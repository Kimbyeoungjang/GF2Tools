from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from ..atomic_io import atomic_write_bytes
from ..user_json import read_user_json, versioned_maps

SCHEMA_ID = "gfl2-formation-member-preferences"
SCHEMA_VERSION = 1
MAX_TURNS = 64
MAX_ACTION_LENGTH = 240


def _clean_actions(value: object) -> list[str]:
    rows = value if isinstance(value, list) else []
    out = [str(item or "").strip()[:MAX_ACTION_LENGTH] for item in rows[:MAX_TURNS]]
    while out and not out[-1]:
        out.pop()
    return out


class FormationMemberPreferenceStore:
    """Formation-local display, skill-cycle overrides and read-only saved observations.

    Preferences deliberately live outside the strict SQLite schema. They are
    user presentation/planning choices; saved observations are a separate map.
    Both are backed up with the other user-side JSON files.
    """

    def __init__(self, data_dir: str | Path):
        self.path = Path(data_dir) / "formation_member_preferences.json"

    @staticmethod
    def _valid(raw):
        return (versioned_maps(raw, SCHEMA_ID, (SCHEMA_VERSION,), ('plans',),
                               ('captured_formations', 'equipment_plans', 'final_panel_presets'))
                and all(isinstance(plan, dict) and all(isinstance(row, dict) for row in plan.values())
                        for plan in raw['plans'].values())
                and all(isinstance(row, dict) for section in ('captured_formations', 'equipment_plans', 'final_panel_presets')
                        for row in raw.get(section, {}).values()))

    def load(self, *, strict=False) -> dict[str, Any]:
        try:
            raw = read_user_json(self.path, self._valid)
        except ValueError:
            if strict:
                raise
            raw = None
        if raw is None:
            return {"schema_id": SCHEMA_ID, "schema_version": SCHEMA_VERSION, "plans": {}}
        plans = raw.get("plans") if isinstance(raw.get("plans"), dict) else {}
        result = {"schema_id": SCHEMA_ID, "schema_version": SCHEMA_VERSION, "plans": dict(plans)}
        if isinstance(raw.get('captured_formations'), dict):
            result['captured_formations'] = dict(raw['captured_formations'])
        if isinstance(raw.get('equipment_plans'), dict):
            result['equipment_plans'] = dict(raw['equipment_plans'])
        if isinstance(raw.get('final_panel_presets'), dict):
            result['final_panel_presets'] = dict(raw['final_panel_presets'])
        return result

    @staticmethod
    def clean_payload(payload: dict[str, Any]) -> dict[str, Any]:
        clean = {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "plans": dict(payload.get("plans") or {}),
        }
        if payload.get('captured_formations'):
            clean['captured_formations'] = dict(payload['captured_formations'])
        if payload.get('equipment_plans'):
            clean['equipment_plans'] = dict(payload['equipment_plans'])
        if payload.get('final_panel_presets'):
            clean['final_panel_presets'] = dict(payload['final_panel_presets'])
        return clean

    def encode(self, payload: dict[str, Any]) -> bytes:
        # Stable LF bytes on Windows and POSIX for crash recovery comparisons.
        return json.dumps(self.clean_payload(payload), ensure_ascii=False, indent=2).encode("utf-8")

    def save(self, payload: dict[str, Any]) -> Path:
        read_user_json(self.path, self._valid)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return atomic_write_bytes(self.path, self.encode(payload))

    def save_captured_formation(self, plan_id: int, created_at: str, observation: dict[str, Any]) -> Path:
        payload = self.load(strict=True)
        payload.setdefault('captured_formations', {})[str(plan_id)] = {
            'created_at': created_at, 'observation': observation,
        }
        return self.save(payload)

    def captured_formation(self, plan_id: int, created_at: str):
        entry = self.load().get('captured_formations', {}).get(str(plan_id))
        if not isinstance(entry, dict) or entry.get('created_at') != created_at:
            return None
        observation = entry.get('observation')
        if isinstance(observation, dict) and isinstance(observation.get('slots'), list):
            return observation
        return None

    def remove_captured_formation(self, plan_id: int) -> None:
        payload = self.load(strict=True)
        captured = payload.get('captured_formations', {}).pop(str(plan_id), None)
        equipment = payload.get('equipment_plans', {}).pop(str(plan_id), None)
        presets = payload.get('final_panel_presets', {}).pop(str(plan_id), None)
        if captured is not None or equipment is not None or presets is not None:
            self.save(payload)

    @staticmethod
    def _keys(plan_id: int, position: int) -> tuple[str, str]:
        return str(int(plan_id)), str(int(position))

    def member(self, plan_id: int, position: int, doll_id: int | None = None) -> dict[str, Any]:
        payload = self.load()
        plan_key, pos_key = self._keys(plan_id, position)
        raw = dict((payload.get("plans") or {}).get(plan_key, {}).get(pos_key, {}) or {})
        if doll_id is not None and int(raw.get("doll_id") or 0) != int(doll_id):
            return {}
        return raw

    def update_member(self, plan_id: int, position: int, doll_id: int, **changes: object) -> Path:
        payload = self.load(strict=True)
        plans = payload.setdefault("plans", {})
        plan_key, pos_key = self._keys(plan_id, position)
        plan = plans.setdefault(plan_key, {})
        current = dict(plan.get(pos_key) or {})
        if int(current.get("doll_id") or 0) != int(doll_id):
            current = {"doll_id": int(doll_id)}
        for key, value in changes.items():
            if key == "skill_cycle":
                value = _clean_actions(value)
            if value in (None, "", []):
                current.pop(key, None)
            else:
                current[key] = value
        current["doll_id"] = int(doll_id)
        if set(current) == {"doll_id"}:
            plan.pop(pos_key, None)
        else:
            plan[pos_key] = current
        if not plan:
            plans.pop(plan_key, None)
        return self.save(payload)

    def clear_member(self, plan_id: int, position: int) -> Path:
        payload = self.load(strict=True)
        plans = payload.get("plans") or {}
        plan_key, pos_key = self._keys(plan_id, position)
        plan = plans.get(plan_key)
        if isinstance(plan, dict):
            plan.pop(pos_key, None)
            if not plan:
                plans.pop(plan_key, None)
        return self.save(payload)

    def clear_plan(self, plan_id: int) -> Path:
        payload = self.load(strict=True)
        plans = payload.get("plans") or {}
        plans.pop(str(int(plan_id)), None)
        return self.save(payload)

    def skill_actions(self, plan_id: int, position: int, doll_id: int) -> list[str]:
        return _clean_actions(self.member(plan_id, position, doll_id).get("skill_cycle"))

    def set_skill_actions(self, plan_id: int, position: int, doll_id: int, actions: list[str]) -> Path:
        return self.update_member(plan_id, position, doll_id, skill_cycle=actions)

    def set_plan_skill_actions(self, plan_id: int, rows: Iterable[dict[str, Any]]) -> Path:
        """Apply multiple formation-local cycles with one atomic JSON write."""
        payload = self.load(strict=True)
        plans = payload.setdefault("plans", {})
        plan_key = str(int(plan_id))
        plan = dict(plans.get(plan_key) or {})
        for raw in rows:
            try:
                position = int(raw.get("position") or 0)
                doll_id = int(raw.get("doll_id") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            if position <= 0 or doll_id <= 0:
                continue
            pos_key = str(position)
            current = dict(plan.get(pos_key) or {})
            if int(current.get("doll_id") or 0) != doll_id:
                current = {"doll_id": doll_id}
            actions = _clean_actions(raw.get("actions"))
            if actions:
                current["skill_cycle"] = actions
            else:
                current.pop("skill_cycle", None)
            current["doll_id"] = doll_id
            if set(current) == {"doll_id"}:
                plan.pop(pos_key, None)
            else:
                plan[pos_key] = current
        if plan:
            plans[plan_key] = plan
        else:
            plans.pop(plan_key, None)
        return self.save(payload)


class FormationSkillCycleAdapter:
    """Adapter exposing the DollSkillCycleDialog store interface for one slot."""

    def __init__(
        self, store: FormationMemberPreferenceStore, plan_id: int, position: int, doll_id: int,
    ):
        self.store = store
        self.plan_id = int(plan_id)
        self.position = int(position)
        self.doll_id = int(doll_id)

    def actions_for(self, _doll_id: int | None) -> list[str]:
        return self.store.skill_actions(self.plan_id, self.position, self.doll_id)

    def set_actions(self, _doll_id: int, actions: list[str]) -> Path:
        return self.store.set_skill_actions(self.plan_id, self.position, self.doll_id, actions)


def formation_cycle_candidates(
    repo, store: FormationMemberPreferenceStore, doll_id: int, *, include_empty: bool = False
) -> list[dict[str, Any]]:
    """Return saved formation slots for one Doll and their local cycles."""
    out: list[dict[str, Any]] = []
    rows = repo.con.execute(
        """SELECT p.id AS plan_id,p.name AS plan_name,m.position
           FROM formation_members AS m
           JOIN formation_plans AS p ON p.id=m.plan_id
           WHERE m.doll_id=?
           ORDER BY p.updated_at DESC,p.id DESC,m.position""",
        (int(doll_id),),
    )
    for raw in rows:
        plan_id = int(raw["plan_id"])
        position = int(raw["position"])
        actions = store.skill_actions(plan_id, position, int(doll_id))
        if not actions and not include_empty:
            continue
        out.append({
            "plan_id": plan_id,
            "plan_name": str(raw["plan_name"] or f"제대 {plan_id}"),
            "position": position,
            "actions": actions,
        })
    return out

