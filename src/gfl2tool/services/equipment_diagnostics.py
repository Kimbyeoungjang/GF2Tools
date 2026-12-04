"""Conservative, read-only doll equipment diagnostics using imported snapshots.

Do not confuse a missing external CSV with an empty slot; never invent key
slot limits, weapon power, attachment stats or remolding loadouts.  A formation
planner's remolding allocation is not an in-game equipment state.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Mapping


def _positive(value: object) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _ids(raw: object) -> list[int]:
    if not isinstance(raw, list):
        return []
    return [value for item in raw if (value := _positive(item)) > 0]


def build_equipment_diagnostics(
    user_data: Mapping[str, Any],
    catalog: Mapping[str, Any],
    dolls_by_id: Mapping[int, Mapping[str, Any]],
    *, owned_doll_ids: set[int] | None = None,
) -> dict[str, Any]:
    """Return factual diagnostic rows and independently verifiable warnings.

    `owned_doll_ids` is optional because a standalone imported equipment file
    can be inspected before importing an owned doll CSV.  When supplied, dolls
    absent from the equipment CSV remain `not_imported`, not `unequipped`.
    """
    dolls = user_data.get("dolls") if isinstance(user_data.get("dolls"), dict) else {}
    weapons = user_data.get("weapons_by_uid") if isinstance(user_data.get("weapons_by_uid"), dict) else {}
    attachments = user_data.get("attachments_by_uid") if isinstance(user_data.get("attachments_by_uid"), dict) else None
    keys = user_data.get("common_keys_by_uid") if isinstance(user_data.get("common_keys_by_uid"), dict) else None
    weapons_catalog = {
        _positive(entry.get("id")): entry
        for entry in catalog.get("weapons", [])
        if isinstance(entry, dict) and _positive(entry.get("id"))
    }
    references: dict[int, set[int]] = defaultdict(set)
    for raw_id, state in dolls.items():
        if not isinstance(state, dict):
            continue
        doll_id = _positive(raw_id)
        weapon_uid = _positive(state.get("weapon_uid"))
        if doll_id and weapon_uid:
            references[weapon_uid].add(doll_id)

    attachment_count = Counter()
    orphan_attachments = 0
    if attachments is not None:
        for attachment in attachments.values():
            if not isinstance(attachment, dict):
                continue
            weapon_uid = _positive(attachment.get("weapon_uid"))
            if weapon_uid:
                attachment_count[weapon_uid] += 1
                if str(weapon_uid) not in weapons:
                    orphan_attachments += 1

    id_set = {int(k) for k in dolls if str(k).isdigit() and int(k) > 0}
    if owned_doll_ids is not None:
        id_set |= {int(k) for k in owned_doll_ids if int(k) > 0}

    rows: list[dict[str, Any]] = []
    totals = Counter()
    for doll_id in sorted(id_set):
        definition = dolls_by_id.get(doll_id) or {}
        name = str(definition.get("name_ko") or definition.get("name") or f"인형 ID {doll_id}")
        state = dolls.get(str(doll_id))
        if not isinstance(state, dict):
            rows.append({
                "doll_id": doll_id, "name": name, "status": "not_imported",
                "issues": ["장비 데이터 미수집"], "weapon": "확인 불가",
                "weapon_uid": 0, "fixed_keys": None, "common_keys": None,
                "expansion_keys": None, "attachments": None,
            })
            totals["not_imported"] += 1
            continue

        uid = _positive(state.get("weapon_uid"))
        weapon = weapons.get(str(uid)) if uid else None
        fixed = _ids(state.get("fixed_key_ids"))
        common = _ids(state.get("common_key_ids"))
        common_uids = _ids(state.get("common_key_uids"))
        expansion = _ids(state.get("expansion_key_ids"))
        issues: list[str] = []
        # `common_key_ids` is a list of kinds while UIDs denote physical
        # instances. One kind may be equipped more than once, so do NOT zip
        # the lists or treat a different length as a defect.
        if common_uids and keys is not None:
            keyed_types: set[int] = set()
            for key_uid in common_uids:
                key_state = keys.get(str(key_uid))
                if not isinstance(key_state, dict):
                    issues.append(f"공용키 UID {key_uid}가 보유 데이터에 없습니다")
                    continue
                key_id = _positive(key_state.get("key_id"))
                if key_id:
                    keyed_types.add(key_id)
            if common and keyed_types and set(common) != keyed_types:
                issues.append("공용키 장착 종류가 UID의 실제 종류와 다릅니다")
        weapon_label = "미장착" if uid == 0 else f"무기 UID {uid}"
        if uid and not isinstance(weapon, dict):
            issues.append("장착 무기 UID가 무기 CSV에 없습니다")
        elif isinstance(weapon, dict):
            item_id = _positive(weapon.get("item_id"))
            candidates = _ids(weapon.get("item_id_candidates"))
            if item_id not in weapons_catalog:
                matched = [candidate for candidate in candidates if candidate in weapons_catalog]
                if len(set(matched)) == 1:
                    item_id = matched[0]
            weapon_row = weapons_catalog.get(item_id) or {}
            weapon_label = str(weapon_row.get("name") or f"무기 ID {item_id or '?'}")
            owner_id = _positive(weapon.get("equipped_doll_id"))
            if owner_id and owner_id != doll_id:
                issues.append(f"무기 CSV의 장착 인형 ID가 다릅니다 ({owner_id})")
            expected_code = str(definition.get("weapon_type_code") or "")
            actual_code = str(weapon_row.get("weapon_type_code") or "")
            if expected_code and actual_code and expected_code != actual_code:
                issues.append("인형과 무기의 유형 정보가 일치하지 않습니다")
        if uid and len(references[uid]) > 1:
            issues.append("같은 무기 UID가 여러 인형에 연결되어 있습니다")
        if uid == 0:
            totals["no_weapon"] += 1
        if issues:
            totals["needs_check"] += 1
        else:
            totals["ok"] += 1
        rows.append({
            "doll_id": doll_id, "name": name, "status": "needs_check" if issues else "ok",
            "issues": issues, "weapon": weapon_label, "weapon_uid": uid,
            "fixed_keys": len(fixed),
            "common_keys": len(common_uids) if common_uids else len(common),
            "common_key_types": len(set(common)),
            "expansion_keys": len(expansion),
            "attachments": attachment_count.get(uid, 0) if attachments is not None and uid else (0 if attachments is not None else None),
        })
    total_keys = len(keys) if keys is not None else None
    orphan_weapons = sum(1 for uid, state in weapons.items() if (
        _positive(uid) and not references.get(_positive(uid))
        and not _positive(state.get("equipped_doll_id") if isinstance(state, dict) else 0)
    ))
    return {
        "rows": rows, "summary": {
            "dolls": len(rows), "checked": totals["ok"] + totals["needs_check"],
            "not_imported": totals["not_imported"], "needs_check": totals["needs_check"],
            "without_weapon": totals["no_weapon"],
            "available_weapons": orphan_weapons,
            "unlinked_attachment_weapon_uids": orphan_attachments if attachments is not None else None,
            "all_common_keys": total_keys,
        },
    }
