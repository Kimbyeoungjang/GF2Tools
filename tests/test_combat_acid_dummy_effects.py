"""Account-derived bounded support and nominal strong-acid sequence extension."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_dummy_effect_editor import (
    effect_template, build_effect_sequence, effect_editor_bytes,
)
from gfl2tool.services.doll_combat.acid_dummy_editor import build_sequence_condition
from gfl2tool.services.doll_combat.acid_dummy_workbench import parse_statistical_input, StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_dummy_sequence import fixture


def setup(*, support=True, acid=True, leap=False):
    r, rows = fixture()
    for m in r['members']:
        if m['doll_id'] != 1051:
            m['loadout'] = dict(other_key_ids=[921021] if leap and m['doll_id'] == 1021 else [])
    rows[0]['skill_id'] = 10510501
    rows[1]['skill_id'] = 10520401
    turns = [1, 1, 1]
    effects = effect_template(r, rows, turns, support=support, acid=acid)
    effects.update(confirmed_effect_scope=True, confirmed_resources=True, confirmed_effective_operands=True)
    for u in effects['units']:
        u.update(point_cap=6, initial_points=6, turn_gain=0, turn_cooldown_tick=1)
        for sk in u['skills']:
            sk.update(initial_cooldown=0, cost=0, gain=0, cooldown=0)
    op = build_sequence_condition(r, rows, turns, 1, confirm_fixed_sequence=True)['scenario']['config']['conditions'][0]['operands']
    if support:
        effects['support']['initial_used'] = 2 if leap else 0
        for rule in effects['support']['rules']:
            rule.update(enabled=True, moved_before=False, normal=[deepcopy(op), deepcopy(op)])
            if leap:
                rule['leap'] = [deepcopy(op), deepcopy(op)]
    if acid:
        effects['acid'].update(initial_counter=0, initial_stacks=2)
    return r, rows, turns, effects


def scenario(r, rows, turns, effects):
    raw = effect_editor_bytes(r, rows, turns, effects, confirm_fixed_sequence=True, assume_independent_runs=True)
    return parse_statistical_input(raw)['experiments'][0]['scenario']


def model(s):
    s = dict(s, checkpoint=tuple(s['checkpoint']))
    out = compile_dynamic_preview(**s)
    return next(m for m in out['pairs'][0]['models'] if m['model'] == 'additive_ceil' and m['break_timing'] == 'immediate_zero')


def test_combined_support_and_acid():
    args = setup()
    before = deepcopy(args)
    m = model(scenario(*args))
    assert m['complete'] and len(m['paths']) == 32
    assert sum(Fraction(p['probability']) for p in m['paths']) == 1
    for p in m['paths']:
        assert [a['doll_id'] for a in p['actions']] == [1051, 1052, 1021]
        assert [len(a['hits']) for a in p['actions']] == [2, 2, 1]
        assert p['projected_support_used'] == 2
        assert p['projected_strong_acid_stacks'][1] > 2
    assert args == before


def test_leap_profile_and_ledger():
    m = model(scenario(*setup(leap=True)))
    assert m['complete']
    for p in m['paths']:
        assert p['actions'][0]['hits'][1]['skill_id'] == 102109081
        assert p['actions'][1]['hits'][1]['skill_id'] == 102108011
        assert p['projected_support_used'] == 4


def test_acid_only_no_support():
    m = model(scenario(*setup(support=False)))
    assert m['complete'] and len(m['paths']) == 8
    assert all(p['projected_strong_acid_stacks'][1] > 2 and all(len(a['hits']) == 1 for a in p['actions']) for p in m['paths'])


def test_support_only_workbench():
    args = setup(acid=False)
    w = StatisticalWorkbench(effect_editor_bytes(*args, confirm_fixed_sequence=True, assume_independent_runs=True))
    assert len(w.plan['experiments']) == 1


@pytest.mark.parametrize('field', ['confirmed_effect_scope', 'confirmed_resources', 'confirmed_effective_operands'])
def test_confirmation(field):
    r, rows, turns, effects = setup()
    effects[field] = False
    with pytest.raises(ValueError):
        scenario(r, rows, turns, effects)


@pytest.mark.parametrize('mutation', ['stale', 'rank', 'leap', 'cost', 'missing', 'source', 'disabled', 'stacks', 'counter', 'unknown', 'missing_profiles', 'bad_rate'])
def test_invalid(mutation):
    r, rows, turns, e = setup()
    rule = e['support']['rules'][0]
    if mutation == 'stale':
        rows[0]['final_attack'] = '2000'
    elif mutation == 'rank':
        e['support']['rank'] = 5
    elif mutation == 'leap':
        e['support']['leap'] = True
    elif mutation == 'cost':
        e['units'][0]['skills'][0]['cost'] = None
    elif mutation == 'missing':
        e['units'].pop()
    elif mutation == 'source':
        rule['source_case_id'] = 3
    elif mutation == 'disabled':
        for item in e['support']['rules']:
            item['enabled'] = False
    elif mutation == 'stacks':
        e['acid']['initial_stacks'] = 11
    elif mutation == 'counter':
        e['acid']['initial_counter'] = 3
    elif mutation == 'unknown':
        e['acid']['assume_automatic'] = True
    elif mutation == 'missing_profiles':
        rule['normal'].pop()
    elif mutation == 'bad_rate':
        rule['normal'][0]['crit_rate_percent'] = '101'
    with pytest.raises(ValueError):
        scenario(r, rows, turns, e)


def test_acid_multiturn_rejected():
    r, rows, _, _ = setup()
    with pytest.raises(ValueError, match='동일 턴'):
        effect_template(r, rows, [1, 1, 2], support=False, acid=True)


def test_initial_template_not_confirmed():
    r, rows, turns, _ = setup()
    e = effect_template(r, rows, turns, support=True, acid=True)
    with pytest.raises(ValueError):
        build_effect_sequence(r, rows, turns, e, confirm_fixed_sequence=True)


def test_nominal_effect_summary_in_plan():
    w = StatisticalWorkbench(effect_editor_bytes(*setup(), confirm_fixed_sequence=True, assume_independent_runs=True))
    previews = w.plan['nominal_effect_previews']
    assert len(previews) == 1 and len(previews[0]['candidates']) == 18
    for row in previews[0]['candidates']:
        assert row['states'] == [dict(strong_acid_stacks=[dict(target_id=1, stacks=5)],
                                     final_turn_support_used=2, probability='1')]


def test_support_skips_on_direct_death():
    r, rows, turns, e = setup()
    for row in rows:
        row['hp'] = '100'
    # Rebind explicit confirmations to the changed initial state.
    e['sequence_token'] = effect_template(r, rows, turns, support=True, acid=True)['sequence_token']
    m = model(scenario(r, rows, turns, e))
    assert m['complete']
    assert all(p['projected_support_used'] == 0 and p['projected_strong_acid_stacks'] == {} for p in m['paths'])


def test_unavailable_resource_blocks_complete_model():
    r, rows, turns, e = setup()
    unit = next(u for u in e['units'] if u['doll_id'] == 1051)
    unit['initial_points'] = 0
    unit['skills'][0]['cost'] = 1
    m = model(scenario(r, rows, turns, e))
    assert not m['complete'] and m['complete_probability'] == '0'
