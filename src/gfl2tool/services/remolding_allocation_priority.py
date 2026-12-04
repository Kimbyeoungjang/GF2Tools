from __future__ import annotations

from pathlib import Path
from typing import Iterable

from ..atomic_io import atomic_write_json
from ..user_json import read_user_json, versioned_maps

SCHEMA_ID = "gfl2-remolding-allocation-priority"
SCHEMA_VERSION = 1


def _clean_order(values: Iterable[object]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        key = str(raw or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def _normalized_subset(saved: Iterable[object], available: Iterable[object]) -> list[str]:
    available_order = _clean_order(available)
    allowed = set(available_order)
    out = [key for key in _clean_order(saved) if key in allowed]
    seen = set(out)
    out.extend(key for key in available_order if key not in seen)
    return out


class RemoldingAllocationPriorityStore:
    """Persist user-defined character ordering for remolding allocation.

    The optimizer page owns one global ranking while formation plans can keep a
    formation-local ranking.  Formation-local ordering is intentionally separate
    because the same Doll may have a different importance in another squad.
    """

    def __init__(self, data_dir: str | Path):
        self.path = Path(data_dir) / "remolding_allocation_priorities.json"

    @staticmethod
    def empty_payload() -> dict:
        return {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "global_order": [],
            "formations": {},
        }

    @staticmethod
    def _valid(raw):
        return (versioned_maps(raw, SCHEMA_ID, (SCHEMA_VERSION,), ('formations',)) and isinstance(raw.get('global_order'), list) and all(isinstance(v, list) for v in raw['formations'].values()))

    def load(self) -> dict:
        if not self.path.is_file():
            return self.empty_payload()
        try:
            raw = read_user_json(self.path, self._valid)
        except ValueError:
            return self.empty_payload()
        if raw is None:
            return self.empty_payload()
        if (
            not isinstance(raw, dict)
            or raw.get("schema_id") != SCHEMA_ID
            or int(raw.get("schema_version") or 0) != SCHEMA_VERSION
        ):
            return self.empty_payload()
        formations = raw.get("formations") if isinstance(raw.get("formations"), dict) else {}
        return {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "global_order": _clean_order(raw.get("global_order") or []),
            "formations": {
                str(plan_id): _clean_order(order if isinstance(order, list) else [])
                for plan_id, order in formations.items()
            },
        }

    def save(self, payload: dict) -> Path:
        read_user_json(self.path, self._valid)
        clean = self.empty_payload()
        clean["global_order"] = _clean_order(payload.get("global_order") or [])
        clean["formations"] = {
            str(plan_id): _clean_order(order if isinstance(order, list) else [])
            for plan_id, order in dict(payload.get("formations") or {}).items()
            if _clean_order(order if isinstance(order, list) else [])
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return atomic_write_json(self.path, clean, ensure_ascii=False, indent=2)

    def global_order(self, available_keys: Iterable[object]) -> list[str]:
        return _normalized_subset(self.load().get("global_order") or [], available_keys)

    def set_global_order(self, ordered_keys: Iterable[object]) -> Path:
        payload = self.load()
        payload["global_order"] = _clean_order(ordered_keys)
        return self.save(payload)

    def update_global_subset(self, ordered_subset: Iterable[object]) -> Path:
        """Reorder only the supplied characters while preserving all other ranks."""
        subset = _clean_order(ordered_subset)
        if not subset:
            return self.set_global_order([])
        payload = self.load()
        current = _clean_order(payload.get("global_order") or [])
        subset_set = set(subset)
        indices = [index for index, key in enumerate(current) if key in subset_set]
        insert_at = min(indices) if indices else len(current)
        remaining = [key for key in current if key not in subset_set]
        insert_at = min(insert_at, len(remaining))
        payload["global_order"] = remaining[:insert_at] + subset + remaining[insert_at:]
        return self.save(payload)

    def formation_order(self, plan_id: int, available_keys: Iterable[object]) -> list[str]:
        payload = self.load()
        saved = (payload.get("formations") or {}).get(str(int(plan_id)), [])
        return _normalized_subset(saved, available_keys)

    def set_formation_order(self, plan_id: int, ordered_keys: Iterable[object]) -> Path:
        payload = self.load()
        formations = payload.setdefault("formations", {})
        order = _clean_order(ordered_keys)
        if order:
            formations[str(int(plan_id))] = order
        else:
            formations.pop(str(int(plan_id)), None)
        return self.save(payload)

    def clear_formation(self, plan_id: int) -> Path:
        payload = self.load()
        (payload.get("formations") or {}).pop(str(int(plan_id)), None)
        return self.save(payload)
