"""RC39 independent cancellation and static-slot validation regression."""
from __future__ import annotations

from copy import deepcopy

import pytest

from test_support_allocation import fixture
from test_allocation_oracles import _key_scenario
from test_search_quality import _three_slot_scenario
from gfl2tool.services.key_allocation import allocate_keys, CRIT_INDEX
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION, ATTACK_ESTIMATE
from gfl2tool.services.support_allocation import suggest_support_chips


class CancelOnPoll:
    def __init__(self, nth):
        self.nth = nth
        self.count = 0

    def __call__(self):
        self.count += 1
        return self.count >= self.nth


def test_critical_keys_cancel_from_within_combinations_without_modifying_inventory():
    payload, account = _key_scenario([{'29': i * 5, '9': i % 100}
                                      for i in range(60)], equipped=3)
    previous = deepcopy(account)
    poll = CancelOnPoll(8)
    with pytest.raises(RuntimeError, match='계산 취소'):
        allocate_keys(payload, account, [(5, 60)], objective=CRIT_INDEX,
                      candidate_limit=60, should_cancel=poll)
    assert poll.count == 8
    assert account == previous


@pytest.mark.parametrize('objective', [CRIT_EXPECTATION, ATTACK_ESTIMATE])
def test_parts_cancel_inside_search_without_mutating_original(objective):
    slots = [[(10 + i % 70, 10 + i % 70, 50 + i % 70, 30 + i % 70)
              for i in range(85)] for _ in range(3)]
    payload, account = _three_slot_scenario(slots)
    before = deepcopy(account)
    poll = CancelOnPoll(15)
    with pytest.raises(RuntimeError, match='계산 취소'):
        allocate_parts(payload, account, [(5, 60)], objective=objective,
                       should_cancel=poll)
    assert poll.count == 15
    assert account == before


def test_cancelled_before_start_is_not_converted_into_skipped_or_empty_success():
    payload, account = _key_scenario([{'29': 1} for _ in range(5)], equipped=2)
    with pytest.raises(RuntimeError, match='계산 취소'):
        allocate_keys(payload, account, [(5, 60)], should_cancel=lambda: True)
    payload, account = _three_slot_scenario([[ (1,1,1,1), (2,2,2,2)] for _ in range(3)])
    with pytest.raises(RuntimeError, match='계산 취소'):
        allocate_parts(payload, account, [(5, 60)], should_cancel=lambda: True)


@pytest.mark.parametrize('corruption', ['duplicate_slot', 'bad_capacity', 'bad_tier',
                                         'duplicate_model', 'bad_model_id', 'missing_position'])
def test_malformed_reference_never_produces_recommendation(corruption):
    document, reference = fixture()
    previous = deepcopy(document)
    if corruption == 'duplicate_slot':
        reference['support_slots'].append(dict(reference['support_slots'][0]))
    elif corruption == 'bad_capacity':
        reference['support_slots'][0]['capacity_cost'] = '6'
    elif corruption == 'bad_tier':
        reference['support_slots'][0]['chip_tier'] = True
    elif corruption == 'duplicate_model':
        reference['support_normal'].append(dict(reference['support_normal'][0]))
    elif corruption == 'bad_model_id':
        reference['support_normal'][0]['id'] = '1'
    elif corruption == 'missing_position':
        reference['support_slots'][0]['slot_position'] = 8
    result = suggest_support_chips(document, reference)
    assert result['status'] == 'invalid_reference'
    assert result['changes'] == []
    assert document == previous


def test_duplicate_frame_in_capture_is_rejected_not_counted_twice():
    document, reference = fixture()
    document['sections']['support_formations']['formations'][0]['frames']['duplicate'] = {
        'frame_id': 1, 'slots': [None] * 7}
    result = suggest_support_chips(document, reference)
    assert result['status'] == 'invalid_capture'
    assert result['changes'] == []


def test_empty_occupied_uid_rejected():
    document, reference = fixture()
    document['sections']['support_formations']['formations'][0]['frames']['1']['slots'][0] = ''
    assert suggest_support_chips(document, reference)['status'] == 'invalid_capture'


def test_synthetic_benchmark_does_not_touch_account_data():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / 'tools' / 'benchmark_allocation_baseline.py'
    spec = spec_from_file_location('gf2_benchmark_rc39', path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    payload, account = module.scenario(9, 12)
    assert set(account['common_keys_by_uid']) == {f'k{i:05d}' for i in range(9)}
    assert len(account['attachments_by_uid']) == 12
    assert len(module.profile('attack', lambda: allocate_keys(
        payload, account, [(5, 60)], candidate_limit=9))) >= 4


def test_integrated_preview_forwards_cancellation_to_inner_allocators():
    from unittest.mock import patch
    from test_integrated_formation_joint_resources import _scenario
    from gfl2tool.services import integrated_formation as module
    payload, account, plan, repo, optimizer = _scenario()
    flag = CancelOnPoll(1_000)
    def key_stub(*args, **kwargs):
        assert kwargs['should_cancel'] is flag
        raise RuntimeError('계산 취소')
    with patch.object(module, 'FormationService') as forms, \
         patch.object(module, 'EquipmentOptimizer', optimizer), \
         patch.object(module, 'expand_linked_owned_doll_rows', side_effect=lambda rows: rows), \
         patch.object(module, 'allocate_keys', side_effect=key_stub):
        forms.return_value.get.return_value = plan
        with pytest.raises(RuntimeError, match='계산 취소'):
            module.preview_formation(repo, payload, account, 5,
                                     priority_keys=['char1', 'char2'],
                                     include_remoldings=False, should_cancel=flag)
