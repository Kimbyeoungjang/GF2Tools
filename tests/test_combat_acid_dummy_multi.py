"""Bounded multi-target editor and actual death-chain replay."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_multi_editor import multi_template
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes, build_effect_sequence
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_matrix_tick_damage import path_tick_boundaries
from test_combat_acid_dummy_lifecycle import configured, OPTS
from test_combat_acid_dummy_effects import scenario, model


def multi(*, count=2, distance=1, spread='spread_before_damage', support=False, hp=1):
    args = configured(hp=hp, support=support)
    r, rows, turns, effects = args
    p = multi_template(turns,count)
    p.update(confirmed_fixed_targets=True, confirmed_static_death_chain=True,
             action_target_ids=[1, count, count],spread_order=spread)
    for row in p['secondary']:
        row.update(hp=1 if row['target_id']<count else 100000, stability=2, broken=False,initial_stacks=0)
        row['lifecycle'].update(confirmed_boundary_schedule=True,confirmed_tick_hypothesis=True,initial_acid_duration=0,initial_toxic_duration=0)
        for b in row['lifecycle']['boundaries']:
            b.update(attack=1000,factor_permille=1000,tick_order='grant_first',duration_order='after_action_end')
    for row in p['distances']:
        row['distance']=distance
    for row in p['damage']:
        row['damage']=100
    effects['acid']['multi_target']=p
    return args


def test_two_target_burst_and_scope():
    args=multi()
    before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete'] and sum(Fraction(p['probability']) for p in m['paths'])==1
    for p in m['paths']:
        ledger=receipt_ledger(p)
        assert ledger[1,1052,None,'toxic_death_burst']==[100,100,0]
        assert p['projected_targets'][1]['hp']==0
        assert p['projected_toxic_durations'][2]==1
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'toxic_death_burst','turn':1}))
    assert w.plan['total_requested_runs']==0
    assert args==before


def test_three_target_chain_and_overkill():
    m=model(scenario(*multi(count=3)))
    assert m['complete']
    for p in m['paths']:
        ledger=receipt_ledger(p)
        assert ledger[1,1052,None,'toxic_death_burst']==[300,201,99]
        assert p['projected_targets'][2]['hp']==0
        assert p['projected_toxic_durations'][3]==1


def test_outside_radius_no_burst_damage():
    m=model(scenario(*multi(distance=9)))
    assert m['complete']
    for p in m['paths']:
        assert all(k[-1]!='toxic_death_burst' for k in receipt_ledger(p))
        assert not p['projected_toxic_durations']


@pytest.mark.parametrize('mutation',['confirm','target','distance','damage','secondary','duration','order','empty','duplicate'])
def test_invalid(mutation):
    args=multi(); p=args[-1]['acid']['multi_target']
    if mutation=='confirm':p['confirmed_fixed_targets']=False
    elif mutation=='target':p['action_target_ids'][0]=3
    elif mutation=='distance':p['distances'][0]['distance']=0
    elif mutation=='damage':p['damage'][0]['damage']=None
    elif mutation=='secondary':p['secondary'][0]['hp']=0
    elif mutation=='duration':p['secondary'][0]['lifecycle']['initial_acid_duration']=1
    elif mutation=='order':p['spread_order']='auto'
    elif mutation=='empty':p['secondary']=[]
    elif mutation=='duplicate':p['damage'][1]=deepcopy(p['damage'][0])
    with pytest.raises(ValueError):scenario(*args)


def test_dead_fixed_target_not_implicitly_retargeted():
    args=multi();args[-1]['acid']['multi_target']['action_target_ids']=[1,1,2]
    m=model(scenario(*args))
    assert not m['complete']


def test_scope_missing_skill_key_fails_cleanly():
    args=multi()
    with pytest.raises(ValueError):
        effect_editor_bytes(*args,**OPTS,damage_filter={'source':'toxic_death_burst','skill_id':10520401})


def test_spread_after_damage_does_not_trigger_uninfected_death():
    m=model(scenario(*multi(count=3,spread='spread_after_damage')))
    assert m['complete']
    for p in m['paths']:
        assert receipt_ledger(p)[1,1052,None,'toxic_death_burst']==[200,101,99]


def test_tick_death_and_conditional_burst_distribution():
    args=multi(hp=2500); r, rows, turns, effects=args
    effects['acid']['multi_target']['action_target_ids']=[1,1,2]
    m=model(scenario(*args))
    assert m['complete']
    masses={}
    for p in m['paths']:
        ledger=receipt_ledger(p)
        tick=ledger.get((2,1052,None,'strong_acid_tick'),[0])[0]
        burst=ledger.get((2,1052,None,'toxic_death_burst'),[0])[0]
        masses[tick,burst]=masses.get((tick,burst),Fraction(0))+Fraction(p['probability'])
    # Additional target may tick after being infected, so track the boundary origin separately.
    assert sum(masses.values())==1
    assert {b for _,b in masses}=={0,100}
    assert sum(w for (_,b),w in masses.items() if b==100)==Fraction(9,16)
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'toxic_death_burst','turn':2}))
    for candidate in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in candidate['states'])==1
        assert all(len(s['final_targets'])==2 and s['conditional_death_burst_totals']['predicted_damage']==100 for s in candidate['states'])


def test_support_target_follows_declared_attack():
    args=multi(support=True,hp=100000)
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        receipt_ledger(p)
        for action,target in zip(p['actions'],[1,2,2]):
            assert all(h['target_id']==target for h in action['hits'])
        assert [len(a['hits']) for a in p['actions']]==[2,2,1]
        assert p['projected_support_used']==0


def test_all_targets_dead_ends_without_fake_actions():
    args=multi()
    args[-1]['acid']['multi_target']['secondary'][0]['hp']=1
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        assert len(p['actions'])==1 and all(s['hp']==0 for s in p['projected_targets'].values())
        assert receipt_ledger(p)[1,1052,None,'toxic_death_burst']==[100,1,99]


def test_no_burst_scope_is_not_observed_zero_evidence():
    args=multi(distance=9)
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'toxic_death_burst'},assume_receipt_counter_matches=True))
    assert w.plan['total_requested_runs']==0


def test_template_declares_all_directed_pairs():
    from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_template
    r,rows,turns,e=multi()
    template=effect_template(r,rows,turns,support=False,acid=True,lifecycle=True,target_count=3)['acid']['multi_target']
    assert len(template['distances'])==3 and len(template['damage'])==6
    assert not template['confirmed_fixed_targets'] and all(x is None for x in template['action_target_ids'])
    with pytest.raises(ValueError):effect_template(r,rows,turns,support=False,acid=True,target_count=2)
