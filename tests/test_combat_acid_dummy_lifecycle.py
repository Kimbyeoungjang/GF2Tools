"""Account editor integration for explicitly bounded toxic/acid lifecycle."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_template, effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_matrix_tick_damage import path_tick_boundaries
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from test_combat_acid_dummy_effects import setup, scenario, model

OPTS = dict(confirm_fixed_sequence=True, assume_independent_runs=True)


def configured(*, support=False, order='grant_first', duration_order='after_action_end', hp=None):
    r, rows, _, old = setup(support=support)
    if hp is not None:
        for row in rows:
            row['hp'] = str(hp)
    turns = [1,1,2]
    e = effect_template(r, rows, turns, support=support, acid=True, lifecycle=True)
    e.update(confirmed_effect_scope=True, confirmed_resources=True, confirmed_effective_operands=True,
             units=old['units'], support=old['support'])
    e['acid'].update(initial_stacks=2, initial_counter=0)
    p = e['acid']['lifecycle']
    p.update(confirmed_boundary_schedule=True, confirmed_tick_hypothesis=True,
             initial_acid_duration=2, initial_toxic_duration=2)
    p['boundaries'][0].update(attack=1000, factor_permille=1000, tick_order=order, duration_order=duration_order)
    return r, rows, turns, e


def test_complete_exact_and_immutable():
    args = configured()
    saved = deepcopy(args)
    m = model(scenario(*args))
    assert m['complete'] and sum(Fraction(p['probability']) for p in m['paths']) == 1
    for p in m['paths']:
        tick, step = path_tick_boundaries(p)
        assert tick['tick_stacks'] == tick['stacks_before'] + 1
        assert tick['conditional_tick_hits'][0]['assumed_damage'] == tick['tick_stacks'] * 120
        assert step['toxic_duration_after'] == 1
        assert p['projected_toxic_durations'] == {1:1}
        receipt_ledger(p)  # reconciles canonical total and effective loss
    assert args == saved


def test_order_and_factor():
    a = model(scenario(*configured(order='grant_first')))
    b = model(scenario(*configured(order='tick_first')))
    assert Fraction(a['conditional_expectations']['predicted_damage']) - Fraction(b['conditional_expectations']['predicted_damage']) == 120
    args = configured()
    args[-1]['acid']['lifecycle']['boundaries'][0]['factor_permille'] = 333
    for p in model(scenario(*args))['paths']:
        tick = path_tick_boundaries(p)[0]
        assert tick['conditional_tick_hits'][0]['assumed_damage'] == tick['tick_stacks']*120*333//1000


def test_support_and_scope():
    args = configured(support=True)
    m = model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        receipt_ledger(p)
    raw = effect_editor_bytes(*args, **OPTS, damage_filter={'source':'strong_acid_tick','turn':2})
    w = StatisticalWorkbench(raw)
    assert w.plan['total_requested_runs'] == 0
    assert w.plan['scoped_damage_previews'][0]['receipt_scope_requires_game_counter_check']


@pytest.mark.parametrize('mutation', ['unconfirmed','factor','tick_order','duration_order','turn','missing','duration','toxic','defense'])
def test_invalid(mutation):
    args = configured()
    acid = args[-1]['acid']; p = acid['lifecycle']; b = p['boundaries'][0]
    if mutation=='unconfirmed': p['confirmed_boundary_schedule']=False
    elif mutation=='factor': b['factor_permille']=10001
    elif mutation=='tick_order': b['tick_order']='auto'
    elif mutation=='duration_order': b['duration_order']=None
    elif mutation=='turn': b['before_turn']=1
    elif mutation=='missing': p['boundaries']=[]
    elif mutation=='duration': p['initial_acid_duration']=0
    elif mutation=='toxic': p['initial_toxic_duration']=3
    elif mutation=='defense': acid['defense_research']={}
    with pytest.raises(ValueError): scenario(*args)


def test_terminal_tick_and_absence_probability():
    args = configured(hp=2500)
    m = model(scenario(*args))
    assert m['complete']
    masses = {}
    for p in m['paths']:
        receipt_ledger(p)
        assert len(p['actions']) == 2
        assert p['projected_targets'][1]['hp'] == 0
        assert not p['projected_toxic_durations'] and not p['projected_strong_acid_stacks']
        d = p['strong_acid_conditional_tick_totals']['assumed_damage']
        masses[d] = masses.get(d, Fraction(0)) + Fraction(p['probability'])
    assert masses == {600:Fraction(9,16), 0:Fraction(7,16)}
    w = StatisticalWorkbench(effect_editor_bytes(*args, **OPTS, damage_filter={'source':'strong_acid_tick'}))
    assert w.plan['nominal_effect_previews']
    for candidate in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in candidate['states']) == 1
        assert all('conditional_tick_totals' in s and 'toxic_durations' in s for s in candidate['states'])


def test_duration_before_expiration():
    args = configured(duration_order='before_action_end')
    p = args[-1]['acid']['lifecycle']
    p['initial_toxic_duration'] = 1
    m = model(scenario(*args))
    for path in m['paths']:
        step,tick = path_tick_boundaries(path)
        assert step['toxic_duration_after']==0 and not tick['toxic_action_grant']
        assert tick['tick_stacks']==tick['stacks_before']
