"""RC33: local read-only export, spreadsheet safety, and stale UID plans."""
from __future__ import annotations

import csv
from copy import deepcopy
from io import StringIO

import pytest

from gfl2tool.services.integrated_formation import _audit_final_ownership
from gfl2tool.services.integrated_formation_export import (
    format_csv, format_markdown, save_formation_preview,
)


def _result():
    return {
        'schema': 1, 'plan_id': 5, 'plan_name': '테스트 제대',
        'order': [1, 2], 'names': {'1': '=HYPERLINK("danger")', '2': '둘째 | 인형'},
        'keys': {'rows': [{'doll_id': 1, 'old_uids': ['1234567890123456789'],
                            'new_uids': ['9876543210987654321'], 'changes': 1,
                            'before': 1, 'after': 3, 'gain': 2}]},
        'parts': {'rows': [{'doll_id': 2, 'before': 22, 'after': 25, 'gain': 3,
                            'rows': [{'slot_name': '파츠 1', 'old_uid': 'p1',
                                      'new_uid': 'p2', 'same_model_effect': True}]}]},
        'remoldings': {'members': {1: {'doll_id': 1, 'remolding_uids': ['r1', 'r2']}}},
        'assumptions': {'assume_key_to_part': False, 'assume_calibration': False,
                        'include_remoldings': True},
        'audit': {'key_uids': 1, 'part_uids': 1, 'remolding_uids': 2,
                  'not_written_to_account': True, 'distinct_within_each_category': True,
                  'ownership_replay': {'keys_checked': 1, 'part_slots_checked': 1}},
        'warnings': ['서로 다른 단위의 점수는 합산하지 않습니다.'],
    }


def test_exports_read_only_and_preserves_unmodified_uid_in_markdown(tmp_path):
    data = _result()
    original = deepcopy(data)
    md = format_markdown(data)
    assert '9876543210987654321' in md
    assert '둘째 \\| 인형' in md
    assert '기존 장착품과 1:1 교체를 의미하지 않음' in md
    assert '서로 다른 단위' in md
    path = tmp_path / 'sample.md'
    assert save_formation_preview(path, data, output_format='md', hide_uids=False) == path
    assert path.read_text(encoding='utf-8') == md
    assert data == original


def test_csv_bom_formula_safety_and_long_ids_preserved():
    result = _result()
    text = format_csv(result)
    assert text.startswith('\ufeff')
    parsed = list(csv.DictReader(StringIO(text.lstrip('\ufeff'))))
    assert len(parsed) == 4
    assert parsed[0]['인형 이름'].startswith("'=")
    assert parsed[0]['기존 UID'] == "'1234567890123456789"
    assert parsed[0]['추천 UID'] == "'9876543210987654321"
    assert parsed[1]['구분'] == '파츠'
    assert parsed[2]['구분'] == '리몰딩'
    assert parsed[2]['기존 UID'] == ''


def test_refuse_unverified_or_unknown_format_and_do_not_overwrite(tmp_path):
    result = _result()
    path = tmp_path / 'plan.md'
    path.write_bytes(b'original')
    result['audit']['not_written_to_account'] = False
    with pytest.raises(ValueError, match='소유권'):
        save_formation_preview(path, result, output_format='md')
    assert path.read_bytes() == b'original'
    with pytest.raises(ValueError, match='형식|확장자'):
        save_formation_preview(path, _result(), output_format='csv')
    with pytest.raises(ValueError, match='형식|확장자'):
        save_formation_preview(path, _result(), output_format='json')


def _ownership_case():
    return {
        'dolls': {'1': {'weapon_uid': '101', 'common_key_uids': ['k1']},
                  '2': {'weapon_uid': '102', 'common_key_uids': ['k2']}},
        'common_keys_by_uid': {'k1': {}, 'k2': {}, 'free': {}},
        'weapons_by_uid': {'101': {'equipped_doll_id': 1},
                           '102': {'equipped_doll_id': 2}},
        'attachments_by_uid': {'p1': {'weapon_uid': '101'},
                               'p2': {'weapon_uid': '102'},
                               'unused': {'weapon_uid': 0}},
    }, {'members': [{'doll_id': 1}, {'doll_id': 2}]}


def test_audit_rejects_duplicate_key_proposals_for_same_doll():
    imported, plan = _ownership_case()
    keys = {'rows': [
        {'doll_id': 1, 'old_uids': ['k1'], 'new_uids': ['k1']},
        {'doll_id': 1, 'old_uids': ['k1'], 'new_uids': ['k1']},
    ]}
    with pytest.raises(ValueError, match='두 번'):
        _audit_final_ownership(imported, keys, {'rows': []}, plan)


def test_audit_rejects_duplicate_part_row_and_old_slot():
    imported, plan = _ownership_case()
    part = {'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'p1'}]}
    with pytest.raises(ValueError, match='두 번'):
        _audit_final_ownership(imported, {'rows': []}, {'rows': [part, part]}, plan)
    with pytest.raises(ValueError, match='중복'):
        _audit_final_ownership(imported, {'rows': []},
                               {'rows': [{'doll_id': 1, 'rows': [
                                   {'old_uid': 'p1', 'new_uid': 'p1'},
                                   {'old_uid': 'p1', 'new_uid': 'unused'},
                               ]}]}, plan)


def test_audit_rejects_weapon_owner_mismatch_and_preserves_account():
    imported, plan = _ownership_case()
    before = deepcopy(imported)
    imported['weapons_by_uid']['101']['equipped_doll_id'] = 2
    with pytest.raises(ValueError, match='소유자'):
        _audit_final_ownership(imported, {'rows': []},
                               {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'unused'}]}]},
                               plan)
    imported['weapons_by_uid']['101']['equipped_doll_id'] = 1
    assert _audit_final_ownership(imported, {'rows': []},
                                  {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'unused'}]}]},
                                  plan)['part_slots_checked'] == 1
    assert imported == before


def test_saved_reports_hide_physical_uids_by_default(tmp_path):
    result = _result()
    for kind in ('csv', 'md'):
        path = tmp_path / f'share.{kind}'
        save_formation_preview(path, result, output_format=kind)
        text = path.read_text(encoding='utf-8')
        assert '1234567890123456789' not in text
        assert '9876543210987654321' not in text
        assert '숨김' in text
