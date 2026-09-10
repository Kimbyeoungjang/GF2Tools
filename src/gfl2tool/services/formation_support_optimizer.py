from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Iterable

from .. import reference
from ..repository import Repository, utc_now
from .dolls import DollCharacterResolver
from .formations import FormationService

ATTACK_BOOST_KEY = "sentinel_1"  # 공격 강화
ATTACK_COOP_KEY = "support_1"   # 공격 협동
ELEMENT_COOP_KEYS = {
    "hydro": "support_7",
    "burn": "support_8",
    "freeze": "support_9",
    "electric": "support_10",
    "corrosion": "support_11",
    "physical": "support_12",
}
COOP_KEYS = frozenset({ATTACK_COOP_KEY, *ELEMENT_COOP_KEYS.values()})


@dataclass(frozen=True)
class SupportTargetPlan:
    position: int
    doll_id: int
    character_key: str
    name: str
    allocation_rank: int
    cooperation_keys: tuple[str, ...]
    targets: dict[str, dict[str, int]]
    simplified: bool = False


class FormationSupportOptimizer:
    """Build formation-local target presets for support Dolls.

    Cooperation stats are team-wide and explicitly non-stacking in the reference
    data, so this planner assigns each cooperation option to at most one support.
    Element cooperation follows the damage dealers' deck elements and may be
    carried by any support Doll: the team-wide buff target is more important than
    matching the carrier's own element. Existing non-cooperation targets are
    preserved. A support carrying two cooperation goals drops the mandatory
    attack-boost target and gives both cooperation goals the highest priority.
    """

    def __init__(self, repo: Repository):
        self.repo = repo
        self.formations = FormationService(repo)
        self.resolver = DollCharacterResolver(repo)
        self.options = reference.remolding_options()
        self.element_names = reference.remolding_rules().get("element_names", {})

    @staticmethod
    def _clean_order(values: Iterable[object] | None) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for raw in values or []:
            key = str(raw or "").strip()
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        return out

    def _rank_by_key(self, members: list[dict[str, Any]], priority_order: Iterable[object] | None) -> dict[str, int]:
        formation_keys: list[str] = []
        for member in sorted(members, key=lambda row: int(row.get("position") or 0)):
            key = self.resolver.character_key_for_doll(int(member.get("doll_id") or 0))
            if key and key not in formation_keys:
                formation_keys.append(key)
        requested = self._clean_order(priority_order)
        ordered = [key for key in requested if key in formation_keys]
        ordered.extend(key for key in formation_keys if key not in ordered)
        return {key: index + 1 for index, key in enumerate(ordered)}

    def _character_meta(self, member: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
        key = self.resolver.character_key_for_doll(int(member.get("doll_id") or 0))
        if not key:
            return None
        try:
            return key, self.resolver.recommendation.get_character(key)
        except ValueError:
            return None

    def _formation_elements(
        self,
        members: list[dict[str, Any]],
        rank_by_key: dict[str, int],
    ) -> list[str]:
        # Damage-dealer elements define the deck first. Support-only elements are
        # a fallback for squads that contain no non-support Doll.
        rows: list[tuple[int, int, str]] = []
        fallback: list[tuple[int, int, str]] = []
        for member in members:
            resolved = self._character_meta(member)
            if resolved is None:
                continue
            key, char = resolved
            element = str(char.get("elementType") or "")
            if element not in ELEMENT_COOP_KEYS:
                continue
            row = (
                int(rank_by_key.get(key) or 999),
                int(member.get("position") or 999),
                element,
            )
            fallback.append(row)
            if str(char.get("dollType") or "") != "support":
                rows.append(row)
        source = rows or fallback
        # Keep the first occurrence in formation allocation-priority order.  This
        # makes the primary deck element deterministic when several are present.
        seen: set[str] = set()
        elements: list[str] = []
        for _rank, _position, element in sorted(source):
            if element not in seen:
                seen.add(element)
                elements.append(element)
        return elements

    def _target_spec(self, key: str, *, priority: int, weight: int) -> dict[str, int]:
        option = self.options.get(key) or {}
        level = int(option.get("maxLevel") or 1)
        return {"level": max(1, level), "weight": max(0, int(weight)), "priority": max(1, int(priority))}

    def _normalize_targets(self, targets: dict[str, Any]) -> dict[str, dict[str, int]]:
        normalized: dict[str, dict[str, int]] = {}
        for option_key, requested in targets.items():
            option = self.options.get(str(option_key))
            if not option:
                continue
            spec = self.resolver.recommendation.normalize_target_spec(
                requested,
                int(option.get("maxLevel") or 0),
                int(option.get("weight") or 100),
            )
            if spec:
                normalized[str(option_key)] = spec
        return normalized

    def build_plan(
        self,
        plan_id: int,
        *,
        character_priority_order: Iterable[object] | None = None,
    ) -> dict[str, Any]:
        plan = self.formations.get(int(plan_id))
        members = list(plan.get("members") or [])
        rank_by_key = self._rank_by_key(members, character_priority_order)

        supports: list[tuple[int, int, dict[str, Any], str, dict[str, Any]]] = []
        for member in members:
            resolved = self._character_meta(member)
            if resolved is None:
                continue
            key, char = resolved
            if str(char.get("dollType") or "") != "support":
                continue
            supports.append((
                int(rank_by_key.get(key) or 999),
                int(member.get("position") or 0),
                member,
                key,
                char,
            ))
        supports.sort(key=lambda row: (row[0], row[1]))

        elements = self._formation_elements(members, rank_by_key)
        # Cooperation targets are formation-wide buffs.  Do not constrain an
        # elemental cooperation target to a support Doll with the same element:
        # the damage dealers define which buffs the squad needs, while any support
        # may carry that minor option.  Spread one job per support first, then put
        # overflow onto the lowest-priority support, up to two cooperation goals.
        element_cooperations = [ELEMENT_COOP_KEYS[element] for element in elements]
        cooperation_queue = [*element_cooperations, ATTACK_COOP_KEY]
        assignments: list[list[str]] = [[] for _ in supports]

        pending: list[str] = []
        if supports:
            for coop in cooperation_queue:
                candidate = next((
                    index for index in range(len(supports))
                    if not assignments[index]
                ), None)
                if candidate is None:
                    pending.append(coop)
                else:
                    assignments[candidate].append(coop)

            unassigned: list[str] = []
            for coop in pending:
                candidate = next((
                    index for index in range(len(supports) - 1, -1, -1)
                    if len(assignments[index]) < 2
                ), None)
                if candidate is None:
                    unassigned.append(coop)
                else:
                    assignments[candidate].append(coop)
            pending = unassigned

        output: list[SupportTargetPlan] = []
        option_names = {key: str(meta.get("nameKR") or key) for key, meta in self.options.items()}
        for index, (allocation_rank, position, member, key, char) in enumerate(supports):
            existing = dict(member.get("remolding_targets") or {})
            if not existing:
                existing = self.resolver.recommendation.get_target_profile(key)
            # Cooperation never stacks, so remove any old cooperation target from
            # every support before assigning the unique formation-wide set.
            base = {name: dict(spec) for name, spec in existing.items() if name not in COOP_KEYS}
            assigned = tuple(assignments[index])
            simplified = len(assigned) >= 2
            if simplified:
                # Two cooperation goals are the carrier's first priority. Keep the
                # support's ordinary profile, but move every other goal behind the
                # pair and omit 공격 강화 Lv.6 from this carrier.
                base.pop(ATTACK_BOOST_KEY, None)
                for spec in base.values():
                    try:
                        spec["priority"] = max(2, int(spec.get("priority") or 1) + 1)
                    except (TypeError, ValueError):
                        spec["priority"] = 2
                for coop_key in assigned:
                    base[coop_key] = self._target_spec(coop_key, priority=1, weight=1800)
            else:
                # A normal support still receives the mandatory attack-boost goal.
                base[ATTACK_BOOST_KEY] = self._target_spec(ATTACK_BOOST_KEY, priority=1, weight=1600)
                for coop_index, coop_key in enumerate(assigned):
                    base[coop_key] = self._target_spec(coop_key, priority=2 + coop_index, weight=1400 - coop_index * 100)

            # Formation-local support presets intentionally allow elemental
            # cooperation targets even when the carrier has another element.
            # Use the schema-only target normalizer rather than the character
            # recommendation eligibility filter.
            normalized = self._normalize_targets(base)
            output.append(SupportTargetPlan(
                position=position,
                doll_id=int(member.get("doll_id") or 0),
                character_key=key,
                name=str(char.get("nameKR") or member.get("doll_name") or key),
                allocation_rank=allocation_rank,
                cooperation_keys=assigned,
                targets=normalized,
                simplified=simplified,
            ))

        return {
            "plan_id": int(plan_id),
            "plan_name": str(plan.get("name") or f"제대 {plan_id}"),
            "elements": elements,
            "element_labels": [str(self.element_names.get(element, element)) for element in elements],
            "supports": output,
            "option_names": option_names,
            "unassigned_cooperations": pending,
        }

    def apply_plan(self, plan_id: int, support_plan: dict[str, Any]) -> dict[str, Any]:
        rows = list(support_plan.get("supports") or [])
        if not rows:
            return self.formations.get(int(plan_id))
        current = self.formations.get(int(plan_id))
        members = {int(row.get("position") or 0): row for row in current.get("members") or []}
        with self.repo.transaction():
            for item in rows:
                position = int(item.position if isinstance(item, SupportTargetPlan) else item.get("position") or 0)
                targets = item.targets if isinstance(item, SupportTargetPlan) else dict(item.get("targets") or {})
                member = members.get(position)
                if member is None:
                    raise ValueError(f"{position}번 슬롯의 서포터를 찾지 못했습니다.")
                self.repo.con.execute(
                    """UPDATE formation_members SET remolding_targets_json=?
                       WHERE plan_id=? AND position=?""",
                    (
                        json.dumps(targets, ensure_ascii=False),
                        int(plan_id),
                        position,
                    ),
                )
            self.repo.con.execute(
                "UPDATE formation_plans SET updated_at=? WHERE id=?",
                (utc_now(), int(plan_id)),
            )
        return self.formations.get(int(plan_id))
