"""Optional item ID names with visible, evidence-based confidence levels.

Bundled names are verified against the specified static reference. Unverified
legacy candidates are never automatically linked.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Mapping
from .. import reference


@dataclass(frozen=True)
class ItemIdentity:
    name: str
    status: str
    gift_base: int | None = None

    @property
    def label(self) -> str:
        return self.name if self.status in {"user_verified", "table_verified"} else f"{self.name} (후보)"

    @property
    def explanation(self) -> str:
        if self.status == "table_verified":
            return "게임 Table의 아이템 이름입니다."
        if self.status == "user_verified":
            return "사용자가 게임 스크린샷으로 확인한 아이템 ID/이름입니다."
        return "스크린샷·CSV 수량·배열 순서로 추정한 이름이며 확정되지 않았습니다."


@lru_cache(maxsize=1)
def item_identity_map() -> dict[int, ItemIdentity]:
    path = resources.files("gfl2tool.reference_data").joinpath("item_name_candidates.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    items: dict[int, ItemIdentity] = {}
    for entry in raw.get("entries", []):
        if not isinstance(entry, dict):
            continue
        try:
            item_id = int(entry.get("id") or 0)
        except (TypeError, ValueError):
            continue
        name = str(entry.get("name_ko") or "").strip()
        status = str(entry.get("status") or "")
        if item_id > 0 and name and status in {"user_verified", "table_verified", "visual_match_candidate", "visual_match_candidate_previous_review", "inferred_by_elimination"}:
            items[item_id] = ItemIdentity(name, status, entry.get("gift_base"))
    return items


def item_identities() -> dict[int, ItemIdentity]:
    result = dict(item_identity_map())
    for row in reference.account_reference().get("items", []):
        if row.get("name_ko"):
            result[row["id"]] = ItemIdentity(row["name_ko"], "table_verified", row.get("gift_base"))
    return result


def item_identity(item_id: int, *, identities: Mapping[int, ItemIdentity] | None = None) -> ItemIdentity | None:
    """Look up one item, optionally reusing a previously loaded catalog."""
    return (item_identities() if identities is None else identities).get(int(item_id))
