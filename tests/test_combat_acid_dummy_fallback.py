"""First-living fixed-skill target research, no optimization of target order."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_editor import build_sequence_condition
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from test_combat_acid_dummy_multi import multi
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_lifecycle import OPTS


def configured(*, count=2, hp=1, support=False):
    args = multi(count=count, hp=hp, support=support)
    r, rows, turns, effects = args
    p = effects['acid']['multi_target']
    p['action_target_ids'] = [1, 1, count]
    op = build_sequence_condition(r,rows,turns,1,confirm_fixed_sequence=True)['scenario']['config']['conditions'][2]['operands']
    p['fallback'] = dict(assume_first_alive_legal=True,choices=[dict(base_case_id=2,target_id=count,operands=[deepcopy(op),deepcopy(op)])])
    return args


def test_dead_target_fallback_and_immutable():
    args = configured()
    before = deepcopy(args)
    m = model(scenario(*args))
    assert m['complete'] and sum(Fraction(p['probability']) for p in m['paths'])==1
    for p in m['paths']:
        h = p['actions'][1]['hits'][0]
        assert h['target_id']==2 and h['hit_source']=='hypothetical_skill_choice'
        assert p['actions'][1]['skill_selection']['declared_target_ids']==[1,2]
        receipt_ledger(p)
    assert args==before


def test_living_original_never_replaced():
    m = model(scenario(*configured(hp=100000)))
    assert m['complete']
    assert all(p['actions'][1]['hits'][0]['target_id']==1 for p in m['paths'])


def test_declared_priority_skips_dead():
    args = configured(count=3)
    fallback = args[-1]['acid']['multi_target']['fallback']
    fallback['choices'].insert(0,dict(deepcopy(fallback['choices'][0]),target_id=2))
    m = model(scenario(*args))
    assert m['complete']
    assert all(p['actions'][1]['hits'][0]['target_id']==3 for p in m['paths'])


def test_scope_and_plan_receipts():
    args = configured()
    w = StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_skill_choice'}))
    assert w.plan['total_requested_runs']==0
    for c in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in c['states'])==1
        assert all(s['target_selections'][1]['fallback_used'] for s in c['states'])


@pytest.mark.parametrize('mutation',['unconfirmed','original','duplicate','missing','bad_number','support','invalid_target','bad_case'])
def test_invalid(mutation):
    args = configured(support=mutation=='support')
    f = args[-1]['acid']['multi_target']['fallback']
    c = f['choices'][0]
    if mutation=='unconfirmed': f['assume_first_alive_legal']=False
    elif mutation=='original': c['target_id']=1
    elif mutation=='duplicate': f['choices'].append(deepcopy(c))
    elif mutation=='missing': c['operands'].pop()
    elif mutation=='bad_number': c['operands'][0]['final_attack']=''
    elif mutation=='invalid_target': c['target_id']=3
    elif mutation=='bad_case': c['base_case_id']=0
    with pytest.raises(ValueError): scenario(*args)


def test_critical_death_changes_target_probability():
    args = configured(hp=100000)
    baseline = model(scenario(*args))
    damages = sorted({p['actions'][0]['hits'][0]['predicted_damage'] for p in baseline['paths']})
    assert len(damages)==2
    args = configured(hp=damages[1])
    m = model(scenario(*args))
    assert m['complete']
    masses = {}
    for p in m['paths']:
        h = p['actions'][1]['hits'][0]
        masses[h['target_id']] = masses.get(h['target_id'], Fraction(0)) + Fraction(p['probability'])
        receipt_ledger(p)
    assert masses=={1:Fraction(3,4),2:Fraction(1,4)}


def test_first_living_priority_not_damage_optimization():
    args = configured(count=3)
    p = args[-1]['acid']['multi_target']
    p['secondary'][0]['hp']=100000
    fallback = p['fallback']
    low = dict(deepcopy(fallback['choices'][0]),target_id=2)
    for op in low['operands']:
        op['final_attack']='1'
        op['target_defense']='0'
    fallback['choices'].insert(0,low)
    m = model(scenario(*args))
    assert m['complete']
    assert not m['skill_policy']['finite_horizon_optimality_confirmed']
    assert all(p['actions'][1]['hits'][0]['target_id']==2 for p in m['paths'])


def test_dynamic_defense_uses_alternate_operand():
    from test_combat_acid_dummy_lifecycle_defense import setup_rank, run
    args = setup_rank(configured())
    for op in args[-1]['acid']['multi_target']['fallback']['choices'][0]['operands']:
        op['target_defense']='300'
    m = run(args,'per_stack_percent')
    assert m['complete']
    for p in m['paths']:
        h = p['actions'][1]['hits'][0]
        assert h['target_id']==2
        assert h['target_modifier_hypothesis']['base_defense']=='300'
        receipt_ledger(p)


def test_no_legal_fallback_blocks_without_choosing_unlisted_enemy():
    args = configured(count=3)
    p = args[-1]['acid']['multi_target']
    p['fallback']['choices'][0]['target_id']=2
    m = model(scenario(*args))
    assert not m['complete'] and m['complete_probability']=='0'


def test_formula_burst_compatible_with_retarget():
    args = configured()
    # Static formula operands for both targets, with independent critical outcomes.
    from gfl2tool.services.doll_combat.acid_dummy_multi_editor import burst_formula_template
    p = args[-1]['acid']['multi_target']
    formula = burst_formula_template(2)
    formula.update(assume_community_formula=True,assume_static_effective_operands=True,
                   assume_per_hit_ceiling=True,assume_independent_death_hits=True)
    for row in formula['rows']:
        for state in ('unbroken','broken'):
            row[state].update(final_attack=100,target_defense=100,damage_bonus_percent=0,
                              weakness_count=0,cover_multiplier=1,critical=None,crit_damage_percent=150,crit_rate_percent=25)
    p.update(formula=formula,damage=[])
    m = model(scenario(*args))
    assert m['complete'] and sum(Fraction(p['probability']) for p in m['paths'])==1
    for path in m['paths']:
        assert path['actions'][1]['hits'][0]['target_id']==2
        receipt_ledger(path)
