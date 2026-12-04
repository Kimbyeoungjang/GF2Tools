"""Fixed multi-action account editor: shared HP, exact probabilities and guards."""
from copy import deepcopy
from fractions import Fraction
import json

import pytest

from gfl2tool.services.doll_combat.acid_account_experiments import _skills
from gfl2tool.services.doll_combat.acid_dummy_editor import (
    build_sequence_condition, choices, sequence_editor_bytes,
)
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from gfl2tool.services.doll_combat.acid_dummy_workbench import parse_statistical_input, StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_dummy_editor import filled, report


def fixture():
    # Synthetic account report boundary; not evidence that a real account owns these dolls.
    r = report()
    for member in r['members']:
        if member['doll_id'] != 1051:
            member.update(status='current_loadout_candidate', rank=0, skills=_skills(member['doll_id'], 0))
    selected = [next(c for c in choices(r) if c['doll_id'] == did) for did in (1051, 1052, 1021)]
    rows = [dict(filled(r), doll_id=c['doll_id'], skill_id=c['skill_id'], stability='2') for c in selected]
    return r, rows


def encoded(r, rows, turns, **kwargs):
    opts = dict(confirm_fixed_sequence=True, assume_independent_runs=True)
    opts.update(kwargs)
    return sequence_editor_bytes(r, rows, turns, **opts)


def experiment(r, rows, turns):
    return parse_statistical_input(encoded(r, rows, turns))['experiments'][0]


def test_three_dolls_two_turns_exact():
    r, rows = fixture()
    before = deepcopy((r, rows))
    e = experiment(r, rows, [1, 1, 2])
    s = e['scenario']
    assert e['protocol']['turns'] == 2 and len(s['states']) == 1
    assert [a['doll_id'] for a in s['future_actions'][1]] == [1051, 1052, 1021]
    assert [a['action_index'] for a in s['future_actions'][1]] == [2, 3, 4]
    assert [(a['case_id'], a['broken']) for a in s['config']['conditions']] == [(c, b) for c in range(1, 4) for b in (False, True)]
    plan = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=s)
    models = plan['pairs'][0]['models']
    assert len(models) == 18 and all(m['complete'] and m['path_count'] == 8 for m in models)
    m = next(m for m in models if m['model'] == 'additive_ceil' and m['break_timing'] == 'immediate_zero')
    assert m['expected'] == '10029/4'
    assert m['outcomes'] == [dict(damage=d, probability=p) for d, p in
        [(2229, '27/64'), (2592, '9/32'), (2616, '9/64'), (2955, '3/64'), (2979, '3/32'), (3342, '1/64')]]
    assert sum(Fraction(x['probability']) for x in m['outcomes']) == 1
    assert (r, rows) == before


def test_state_continuity_and_break():
    r, rows = fixture()
    s = experiment(r, rows, [1, 1, 2])['scenario']
    s['checkpoint'] = tuple(s['checkpoint'])
    out = compile_dynamic_preview(**s)
    for m in out['pairs'][0]['models']:
        for p in m['paths']:
            hits = [a['hits'][0] for a in p['actions']]
            assert len(hits) == 3
            assert hits[0]['before'] == dict(hp=10000, stability=2, broken=False)
            for prev, nxt in zip(hits, hits[1:]):
                assert prev['after']['hp'] == nxt['before']['hp']
                assert prev['after']['stability'] == nxt['before']['stability']
            assert hits[1]['before']['hp'] < 10000
            assert sum(h['effective_hp_loss'] for h in hits) == p['effective_hp_loss']
            if m['break_timing'] == 'immediate_zero':
                assert hits[1]['before']['broken'] is True


def test_early_death_is_incomplete_not_zero_filled():
    r, rows = fixture()
    for row in rows:
        row['hp'] = '100'
    e = experiment(r, rows, [1, 1, 2])
    models = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=e['scenario'])['pairs'][0]['models']
    assert all(not m['complete'] and m['complete_probability'] == '0' and m['outcomes'] is None for m in models)
    w = StatisticalWorkbench(encoded(r, rows, [1, 1, 2]))
    assert w.plan['total_requested_runs'] == 0


def test_six_actions_keep_all_64_paths():
    r, rows = fixture()
    e = experiment(r, rows+deepcopy(rows), [1, 1, 1, 2, 2, 2])
    models = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=e['scenario'])['pairs'][0]['models']
    assert all(m['complete'] and m['path_count'] == 64 for m in models)


def test_workbench_plan_and_template():
    r, rows = fixture()
    raw = encoded(r, rows, [1, 1, 2])
    w = StatisticalWorkbench(raw)
    assert w.plan['total_requested_runs'] > 0
    w.verify_record(json.dumps(w.plan).encode())
    exp = w.plan['experiments'][0]
    assert exp['protocol']['turns'] == 2
    lines = w.template(exp['label']).decode('utf-8-sig').splitlines()
    assert len(lines) == exp['fixed_runs']+1
    assert all(line.split(',')[3] == '2' for line in lines[1:])
    assert '987654321' not in raw.decode()


@pytest.mark.parametrize('turns', [[1, 3, 3], [1, 2, 1], [2, 2, 2], [1, 1], [1, True, 2], [1, 2, 7], (1, 1, 2)])
def test_invalid_turns(turns):
    r, rows = fixture()
    with pytest.raises(ValueError):
        encoded(r, rows, turns)


@pytest.mark.parametrize('field,value', [('hp', '10001'), ('stability', '3'), ('broken', True),
    ('stage', 'another'), ('game_build', 'other'), ('damage_scope', 'effective_hp_loss')])
def test_shared_state_and_protocol_mismatch(field, value):
    r, rows = fixture()
    rows[1][field] = value
    with pytest.raises(ValueError, match='초기 적 상태'):
        encoded(r, rows, [1, 1, 2])


def test_repeated_doll_requires_different_turn():
    r = report()
    rows = [filled(r), filled(r, 10510501)]
    with pytest.raises(ValueError, match='주 행동 중복'):
        encoded(r, rows, [1, 1])
    assert experiment(r, rows, [1, 2])['protocol']['turns'] == 2


@pytest.mark.parametrize('kwargs', [dict(confirm_fixed_sequence=False), dict(confirm_fixed_sequence=1),
    dict(assume_independent_runs=False), dict(max_runs=201)])
def test_explicit_confirmations(kwargs):
    r, rows = fixture()
    with pytest.raises(ValueError):
        encoded(r, rows, [1, 1, 2], **kwargs)


def test_invalid_account_skill_and_per_action_confirmation():
    r, rows = fixture()
    rows[1]['skill_id'] = 10510501
    with pytest.raises(ValueError):
        encoded(r, rows, [1, 1, 2])
    r, rows = fixture()
    rows[1]['operands_confirmed'] = False
    with pytest.raises(ValueError, match='operands_confirmed'):
        encoded(r, rows, [1, 1, 2])


def test_operand_rows_are_independent():
    r, rows = fixture()
    rows[0]['terms'] = 'hit_damage:100'
    e = build_sequence_condition(r, rows, [1, 1, 2], 1, confirm_fixed_sequence=True)
    cond = e['scenario']['config']['conditions']
    cond[0]['operands']['terms'][0]['raw_permille'] = 20
    assert cond[1]['operands']['terms'][0]['raw_permille'] == 100
    assert rows[0]['terms'] == 'hit_damage:100'


@pytest.mark.parametrize('count', [0, 1, 7])
def test_action_limits(count):
    r, rows = fixture()
    with pytest.raises(ValueError):
        encoded(r, [rows[0]]*count, list(range(1, count+1)))
