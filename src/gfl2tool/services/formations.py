from __future__ import annotations

import json
from typing import Any

from .. import reference
from ..repository import Repository, utc_now
from .dolls import resolve_linked_owned_doll_row


class FormationService:
    MAX_MEMBERS = 6

    def __init__(self, repo: Repository):
        self.repo = repo

    def _owned_doll_row(self, doll_id: int) -> dict[str, Any] | None:
        """Resolve direct and linked-form ownership without duplicating DB rows."""
        doll_id = int(doll_id)
        direct = self.repo.con.execute(
            "SELECT doll_id,name FROM dolls WHERE doll_id=?",
            (doll_id,),
        ).fetchone()
        if direct is not None:
            return dict(direct)

        stored_rows = [
            dict(row)
            for row in self.repo.con.execute("SELECT doll_id,name FROM dolls")
        ]
        return resolve_linked_owned_doll_row(stored_rows, doll_id)

    def _insert_plan_uncommitted(self, name: str, notes: str = "") -> int:
        name = name.strip()
        if not name:
            raise ValueError("제대 이름을 입력하세요.")
        if self.repo.con.execute("SELECT 1 FROM formation_plans WHERE name=?", (name,)).fetchone():
            raise ValueError("같은 이름의 제대가 이미 있습니다.")
        now = utc_now()
        cur = self.repo.con.execute(
            "INSERT INTO formation_plans(name,notes,created_at,updated_at) VALUES(?,?,?,?)",
            (name, notes.strip(), now, now),
        )
        return int(cur.lastrowid)

    def create(self, name: str, notes: str = "") -> int:
        with self.repo.transaction():
            return self._insert_plan_uncommitted(name, notes)

    def _unique_shared_name(self, requested: str) -> str:
        base = str(requested or "공유 제대").strip()[:100] or "공유 제대"
        existing = {
            str(row["name"])
            for row in self.repo.con.execute("SELECT name FROM formation_plans")
            if row["name"]
        }
        candidate = f"{base} (공유)"[:100]
        if candidate not in existing:
            return candidate
        for index in range(2, 1000):
            suffix = f" (공유 {index})"
            candidate = f"{base[:max(1, 100 - len(suffix))]}{suffix}"
            if candidate not in existing:
                return candidate
        raise ValueError("공유 제대 이름을 만들 수 없습니다. 기존 제대 이름을 정리한 뒤 다시 시도하세요.")

    def create_shared(self, name: str, members: list[dict[str, Any]]) -> int:
        """Create a formation-only shared plan atomically.

        Shared links deliberately carry no remolding assignments or targets.
        Every referenced Doll must be owned directly or through a linked ownership
        form; otherwise the whole import is rejected before a plan is created.
        """
        normalized: list[tuple[int, int]] = []
        seen_positions: set[int] = set()
        seen_dolls: set[int] = set()
        missing: list[str] = []
        for row in members[: self.MAX_MEMBERS]:
            try:
                position = int(row.get("position") or 0)
                doll_id = int(row.get("doll_id") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            if not 1 <= position <= self.MAX_MEMBERS or doll_id <= 0:
                continue
            if position in seen_positions or doll_id in seen_dolls:
                raise ValueError("공유 제대 데이터에 슬롯 또는 인형이 중복되어 있습니다.")
            seen_positions.add(position)
            seen_dolls.add(doll_id)
            owned = self._owned_doll_row(doll_id)
            if owned is None:
                label = str(row.get("name") or reference.dolls().get(doll_id) or doll_id)
                missing.append(label)
            normalized.append((position, doll_id))
        if not normalized:
            raise ValueError("공유 제대에 가져올 인형이 없습니다.")
        if missing:
            raise ValueError("현재 보유 데이터에 없는 인형이 있습니다: " + ", ".join(missing))
        shared_name = self._unique_shared_name(name)
        with self.repo.transaction():
            plan_id = self._insert_plan_uncommitted(shared_name)
            for position, doll_id in sorted(normalized):
                self._set_member_uncommitted(plan_id, position, doll_id)
        return plan_id

    def list(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.repo.con.execute(
                """SELECT p.*, COUNT(m.position) AS member_count
                   FROM formation_plans AS p
                   LEFT JOIN formation_members AS m ON m.plan_id=p.id
                   GROUP BY p.id
                   ORDER BY p.updated_at DESC,p.name"""
            )
        ]

    def delete(self, plan_id: int) -> None:
        from .formation_preferences import FormationMemberPreferenceStore
        from ..atomic_io import atomic_write_bytes
        store = FormationMemberPreferenceStore(self.repo.path.parent)
        previous = store.path.read_bytes() if store.path.is_file() else None
        try:
            with self.repo.transaction():
                self.repo.con.execute("DELETE FROM formation_plans WHERE id=?", (plan_id,))
                store.remove_captured_formation(plan_id)
        except BaseException:
            if previous is not None and (not store.path.is_file() or store.path.read_bytes() != previous):
                atomic_write_bytes(store.path, previous)
            raise

    def rename(self, plan_id: int, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("제대 이름을 입력하세요.")
        if self.repo.con.execute("SELECT 1 FROM formation_plans WHERE name=? AND id<>?", (name, plan_id)).fetchone():
            raise ValueError("같은 이름의 제대가 이미 있습니다.")
        with self.repo.transaction():
            self.repo.con.execute(
                "UPDATE formation_plans SET name=?,updated_at=? WHERE id=?",
                (name, utc_now(), plan_id),
            )

    def get(self, plan_id: int) -> dict[str, Any]:
        with self.repo.read_transaction():
            plan = self.repo.con.execute("SELECT * FROM formation_plans WHERE id=?", (plan_id,)).fetchone()
            if not plan:
                raise ValueError("제대 계획을 찾을 수 없습니다.")
            members: list[dict[str, Any]] = []
            for row in self.repo.con.execute(
                "SELECT * FROM formation_members WHERE plan_id=? ORDER BY position", (plan_id,)
            ):
                raw = dict(row)
                members.append({
                    "plan_id": int(raw["plan_id"]),
                    "position": int(raw["position"]),
                    "doll_id": int(raw["doll_id"]),
                    "doll_name": raw.get("doll_name"),
                    "remolding_uids": json.loads(raw.get("remolding_uids_json") or "[]"),
                    "remolding_targets": json.loads(raw.get("remolding_targets_json") or "{}"),
                })
            return {**dict(plan), "members": members}

    def _validate_inventory_resources(self, remolding_uids: list[str]) -> None:
        for uid in remolding_uids:
            if not self.repo.exists("remoldings", "uid", uid):
                raise ValueError(f"보유하지 않은 리몰딩입니다: {uid}")

    def _validate_plan_uniqueness(
        self,
        plan_id: int,
        position: int,
        doll_id: int,
        remolding_uids: list[str],
    ) -> None:
        duplicate = self.repo.con.execute(
            "SELECT position FROM formation_members WHERE plan_id=? AND doll_id=? AND position<>?",
            (plan_id, doll_id, position),
        ).fetchone()
        if duplicate:
            raise ValueError(f"이 인형은 이미 {duplicate['position']}번 슬롯에 배치되어 있습니다.")

        remoldings = set(remolding_uids)
        if len(remoldings) != len(remolding_uids):
            raise ValueError("한 슬롯에 같은 리몰딩을 중복 배치할 수 없습니다.")
        for row in self.repo.con.execute(
            "SELECT position,remolding_uids_json FROM formation_members "
            "WHERE plan_id=? AND position<>?",
            (plan_id, position),
        ):
            other_pos = int(row["position"])
            if remoldings & set(json.loads(row["remolding_uids_json"] or "[]")):
                raise ValueError(f"같은 리몰딩이 {other_pos}번 슬롯에서 이미 사용 중입니다.")

    def _set_member_uncommitted(
        self,
        plan_id: int,
        position: int,
        doll_id: int,
        *,
        remolding_uids: list[str] | None = None,
        remolding_targets: dict[str, Any] | None = None,
    ) -> None:
        if position < 1 or position > self.MAX_MEMBERS:
            raise ValueError(f"제대 슬롯은 1~{self.MAX_MEMBERS} 범위입니다.")
        if not self.repo.con.execute("SELECT 1 FROM formation_plans WHERE id=?", (plan_id,)).fetchone():
            raise ValueError("제대 계획을 찾을 수 없습니다.")

        doll_row = self._owned_doll_row(doll_id)
        if doll_row is None:
            raise ValueError("선택한 인형이 현재 보유 데이터에 없습니다.")

        remolding_uids = [str(x) for x in (remolding_uids or [])]
        remolding_targets = self._normalize_remolding_targets(remolding_targets or {})
        self._validate_inventory_resources(remolding_uids)
        self._validate_plan_uniqueness(plan_id, position, doll_id, remolding_uids)

        display_name = (doll_row["name"] if doll_row["name"] else None) or reference.dolls().get(doll_id)
        self.repo.con.execute(
            """INSERT OR REPLACE INTO formation_members
               (plan_id,position,doll_id,doll_name,remolding_uids_json,remolding_targets_json)
               VALUES(?,?,?,?,?,?)""",
            (
                plan_id,
                position,
                doll_id,
                display_name,
                json.dumps(remolding_uids, ensure_ascii=False),
                json.dumps(remolding_targets, ensure_ascii=False),
            ),
        )
        self.repo.con.execute("UPDATE formation_plans SET updated_at=? WHERE id=?", (utc_now(), plan_id))

    def set_member(
        self,
        plan_id: int,
        position: int,
        doll_id: int,
        *,
        remolding_uids: list[str] | None = None,
        remolding_targets: dict[str, Any] | None = None,
    ) -> None:
        with self.repo.transaction():
            self._set_member_uncommitted(
                plan_id, position, doll_id,
                remolding_uids=remolding_uids,
                remolding_targets=remolding_targets,
            )

    def add_members(self, plan_id: int, doll_ids: list[int]) -> dict[str, Any]:
        """Append owned dolls to the first free formation slots atomically."""
        plan = self.get(plan_id)
        occupied_positions = {int(row["position"]) for row in plan["members"]}
        occupied_dolls = {int(row["doll_id"]) for row in plan["members"]}
        free_positions = [
            position
            for position in range(1, self.MAX_MEMBERS + 1)
            if position not in occupied_positions
        ]
        requested: list[int] = []
        seen = set(occupied_dolls)
        for raw in doll_ids:
            doll_id = int(raw)
            if doll_id <= 0 or doll_id in seen:
                continue
            requested.append(doll_id)
            seen.add(doll_id)
        if not requested:
            return plan
        if len(requested) > len(free_positions):
            raise ValueError(f"남은 제대 자리는 {len(free_positions)}칸입니다.")
        with self.repo.transaction():
            for position, doll_id in zip(free_positions, requested):
                self._set_member_uncommitted(plan_id, position, doll_id)
        return self.get(plan_id)


    def _normalize_remolding_targets(self, targets: dict[str, Any]) -> dict[str, dict[str, int]]:
        from .remolding_recommendation import RemoldingRecommendationService
        options = reference.remolding_options()
        normalized: dict[str, dict[str, int]] = {}
        for key, value in (targets or {}).items():
            option = options.get(str(key))
            if not option:
                continue
            spec = RemoldingRecommendationService.normalize_target_spec(value, int(option.get("maxLevel") or 0), int(option.get("weight") or 100))
            if spec:
                normalized[str(key)] = spec
        return normalized

    @staticmethod
    def _merge_optimized_members(
        plan: dict[str, Any],
        optimized_members: dict[int, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        final_members: list[dict[str, Any]] = []
        positions = {str(member['position']) for member in plan['members']}
        normalized = {str(pos): row for pos, row in optimized_members.items()}
        if len(normalized) != len(optimized_members) or set(normalized) - positions:
            raise ValueError('현재 제대에 없는 슬롯의 자동 배치 결과입니다. 다시 계산하세요.')
        for member in plan["members"]:
            pos = int(member["position"])
            suggestion = normalized.get(str(pos))
            if suggestion is None:
                raise ValueError(f"{pos}번 슬롯의 자동 배치 결과가 없습니다. 다시 계산하세요.")
            if not isinstance(suggestion, dict) or ("doll_id" in suggestion and suggestion["doll_id"] != member["doll_id"]):
                raise ValueError(f"{pos}번 슬롯의 인형이 변경됐습니다. 다시 계산하세요.")
            uids = suggestion.get("remolding_uids")
            if not isinstance(uids, list):
                raise ValueError(f"{pos}번 슬롯의 리몰딩 목록이 잘못됐습니다. 다시 계산하세요.")
            row = dict(member)
            row["remolding_uids"] = [str(x) for x in uids]
            final_members.append(row)
        return final_members

    def _validate_final_remolding_members(self, final_members: list[dict[str, Any]]) -> None:
        doll_seen: dict[int, int] = {}
        remolding_seen: dict[str, int] = {}
        for row in final_members:
            pos = int(row["position"])
            doll_id = int(row["doll_id"])
            if doll_id in doll_seen:
                raise ValueError(
                    f"같은 인형이 {doll_seen[doll_id]}번과 {pos}번 슬롯에 중복 배치되어 있습니다."
                )
            doll_seen[doll_id] = pos

            remoldings = [str(x) for x in row.get("remolding_uids", [])]
            self._validate_inventory_resources(remoldings)
            if len(remoldings) != len(set(remoldings)):
                raise ValueError(f"{pos}번 슬롯의 리몰딩 목록에 같은 항목이 중복되어 있습니다.")
            for uid in remoldings:
                previous = remolding_seen.get(uid)
                if previous is not None:
                    raise ValueError(
                        f"같은 리몰딩이 {previous}번과 {pos}번 슬롯에서 중복 사용됩니다."
                    )
                remolding_seen[uid] = pos

    def _write_remolding_members(
        self,
        plan_id: int,
        final_members: list[dict[str, Any]],
    ) -> None:
        with self.repo.transaction():
            for row in final_members:
                self.repo.con.execute(
                    """UPDATE formation_members
                       SET remolding_uids_json=?
                       WHERE plan_id=? AND position=?""",
                    (
                        json.dumps([str(x) for x in row.get("remolding_uids", [])], ensure_ascii=False),
                        plan_id,
                        int(row["position"]),
                    ),
                )
            self.repo.con.execute(
                "UPDATE formation_plans SET updated_at=? WHERE id=?",
                (utc_now(), plan_id),
            )

    def apply_remolding_plan(
        self,
        plan_id: int,
        optimized_members: dict[int, dict[str, Any]],
    ) -> dict[str, Any]:
        """Atomically apply a remolding optimizer preview to one formation."""
        plan = self.get(plan_id)
        if not plan["members"]:
            raise ValueError("적용할 제대 인형이 없습니다.")

        final_members = self._merge_optimized_members(plan, optimized_members)
        self._validate_final_remolding_members(final_members)
        self._write_remolding_members(plan_id, final_members)
        return self.get(plan_id)

    def remove_member(self, plan_id: int, position: int) -> None:
        with self.repo.transaction():
            self.repo.con.execute(
                "DELETE FROM formation_members WHERE plan_id=? AND position=?", (plan_id, position)
            )
            self.repo.con.execute("UPDATE formation_plans SET updated_at=? WHERE id=?", (utc_now(), plan_id))

    def list_game_formations(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        doll_names = {
            int(row["doll_id"]): str(row["name"])
            for row in self.repo.con.execute("SELECT doll_id,name FROM dolls WHERE name IS NOT NULL AND name<>''")
        }
        fallback_names = reference.dolls()
        for row in self.repo.con.execute("SELECT * FROM game_formations ORDER BY id"):
            members = json.loads(row["members_json"])
            names: list[str] = []
            for member in members:
                did = int(member.get("doll_id", 0) or 0)
                if did <= 0:
                    continue
                name = doll_names.get(did) or member.get("doll_name") or fallback_names.get(did) or str(did)
                names.append(str(name))
            out.append({**dict(row), "members": members, "member_names": names})
        if out:
            from .account_v35 import read_saved_v35
            from .saved_formations import match_saved_formations
            observations = match_saved_formations(out, read_saved_v35(self.repo))
            for row in out:
                row['observation'] = observations.get(row['id'])
                if row['observation'] is not None:
                    positions = [int(slot['slot_position']) for slot in row['observation']['slots'] if int(slot['doll_id'] or 0)>0]
                    row['members'] = [dict(member, position=position) for member, position in zip(row['members'], positions)]
        return out

    def import_game_formation(self, game_formation_id: int, new_name: str | None = None, *, restore_remoldings: bool = False) -> int:
        row = next((r for r in self.list_game_formations() if r['id']==game_formation_id), None)
        if not row:
            raise ValueError("캡처된 게임 제대를 찾을 수 없습니다.")
        base_name = str(row["name"] or "게임 제대")
        name = (new_name or f"{base_name} 복사본").strip()
        candidate = name
        suffix = 2
        while self.repo.con.execute("SELECT 1 FROM formation_plans WHERE name=?", (candidate,)).fetchone():
            candidate = f"{name} ({suffix})"
            suffix += 1

        observation = row.get('observation')
        if observation is not None and self.repo.con.in_transaction:
            raise ValueError('저장 제대 가져오기는 독립 작업으로 실행해야 합니다.')
        if restore_remoldings and observation is None:
            raise ValueError('저장 제대의 검증된 리몰딩 정보가 없습니다.')
        by_position = {int(slot['slot_position']): slot for slot in observation['slots']} if observation else {}
        from .saved_formations import remolding_uids
        prepared = []
        seen = set()
        for index, member in enumerate(row['members'], 1):
            position = int(member.get('position', index))
            doll_id = int(member.get('doll_id', 0) or 0)
            if doll_id <= 0:
                continue
            if not 1 <= position <= self.MAX_MEMBERS or position in seen:
                raise ValueError('지원하지 않는 저장 제대 슬롯 또는 중복 위치입니다.')
            seen.add(position)
            uids = remolding_uids(by_position[position]) if restore_remoldings else []
            prepared.append((position, doll_id, uids))
        # The original snapshot is stored with existing user preferences, not
        # editable turn cycles or the global current equipment state.
        from .formation_preferences import FormationMemberPreferenceStore
        from ..atomic_io import atomic_write_bytes
        store = FormationMemberPreferenceStore(self.repo.path.parent)
        previous = store.path.read_bytes() if observation and store.path.is_file() else None
        writing = False
        try:
            with self.repo.transaction():
                plan_id = self._insert_plan_uncommitted(candidate)
                for position, doll_id, uids in prepared:
                    self._set_member_uncommitted(plan_id, position, doll_id, remolding_uids=uids)
                if observation is not None:
                    created_at = self.repo.con.execute('SELECT created_at FROM formation_plans WHERE id=?',(plan_id,)).fetchone()[0]
                    writing = True
                    store.save_captured_formation(plan_id, created_at, observation)
        except BaseException:
            if writing:
                if previous is None:
                    store.path.unlink(missing_ok=True)
                else:
                    atomic_write_bytes(store.path, previous)
            raise
        return plan_id

    def captured_formation(self, plan_id: int):
        from .formation_preferences import FormationMemberPreferenceStore
        row = self.repo.con.execute('SELECT created_at FROM formation_plans WHERE id=?',(plan_id,)).fetchone()
        if row is None:
            return None
        return FormationMemberPreferenceStore(self.repo.path.parent).captured_formation(plan_id, row['created_at'])
