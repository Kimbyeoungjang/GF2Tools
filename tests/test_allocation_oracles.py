"""RC37: independent small exhaustive oracles; no personal account fixtures.

The oracles only compare the *declared provisional objective*, never claim
that the unverified game attack/critical formula is fully reproduced.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from itertools import combinations
from random import Random

import pytest

from gfl2tool.services.account_reference import empty_reference
from gfl2tool.services.integrated_formation import _audit_final_ownership
from gfl2tool.services.key_allocation import ATTACK_RATIO, CRIT_INDEX, allocate_keys
from gfl2tool.services.support_allocation import suggest_support_chips


def _key_scenario(properties: list[dict[str, int]], equipped: int = 1):
    p = empty_reference()
    p.update(source_table_version='1212770',
             common_key_properties=[{'id': 92000 + i, 'property_raw': props}
                                    for i, props in enumerate(properties)],
             doll_base_properties=[{'id': 5, 'property_raw': {'2': 100, '3': 1, '5': 1,
                                                            '9': 0, '10': 3000}}],
             doll_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
             weapon_models=[{'id': 11, 'weapon_type_id': 4, 'property_raw': {'2': 100}}],
             weapon_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}])
    keys = {f'k{i:03d}': {'key_id': 92000 + i} for i in range(len(properties))}
    user = {'dolls': {'5': {'common_key_uids': [f'k{i:03d}' for i in range(equipped)],
                            'weapon_uid': 55}},
            'weapons_by_uid': {'55': {'item_id': 11, 'level': 60, 'equipped_doll_id': 5}},
            'common_keys_by_uid': keys}
    return p, user


def _oracle_key_score(properties, indices, criterion):
    # Independent direct equation for the currently documented tentative score.
    v = {key: sum(Decimal(properties[i].get(key, 0)) for i in indices)
         for key in ('2', '29', '9', '10')}
    if criterion == ATTACK_RATIO:
        return v['29'] / 10
    attack = (Decimal(200) + v['2']) * (1 + v['29'] / 1000)
    crit = min(Decimal(100), v['9'] / 10) / 100
    damage = (Decimal(300) + v['10'] / 10) / 100
    return attack * (1 + crit * (damage - 1))


@pytest.mark.parametrize('objective', [ATTACK_RATIO, CRIT_INDEX])
@pytest.mark.parametrize('slots', [1, 2, 3])
def test_small_key_pool_matches_independent_exhaustive_oracle(objective, slots):
    rng = Random(0x37 + slots + (0 if objective == ATTACK_RATIO else 17))
    for _ in range(16):
        properties = [{k: rng.randrange(0, high) for k, high in
                       (('2', 90), ('29', 180), ('9', 170), ('10', 190))}
                      for _ in range(7)]
        p, user = _key_scenario(properties, slots)
        before = deepcopy(user)
        result = allocate_keys(p, user, [(5, 60)], objective=objective, candidate_limit=36)
        assert not result['reason'] and len(result['rows']) == 1
        row = result['rows'][0]
        expected = max(_oracle_key_score(properties, indices, objective)
                       for indices in combinations(range(7), slots))
        baseline = _oracle_key_score(properties, range(slots), objective)
        assert row['after'] == expected
        assert row['before'] == baseline
        assert not row['candidate_limited']
        assert len(set(row['new_uids'])) == slots
        assert user == before


def test_critical_candidate_shortlist_does_not_lose_crit_only_winner():
    # Old implementation filled all 36 shortlist positions with high attack
    # ratio keys, dropping a better critical key despite the crit objective.
    properties = [{'29': 0}]
    properties += [{'29': 800 + i} for i in range(40)]
    properties += [{'9': 1000}]
    p, user = _key_scenario(properties)
    result = allocate_keys(p, user, [(5, 60)], objective=CRIT_INDEX, candidate_limit=36)
    row = result['rows'][0]
    assert row['candidate_limited']
    assert row['candidate_pool_size'] == 42
    assert row['searched_candidates'] == 36
    assert row['new_uids'] == ['k041']
    assert row['after'] == max(_oracle_key_score(properties, (i,), CRIT_INDEX)
                               for i in range(len(properties)))


def test_full_part_snapshot_is_required_even_when_subset_is_physically_valid():
    imported = {
        'dolls': {'1': {'weapon_uid': '11', 'common_key_uids': []}},
        'common_keys_by_uid': {},
        'weapons_by_uid': {'11': {'equipped_doll_id': 1}},
        'attachments_by_uid': {'p1': {'weapon_uid': 11}, 'p2': {'weapon_uid': 11},
                               'free': {'weapon_uid': 0}},
    }
    snapshot = deepcopy(imported)
    plan = {'members': [{'doll_id': 1}]}
    with pytest.raises(ValueError, match='원본 장착 슬롯 전체'):
        _audit_final_ownership(imported, {'rows': []}, {
            'rows': [{'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'free'}]}]}, plan)
    full = {'rows': [{'doll_id': 1, 'rows': [
        {'old_uid': 'p1', 'new_uid': 'free'},
        {'old_uid': 'p2', 'new_uid': 'p2'}]}]}
    assert _audit_final_ownership(imported, {'rows': []}, full, plan) == {
        'keys_checked': 0, 'part_slots_checked': 2}
    assert imported == snapshot


def _support_scenario(scores: list[int], installed: int):
    slot_rows = []
    for frame in range(1, 7):
        for pos in range(1, 8):
            tier = 1 if pos <= 4 else 2 if pos <= 6 else 3
            slot_rows.append({'id': (frame - 1) * 7 + pos,
                              'frame_type': frame, 'slot_position': pos,
                              'chip_tier': tier, 'capacity_cost': {1: 6, 2: 12, 3: 24}[tier]})
    # Protect one installed UID outside the selected formation, even if best.
    normal = {f'{i + 100}': {'uid': f'{i + 100}', 'model_id': 10,
                             'attributes': [score, 0, 0, 0, 0, 0]}
              for i, score in enumerate(scores)}
    form1 = {'position': 1, 'used_capacity': installed * 6,
             'frames': {'1': {'frame_id': 1,
                              'slots': [str(i + 100) if i < installed else None for i in range(7)]}}}
    form2 = {'position': 2, 'used_capacity': 6,
             'frames': {'1': {'frame_id': 1,
                              'slots': [str(len(scores) + 99), None, None, None, None, None, None]}}}
    # The outside-formation protected chip must be one of the available items.
    document = {'status': {'support_formations': 'observed', 'support_chips': 'observed'},
                'sections': {'support_formations': {'formations': [form1, form2]},
                             'support_chips': {'normal': normal, 'special': {}}}}
    reference = {'support_slots': slot_rows,
                 'support_normal': [{'id': 10, 'attribute_id': 1, 'chip_tier': 1}]}
    return document, reference


def test_support_chip_selection_matches_small_exhaustive_oracle_and_protects_others():
    rng = Random(3701)
    for installed in (1, 2, 3):
        for _ in range(18):
            scores = [rng.randrange(0, 100) for _ in range(8)]
            document, reference = _support_scenario(scores, installed)
            before = deepcopy(document)
            result = suggest_support_chips(document, reference, formation_positions=[1],
                                           weights=(1, 0, 0, 0, 0, 0))
            assert result['status'] == 'ok'
            expected = max(sum(scores[i] for i in selection)
                           for selection in combinations(range(7), installed))
            assert result['suggested_total'] == expected
            assert result['total_gain'] == expected - sum(scores[:installed])
            assert all(change['new_uid'] != '107' for change in result['changes'])
            assert len({change['new_uid'] for change in result['changes']}) == len(result['changes'])
            assert document == before


def _part_scenario(slot_values):
    from gfl2tool.services.part_allocation import ATTACK_ESTIMATE, CRIT_EXPECTATION
    p = empty_reference()
    p.update(source_table_version='1212770',
             doll_base_properties=[{'id': 5, 'property_raw': {
                 '2': 100, '3': 100, '5': 100, '9': 300, '10': 2000}}],
             doll_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
             weapon_models=[{'id': 11, 'weapon_type_id': 4,
                             'property_raw': {'2': 100, '9': 0, '10': 0}}],
             weapon_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
             part_models=[{'id': 21, 'part_type_id': 1}, {'id': 22, 'part_type_id': 2}],
             part_types=[{'id': 1, 'slot_type_raw': 1, 'weapon_type_id': 4},
                         {'id': 2, 'slot_type_raw': 2, 'weapon_type_id': 4}])
    inventory = {}
    for index, options in enumerate(slot_values):
        for pos, (attack, ratio, crit, damage) in enumerate(options):
            stats = 0
            for slot, (code, value) in enumerate(((1, attack), (29, ratio),
                                                  (9, crit), (10, damage))):
                if value:
                    stats |= (code * 256 + value) << (16 * slot)
            inventory[f'{index}-{pos}'] = {
                'weapon_uid': 55 if pos == 0 else 0,
                'part_id': 21 + index, 'effect_id': 0,
                'state_raw': 0, 'packed_stats': stats, 'packed_calibration': 0}
    imported = {'dolls': {'5': {'weapon_uid': '55'}},
                'weapons_by_uid': {'55': {'item_id': 11, 'level': 60, 'equipped_doll_id': 5}},
                'attachments_by_uid': inventory}
    return p, imported


@pytest.mark.parametrize('objective', [0, -1])
def test_two_slot_parts_match_exhaustive_oracle_for_provisional_score(objective):
    from gfl2tool.services.part_allocation import allocate_parts
    rng = Random(1737 + objective)
    for _ in range(16):
        slots = [[(rng.randrange(0, 100), rng.randrange(0, 100),
                   rng.randrange(0, 100), rng.randrange(0, 100)) for _ in range(4)]
                 for _ in range(2)]
        payload, imported = _part_scenario(slots)
        snapshot = deepcopy(imported)
        result = allocate_parts(payload, imported, [(5, 60)],
                                objective=objective, include_locked=False)
        assert not result['reason'] and len(result['rows']) == 1
        row = result['rows'][0]
        def score(selected):
            attack = Decimal(200) + sum(v[0] for v in selected)
            ratio = sum(Decimal(v[1]) / 10 for v in selected)
            if objective == 0:
                return attack * (1 + ratio / 100)
            crit_rate = Decimal(30) + sum(Decimal(v[2]) / 10 for v in selected)
            crit_damage = Decimal(200) + sum(Decimal(v[3]) / 10 for v in selected)
            return attack * (1 + ratio / 100) * (
                1 + min(Decimal(100), crit_rate) / 100 * (crit_damage / 100 - 1))
        full = max(score([first, second]) for first in slots[0] for second in slots[1])
        baseline = score([slots[0][0], slots[1][0]])
        assert row['before'] == baseline
        assert row['after'] == full
        assert len({slot['new_uid'] for slot in row['rows']}) == 2
        assert imported == snapshot


@pytest.mark.parametrize('mutate,expected_status', [
    (lambda doc, ref: doc.update(status=['incorrect']), 'invalid_capture'),
    (lambda doc, ref: doc.update(sections=['incorrect']), 'invalid_capture'),
    (lambda doc, ref: doc['sections']['support_formations']['formations'].append(None), 'invalid_capture'),
    (lambda doc, ref: ref.update(support_slots=[None] * 42), 'invalid_reference'),
    (lambda doc, ref: ref.update(support_normal=['incorrect']), 'invalid_reference'),
])
def test_support_corrupt_inputs_fail_closed_instead_of_crashing(mutate, expected_status):
    doc, ref = _support_scenario([10, 20, 30, 40, 50, 60, 70, 80], 2)
    mutate(doc, ref)
    assert suggest_support_chips(doc, ref)['status'] == expected_status


def test_support_unexpected_weight_and_reference_type_fail_closed():
    doc, ref = _support_scenario([10, 20, 30, 40, 50, 60, 70, 80], 2)
    assert suggest_support_chips(doc, ref, weights=None)['status'] == 'invalid_weights'
    assert suggest_support_chips(doc, None)['status'] == 'invalid_reference'
