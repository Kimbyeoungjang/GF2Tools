"""RC41: real work counts, phase forwarding, cancellation, and unchanged allocation.

Only synthetic inventories are used; no account exports are embedded in tests.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from math import comb
from pathlib import Path
from unittest.mock import patch

import pytest

from gfl2tool.services.key_allocation import allocate_keys, CRIT_INDEX, ATTACK_RATIO
from gfl2tool.services.part_allocation import (
    allocate_parts, CRIT_EXPECTATION, ATTACK_ESTIMATE, _beam_critical_states,
)
from gfl2tool.services.integrated_formation import preview_formation
from test_allocation_oracles import _key_scenario
from test_search_quality import _three_slot_scenario
from test_integrated_formation_joint_resources import _scenario


def _validate_reports(events):
    assert events, 'worker should report progress to the user'
    for event in events:
        if 'work_total' in event:
            assert type(event['work_total']) is int and event['work_total'] > 0
            assert type(event['work_done']) is int
            assert 0 <= event['work_done'] <= event['work_total']
        if 'member_total' in event:
            assert 1 <= event['member_index'] <= event['member_total']


def test_critical_keys_count_all_real_evaluated_combinations_and_preserve_result():
    payload, imported = _key_scenario([{'29': 2*i, '9': i*3} for i in range(16)], equipped=3)
    original = deepcopy(imported)
    events = []
    reported = allocate_keys(payload, imported, [(5, 60)], objective=CRIT_INDEX,
                             candidate_limit=16, on_progress=events.append)
    reference = allocate_keys(payload, imported, [(5, 60)], objective=CRIT_INDEX,
                              candidate_limit=16)
    assert reported == reference
    assert imported == original
    _validate_reports(events)
    subsets = [e for e in events if e.get('work_unit') == '조합']
    assert subsets[0]['work_done'] == 0
    assert subsets[-1]['work_done'] == comb(16, 3)
    assert all(e['work_total'] == comb(16, 3) for e in subsets)


def test_additive_key_selection_reports_one_selection_not_all_unvisited_combinations():
    payload, imported = _key_scenario([{'29': i} for i in range(60)], equipped=3)
    events = []
    result = allocate_keys(payload, imported, [(5, 60)], objective=ATTACK_RATIO,
                           candidate_limit=60, on_progress=events.append)
    assert result['rows'][0]['candidate_combinations'] == comb(60, 3)
    assert any(e.get('work_unit') == '선택' and e.get('work_done') == 1
               and e.get('work_total') == 1 for e in events)
    assert not any(e.get('work_total') == comb(60, 3) for e in events)


@pytest.mark.parametrize('options,mode', [(5, 'exhaustive'), (32, 'beam')])
def test_critical_parts_report_actual_explored_slot_counts(options, mode):
    slots = [[(i+10, 30+i, 20+i, 100+i) for i in range(options)] for _ in range(3)]
    payload, imported = _three_slot_scenario(slots)
    original = deepcopy(imported)
    events = []
    result = allocate_parts(payload, imported, [(5, 60)], objective=CRIT_EXPECTATION,
                            on_progress=events.append)
    assert result['rows'][0]['search_mode'] == mode
    assert result == allocate_parts(payload, imported, [(5, 60)], objective=CRIT_EXPECTATION)
    assert imported == original
    _validate_reports(events)
    for slot_index in (1, 2, 3):
        current_slot = [e for e in events if f'슬롯 {slot_index}/3' in e.get('detail', '')]
        assert current_slot
        assert current_slot[0]['work_done'] == 0
        assert current_slot[-1]['work_done'] == current_slot[-1]['work_total']


def test_progress_does_not_invalidate_existing_mid_search_cancellation():
    payload, imported = _key_scenario([{'29': i*2, '9': i*4} for i in range(40)], equipped=3)
    prior = deepcopy(imported)
    events = []
    flag = [False]
    def report(event):
        events.append(event)
        if event.get('work_unit') == '조합' and event['work_done'] >= 256:
            flag[0] = True
    with pytest.raises(RuntimeError, match='계산 취소'):
        allocate_keys(payload, imported, [(5, 60)], objective=CRIT_INDEX,
                      candidate_limit=40, should_cancel=lambda: flag[0], on_progress=report)
    assert imported == prior
    _validate_reports(events)
    assert not any(e.get('work_unit') == '조합' and e['work_done'] == comb(40, 3)
                   for e in events)


def test_integrated_stages_relay_member_and_work_without_changing_allocation():
    payload, imported, plan, repo, optimizer = _scenario()
    events = []
    with patch('gfl2tool.services.integrated_formation.FormationService') as forms, \
         patch('gfl2tool.services.integrated_formation.EquipmentOptimizer', optimizer), \
         patch('gfl2tool.services.integrated_formation.expand_linked_owned_doll_rows',
               side_effect=lambda rows: rows):
        forms.return_value.get.return_value = plan
        observed = preview_formation(repo, payload, imported, 5,
                                     priority_keys=['char1','char2'], on_progress=events.append)
    _validate_reports(events)
    assert [event['stage_index'] for event in events if event.get('stage') != ''] == sorted(
        event['stage_index'] for event in events)
    assert {event['stage'] for event in events} == {'키', '파츠', '리몰딩', '검증'}
    assert events[-1]['stage'] == '검증' and events[-1]['work_done'] == events[-1]['work_total'] == 1
    assert observed['audit']['not_written_to_account']


def test_integrated_three_stage_preview_when_remolding_is_disabled():
    payload, imported, plan, repo, optimizer = _scenario()
    events = []
    with patch('gfl2tool.services.integrated_formation.FormationService') as forms, \
         patch('gfl2tool.services.integrated_formation.EquipmentOptimizer', optimizer), \
         patch('gfl2tool.services.integrated_formation.expand_linked_owned_doll_rows',
               side_effect=lambda rows: rows):
        forms.return_value.get.return_value = plan
        result = preview_formation(repo, payload, imported, 5, priority_keys=['char1','char2'],
                                   include_remoldings=False, on_progress=events.append)
    assert {e['stage_total'] for e in events} == {3}
    assert events[-1]['stage_index'] == 3
    assert result['remoldings'] == {}


def test_ui_progress_is_queued_through_qt_and_shows_exact_count_labels():
    path = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/dialogs/integrated_formation.py'
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == 'IntegratedFormationDialog')
    methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
    assert '_progress' in methods
    assert 'run_cancellable_progress_worker(' in source
    assert 'on_progress=self._progress' in source
    assert 'QProgressBar' in source
    assert 'work_done' in source and 'work_total' in source
    assert "f' · {done:,}/{total:,} {unit}'" in source
    assert 'self._cancel_requested or self._job_handle is None' in source


def test_two_doll_shared_key_pool_respects_priority_and_preserves_unique_uids():
    """Exhaustive two-player / one-slot additive oracle under priority ordering."""
    properties = [{'29': 1}, {'29': 2}, {'29': 100}, {'29': 80}]
    payload, account = _key_scenario(properties, equipped=1)
    account['dolls']['6'] = {'common_key_uids': ['k001'], 'weapon_uid': 66}
    account['weapons_by_uid']['66'] = {'item_id': 11, 'level': 60,
                                       'equipped_doll_id': 6}
    before = deepcopy(account)
    events = []
    first = allocate_keys(payload, account, [(5, 60), (6, 60)],
                          objective=ATTACK_RATIO, on_progress=events.append)
    second = allocate_keys(payload, account, [(6, 60), (5, 60)],
                           objective=ATTACK_RATIO)
    assert [row['doll_id'] for row in first['rows']] == [5, 6]
    assert first['rows'][0]['new_uids'] == ['k002']
    assert first['rows'][1]['new_uids'] == ['k003']
    assert second['rows'][0]['new_uids'] == ['k002']
    assert second['rows'][1]['new_uids'] == ['k003']
    for result in (first, second):
        assigned = [uid for row in result['rows'] for uid in row['new_uids']]
        assert len(assigned) == len(set(assigned))
    assert events[0]['member_index'] == 1
    assert events[-1]['member_index'] == 2
    assert account == before
