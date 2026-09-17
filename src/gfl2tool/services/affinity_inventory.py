from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from ..atomic_io import atomic_write_json


AFFINITY_INVENTORY_FILE = "affinity_inventory.json"
AFFINITY_INVENTORY_SCHEMA = 1
MAX_AFFINITY_ITEM_QUANTITY = 99_999


class AffinityInventoryStore:
    """Persist user-entered RAM/gift inventory in the normal data directory.

    The file intentionally lives next to the SQLite database so the existing
    full-data backup/restore path includes it automatically. Item names are the
    stable key because affinity reference data is user-facing and does not
    currently expose a separate gift identifier.
    """

    def __init__(self, data_root: str | Path):
        self.path = Path(data_root) / AFFINITY_INVENTORY_FILE

    @staticmethod
    def _clean_counts(raw: object) -> dict[str, int]:
        if not isinstance(raw, Mapping):
            return {}
        clean: dict[str, int] = {}
        for name, value in raw.items():
            key = str(name or "").strip()
            if not key:
                continue
            try:
                count = max(0, min(MAX_AFFINITY_ITEM_QUANTITY, int(value)))
            except (TypeError, ValueError):
                continue
            if count:
                clean[key] = count
        return clean

    def load(self) -> dict[str, int]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        return self._clean_counts(payload.get("items"))

    def save(self, counts: Mapping[str, int]) -> Path:
        clean = self._clean_counts(counts)
        payload = {
            "schema": AFFINITY_INVENTORY_SCHEMA,
            "items": clean,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return atomic_write_json(self.path, payload, ensure_ascii=False, indent=2)
