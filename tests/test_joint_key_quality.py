"""RC42: bounded independent team oracles; synthetic inputs only.

The test proves differences *within the provisional score contract*, not
actual game damage or ownership transfer eligibility outside this tool.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from random import Random

import pytest

from gfl2tool.services.joint_key_audit import compare_joint_keys
from gfl2tool.services.key_allocation import ATTACK_RATIO, CRIT_INDEX, allocate_keys
from test_allocation_oracles import _key_scenario


def _two_doll_scenario(properties):
    payload, imported = _key_scenario(properties, equipped=1)
    # A has 200 fixed attack; B has 1100 fixed attack. Shared +10% ratio is
    # worth far more to B under the documented provisional critical score.
    payload['doll_base_properties'].append({
        'id': 6, 'property_raw': {'2': 1000, '3': 1, '5': 1,
                                   '9': 0, '10': 3000}})
    imported['dolls']['6'] = {'common_key_uids': ['k001'], 'weapon_uid': 66}
    imported['weapons_by_uid']['66'] = {
        'item_id': 11, 'level': 60, 'equipped_doll_id': 6}
    return payload, imported


def _independent_one_slot_oracle(properties, *, objective):
    """Independent arithmetic + exhaustive legal sequential assignments."""
    def score(did, uid):
        row = properties[int(uid[1:])]
        ratio = Decimal(row.get('29', 0)) / 10
        if objective == ATTACK_RATIO:
            return ratio
        attack = (Decimal(200 if did == 5 else 1100) + Decimal(row.get('2', 0))) * (1 + ratio / 100)
        rate = min(Decimal(100), Decimal(row.get('9', 0)) / 10) / 100
        damage = (Decimal(3000) + Decimal(row.get('10', 0))) / 1000
        return attack * (1 + rate * (damage - 1))

    start = {5: 'k000', 6: 'k001'}
    free = set(f'k{i:03d}' for i in range(2, len(properties)))
    baseline = {did: score(did, start[did]) for did in (5, 6)}
    candidates = []
    for a in sorted(free | {start[5]}):
        if score(5, a) < baseline[5]:
            continue
        released = (free - {a}) | ({start[5]} - {a})
        for b in sorted(released | {start[6]}):
            if score(6, b) < baseline[6]:
                continue
            assert a != b
            values = (score(5, a), score(6, b))
            changes = int(a != start[5]) + int(b != start[6])
            candidates.append((values, changes, (a, b)))
    def order_priority(row):
        values, changes, ids = row
        return (-values[0], -values[1], changes, ids)
    def order_team(row):
        values, changes, ids = row
        return (-sum(values), -values[0], -values[1], changes, ids)
    return min(candidates, key=order_priority), min(candidates, key=order_team), len(candidates)


def test_critical_team_sum_can_beat_priority_greedy_without_downgrades():
    properties = [{'29': 0}, {'29': 0}, {'29': 100}]
    payload, account = _two_doll_scenario(properties)
    snapshot = deepcopy(account)
    audit = compare_joint_keys(payload, account, [(5, 60), (6, 60)])
    assert audit['status'] == 'exact'
    assert audit['assumption'].startswith('우선순위')
    assert audit['greedy_uids'] == [['k002'], ['k001']]
    assert audit['priority_uids'] == [['k002'], ['k001']]
    assert audit['team_uids'] == [['k000'], ['k002']]
    assert audit['greedy_total'] == Decimal(1320)
    assert audit['team_total'] == Decimal(1410)
    assert audit['team_gain_over_greedy'] == Decimal(90)
    assert audit['evaluated_assignments'] == 4
    assert audit['greedy_matches_priority_scores']
    assert account == snapshot


@pytest.mark.parametrize('objective', [CRIT_INDEX, ATTACK_RATIO])
def test_random_small_joint_oracle_matches_independent_enumeration(objective):
    rng = Random(4200 if objective == CRIT_INDEX else 4201)
    for _ in range(40):
        properties = [{'29': 0}, {'29': 0}]
        properties += [{'2': rng.randrange(0, 130),
                        '29': rng.randrange(0, 150),
                        '9': rng.randrange(0, 300),
                        '10': rng.randrange(0, 100)} for _ in range(rng.randrange(1, 5))]
        payload, account = _two_doll_scenario(properties)
        expected_p, expected_t, count = _independent_one_slot_oracle(properties, objective=objective)
        audit = compare_joint_keys(payload, account, [(5, 60), (6, 60)],
                                   objective=objective)
        assert audit['status'] == 'exact'
        assert audit['evaluated_assignments'] == count
        assert tuple(audit['priority_scores']) == expected_p[0]
        assert tuple(audit['team_scores']) == expected_t[0]
        assert tuple(audit['priority_uids'][0] + audit['priority_uids'][1]) == expected_p[2]
        assert tuple(audit['team_uids'][0] + audit['team_uids'][1]) == expected_t[2]
        assert audit['team_total'] >= audit['greedy_total']


def test_attack_ratio_topk_is_globally_exact_even_with_tiny_shortlist():
    # Regression: previously candidate_limit=1 retained the installed key
    # and silently ignored a better free UID, although top-k is inexpensive.
    properties = [{'29': 0}, {'29': 2}, {'29': 400}]
    payload, account = _key_scenario(properties, equipped=1)
    original = deepcopy(account)
    result = allocate_keys(payload, account, [(5, 60)], objective=ATTACK_RATIO,
                           candidate_limit=1)
    row = result['rows'][0]
    assert row['new_uids'] == ['k002']
    assert row['candidate_pool_size'] == row['searched_candidates'] == 3
    assert row['search_mode'] == 'exact_topk'
    assert not row['candidate_limited']
    assert account == original


def test_joint_audit_protects_unselected_owners_and_does_not_mutate():
    payload, account = _two_doll_scenario([{'29': 0}, {'29': 0}, {'29': 100}, {'29': 500}])
    account['dolls']['7'] = {'common_key_uids': ['k003'], 'weapon_uid': 77}
    before = deepcopy(account)
    audit = compare_joint_keys(payload, account, [(5, 60), (6, 60)])
    assert audit['status'] == 'exact'
    assert all('k003' not in group for group in audit['team_uids'])
    assert audit['team_total'] == Decimal(1410)
    assert account == before


def test_joint_audit_skips_large_pool_without_claiming_optimality():
    payload, account = _two_doll_scenario([{'29': 0}, {'29': 0}] +
                                           [{'29': i} for i in range(20)])
    result = compare_joint_keys(payload, account, [(5, 60), (6, 60)],
                                max_uids=10)
    assert result['status'] == 'skipped'
    assert '초과' in result['reason']
    assert 'team_total' not in result


def test_joint_audit_cancellation_between_search_branches():
    payload, account = _two_doll_scenario([{'29': 0}, {'29': 0}] +
                                           [{'29': 10} for _ in range(5)])
    polls = [0]
    def cancel():
        polls[0] += 1
        return polls[0] > 6
    with pytest.raises(RuntimeError, match='계산 취소'):
        compare_joint_keys(payload, account, [(5, 60), (6, 60)],
                           should_cancel=cancel)


def test_joint_audit_fail_closed_for_corrupt_original_uid():
    payload, account = _two_doll_scenario([{'29': 0}, {'29': 0}, {'29': 100}])
    account['dolls']['6']['common_key_uids'] = ['missing']
    audit = compare_joint_keys(payload, account, [(5, 60), (6, 60)])
    assert audit['status'] == 'skipped'
    assert '장착 UID' in audit['reason']


def test_joint_audit_budget_guard_rejects_input_with_many_legal_assignments():
    payload, account = _two_doll_scenario([{'29': 0}, {'29': 0}] +
                                           [{'29': i} for i in range(6)])
    audit = compare_joint_keys(payload, account, [(5, 60), (6, 60)],
                               max_uids=12, max_assignments=10)
    assert audit['status'] == 'skipped'
    assert '배분' in audit['reason']


def test_integrated_preview_opt_in_reports_audit_without_changing_recommendations():
    from unittest.mock import patch
    from gfl2tool.services.integrated_formation import preview_formation, report_text
    from test_integrated_formation_joint_resources import _scenario
    payload, imported, plan, repo, optimizer = _scenario()
    imported['dolls']['2']['common_key_uids'] = ['k_new']
    before = deepcopy(imported)
    with patch('gfl2tool.services.integrated_formation.FormationService') as forms, \
         patch('gfl2tool.services.integrated_formation.EquipmentOptimizer', optimizer), \
         patch('gfl2tool.services.integrated_formation.expand_linked_owned_doll_rows',
               side_effect=lambda rows: rows):
        forms.return_value.get.return_value = plan
        ordinary = preview_formation(repo, payload, imported, 5,
                                     priority_keys=['char1', 'char2'],
                                     include_remoldings=False)
        compared = preview_formation(repo, payload, imported, 5,
                                     priority_keys=['char1', 'char2'],
                                     include_remoldings=False,
                                     compare_joint_key_scores=True)
    assert 'key_joint_comparison' not in ordinary
    assert compared['key_joint_comparison']['status'] == 'exact'
    assert ordinary['keys'] == compared['keys']
    assert ordinary['parts'] == compared['parts']
    assert '공용키 공동 배분 비교' in report_text(compared)
    assert imported == before
