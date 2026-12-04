"""RC67: compatibility, linked weapon and stale application regressions."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from gfl2tool.models import Doll, Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services.formations import FormationService
from gfl2tool.services.integrated_formation import _audit_final_ownership, _audit_unique, preview_formation
from test_integrated_formation_joint_resources import _scenario


def test_linked_weapon_side_only_preview_succeeds():
    payload, imported, plan, repo, optimizer = _scenario()
    # Second doll has a verified reverse weapon link, but no direct doll row.
    del imported['dolls']['2']
    before = deepcopy(imported)
    with patch('gfl2tool.services.integrated_formation.FormationService') as forms, \
         patch('gfl2tool.services.integrated_formation.EquipmentOptimizer', optimizer), \
         patch('gfl2tool.services.integrated_formation.expand_linked_owned_doll_rows', side_effect=lambda rows: rows):
        forms.return_value.get.return_value = plan
        result = preview_formation(repo, payload, imported, 5, priority_keys=['char1', 'char2'])
    assert result['audit']['ownership_replay']['part_slots_checked'] == 2
    assert result['parts']['rows'][1]['rows'][0]['new_uid'] == 'a'
    assert result['keys']['skipped'][0]['doll_id'] == 2
    assert imported == before


@pytest.mark.parametrize('field,value', [('part_id', 12), ('effect_id', 99), ('state_raw', 3), ('weapon_uid', None)])
def test_owned_part_still_requires_compatibility_and_known_free_state(field, value):
    payload, imported, plan, _, _ = _scenario()
    imported['attachments_by_uid']['c'][field] = value
    with pytest.raises(ValueError, match='파츠'):
        _audit_final_ownership(imported, {'rows': []}, {'rows': [
            {'doll_id': 1, 'rows': [{'old_uid': 'a', 'new_uid': 'c'}]}
        ]}, plan, payload=payload)


def test_combined_key_not_eligible_in_integrated_preview():
    payload, imported, plan, _, _ = _scenario()
    imported['common_keys_by_uid']['k_new']['key_id'] = 911001
    payload['combined_key_properties'] = [{'id': 911001, 'property_raw': {'29': 100}}]
    with pytest.raises(ValueError, match='공용키 장착 조건'):
        _audit_final_ownership(imported, {'rows': [
            {'doll_id': 1, 'old_uids': ['k_old'], 'new_uids': ['k_new']}
        ]}, {'rows': []}, plan, payload=payload)


def test_reverse_link_must_be_unique():
    payload, imported, plan, _, _ = _scenario()
    del imported['dolls']['2']
    imported['weapons_by_uid']['83'] = dict(imported['weapons_by_uid']['82'])
    with pytest.raises(ValueError, match='무기.*중복'):
        _audit_final_ownership(imported, {'rows': []}, {'rows': [
            {'doll_id': 2, 'rows': [{'old_uid': 'b', 'new_uid': 'c'}]}
        ]}, plan, payload=payload)


@pytest.mark.parametrize('members', [
    {1: {'doll_id': 2, 'remolding_uids': ['r1']}, 2: {'doll_id': 1, 'remolding_uids': ['r2']}},
    {1: {'doll_id': 1, 'remolding_uids': ['r1']}},
    {1: {'doll_id': 1, 'remolding_uids': ['r1']}, 2: {'doll_id': 2, 'remolding_uids': []}, 3: {'doll_id': 3, 'remolding_uids': []}},
])
def test_remolding_result_must_match_plan_slots(members):
    payload, imported, plan, _, _ = _scenario()
    with pytest.raises(ValueError, match='제대 슬롯'):
        _audit_unique(imported, {'rows': []}, {'rows': []}, {'members': members}, plan,
                      {'r1', 'r2'}, payload=payload)


@pytest.mark.parametrize('suggestion', [
    {1: {'doll_id': 1002, 'remolding_uids': ['r2']}},
    {1: {'doll_id': 1001, 'remolding_uids': 'r2'}},
    {1: {'doll_id': 1001}},
    {1: {'doll_id': 1001, 'remolding_uids': ['r2']}, 2: {'remolding_uids': []}},
    {1: {'remolding_uids': ['r2']}, '1': {'remolding_uids': []}},
])
def test_stale_or_malformed_apply_leaves_formation_untouched(tmp_path, suggestion):
    with Repository(tmp_path / 'test.db') as repo:
        repo.replace_dolls([Doll(1001, 'A', 60, 1), Doll(1002, 'B', 60, 1)])
        repo.replace_remoldings([Remolding('r1', 985401, '', [RemoldingSlot('x', 'A')]),
                                 Remolding('r2', 985402, '', [RemoldingSlot('x', 'B')])])
        svc = FormationService(repo)
        pid = svc.create('제대')
        svc.set_member(pid, 1, 1001, remolding_uids=['r1'])
        before = svc.get(pid)
        with pytest.raises(ValueError, match='다시 계산'):
            svc.apply_remolding_plan(pid, suggestion)
        assert svc.get(pid) == before
        svc.apply_remolding_plan(pid, {'1': {'doll_id': 1001, 'remolding_uids': ['r2']}})
        assert svc.get(pid)['members'][0]['remolding_uids'] == ['r2']
