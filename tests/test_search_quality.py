"""RC38: deterministic performance contracts and exact/heuristic search boundaries.

Synthetic inventories only. Scores are provisional and do not verify game formula.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from itertools import product, combinations
from random import Random

import pytest

from test_allocation_oracles import _key_scenario, _oracle_key_score, _part_scenario
from gfl2tool.services.key_allocation import allocate_keys, ATTACK_RATIO, CRIT_INDEX
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION


def test_attack_topk_exact_larger_pool_without_enumerating_combinations(monkeypatch):
    # 120 choose 3 is 280,840. RC38 must not call score_uids per tuple.
    rng = Random(3838)
    props = [{'29': rng.randrange(0, 500)} for _ in range(120)]
    payload, account = _key_scenario(props, equipped=3)
    snapshot = deepcopy(account)
    import gfl2tool.services.key_allocation as module
    seen = []
    original = module.score_uids

    def count(*args, **kwargs):
        seen.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, 'score_uids', count)
    result = allocate_keys(payload, account, [(5, 60)], objective=ATTACK_RATIO,
                           candidate_limit=120)
    row = result['rows'][0]
    expected = sum(sorted((Decimal(p['29']) / 10 for p in props), reverse=True)[:3])
    assert row['after'] == expected
    assert row['candidate_combinations'] == 280840
    assert row['search_mode'] == 'exact_topk'
    assert len(seen) == 1  # baseline only
    assert account == snapshot


def test_attack_topk_tie_prefers_existing_equipment_and_stable_uid():
    payload, account = _key_scenario([
        {'29': 10}, {'29': 90}, {'29': 90}, {'29': 90}, {'29': 5}], equipped=2)
    result = allocate_keys(payload, account, [(5, 60)], objective=ATTACK_RATIO)
    row = result['rows'][0]
    assert set(row['new_uids']) == {'k001', 'k002'}
    assert row['changes'] == 1
    assert row['gain'] == Decimal(8)

    payload, account = _key_scenario([{'29': 90}, {'29': 90}, {'29': 90}], equipped=2)
    row = allocate_keys(payload, account, [(5, 60)], objective=ATTACK_RATIO)['rows'][0]
    assert row['new_uids'] == ['k000', 'k001']
    assert row['changes'] == 0


def test_crit_keys_bounded_shortlist_is_not_misreported_as_globally_exact():
    props = [{'29': i * 4, '9': i * 2} for i in range(42)]
    payload, account = _key_scenario(props, equipped=2)
    row = allocate_keys(payload, account, [(5, 60)], objective=CRIT_INDEX)['rows'][0]
    assert row['candidate_limited']
    assert row['search_mode'] == 'shortlisted_exhaustive'
    assert row['candidate_combinations'] == 36 * 35 // 2
    assert row['after'] >= row['before']


def _three_slot_scenario(slots):
    payload, account = _part_scenario(slots)
    payload['part_models'].append({'id': 23, 'part_type_id': 3})
    payload['part_types'].append({'id': 3, 'slot_type_raw': 3, 'weapon_type_id': 4})
    return payload, account


def _crit_oracle(slots):
    def score(selected):
        flat = Decimal(200) + sum(Decimal(t[0]) for t in selected)
        ratio = sum(Decimal(t[1]) / 10 for t in selected)
        crit = Decimal(30) + sum(Decimal(t[2]) / 10 for t in selected)
        damage = Decimal(200) + sum(Decimal(t[3]) / 10 for t in selected)
        return flat * (1 + ratio / 100) * (1 + min(Decimal(100), crit) / 100 * (damage / 100 - 1))
    return max(score(x) for x in product(*slots)), score([group[0] for group in slots])


def test_crit_parts_three_slot_exact_search_matches_independent_oracle():
    rng = Random(38031)
    for _ in range(12):
        slots = [[tuple(rng.randrange(0, 160) for _ in range(4)) for _ in range(6)]
                 for _ in range(3)]
        payload, account = _three_slot_scenario(slots)
        snapshot = deepcopy(account)
        result = allocate_parts(payload, account, [(5, 60)], objective=CRIT_EXPECTATION)
        assert not result['reason'] and not result['skipped']
        row = result['rows'][0]
        expected, baseline = _crit_oracle(slots)
        assert row['before'] == baseline
        assert row['after'] == expected
        assert row['search_mode'] == 'exhaustive'
        assert row['possible_combinations'] == 216
        assert account == snapshot


def test_crit_parts_large_search_reports_beam_and_never_degrades_equipment():
    rng = Random(38032)
    slots = [[tuple(rng.randrange(0, 100) for _ in range(4)) for _ in range(28)]
             for _ in range(3)]
    payload, account = _three_slot_scenario(slots)
    result = allocate_parts(payload, account, [(5, 60)], objective=CRIT_EXPECTATION)
    assert not result['reason']
    row = result['rows'][0]
    assert row['search_mode'] == 'beam'
    assert row['possible_combinations'] == 28 ** 3
    assert row['after'] >= row['before']
    assert len({slot['new_uid'] for slot in row['rows']}) == 3


def test_integrated_preview_warns_if_any_part_uses_bounded_beam():
    """The UI report must not silently present a heuristic as an exact result."""
    from unittest.mock import patch
    import gfl2tool.services.integrated_formation as integration
    from test_integrated_formation_joint_resources import _preview

    original = integration.allocate_parts

    def mocked(*args, **kwargs):
        result = original(*args, **kwargs)
        assert result['rows']
        result['rows'][0]['search_mode'] = 'beam'
        return result

    with patch.object(integration, 'allocate_parts', side_effect=mocked):
        result = _preview()
    assert any('치명 파츠를 근사 탐색' in line for line in result['warnings'])
    assert '최적해 보장은 없습니다' in integration.report_text(result)
