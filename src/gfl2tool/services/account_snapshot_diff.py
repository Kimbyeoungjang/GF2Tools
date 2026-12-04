"""Read-only, bounded comparison of two external user CSV bundle snapshots."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any
import zipfile

from ..account_csv import HEADERS as ACCOUNT_CSV_HEADERS, STATUS_FILE as ACCOUNT_STATUS_FILE, deserialize as read_account_csv


_FIELDS = {
    "dolls.csv": ("doll_id", "보유 인형"),
    "remoldings.csv": ("uid", "리몰딩"),
    "weapons.csv": ("uid", "무기"),
    "attachments.csv": ("uid", "부착물"),
    "common_keys.csv": ("uid", "공용키/결합키"),
}
_MAX_CSV_SIZE = 8 * 1024 * 1024
_MAX_CSV_ROWS = 200_000
_ASCII_ID = re.compile(r"[0-9]+\Z")
_REMOLDING_UID = re.compile(r"[Uu][0-9]+\Z")


def _normalized_identifier(filename: str, key: str, raw_key: str, line: int) -> str:
    """Accept exporter U+digits remolding UID and strictly bounded numeric IDs."""
    if filename == "remoldings.csv" and _REMOLDING_UID.fullmatch(raw_key):
        digits = raw_key[1:]
        if len(digits) <= 19 and int(digits) > 0:
            return f"U{int(digits)}"
    elif _ASCII_ID.fullmatch(raw_key):
        if len(raw_key) <= 19 and int(raw_key) > 0:
            return str(int(raw_key))
    raise ValueError(f"{filename} {line}행의 {key}가 올바르지 않습니다.")


def _read_snapshot(path: str | Path, *, restore_preview: bool = False) -> dict[str, Any]:
    datasets: dict[str, Any] = {}
    with zipfile.ZipFile(path, "r") as archive:
        archive_names = [info.filename for info in archive.infolist()]
        names = set(archive_names)
        # ZipFile.getinfo() silently picks the last duplicate filename. Do not
        # compare ambiguous exports where two different CSV bodies coexist.
        expected = {*_FIELDS, "items.csv"}
        if any(archive_names.count(name) > 1 for name in expected):
            raise ValueError("CSV ZIP에 동일한 이름의 파일이 중복되어 있습니다.")
        for filename in (*_FIELDS, "items.csv"):
            if filename not in names:
                continue
            info = archive.getinfo(filename)
            if info.file_size > _MAX_CSV_SIZE:
                raise ValueError(f"{filename} 파일 크기가 제한을 초과합니다.")
            with archive.open(filename) as raw:
                payload = raw.read(_MAX_CSV_SIZE + 1)
            if len(payload) > _MAX_CSV_SIZE:
                raise ValueError(f"{filename} 파일 크기가 제한을 초과합니다.")
            try:
                text = payload.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValueError(f"{filename} 파일의 문자 인코딩을 확인하세요.") from exc
            reader = csv.DictReader(io.StringIO(text))
            key = "item_id" if filename == "items.csv" else _FIELDS[filename][0]
            if key not in (reader.fieldnames or []):
                raise ValueError(f"{filename}의 {key} 열이 누락되었습니다.")
            if filename == "items.csv" and "quantity" not in (reader.fieldnames or []):
                raise ValueError("items.csv의 quantity 열이 누락되었습니다.")
            result: dict[str, int] | set[str]
            result = {} if filename == "items.csv" else set()
            for index, row in enumerate(reader, 1):
                if index > _MAX_CSV_ROWS:
                    raise ValueError(f"{filename}의 행이 너무 많습니다.")
                raw_key = str(row.get(key) or "").strip()
                if restore_preview and filename == "remoldings.csv":
                    # Local GF2Tools backups also contain manually entered UIDs.
                    # Match the importer's exact leading-U normalization here;
                    # account-to-account comparisons retain strict ID checking.
                    normalized_key = raw_key.removeprefix("U")
                    if not normalized_key:
                        raise ValueError(f"{filename} {index}행의 uid가 비어 있습니다.")
                else:
                    normalized_key = _normalized_identifier(filename, key, raw_key, index)
                if normalized_key in result:
                    raise ValueError(f"{filename}에 중복 ID가 있습니다: {normalized_key}")
                if filename == "items.csv":
                    raw_quantity = str(row.get("quantity") or "").strip()
                    if not raw_quantity.isdecimal():
                        raise ValueError(f"items.csv {index}행 수량이 올바르지 않습니다.")
                    value = int(raw_quantity)
                    if value > 2**63 - 1:
                        raise ValueError(f"items.csv {index}행 수량이 너무 큽니다.")
                    result[normalized_key] = value
                else:
                    result.add(normalized_key)
            datasets[filename] = result
    if not datasets:
        raise ValueError("비교할 인형/리몰딩/장비/아이템 CSV가 없습니다.")
    return datasets



# Keys are stable identifiers within *one* account capture. The status file
# determines whether a section was captured; missing does not mean empty.
_EXTRA_ROW_KEYS: dict[str, tuple[str, ...]] = {
    "doll_progress.csv": ("doll_id",),
    "doll_core_slots.csv": ("doll_id", "slot"),
    "doll_key_values.csv": ("doll_id", "kind", "position"),
    "doll_helix.csv": ("doll_id", "position"),
    "doll_skills.csv": ("doll_id", "position"),
    "doll_saved_strategies.csv": ("doll_id", "strategy_position"),
    "doll_saved_strategy_skills.csv": ("doll_id", "strategy_position", "position"),
    "doll_costumes.csv": ("source", "costume_id"),
    "remolding_details.csv": ("uid",),
    "remolding_options.csv": ("uid", "position"),
    "support_settings.csv": (),
    "support_formations.csv": ("position",),
    "support_units.csv": ("formation_position", "slot_position"),
    "support_unit_extras.csv": ("formation_position", "slot_position", "position"),
    "support_attributes.csv": ("formation_position", "attribute_id"),
    "support_frames.csv": ("formation_position", "frame_id"),
    "support_frame_slots.csv": ("formation_position", "frame_id", "slot_position"),
    "support_special_slots.csv": ("formation_position", "slot_position"),
    "support_ammunition.csv": ("position",),
    "support_chips.csv": ("kind", "uid"),
    "support_owned_units.csv": ("position",),
    "achievements.csv": ("achievement_id",),
}
_EXTRA_CSV_LIMIT = 24 * 1024 * 1024
_EXTRA_TOTAL_LIMIT = 72 * 1024 * 1024
_EXTRA_STATUS_LABELS = {
    'dolls': '인형 진행·헬릭스·스킬',
    'remoldings': '리몰딩 상세',
    'support_formations': '협동대열 편성',
    'support_chips': '협동대열 소자',
    'support_unit_ids': '지원 유닛',
    'achievement_states': '업적 기록',
    'wardrobe_11627': '의상 상태',
}


def _read_extended_snapshot(path: str | Path) -> dict[str, Any] | None:
    """Verify all category CSVs as a coherent snapshot, bounded before unzip.

    No rows are silently accepted from a partially extracted, corrupt, or
    duplicate ZIP. Never extract paths or touch a user's live database.
    """
    with zipfile.ZipFile(path) as archive:
        names = [info.filename for info in archive.infolist()]
        selected = [name for name in names if name in ACCOUNT_CSV_HEADERS]
        if not selected:
            return None  # Legacy exporter genuinely did not collect these.
        if len(set(selected)) != len(selected):
            raise ValueError('계정 확장 CSV에 중복 파일이 있습니다.')
        if ACCOUNT_STATUS_FILE not in selected:
            raise ValueError('계정 확장 CSV는 있지만 account_status.csv가 없습니다.')
        total = sum(archive.getinfo(name).file_size for name in selected)
        if total > _EXTRA_TOTAL_LIMIT:
            raise ValueError('계정 CSV 총 용량 제한을 초과했습니다.')
        files: dict[str, bytes] = {}
        for name in selected:
            info = archive.getinfo(name)
            if info.file_size > _EXTRA_CSV_LIMIT:
                raise ValueError(f'{name}: 허용된 크기를 초과했습니다.')
            with archive.open(name) as stream:
                raw = stream.read(_EXTRA_CSV_LIMIT + 1)
            if len(raw) != info.file_size or len(raw) > _EXTRA_CSV_LIMIT:
                raise ValueError(f'{name}: 파일 크기 또는 내용이 손상됐습니다.')
            files[name] = raw
    # Includes schema version, presence flags, ordered rows, referential links,
    # and duplicate/unknown field rejection. No need to guess schema variants.
    document = read_account_csv(files)
    rows_by_file = {}
    for name, raw in files.items():
        if name == ACCOUNT_STATUS_FILE:
            continue
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        keys = _EXTRA_ROW_KEYS[name]
        result: dict[tuple[str, ...], dict[str, str]] = {}
        for i, row in enumerate(reader):
            key = tuple(row[field] for field in keys) if keys else (str(i),)
            if key in result:
                raise ValueError(f'{name}: 중복된 행 키')
            result[key] = row
        rows_by_file[name] = result
    return {'status': document['status'], 'rows': rows_by_file}


def compare_extended_csv_bundles(before: str | Path, after: str | Path) -> dict[str, Any]:
    """Explain changed collected states, without interpreting raw game rules."""
    old = _read_extended_snapshot(before)
    new = _read_extended_snapshot(after)
    if old is None and new is None:
        return {'available': False, 'sections': [], 'files': []}
    sections = []
    for key, label in _EXTRA_STATUS_LABELS.items():
        prev = old['status'].get(key, 'missing') if old else 'missing'
        curr = new['status'].get(key, 'missing') if new else 'missing'
        sections.append({'section': key, 'label': label, 'before': prev, 'after': curr,
                         'comparable': prev == curr == 'observed'})
    files = []
    for name in _EXTRA_ROW_KEYS:
        a = old['rows'].get(name) if old else None
        b = new['rows'].get(name) if new else None
        if a is None or b is None:
            files.append({'file': name, 'comparable': False,
                          'before': len(a) if a is not None else None,
                          'after': len(b) if b is not None else None})
            continue
        akeys, bkeys = set(a), set(b)
        shared = akeys & bkeys
        fields = {
            field: sum(a[key][field] != b[key][field] for key in shared)
            for field in ACCOUNT_CSV_HEADERS[name]
            if field not in _EXTRA_ROW_KEYS[name]
        }
        changed_fields = {field: count for field, count in fields.items() if count}
        changed = sum(a[key] != b[key] for key in shared)
        # Bounded examples for controlled 1-setting changes. Do not dump a
        # user's entire skill setup, item inventory, or capture raw payload.
        examples = []
        if name in ('doll_skills.csv', 'doll_helix.csv', 'doll_progress.csv'):
            allowed_fields = {
                'doll_skills.csv': ('skill_id', 'parameter_raw'),
                'doll_helix.csv': ('value_raw',),
                'doll_progress.csv': ('costume_id', 'costume_state_raw',
                                       'core_level', 'skill_mode_raw',
                                       'skill_submode_raw', 'expansion_stage_raw'),
            }[name]
            for key in sorted(shared):
                for field in allowed_fields:
                    if a[key][field] != b[key][field]:
                        examples.append({'key': key, 'field': field,
                                         'before': a[key][field], 'after': b[key][field]})
                    if len(examples) >= 20:
                        break
                if len(examples) >= 20:
                    break
        files.append({'file': name, 'comparable': True, 'before': len(a),
                      'after': len(b), 'added': len(bkeys - akeys),
                      'removed': len(akeys - bkeys), 'changed': changed,
                      'fields_changed': changed_fields, 'examples': examples})
    return {'available': True, 'sections': sections, 'files': files}


def _read_core_detail_fields(path: str | Path) -> dict[str, Any]:
    """Read same-UID mutable columns, not merely owned record membership.

    Existing IDs can retain their UID while their level, options, or equipment
    assignment changes. Do not infer why or when any change happened.
    """
    result: dict[str, Any] = {}
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for filename, (key, _label) in _FIELDS.items():
            if filename not in names:
                continue
            info = archive.getinfo(filename)
            if info.file_size > _MAX_CSV_SIZE:
                raise ValueError(f'{filename} 파일 크기가 제한을 초과합니다.')
            with archive.open(filename) as stream:
                body = stream.read(_MAX_CSV_SIZE + 1)
            if len(body) != info.file_size or len(body) > _MAX_CSV_SIZE:
                raise ValueError(f'{filename} 크기가 올바르지 않습니다.')
            try:
                reader = csv.DictReader(io.StringIO(body.decode('utf-8-sig')), restkey='_extra')
                fields = reader.fieldnames or []
                if len(fields) != len(set(fields)) or key not in fields:
                    raise ValueError(f'{filename} CSV 헤더가 올바르지 않습니다.')
                rows: dict[str, dict[str, str]] = {}
                for i, row in enumerate(reader, 1):
                    if i > _MAX_CSV_ROWS or '_extra' in row or any(v is None for v in row.values()):
                        raise ValueError(f'{filename} CSV 행이 올바르지 않습니다.')
                    ident = _normalized_identifier(filename, key, str(row[key]).strip(), i)
                    if ident in rows:
                        raise ValueError(f'{filename}에 중복 ID가 있습니다.')
                    rows[ident] = {field: row[field] for field in fields if field != key}
                result[filename] = {'fields': tuple(x for x in fields if x != key), 'rows': rows}
            except UnicodeDecodeError as exc:
                raise ValueError(f'{filename} 인코딩이 올바르지 않습니다.') from exc
    return result


def compare_core_field_changes(before: str | Path, after: str | Path) -> list[dict[str, Any]]:
    """Changes to existing inventory rows, including weapon/part state.

    Fields introduced by a newer Exporter are reported as a schema change,
    not fabricated as if their old missing value had been zero.
    """
    old = _read_core_detail_fields(before)
    new = _read_core_detail_fields(after)
    output = []
    for filename, (_key, label) in _FIELDS.items():
        if filename not in old or filename not in new:
            continue
        a, b = old[filename], new[filename]
        common_fields = set(a['fields']) & set(b['fields'])
        columns = {name: 0 for name in sorted(common_fields)}
        rows_changed = 0
        for ident in a['rows'].keys() & b['rows'].keys():
            changed = False
            for field in columns:
                if a['rows'][ident][field] != b['rows'][ident][field]:
                    columns[field] += 1
                    changed = True
            rows_changed += changed
        output.append({'file': filename, 'label': label, 'changed': rows_changed,
                       'fields_changed': {k: v for k, v in columns.items() if v},
                       'new_fields': sorted(set(b['fields']) - set(a['fields'])),
                       'removed_fields': sorted(set(a['fields']) - set(b['fields']))})
    return output

def summarize_user_csv_bundle(path: str | Path, *, data_root=None) -> dict[str, int]:
    """Preview the bounded set of owned records without modifying the database."""
    from .exporter_version import inspect_exporter_bundle
    if inspect_exporter_bundle(path).reason in ('v35', 'v36'):
        from .account_reference_bridge import read_application_bundle
        bundle = read_application_bundle(path, data_root)
        names = {'remolding_details.csv':'remoldings.csv', 'formation_saved_groups.csv':'formations.csv'}
        return {names.get(name,name):len(rows) for name,rows in bundle.rows.items()}
    datasets = _read_snapshot(path, restore_preview=True)
    return {name: len(records) for name, records in datasets.items()}


def _compare_v35(before, after, data_root):
    from .account_reference_bridge import read_application_bundle
    from gf2_account_import.dataset_catalog import HEADERS, KEYS
    old = read_application_bundle(before, data_root)
    new = read_application_bundle(after, data_root)
    if not old.complete_capture or not new.complete_capture:
        raise ValueError('완료된 계정 백업만 비교할 수 있습니다.')
    observed = {'observed', 'observed_projection', 'partial_decoder_observed', 'validated_observed_links'}
    files, core_changes, rows = [], [], []
    labels = {**{name: label for name, (_, label) in _FIELDS.items()}, 'remolding_details.csv': '리몰딩'}
    comparable = set()
    for name in sorted(HEADERS):
        a, b = old.rows.get(name), new.rows.get(name)
        sa = old.manifest['datasets'].get(name, {}).get('status')
        sb = new.manifest['datasets'].get(name, {}).get('status')
        entry = {'file': name, 'before': len(a) if a is not None else None,
                 'after': len(b) if b is not None else None,
                 'comparable': a is not None and b is not None and sa == sb and sa in observed}
        if entry['comparable']:
            comparable.add(name)
            aa = {tuple(r[k] for k in KEYS[name]): r for r in a}
            bb = {tuple(r[k] for k in KEYS[name]): r for r in b}
            shared = aa.keys() & bb.keys()
            changes = {field: sum(aa[key][field] != bb[key][field] for key in shared)
                       for field in HEADERS[name] if field not in KEYS[name]}
            entry.update(added=len(bb.keys() - aa.keys()), removed=len(aa.keys() - bb.keys()),
                         changed=sum(aa[key] != bb[key] for key in shared),
                         fields_changed={k: v for k, v in changes.items() if v})
        files.append(entry)
        if name in labels:
            summary = {'label': labels[name], 'available': entry['comparable']}
            if entry['comparable']:
                summary.update({k: entry[k] for k in ('before', 'after', 'added', 'removed')})
                core_changes.append({'file': name, 'label': labels[name], 'changed': entry['changed'],
                                     'fields_changed': entry['fields_changed'], 'new_fields': [], 'removed_fields': []})
            rows.append(summary)
    items, only_before, only_after = [], [], []
    if 'items.csv' in comparable:
        a = {int(r['item_id']): int(r['quantity']) for r in old.rows['items.csv']}
        b = {int(r['item_id']): int(r['quantity']) for r in new.rows['items.csv']}
        only_before, only_after = sorted(a.keys() - b.keys()), sorted(b.keys() - a.keys())
        items = [{'item_id': k, 'before': a[k], 'after': b[k], 'change': b[k]-a[k]}
                 for k in a.keys() & b.keys() if a[k] != b[k]]
        items.sort(key=lambda row: (-abs(row['change']), row['item_id']))
    return {'rows': rows, 'items_available': 'items.csv' in comparable,
            'item_changes': items, 'item_only_before': only_before, 'item_only_after': only_after,
            'core_field_changes': core_changes, 'extended': {'available': True, 'sections': [], 'files': files},
            'reference_changed': old.manifest.get('reference_data') != new.manifest.get('reference_data'),
            'v35': True}


def compare_user_csv_bundles(before: str | Path, after: str | Path, *, data_root=None) -> dict[str, Any]:
    """Compare two captured states; no claim about acquisition dates or causes."""
    from .exporter_version import inspect_exporter_bundle
    old_v35 = inspect_exporter_bundle(before).reason in ('v35', 'v36')
    new_v35 = inspect_exporter_bundle(after).reason in ('v35', 'v36')
    if old_v35 != new_v35:
        raise ValueError('V35와 이전 형식의 계정 백업은 직접 비교할 수 없습니다.')
    if old_v35:
        return _compare_v35(before, after, data_root)
    old = _read_snapshot(before)
    new = _read_snapshot(after)
    rows: list[dict[str, Any]] = []
    for filename, (_key, label) in _FIELDS.items():
        if filename not in old or filename not in new:
            rows.append({"label": label, "available": False})
            continue
        a, b = old[filename], new[filename]
        rows.append({"label": label, "available": True, "before": len(a), "after": len(b),
                     "added": len(b - a), "removed": len(a - b)})
    item_deltas: list[dict[str, int]] = []
    item_only_before: list[int] = []
    item_only_after: list[int] = []
    if "items.csv" in old and "items.csv" in new:
        a, b = old["items.csv"], new["items.csv"]
        # An absent ID is *unknown*, not necessarily zero. Older exporter
        # versions can omit zero-stock records or whole item categories.
        item_only_before = sorted(int(raw_id) for raw_id in a.keys() - b.keys())
        item_only_after = sorted(int(raw_id) for raw_id in b.keys() - a.keys())
        for raw_id in a.keys() & b.keys():
            previous = int(a[raw_id])
            current = int(b[raw_id])
            if current != previous:
                item_deltas.append({"item_id": int(raw_id), "before": previous,
                                    "after": current, "change": current - previous})
        item_deltas.sort(key=lambda row: (-abs(row["change"]), row["item_id"]))
    extended = compare_extended_csv_bundles(before, after)
    core_changes = compare_core_field_changes(before, after)
    return {"rows": rows, "items_available": "items.csv" in old and "items.csv" in new,
            "item_changes": item_deltas,
            "item_only_before": item_only_before, "item_only_after": item_only_after,
            "extended": extended, "core_field_changes": core_changes}


def format_snapshot_diff(data: dict[str, Any], *, max_item_rows: int = 30) -> str:
    lines = ["사용자 CSV 비교 결과", "", "두 ZIP의 보유 상태 차이이며, 획득/소모 원인이나 발생 시각을 추정하지 않습니다.", ""]
    if data.get('v35'):
        lines.append('V35: 검증된 CSV 관측값 비교이며, 해독되지 않은 필드나 상태 후보의 의미를 확정하지 않습니다.')
        if data.get('reference_changed'):
            lines.append('참조 팩이 달라 파생 컬럼은 게임 상태 변화 없이 달라질 수 있습니다.')
    for row in data["rows"]:
        if not row["available"]:
            lines.append(f"{row['label']}: 한쪽 ZIP에 CSV가 없어 비교하지 않음")
            continue
        lines.append(
            f"{row['label']}: {row['before']:,} → {row['after']:,} "
            f"(새 ID +{row['added']:,} / 사라진 ID -{row['removed']:,})"
        )
    lines.append("")
    if not data["items_available"]:
        lines.append("아이템: 두 ZIP의 items.csv가 모두 있어야 비교할 수 있습니다.")
    else:
        rows = data["item_changes"]
        lines.append(f"수량이 바뀐 아이템: {len(rows):,}종 (상위 {min(len(rows), max_item_rows):,}종)")
        only_before = data.get("item_only_before", [])
        only_after = data.get("item_only_after", [])
        if only_before or only_after:
            lines.append(f"한쪽에만 기록된 아이템: 이전 {len(only_before):,}종 / 이후 {len(only_after):,}종 (수량 변화 미산정)")
        for row in rows[:max_item_rows]:
            lines.append(f"ID {row['item_id']}: {row['before']:,} → {row['after']:,} ({row['change']:+,})")
        if len(rows) > max_item_rows:
            lines.append(f"그 외 {len(rows) - max_item_rows:,}종은 화면에서 생략했습니다.")
    changed_core = [entry for entry in data.get('core_field_changes', [])
                    if entry['changed'] or entry['new_fields'] or entry['removed_fields']]
    if changed_core:
        lines.extend(['', '기존 UID 속성 변경'])
        for item in changed_core:
            changed_fields = ', '.join(f'{key} {value}건' for key, value in item['fields_changed'].items())
            lines.append(f"{item['label']}: 기존 UID 중 {item['changed']}개 내용 변경"
                         + (f" ({changed_fields})" if changed_fields else ''))
            if item['new_fields'] or item['removed_fields']:
                lines.append(f"{item['file']} 스키마 차이: 신규 열 {item['new_fields']} / 사라진 열 {item['removed_fields']}")
    extra = data.get('extended')
    if extra and extra['available']:
        lines.extend(['', '신규 계정 CSV 비교', ''])
        for section in extra['sections']:
            if not section['comparable']:
                lines.append(
                    f"{section['label']}: 비교 불가 "
                    f"(이전 {section['before']} / 이후 {section['after']})"
                )
        not_comparable = [e for e in extra['files'] if not e['comparable']]
        if not_comparable:
            lines.append(f"파일 단위 비교 불가: {len(not_comparable)}개 (한쪽 미수집 · 수량 변화 미산정)")
        comparable = [e for e in extra['files'] if e['comparable']]
        for entry in comparable:
            if any(entry[name] for name in ('added', 'removed', 'changed')):
                counts = ', '.join(f'{field} {number}건' for field, number in entry['fields_changed'].items())
                lines.append(
                    f"{entry['file']}: {entry['before']:,} → {entry['after']:,} "
                    f"(새 키 +{entry['added']:,} / 사라진 키 -{entry['removed']:,} / "
                    f"내용 변경 {entry['changed']:,})"
                    + (f" · 변경 열: {counts}" if counts else '')
                )
                for example in entry.get('examples', []):
                    # Show a single changed value for each selected doll/slot,
                    # not the full potentially sensitive player state.
                    where = '/'.join(example['key'])
                    lines.append(
                        f"  {where} {example['field']}: "
                        f"{example['before'] or '(없음)'} → {example['after'] or '(없음)'}"
                    )
        if comparable and not any(any(entry[key] for key in ('added','removed','changed'))
                              for entry in comparable):
            lines.append('양쪽에 존재하는 신규 CSV의 내용은 일치합니다.')
        lines.extend(['', '미수집과 상태 미확정은 보유 0개를 의미하지 않습니다.'])
    return "\n".join(lines)
