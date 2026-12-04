"""Lossless, read-only projection of optional account CSV inventory data.

Keep packed attachment values for future decoders, but never treat their raw
numbers as calibrated attributes without a documented wire-format decoder.
The data stays local and is stored with the existing equipment user sidecar.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


# The exporter normally produces <1,000 rows per file. Upper bounds prevent
# unexpectedly huge imports without imposing small account-specific limits.
_MAX_ROWS = 200_000
_MAX_PACKED_LENGTH = 80


def _non_negative(raw: object, label: str) -> int:
    try:
        value = int(str(raw if raw is not None else "").strip())
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{label} 값은 정수여야 합니다.") from exc
    if value < 0 or value > 2**63 - 1:
        raise ValueError(f"{label} 값이 허용 범위를 벗어났습니다.")
    return value


def _read_rows(path: Path, columns: set[str]):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not columns.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"{path.name}의 필수 열이 누락되었습니다: {', '.join(sorted(columns))}")
        for index, row in enumerate(reader, 2):
            if index > _MAX_ROWS + 1:
                raise ValueError(f"{path.name}의 데이터 행이 너무 많습니다.")
            yield index, row


def read_optional_account_inventory(root: Path) -> dict[str, dict[str, dict[str, Any]]]:
    """Parse optional full-account datasets; missing files remain absent.

    These CSVs come from the external backup exporter. Do not guess missing
    names or infer attachment stats from packed integer fields.
    """
    result: dict[str, dict[str, dict[str, Any]]] = {}

    attachments = root / "attachments.csv"
    if attachments.is_file():
        entries: dict[str, dict[str, Any]] = {}
        for line, row in _read_rows(
            attachments,
            {"uid", "part_id", "level_raw", "effect_id", "state_raw", "weapon_uid"},
        ):
            uid = _non_negative(row.get("uid"), f"attachments.csv {line}행 UID")
            if uid <= 0 or str(uid) in entries:
                raise ValueError(f"attachments.csv {line}행 UID가 잘못되었거나 중복되었습니다.")
            item: dict[str, Any] = {"uid": uid}
            for field in ("part_id", "level_raw", "effect_id", "state_raw", "weapon_uid"):
                item[field] = _non_negative(row.get(field), f"attachments.csv {line}행 {field}")
            for field in ("packed_stats", "packed_calibration"):
                text = str(row.get(field) or "").strip()
                if len(text) > _MAX_PACKED_LENGTH or (text and not text.isdecimal()):
                    raise ValueError(f"attachments.csv {line}행 {field} 값이 올바르지 않습니다.")
                item[field] = text
            entries[str(uid)] = item
        result["attachments_by_uid"] = entries

    common_keys = root / "common_keys.csv"
    if common_keys.is_file():
        entries = {}
        for line, row in _read_rows(common_keys, {"uid", "key_id"}):
            uid = _non_negative(row.get("uid"), f"common_keys.csv {line}행 UID")
            key_id = _non_negative(row.get("key_id"), f"common_keys.csv {line}행 key_id")
            if uid <= 0 or key_id <= 0 or str(uid) in entries:
                raise ValueError(f"common_keys.csv {line}행 UID/키 ID가 잘못되었거나 중복되었습니다.")
            entries[str(uid)] = {"uid": uid, "key_id": key_id}
        result["common_keys_by_uid"] = entries

    items = root / "items.csv"
    if items.is_file():
        entries = {}
        for line, row in _read_rows(items, {"item_id", "quantity"}):
            item_id = _non_negative(row.get("item_id"), f"items.csv {line}행 item_id")
            quantity = _non_negative(row.get("quantity"), f"items.csv {line}행 quantity")
            if item_id <= 0 or str(item_id) in entries:
                raise ValueError(f"items.csv {line}행 아이템 ID가 잘못되었거나 중복되었습니다.")
            entries[str(item_id)] = {"item_id": item_id, "quantity": quantity}
        result["items_by_id"] = entries

    return result


def export_optional_account_inventory(payload: dict[str, Any], root: Path) -> None:
    """Emit optional sidecars for external backup-tool interoperability."""
    datasets = (
        ("attachments_by_uid", "attachments.csv", (
            "uid", "part_id", "packed_stats", "level_raw", "effect_id",
            "state_raw", "packed_calibration", "weapon_uid")),
        ("common_keys_by_uid", "common_keys.csv", ("uid", "key_id")),
        ("items_by_id", "items.csv", ("item_id", "quantity")),
    )
    for key, filename, columns in datasets:
        if key not in payload:
            continue
        source = payload.get(key)
        if not isinstance(source, dict):
            continue
        modern_fields = {"attachments_by_uid": "normalized_affixes", "common_keys_by_uid": "evolution_observation_status", "items_by_id": "item_reference_status"}
        if any(isinstance(r,dict) and modern_fields[key] in r for r in source.values()):
            # V35 normalized rows remain intact in equipment JSON; a lossy legacy
            # CSV must not replace these richer records on restore.
            continue
        with (root / filename).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            for _uid, entry in sorted(source.items(), key=lambda part: int(part[0]) if str(part[0]).isdigit() else 0):
                if isinstance(entry, dict):
                    writer.writerow(entry)
