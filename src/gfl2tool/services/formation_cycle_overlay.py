from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from ..atomic_io import atomic_write_json
from ..user_json import read_user_json, versioned_maps

SCHEMA_ID = "gfl2-formation-cycle-overlay-state"
SCHEMA_VERSION = 3


def _clean_member_order(values: Iterable[object] | None) -> list[int]:
    out: list[int] = []
    seen: set[int] = set()
    for raw in values or []:
        try:
            doll_id = int(raw)
        except (TypeError, ValueError):
            continue
        if doll_id <= 0 or doll_id in seen:
            continue
        seen.add(doll_id)
        out.append(doll_id)
    return out


def _normalized_member_order(saved: Iterable[object] | None, available: Iterable[object] | None) -> list[int]:
    available_order = _clean_member_order(available)
    allowed = set(available_order)
    out = [doll_id for doll_id in _clean_member_order(saved) if doll_id in allowed]
    seen = set(out)
    out.extend(doll_id for doll_id in available_order if doll_id not in seen)
    return out


class FormationCycleOverlayStateStore:
    """Formation-local cycle overlay geometry and member display order."""

    def __init__(self, data_dir: str | Path):
        self.path = Path(data_dir) / "formation_cycle_overlay_states.json"

    @staticmethod
    def empty_payload() -> dict[str, Any]:
        return {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "plans": {},
            "member_orders": {},
        }

    @staticmethod
    def _clean_states(plans: object) -> dict[str, dict[str, int]]:
        raw_plans = plans if isinstance(plans, dict) else {}
        clean: dict[str, dict[str, int]] = {}
        for plan_id, state in raw_plans.items():
            if not isinstance(state, dict):
                continue
            row: dict[str, int] = {}
            for key in ("x", "y", "width", "height", "opacity", "scale"):
                try:
                    row[key] = int(state[key])
                except (KeyError, TypeError, ValueError):
                    continue
            if row:
                clean[str(plan_id)] = row
        return clean

    @staticmethod
    def _clean_orders(member_orders: object) -> dict[str, list[int]]:
        raw_orders = member_orders if isinstance(member_orders, dict) else {}
        clean: dict[str, list[int]] = {}
        for plan_id, order in raw_orders.items():
            values = _clean_member_order(order if isinstance(order, list) else [])
            if values:
                clean[str(plan_id)] = values
        return clean

    @staticmethod
    def _valid(raw):
        return (versioned_maps(raw, SCHEMA_ID, (1, 2, SCHEMA_VERSION), ('plans',), ('member_orders',)) and all(isinstance(v, dict) for v in raw['plans'].values()) and all(isinstance(v, list) for v in raw.get('member_orders', {}).values()))

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return self.empty_payload()
        try:
            raw = read_user_json(self.path, self._valid)
        except ValueError:
            return self.empty_payload()
        if raw is None:
            return self.empty_payload()
        if not isinstance(raw, dict) or raw.get("schema_id") != SCHEMA_ID:
            return self.empty_payload()
        version = int(raw.get("schema_version") or 0)
        if version == 1:
            # v1 contained only geometry under plans. Preserve it and start with
            # no explicit member ordering.
            return {
                "schema_id": SCHEMA_ID,
                "schema_version": SCHEMA_VERSION,
                "plans": self._clean_states(raw.get("plans")),
                "member_orders": {},
            }
        if version == 2:
            # v2 added per-formation member ordering.  v3 adds a proportional
            # UI scale while keeping the older geometry fields readable.
            return {
                "schema_id": SCHEMA_ID,
                "schema_version": SCHEMA_VERSION,
                "plans": self._clean_states(raw.get("plans")),
                "member_orders": self._clean_orders(raw.get("member_orders")),
            }
        if version != SCHEMA_VERSION:
            return self.empty_payload()
        return {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "plans": self._clean_states(raw.get("plans")),
            "member_orders": self._clean_orders(raw.get("member_orders")),
        }

    def save(self, payload: dict[str, Any]) -> Path:
        read_user_json(self.path, self._valid)
        clean = {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "plans": self._clean_states(payload.get("plans")),
            "member_orders": self._clean_orders(payload.get("member_orders")),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return atomic_write_json(self.path, clean, ensure_ascii=False, indent=2)

    def state_for(self, plan_id: int) -> dict[str, int]:
        return dict((self.load().get("plans") or {}).get(str(int(plan_id)), {}) or {})

    def set_state(self, plan_id: int, state: dict[str, Any]) -> Path:
        payload = self.load()
        clean: dict[str, int] = {}
        for key in ("x", "y", "width", "height", "opacity", "scale"):
            try:
                clean[key] = int(state[key])
            except (KeyError, TypeError, ValueError):
                continue
        plans = payload.setdefault("plans", {})
        if clean:
            plans[str(int(plan_id))] = clean
        else:
            plans.pop(str(int(plan_id)), None)
        return self.save(payload)

    def order_for(self, plan_id: int, available_doll_ids: Iterable[object]) -> list[int]:
        payload = self.load()
        saved = (payload.get("member_orders") or {}).get(str(int(plan_id)), [])
        return _normalized_member_order(saved, available_doll_ids)

    def set_order(self, plan_id: int, ordered_doll_ids: Iterable[object]) -> Path:
        payload = self.load()
        orders = payload.setdefault("member_orders", {})
        order = _clean_member_order(ordered_doll_ids)
        if order:
            orders[str(int(plan_id))] = order
        else:
            orders.pop(str(int(plan_id)), None)
        return self.save(payload)

    def clear_plan(self, plan_id: int) -> Path:
        payload = self.load()
        key = str(int(plan_id))
        (payload.get("plans") or {}).pop(key, None)
        (payload.get("member_orders") or {}).pop(key, None)
        return self.save(payload)
