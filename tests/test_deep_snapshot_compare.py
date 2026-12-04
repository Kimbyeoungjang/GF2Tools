"""RC27 read-only 29-CSV comparison, strict old/new presence and changes."""
from __future__ import annotations

import csv
import io
import os
import zipfile
from pathlib import Path

import pytest

from gfl2tool.services.account_snapshot_diff import (
    compare_user_csv_bundles,
    compare_extended_csv_bundles,
    format_snapshot_diff,
)


ACTUAL_OLD = Path(os.environ.get('GF2_RC27_OLD_ZIP', 'missing-old.zip'))
ACTUAL_NEW = Path(os.environ.get('GF2_RC27_NEW_ZIP', 'missing-new.zip'))


def _edit_zip(path: Path, new: Path, file_name: str, fn, *, drop: bool = False) -> None:
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(new, 'w', zipfile.ZIP_DEFLATED) as zout:
        for meta in zin.infolist():
            if meta.filename == file_name and drop:
                continue
            data = zin.read(meta.filename)
            if meta.filename == file_name:
                data = fn(data)
            zout.writestr(meta.filename, data)


def _replace_one_row(csv_bytes: bytes, match: dict[str, str], new_values: dict[str, str]) -> bytes:
    stream = io.StringIO(csv_bytes.decode('utf-8-sig'))
    reader = csv.DictReader(stream)
    columns = reader.fieldnames
    assert columns
    rows = list(reader)
    matches = [r for r in rows if all(r.get(k) == v for k, v in match.items())]
    assert len(matches) == 1
    matches[0].update(new_values)
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return b'\xef\xbb\xbf' + buffer.getvalue().encode('utf-8')


def test_legacy_vs_full_does_not_assume_added_records():
    if not ACTUAL_OLD.is_file() or not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    r = compare_user_csv_bundles(ACTUAL_OLD, ACTUAL_NEW)
    assert r['extended']['available']
    assert len(r['extended']['files']) == 20
    assert len(r['extended']['sections']) == 7
    assert all(not row['comparable'] for row in r['extended']['sections'])
    assert not any(row['comparable'] for row in r['extended']['files'])
    assert '이전 missing / 이후 observed' in format_snapshot_diff(r)
    assert '한쪽 미수집' in format_snapshot_diff(r)
    assert '양쪽에서 수집된 신규 CSV 항목에는 내용 차이가 없습니다' not in format_snapshot_diff(r)


def test_same_snapshot_is_no_change():
    if not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    r = compare_user_csv_bundles(ACTUAL_NEW, ACTUAL_NEW)
    assert r['extended']['available']
    assert all(row['comparable'] for row in r['extended']['sections'])
    assert all(not row['changed'] and not row['added'] and not row['removed']
               for row in r['extended']['files'])


def test_skill_parameter_single_change_is_detected(tmp_path):
    if not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    path = tmp_path / 'edited.zip'
    _edit_zip(ACTUAL_NEW, path, 'doll_skills.csv', lambda raw: _replace_one_row(
        raw, {'doll_id': '1022', 'position': '2'}, {'parameter_raw': '40406'}))
    r = compare_user_csv_bundles(ACTUAL_NEW, path)
    match = next(row for row in r['extended']['files'] if row['file'] == 'doll_skills.csv')
    assert match['changed'] == 1
    assert match['fields_changed'] == {'parameter_raw': 1}
    assert not match['added'] and not match['removed']
    assert 'doll_skills.csv' in format_snapshot_diff(r)


def test_doll_core_level_change_is_detected(tmp_path):
    if not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    path = tmp_path / 'edited.zip'
    _edit_zip(ACTUAL_NEW, path, 'doll_progress.csv', lambda raw: _replace_one_row(
        raw, {'doll_id': '1022'}, {'core_level': '59'}))
    r = compare_extended_csv_bundles(ACTUAL_NEW, path)
    changed = next(row for row in r['files'] if row['file'] == 'doll_progress.csv')
    assert changed['changed'] == 1
    assert changed['fields_changed'] == {'core_level': 1}


def test_core_weapon_level_change_same_uid(tmp_path):
    if not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    path = tmp_path / 'edited.zip'
    with zipfile.ZipFile(ACTUAL_NEW) as z:
        reader = csv.DictReader(io.StringIO(z.read('weapons.csv').decode('utf-8-sig')))
        row = next(reader)
    new_level = '59' if row['level'] != '59' else '60'
    _edit_zip(ACTUAL_NEW, path, 'weapons.csv', lambda raw: _replace_one_row(
        raw, {'uid': row['uid']}, {'level': new_level}))
    r = compare_user_csv_bundles(ACTUAL_NEW, path)
    rec = next(row for row in r['core_field_changes'] if row['file'] == 'weapons.csv')
    assert rec['changed'] == 1
    assert rec['fields_changed'] == {'level': 1}
    assert '기존 UID 속성 변경' in format_snapshot_diff(r)


def test_partial_extended_csv_rejected(tmp_path):
    if not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    path = tmp_path / 'missing.zip'
    _edit_zip(ACTUAL_NEW, path, 'doll_skills.csv', lambda raw: raw, drop=True)
    with pytest.raises(ValueError, match='CSV|누락|일치|계정'):
        compare_extended_csv_bundles(ACTUAL_NEW, path)


def test_duplicate_extended_csv_rejected(tmp_path):
    if not ACTUAL_NEW.is_file():
        pytest.skip('real user ZIP unavailable')
    path = tmp_path / 'duplicate.zip'
    with zipfile.ZipFile(ACTUAL_NEW) as zin, zipfile.ZipFile(path, 'w',zipfile.ZIP_DEFLATED) as zout:
        for meta in zin.infolist():
            data = zin.read(meta.filename)
            zout.writestr(meta.filename, data)
            if meta.filename == 'doll_skills.csv':
                with pytest.warns(UserWarning, match='Duplicate name: '):
                    zout.writestr(meta.filename, data)
    with pytest.raises(ValueError, match='중복'):
        compare_extended_csv_bundles(ACTUAL_NEW, path)


def _synthetic_capture(tmp_path: Path, label: str, unit_ids: list[int], *, observed: bool = True) -> Path:
    from gfl2tool.account_extension import ExtensionCollector
    from gfl2tool.account_csv import serialize
    doc = ExtensionCollector().document()
    if observed:
        doc['status']['support_unit_ids'] = 'observed'
        doc['sections']['support_unit_ids'] = unit_ids
    files = serialize(doc)
    target = tmp_path / f'{label}.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('dolls.csv', 'doll_id\n1008\n')
        for name, data in files.items():
            zf.writestr(name, data)
    return target


def test_fully_synthetic_changes_and_empty_distinction(tmp_path):
    first = _synthetic_capture(tmp_path, 'first', [300, 301])
    second = _synthetic_capture(tmp_path, 'second', [300, 302])
    result = compare_user_csv_bundles(first, second)
    units = next(row for row in result['extended']['files'] if row['file'] == 'support_owned_units.csv')
    assert units['comparable']
    # Positions 1,2 are stable; position 2's *value* changed.
    assert units['added'] == units['removed'] == 0
    assert units['changed'] == 1
    assert units['fields_changed'] == {'unit_id': 1}
    assert 'support_owned_units.csv' in format_snapshot_diff(result)


def test_missing_capture_never_means_zero(tmp_path):
    old = _synthetic_capture(tmp_path, 'old', [], observed=False)
    new = _synthetic_capture(tmp_path, 'new', [], observed=True)
    result = compare_extended_csv_bundles(old, new)
    status = next(row for row in result['sections'] if row['section'] == 'support_unit_ids')
    assert status['before'] == 'missing'
    assert status['after'] == 'observed'
    assert not status['comparable']
    units = next(row for row in result['files'] if row['file'] == 'support_owned_units.csv')
    assert not units['comparable']
    assert units['before'] is None and units['after'] == 0
