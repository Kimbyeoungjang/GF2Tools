"""RC36: reject unverifiable allocator rows and support opt-in UID omission."""
from __future__ import annotations

import csv
from copy import deepcopy
from io import StringIO

import pytest

from gfl2tool.services.integrated_formation import _audit_final_ownership
from gfl2tool.services.integrated_formation_export import (
    format_csv, format_markdown, save_formation_preview,
)


def _ownership():
    return (
        {'dolls': {'1': {'weapon_uid': '101', 'common_key_uids': ['k1']}},
         'common_keys_by_uid': {'k1': {}, 'k2': {}},
         'weapons_by_uid': {'101': {'equipped_doll_id': 1}},
         'attachments_by_uid': {'p1': {'weapon_uid': '101'}, 'p2': {'weapon_uid': 0}}},
        {'members': [{'doll_id': 1}]},
    )


@pytest.mark.parametrize('keys,parts,phrase', [
    ({'rows': [{'doll_id': 1, 'new_uids': ['k2']}]}, {'rows': []}, '키 추천 행'),
    ({'rows': [{'doll_id': 1, 'old_uids': 'k1', 'new_uids': ['k2']}]}, {'rows': []}, '키 추천 행'),
    ({'rows': [{'doll_id': 1, 'old_uids': ['k1'], 'new_uids': ['k2']}]},
     {'rows': [{'rows': []}]}, '파츠 추천 행'),
    ({'rows': []}, {'rows': [{'doll_id': 1}]}, '파츠 추천 행'),
    ({'rows': []}, {'rows': [{'doll_id': 1, 'rows': [{'new_uid': 'p2'}]}]}, '파츠 추천 슬롯'),
    ({'rows': 'bad'}, {'rows': []}, '키 추천 목록'),
    ({'rows': []}, {'rows': 'bad'}, '파츠 추천 목록'),
])
def test_malformed_rows_fail_closed(keys, parts, phrase):
    imported, plan = _ownership()
    original = deepcopy(imported)
    with pytest.raises(ValueError, match=phrase):
        _audit_final_ownership(imported, keys, parts, plan)
    assert imported == original


def test_valid_allocations_still_pass_and_do_not_write_account():
    imported, plan = _ownership()
    original = deepcopy(imported)
    got = _audit_final_ownership(imported,
        {'rows': [{'doll_id': 1, 'old_uids': ['k1'], 'new_uids': ['k2']}]},
        {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'p2'}]}]},
        plan,
    )
    assert got == {'keys_checked': 1, 'part_slots_checked': 1}
    assert imported == original


def _example_result():
    return {'schema': 1, 'plan_id': 5, 'plan_name': '개인 제대',
            'order': [1], 'names': {'1': '예시 인형'},
            'keys': {'rows': [{'doll_id': 1, 'old_uids': ['123456789012345678'],
                               'new_uids': ['987654321098765432'], 'changes': 1}]},
            'parts': {'rows': [{'doll_id': 1, 'rows': [
                {'slot_name': '파츠', 'old_uid': 'PART_UID_17',
                 'new_uid': 'PART_UID_18', 'same_model_effect': True}]}]},
            'remoldings': {'members': {'1': {'doll_id': 1,
                                            'remolding_uids': ['REMOLDING_UID_1']}}},
            'assumptions': {'assume_key_to_part': False, 'assume_calibration': False,
                            'include_remoldings': True},
            'audit': {'not_written_to_account': True,
                      'distinct_within_each_category': True,
                      'ownership_replay': {'keys_checked': 1, 'part_slots_checked': 1}},
            'warnings': ['서로 다른 점수 단위는 합산하지 않습니다.']}


def test_hidden_uids_in_both_exports_leave_no_original_identifiers(tmp_path):
    result = _example_result()
    before = deepcopy(result)
    for kind, formatter in (('md', format_markdown), ('csv', format_csv)):
        text = formatter(result, hide_uids=True)
        assert '숨김' in text
        for uid in ('123456789012345678', '987654321098765432',
                    'PART_UID_17', 'PART_UID_18', 'REMOLDING_UID_1'):
            assert uid not in text
        path = tmp_path / f'preview.{kind}'
        save_formation_preview(path, result, output_format=kind, hide_uids=True)
        expected = text if kind == 'md' else text.lstrip('\ufeff').replace('\r\n', '\n')
        encoding = 'utf-8' if kind == 'md' else 'utf-8-sig'
        assert path.read_text(encoding=encoding) == expected
    assert result == before


def test_raw_export_contract_unchanged_and_csv_uid_hidden_is_not_formula():
    result = _example_result()
    assert '987654321098765432' in format_markdown(result)
    raw = list(csv.DictReader(StringIO(format_csv(result).lstrip('\ufeff'))))
    assert raw[0]['추천 UID'] == "'987654321098765432"
    masked = list(csv.DictReader(StringIO(format_csv(result, hide_uids=True).lstrip('\ufeff'))))
    assert masked[0]['추천 UID'] == '숨김'
    assert masked[1]['추천 UID'] == '숨김'
