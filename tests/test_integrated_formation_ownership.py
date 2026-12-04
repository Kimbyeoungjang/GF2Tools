"""RC32: independently replay real physical UID ownership before reporting a preview."""
from __future__ import annotations

from copy import deepcopy

import pytest

from gfl2tool.services.integrated_formation import _audit_final_ownership


def _case():
    imported = {
        'dolls': {
            '1': {'weapon_uid': 101, 'common_key_uids': ['k1']},
            '2': {'weapon_uid': 102, 'common_key_uids': ['k2']},
            '3': {'weapon_uid': 103, 'common_key_uids': ['k3']},
        },
        'common_keys_by_uid': {uid: {'key_id': 9101} for uid in ['k1', 'k2', 'k3', 'kf']},
        'attachments_by_uid': {
            'p1': {'weapon_uid': 101},
            'p2': {'weapon_uid': 102},
            'p3': {'weapon_uid': 103},
            'pf': {'weapon_uid': 0},
        },
    }
    plan = {'members': [{'doll_id': 1}, {'doll_id': 2}]}
    return imported, plan


def test_replays_valid_disjoint_replacement_without_modifying_imported():
    imported, plan = _case()
    before = deepcopy(imported)
    keys = {'rows': [{'doll_id': 1, 'old_uids': ['k1'], 'new_uids': ['kf']},
                     {'doll_id': 2, 'old_uids': ['k2'], 'new_uids': ['k1']}]}
    parts = {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'pf'}]},
                      {'doll_id': 2, 'rows': [{'old_uid': 'p2', 'new_uid': 'p1'}]}]}
    assert _audit_final_ownership(imported, keys, parts, plan) == {
        'keys_checked': 2, 'part_slots_checked': 2}
    assert imported == before


def test_rejects_key_stolen_from_outside_formation():
    imported, plan = _case()
    keys = {'rows': [{'doll_id': 1, 'old_uids': ['k1'], 'new_uids': ['k3']}]}
    with pytest.raises(ValueError, match='다른 인형'):
        _audit_final_ownership(imported, keys, {'rows': []}, plan)


def test_rejects_part_stolen_from_outside_weapon():
    imported, plan = _case()
    parts = {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'p3'}]}]}
    with pytest.raises(ValueError, match='다른 무기'):
        _audit_final_ownership(imported, {'rows': []}, parts, plan)


def test_rejects_stale_key_original_assignment():
    imported, plan = _case()
    keys = {'rows': [{'doll_id': 1, 'old_uids': ['k2'], 'new_uids': ['kf']}]}
    with pytest.raises(ValueError, match='원본 장착 상태'):
        _audit_final_ownership(imported, keys, {'rows': []}, plan)


def test_rejects_double_consumption_of_free_part():
    imported, plan = _case()
    parts = {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'pf'}]},
                      {'doll_id': 2, 'rows': [{'old_uid': 'p2', 'new_uid': 'pf'}]}]}
    with pytest.raises(ValueError, match='다른 무기'):
        _audit_final_ownership(imported, {'rows': []}, parts, plan)


def test_rejects_unknown_uid_and_extra_doll():
    imported, plan = _case()
    with pytest.raises(ValueError, match='제대에 없는'):
        _audit_final_ownership(imported, {'rows': [{'doll_id': 3, 'old_uids': ['k3'], 'new_uids': ['k3']}]}, {'rows': []}, plan)
    with pytest.raises(ValueError, match='보유하지 않은'):
        _audit_final_ownership(imported, {'rows': []}, {'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'nope'}]}]}, plan)
