"""Read-only diagnostics for installed reference and imported user inventory.

A pre-release Doll lacking an exact hand-authored remolding profile is *not*
classified as corrupt. Unknown item names/effects are not invented. This
module never fetches data, edits files or changes the user's equipment.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

from .. import reference
from ..repository import Repository
from .attachment_labels import AttachmentLabelIndex
from .remolding_character_fallback import extend_with_uncatalogued_characters
from .tactic_equipment import ImportedEquipmentStore, TacticEquipmentCatalog


def _rows(data: Mapping[str, Any], key: str) -> list[dict[str, Any]]:
    raw = data.get(key)
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _mapping(data: Mapping[str, Any], key: str) -> dict[str, Any] | None:
    value = data.get(key)
    return value if isinstance(value, dict) else None


def _positive(value: object) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def build_data_quality_snapshot(
    repo: Repository,
    *,
    doll_catalog: Mapping[int, Mapping[str, Any]] | None = None,
    remolding_catalog: Mapping[str, Any] | None = None,
    equipment_catalog: Mapping[str, Any] | None = None,
    user_equipment: Mapping[str, Any] | None = None,
    version: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Summarize only facts that can be verified from installed data.

    Optional explicit catalogs make the diagnostic deterministic and testable
    without modifying the process-global reference override root.
    """
    # The equipment catalog loader also selects the installed reference root.
    # Load it first so *all* catalogs in the same report refer to one install.
    catalog = equipment_catalog if equipment_catalog is not None else TacticEquipmentCatalog(repo).load()
    dolls = doll_catalog if doll_catalog is not None else reference.program_dolls()
    remolding = remolding_catalog if remolding_catalog is not None else reference.program_remolding_catalog()
    if user_equipment is not None:
        inventory = user_equipment
    else:
        store = ImportedEquipmentStore(repo)
        inventory = store.load() if store.path.is_file() else {}
    versions = version if version is not None else reference.program_version()

    # Build provisional identities without creating a recommendation service.
    # Its startup migration intentionally writes user profiles; diagnostics
    # must not trigger that migration while examining a user database.
    from .remolding_character_fallback import _exact_rule_key, _known_aliases
    exact = reference.remolding_characters()
    names_to_keys, normalized_keys = _known_aliases(exact)
    provisional_catalog = extend_with_uncatalogued_characters(exact, dict(dolls))
    provisional: list[int] = []
    manual_required: list[int] = []
    without_catalog: list[int] = []
    names: dict[int, str] = {}
    for raw_id, row in dolls.items():
        did = _positive(raw_id)
        if did <= 0 or not isinstance(row, Mapping):
            continue
        names[did] = str(row.get("name_ko") or f"ID {did}")
        if _exact_rule_key(dict(row), names_to_keys, normalized_keys):
            continue
        profile = provisional_catalog.get(f"doll_{did}")
        if not isinstance(profile, dict):
            without_catalog.append(did)
        elif profile.get("profileSource") == "manual_required":
            manual_required.append(did)
        else:
            provisional.append(did)

    # The data snapshot and user CSV can be from different releases. Absence of
    # an imported sidecar is an unknown state, never an empty inventory.
    attachments = _mapping(inventory, "attachments_by_uid")
    keys = _mapping(inventory, "common_keys_by_uid")
    items = _mapping(inventory, "items_by_id")
    imported_weapons = _mapping(inventory, "weapons_by_uid")
    imported_dolls = _mapping(inventory, "dolls")
    label_index = AttachmentLabelIndex(remolding)
    unknown_types = Counter()
    unknown_effects = Counter()
    missing_weapon_links = 0
    invalid_attachment_rows = 0
    if attachments is not None:
        for raw in attachments.values():
            if not isinstance(raw, Mapping):
                invalid_attachment_rows += 1
                continue
            part_id = _positive(raw.get("part_id"))
            effect_id = _positive(raw.get("effect_id"))
            if part_id == 0:
                invalid_attachment_rows += 1
            label = label_index.resolve(part_id, effect_id)
            if label.part_type_id is None and part_id:
                unknown_types[part_id // 10_000] += 1
            if effect_id and not label.effect_known:
                unknown_effects[effect_id] += 1
            weapon_uid = _positive(raw.get("weapon_uid"))
            if weapon_uid and imported_weapons is not None and str(weapon_uid) not in imported_weapons:
                missing_weapon_links += 1

    weapon_types = {
        _positive(row.get("id")) for row in _rows(catalog, "weapons")
    }
    key_types = {
        _positive(row.get("id")) for row in _rows(catalog, "common_keys")
    }
    unknown_weapons = Counter()
    if imported_weapons is not None:
        for row in imported_weapons.values():
            if not isinstance(row, Mapping):
                continue
            weapon_id = _positive(row.get("item_id"))
            if weapon_id and weapon_id not in weapon_types:
                candidates = row.get("item_id_candidates")
                resolved = isinstance(candidates, list) and any(
                    _positive(item) in weapon_types for item in candidates
                )
                if not resolved:
                    unknown_weapons[weapon_id] += 1
    unknown_keys = Counter()
    if keys is not None:
        for row in keys.values():
            if isinstance(row, Mapping):
                key_id = _positive(row.get("key_id"))
                if key_id and key_id not in key_types:
                    unknown_keys[key_id] += 1

    owned_ids = {
        _positive(row.get("doll_id")) for row in repo.rows("dolls")
    } - {0}
    missing_owned = sorted(owned_ids - set(names))
    from .item_identity import item_identity_map
    known_items = set(item_identity_map())
    mapped_item_ids = sum(1 for key in (items or {}) if _positive(key) in known_items)
    active_table = str(versions.get("source_table_version") or "")
    part_table = str(remolding.get("source_table_version") or "")
    report = {
        "version": {
            "game": str(versions.get("game_version") or "미확인"),
            "data": str(versions.get("data_version") or "미확인"),
            "table": active_table or "미확인",
            "part_table": part_table or "미확인",
        },
        "dolls": {
            "catalog": len(names), "owned": len(owned_ids),
            "provisional": sorted(provisional), "manual_required": sorted(manual_required),
            "unresolved": sorted(without_catalog), "owned_without_catalog": missing_owned,
            "names": names,
        },
        "attachments": {
            "count": len(attachments) if attachments is not None else None,
            "unknown_types": sorted(unknown_types.items()),
            "unknown_effects": sorted(unknown_effects.items()),
            "missing_weapon_links": missing_weapon_links,
            "invalid_rows": invalid_attachment_rows,
        },
        "equipment": {
            "dolls": len(imported_dolls) if imported_dolls is not None else None,
            "weapons": len(imported_weapons) if imported_weapons is not None else None,
            "unknown_weapon_ids": sorted(unknown_weapons.items()),
            "keys": len(keys) if keys is not None else None,
            "unknown_key_ids": sorted(unknown_keys.items()),
        },
        "items": {
            "count": len(items) if items is not None else None,
            "named_count": mapped_item_ids if items is not None else None,
        },
        "table_mismatch": bool(active_table and part_table and active_table != part_table),
    }
    return report


def format_data_quality_snapshot(snapshot: Mapping[str, Any]) -> str:
    """Plain-text Korean report safe to copy from the app's dialog."""
    v = snapshot["version"]
    d = snapshot["dolls"]
    a = snapshot["attachments"]
    e = snapshot["equipment"]
    i = snapshot["items"]
    lines = [
        "데이터 연결 상태 (읽기 전용)",
        f"게임 버전: {v['game']} · 프로그램 데이터: {v['data']}",
        f"Table 기준: {v['table']} · 부착물 카탈로그: {v['part_table']}",
        "",
        f"인형: Table {d['catalog']}명 / 보유 {d['owned']}명",
        f"정식 규칙 없는 임시 프로필: {len(d['provisional'])}명",
        f"병과도 확인되지 않아 수동 설정 필요: {len(d['manual_required'])}명",
        f"인형 연결 자체를 확인할 수 없음: {len(d['unresolved'])}명",
    ]
    if d["provisional"]:
        lines.append("임시 프로필 ID: " + ", ".join(
            f"{did} {d['names'].get(did, '')}".strip() for did in d["provisional"]
        ))
    if d["manual_required"]:
        lines.append("수동 설정 대상 ID: " + ", ".join(map(str, d["manual_required"])))
    if d["owned_without_catalog"]:
        lines.append("Table에 없는 보유 인형 ID: " + ", ".join(map(str, d["owned_without_catalog"])))
    lines += [
        "※ 출시 전 선공개 인형의 정식 규칙 부재는 데이터 오류로 판정하지 않습니다.",
        "",
        f"부착물: {str(a['count']) + '개' if a['count'] is not None else '미수집'}",
    ]
    if a["count"] is not None:
        lines.append("유형 미확인: " + str(sum(n for _, n in a["unknown_types"])))
        lines.append("특수 효과 미확인: " + ", ".join(
            f"ID {effect} ({n}개)" for effect, n in a["unknown_effects"]
        ) if a["unknown_effects"] else "특수 효과 미확인: 없음")
        if a["missing_weapon_links"]:
            lines.append(f"없는 무기 UID를 가리키는 부착물: {a['missing_weapon_links']}개")
        if a["invalid_rows"]:
            lines.append(f"형식이 불완전한 부착물 행: {a['invalid_rows']}개")
    lines += [
        "",
        f"무기: {str(e['weapons']) + '개' if e['weapons'] is not None else '미수집'} · "
        f"공용/결합키: {str(e['keys']) + '개' if e['keys'] is not None else '미수집'}",
    ]
    if e["unknown_weapon_ids"]:
        lines.append("카탈로그 이름 미확인 무기 ID: " + ", ".join(
            f"{key}({n})" for key, n in e["unknown_weapon_ids"]
        ))
    if e["unknown_key_ids"]:
        lines.append("카탈로그 이름 미확인 키 ID: " + ", ".join(
            f"{key}({n})" for key, n in e["unknown_key_ids"]
        ))
    lines += [
        f"아이템: {str(i['count']) + '종' if i['count'] is not None else '미수집'}"
        + (f" · 이름 확인/후보 {i['named_count']}종" if i['named_count'] is not None else ""),
    ]
    if snapshot["table_mismatch"]:
        lines.append("참고: 버전 표기가 다른 카탈로그가 함께 설치되어 있습니다. 규칙 정확도를 확인하세요.")
    lines += ["", "미확인 항목은 실제 게임 속성 또는 누락된 CSV를 뜻하지 않을 수 있습니다."]
    return "\n".join(lines)
