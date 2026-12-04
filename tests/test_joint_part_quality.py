"""RC43: independent tiny physical-part team oracle, no private account data."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from itertools import product
from random import Random
from unittest.mock import patch

import pytest

from gfl2tool.services.joint_part_audit import compare_joint_parts
from gfl2tool.services.part_allocation import ATTACK_ESTIMATE, CRIT_EXPECTATION, allocate_parts
from test_part_allocation import fixture


def _tiny_case(old_a=(0, 0), old_b=(0, 0), free=(), *, outside=None):
    payload, imported, part = fixture()
    payload['doll_base_properties'][1]['property_raw']['2'] = 1000
    imported['attachments_by_uid'] = {
        'a': part(old_a[0], old_a[1], 81),
        'b': part(old_b[0], old_b[1], 82),
    }
    for i, (flat, ratio) in enumerate(free):
        imported['attachments_by_uid'][f'c{i}'] = part(flat, ratio)
    if outside:
        imported['attachments_by_uid']['outside'] = part(outside[0], outside[1], 83)
    return payload, imported, part


def _score_simple(uid, did, parts, objective):
    row = parts[uid]
    raw = row['packed_stats']
    # Synthetic fixtures encode either one or two options as raw stat chunks;
    # decode them independently instead of calling the production evaluator.
    flat = Decimal(0)
    ratio = Decimal(0)
    for shift in (0, 16, 32, 48):
        option = (raw >> shift) & 0xffff
        code = option >> 8
        value = option & 0xff
        if code == 1:
            flat += Decimal(value)
        elif code == 29:
            ratio += Decimal(value) / 10
    if objective == 1:
        return flat
    base = Decimal(200 if did == 1 else 1100)
    return (base + flat) * (1 + ratio / 100)


def _independent_small_oracle(imported, objective):
    # Exhaust all two one-slot assignments under the physical ownership and
    # no-downgrade policy. Score arithmetic is deliberately separate.
    parts = imported['attachments_by_uid']
    initially_free = {uid for uid, row in parts.items() if row['weapon_uid'] == 0}
    initial = {1: 'a', 2: 'b'}
    initial_score = {did: _score_simple(uid, did, parts, objective)
                     for did, uid in initial.items()}
    possibilities = []
    for first in sorted(initially_free | {'a'}):
        first_score = _score_simple(first, 1, parts, objective)
        if first_score < initial_score[1]:
            continue
        available = (initially_free - {first}) | ({'a'} - {first})
        for second in sorted(available | {'b'}):
            second_score = _score_simple(second, 2, parts, objective)
            if second_score < initial_score[2]:
                continue
            values = (first_score, second_score)
            changes = int(first != 'a') + int(second != 'b')
            possibilities.append((values, changes, (first, second)))
    priority = min(possibilities, key=lambda r: (-r[0][0], -r[0][1], r[1], r[2]))
    team = min(possibilities, key=lambda r: (-sum(r[0]), -r[0][0], -r[0][1], r[1], r[2]))
    return priority, team, len(possibilities)


def test_joint_attack_team_total_differs_from_lexicographic_priority():
    payload, account, _ = _tiny_case(free=[(0, 200)])
    before = deepcopy(account)
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)])
    assert audit['status'] == 'exact'
    assert audit['greedy_uids'] == [['c0'], ['b']]
    assert audit['priority_uids'] == [['c0'], ['b']]
    assert audit['team_uids'] == [['a'], ['c0']]
    assert audit['greedy_total'] == Decimal(1340)
    assert audit['team_total'] == Decimal(1520)
    assert audit['team_gain_over_greedy'] == Decimal(180)
    assert account == before


@pytest.mark.parametrize('objective', [1, ATTACK_ESTIMATE])
def test_random_small_joint_parts_match_independent_oracle(objective):
    rng = Random(4300 + objective)
    for _ in range(50):
        old_a = (rng.randrange(0, 20), 0)
        old_b = (rng.randrange(0, 20), 0)
        free = [(rng.randrange(0, 50), 0) if i % 2 else (0, rng.randrange(0, 220))
                for i in range(rng.randrange(1, 5))]
        payload, account, _ = _tiny_case(old_a, old_b, free)
        expected_priority, expected_team, count = _independent_small_oracle(account, objective)
        audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=objective)
        assert audit['status'] == 'exact'
        assert audit['evaluated_assignments'] == count
        assert tuple(audit['priority_scores']) == expected_priority[0]
        assert tuple(audit['team_scores']) == expected_team[0]
        assert tuple(group[0] for group in audit['priority_uids']) == expected_priority[2]
        assert tuple(group[0] for group in audit['team_uids']) == expected_team[2]
        assert audit['team_total'] >= audit['greedy_total']


def test_released_physical_uid_can_be_reused_only_by_later_member():
    payload, account, _ = _tiny_case((20, 0), (1, 0), free=[(40, 0)])
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert audit['status'] == 'exact'
    assert audit['greedy_uids'] == [['c0'], ['a']]
    assert audit['priority_uids'] == [['c0'], ['a']]
    assert len(set(sum(audit['priority_uids'], []))) == 2
    assert audit['greedy_total'] == Decimal(60)


def test_outside_equipment_and_model_effect_are_not_stolen():
    payload, account, part = _tiny_case((10, 0), (1, 0), free=[(40, 0)], outside=(250, 0))
    account['attachments_by_uid']['bad_effect'] = part(250, 0, effect=2)
    account['attachments_by_uid']['bad_type'] = part(250, 0, model=12)
    original = deepcopy(account)
    result = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert result['status'] == 'exact'
    assert all('outside' not in group and 'bad_effect' not in group and 'bad_type' not in group
               for groups in (result['team_uids'], result['priority_uids']) for group in groups)
    assert account == original


def test_slots_preserved_and_incompatible_types_not_swapped():
    payload, account, part = _tiny_case((10, 0), (1, 0), free=[(30, 0)])
    account['attachments_by_uid']['a2'] = part(3, 0, owner=81, model=12)
    account['attachments_by_uid']['new2'] = part(60, 0, model=12)
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert audit['status'] == 'exact'
    assert audit['greedy_uids'] == [['c0', 'new2'], ['a']]
    assert [len(r) for r in audit['team_uids']] == [2, 1]
    assert all(len(set(r)) == len(r) for r in audit['team_uids'])
    assert audit['team_total'] >= audit['greedy_total']


def test_locked_and_unknown_part_states_are_respected():
    payload, account, part = _tiny_case((1, 0), (1, 0))
    account['attachments_by_uid']['locked'] = part(100, 0, state=1)
    account['attachments_by_uid']['unknown'] = part(200, 0, state=3)
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1, include_locked=False)
    assert audit['status'] == 'exact'
    assert audit['team_uids'] == [['a'], ['b']]
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1, include_locked=True)
    assert audit['status'] == 'exact'
    assert 'locked' in sum(audit['team_uids'], [])
    assert 'unknown' not in sum(audit['team_uids'], [])


def test_bad_owner_and_duplicate_slot_fail_closed():
    payload, account, part = _tiny_case()
    account['attachments_by_uid']['a']['weapon_uid'] = None
    assert compare_joint_parts(payload, account, [(1, 60), (2, 60)])['status'] == 'skipped'
    account['attachments_by_uid']['a']['weapon_uid'] = 81
    account['attachments_by_uid']['dup'] = part(3, 0, 81)
    result = compare_joint_parts(payload, account, [(1, 60), (2, 60)])
    assert result['status'] == 'skipped'
    assert '슬롯' in result['reason']


def test_large_pool_budget_and_too_many_dolls_skip():
    payload, account, _ = _tiny_case(free=[(n, 0) for n in range(15)])
    assert compare_joint_parts(payload, account, [(1, 60), (2, 60)])['status'] == 'skipped'
    assert compare_joint_parts(payload, account, [(1, 60), (2, 60)], max_uids=30,
                               max_assignments=5)['status'] == 'skipped'
    assert compare_joint_parts(payload, account, [(1, 60), (2, 60), (3, 60), (4, 60)])['status'] == 'skipped'


def test_cancel_during_joint_enumeration():
    payload, account, _ = _tiny_case(free=[(n * 5, 0) for n in range(5)])
    polls = [0]
    def cancelled():
        polls[0] += 1
        return polls[0] > 9
    with pytest.raises(RuntimeError, match='계산 취소'):
        compare_joint_parts(payload, account, [(1, 60), (2, 60)], should_cancel=cancelled)


def test_integrated_preview_opt_in_reports_parts_without_changing_recommendation():
    from gfl2tool.services.integrated_formation import preview_formation, report_text
    from test_integrated_formation_joint_resources import _scenario
    payload, account, plan, repo, optimizer = _scenario()
    original = deepcopy(account)
    with patch('gfl2tool.services.integrated_formation.FormationService') as forms, \
         patch('gfl2tool.services.integrated_formation.EquipmentOptimizer', optimizer), \
         patch('gfl2tool.services.integrated_formation.expand_linked_owned_doll_rows',
               side_effect=lambda rows: rows):
        forms.return_value.get.return_value = plan
        old = preview_formation(repo, payload, account, 5,
                                priority_keys=['char1', 'char2'], include_remoldings=False)
        compared = preview_formation(repo, payload, account, 5,
                                     priority_keys=['char1', 'char2'], include_remoldings=False,
                                     compare_joint_part_scores=True)
    assert 'part_joint_comparison' not in old
    assert compared['part_joint_comparison']['status'] == 'exact'
    assert compared['keys'] == old['keys'] and compared['parts'] == old['parts']
    assert '파츠 공동 배분 비교' in report_text(compared)
    assert original == account


def test_crit_oracle_with_verified_crit_stat_fields():
    payload, account, part = _tiny_case(free=[(0, 80)])
    for row in payload['doll_base_properties']:
        row['property_raw'].update({'9': 100, '10': 3000})
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=CRIT_EXPECTATION)
    assert audit['status'] == 'exact'
    assert audit['team_total'] >= audit['greedy_total']


def test_large_irrelevant_free_inventory_does_not_exhaust_comparison_budget():
    payload, account, part = _tiny_case(free=[(40, 0)])
    for i in range(400):
        account['attachments_by_uid'][f'unrelated{i}'] = part(200, 0, effect=999)
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert audit['status'] == 'exact'
    assert audit['greedy_uids'] == [['c0'], ['b']]
    assert audit['assignment_upper_bound'] < 100


def test_undecoded_equipped_part_is_held_without_guessing_replacement():
    payload, account, part = _tiny_case((10, 0), (1, 0), free=[(200, 0)])
    account['attachments_by_uid']['a']['packed_calibration'] = 100
    audit = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert audit['status'] == 'exact'
    assert audit['greedy_uids'][0] == ['a']
    assert audit['priority_uids'][0] == ['a']
    assert audit['team_uids'][0] == ['a']


def test_include_other_models_respects_same_slot_type_not_any_type():
    payload, account, part = _tiny_case((10, 0), (1, 0))
    payload['part_models'].append({'id': 13, 'part_type_id': 1})
    account['attachments_by_uid']['same_slot'] = part(150, 0, model=13)
    account['attachments_by_uid']['wrong_slot'] = part(200, 0, model=12)
    standard = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert standard['status'] == 'exact'
    assert standard['greedy_uids'] == [['a'], ['b']]
    expanded = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1,
                                   include_other_models=True)
    assert expanded['status'] == 'exact'
    assert 'same_slot' in sum(expanded['greedy_uids'], [])
    assert 'wrong_slot' not in sum(expanded['team_uids'], [])
