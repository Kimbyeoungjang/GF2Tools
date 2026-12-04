"""Evidence-based gift links, using installed Table and verified bundled fallback.
Manual links are only used for names not covered by verified data.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping

from ..affinity import affinity_items
from .. import reference
from .account_reference import gift_links
from .item_identity import item_identity_map
from ..atomic_io import atomic_write_json
from ..user_json import read_user_json
from .affinity_inventory import MAX_AFFINITY_ITEM_QUANTITY

LINKS_FILENAME = "affinity_item_links.json"
LINKS_SCHEMA = 1

# The user explicitly verified these three IDs against the game screenshots.
# Other verified names come from the installed Table or the bundled reference snapshot.
CONFIRMED_RAM_IDS = {
    "평범한 RAM": 300003,
    "대용량 RAM": 300004,
    "차세대 RAM": 300005,
}



class AffinityItemLinkStore:
    def __init__(self, data_root: str | Path):
        self.path = Path(data_root) / LINKS_FILENAME

    @staticmethod
    def _validate(raw: object) -> dict[str, int]:
        if not isinstance(raw, Mapping):
            return {}
        allowed = {item.name for item in affinity_items()}
        clean: dict[str, int] = {}
        used_ids: set[int] = set()
        for raw_name, raw_id in raw.items():
            name = str(raw_name)
            if name not in allowed or type(raw_id) is not int or not (0 < raw_id <= 2**63 - 1):
                continue
            if raw_id in used_ids:
                # Ambiguous duplicates are not used as mappings.
                continue
            clean[name] = raw_id
            used_ids.add(raw_id)
        return clean

    @staticmethod
    def _valid(raw):
        return (type(raw.get('schema')) is int and raw['schema'] == LINKS_SCHEMA and isinstance(raw.get('links'), dict))

    def load(self) -> dict[str, int]:
        try:
            data = read_user_json(self.path, self._valid)
        except ValueError:
            return {}
        if data is None:
            return {}
        if not isinstance(data, dict) or data.get("schema") != LINKS_SCHEMA:
            return {}
        manual = self._validate(data.get("links"))
        # Preserve legacy files while discarding superseded/conflicting links.
        fixed_ids = set(CONFIRMED_RAM_IDS.values())
        return {name: item_id for name, item_id in manual.items()
                if name not in CONFIRMED_RAM_IDS and item_id not in fixed_ids}

    def resolved_links(self) -> dict[str, int]:
        """Use installed Table first; verified bundled names fill missing links."""
        manual = self.load()
        bundled = gift_links({"items": [{"id": i, "name_ko": x.name, "gift_base": x.gift_base}
                             for i, x in item_identity_map().items()
                             if x.status in {"user_verified", "table_verified"}]}, affinity_items())
        installed = gift_links(reference.account_reference(), affinity_items())
        merged = {**installed, **CONFIRMED_RAM_IDS}
        used = set(merged.values())
        for name, item_id in bundled.items():
            if name not in merged and item_id not in used:
                merged[name] = item_id
                used.add(item_id)
        fixed_ids = set(merged.values())
        for name, item_id in manual.items():
            if name not in merged and item_id not in fixed_ids:
                merged[name] = item_id
        return merged

    def save(self, links: Mapping[str, int]) -> Path:
        read_user_json(self.path, self._valid)
        if any(name in CONFIRMED_RAM_IDS or item_id in CONFIRMED_RAM_IDS.values()
               for name, item_id in links.items()):
            raise ValueError("확인된 RAM 아이템 ID는 변경하거나 다른 선물에 연결할 수 없습니다.")
        clean = self._validate(links)
        if len(clean) != len(links):
            raise ValueError("결합도 아이템 연결에 중복 ID 또는 유효하지 않은 항목이 있습니다.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return atomic_write_json(self.path, {"schema": LINKS_SCHEMA, "links": clean}, ensure_ascii=False, indent=2)

    @staticmethod
    def screenshot_link_candidates(
        existing: Mapping[str, int], items_by_id: Mapping[str, object],
    ) -> dict[str, int]:
        """Unverified screenshot candidates eligible for one-time user approval.

        Only offer candidates not already linked by the installed Table.
        A zero quantity is still a valid owned-items.csv row.
        """
        gift_names = {item.name for item in affinity_items() if item.category is not None}
        verified = gift_links(reference.account_reference(), affinity_items())
        used = set(CONFIRMED_RAM_IDS.values()) | set(existing.values()) | set(verified.values())
        result: dict[str, int] = {}
        for item_id, identity in item_identity_map().items():
            if identity.name not in gift_names or identity.name in existing or identity.name in verified:
                continue
            if identity.status in {"user_verified", "table_verified"} or item_id in used:
                continue
            if str(item_id) not in items_by_id:
                continue
            result[identity.name] = item_id
            used.add(item_id)
        return result

    @staticmethod
    def quantities_for_links(
        links: Mapping[str, int], items_by_id: Mapping[str, object],
    ) -> tuple[dict[str, int], list[str]]:
        """Return confirmed quantities plus names missing in the imported CSV.

        An item that is absent from ``items_by_id`` is NOT interpreted as zero.
        Counts above the calculator limit are clamped and reported by the UI.
        """
        valid = AffinityItemLinkStore._validate(links)
        found: dict[str, int] = {}
        missing: list[str] = []
        for name, item_id in valid.items():
            row = items_by_id.get(str(item_id))
            if not isinstance(row, dict):
                missing.append(name)
                continue
            try:
                stored_id = int(row.get("item_id"))
                count = int(row.get("quantity"))
            except (TypeError, ValueError):
                missing.append(name)
                continue
            if stored_id != item_id or count < 0:
                missing.append(name)
                continue
            found[name] = min(MAX_AFFINITY_ITEM_QUANTITY, count)
        return found, missing


# Seven currently unidentifiable gifts have *known groups*, even though the
# name order within a group cannot be proved from the Table. Only all-zero
# groups can be synchronized without guessing an individual name/ID pairing.
# The IDs and candidate names come from the user screenshots + items.csv.
UNRESOLVED_GIFT_GROUPS: tuple[tuple[tuple[int, ...], tuple[str, ...]], ...] = (
    ((300006, 300007), ("최신형 통신기", "게임기")),
    ((300014, 300015), ("전시회 티켓", "온천 휴가권")),
    ((300016, 300017, 300018), ("박물관 기념품", "극장 할인권", "콘서트 티켓")),
)


def unambiguous_zero_gift_quantities(
    items_by_id: Mapping[str, object], links: Mapping[str, int],
) -> dict[str, int]:
    """Infer only zero stock for fully observed, all-zero ambiguous groups.

    The corresponding name order is unknown. If even one member is nonzero,
    missing, malformed, or already assigned inconsistently, nothing is
    inferred for that group. No permanent ID/name link is created.
    """
    allowed = {item.name: item for item in affinity_items()}
    result: dict[str, int] = {}
    for ids, names in UNRESOLVED_GIFT_GROUPS:
        if len(ids) != len(names) or len(set(ids)) != len(ids):
            continue
        group_items = [allowed.get(name) for name in names]
        if any(item is None or item.category is None for item in group_items):
            continue
        # The whole group must describe one gift tier and one affinity score.
        if len({(item.category, item.base) for item in group_items}) != 1:
            continue
        # A manually assigned ID from the group must not contradict its names.
        if any((linked_id in ids and name not in names)
               or (name in names and linked_id not in ids)
               for name, linked_id in links.items()):
            continue
        for item_id in ids:
            row = items_by_id.get(str(item_id))
            if not isinstance(row, Mapping):
                break
            try:
                if (type(row.get("item_id")) is bool or int(row.get("item_id")) != item_id
                        or type(row.get("quantity")) is bool or int(row.get("quantity")) != 0):
                    break
            except (TypeError, ValueError, OverflowError):
                break
        else:
            result.update({name: 0 for name in names if name not in links})
    return result
