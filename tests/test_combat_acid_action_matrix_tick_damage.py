"""Conditional strong-acid tick HP, death chains, terminal and branch accounting."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_lifecycle import advance_combined_lifecycle
from test_combat_acid_action_matrix_toxic import combined, run, tick, chain
from test_combat_acid_action_matrix_leap_resource import B, ULT
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_followup import _cfg


def enable(p, factors=None):
    cfg=p['klukai_resource']['strong_acid']
    cfg['tick_damage']=dict(assume_nominal_times_explicit_factor_floor=True,assume_no_tick_stability_damage=True,
        assume_simultaneous_tick_hits_then_death_chain=True,assume_no_other_tick_effects=True)
    for e in cfg['boundaries']:
        if e['event']=='target_action_end':
            e['tick_damage_factors']=[dict(target_id=i,factor_permille=(factors or {}).get(i,1000)) for i in e['tick_target_ids']]
    return p


def boundaries(path):
    return [e for a in path['actions'] for e in a['strong_acid']['preceding_boundaries']]+path.get('terminal_strong_acid_boundaries',[])


def test_scaled_tick_exact_floor_and_legacy_unchanged():
    p=combined(acid=((1,2,2),),initial=(),boundaries=[dict(tick(2,1,1,targets=(1,2)),attack=101)])
    st=states(); st[1]=state(1000,2); rr=[condition(1,attack=100),condition(2,attack=100)]
    old=model(run(p,st,rr)); enable(p,{1:333,2:1500}); before=deepcopy((p,st,rr))
    r=run(p,st,rr); m=model(r); path=m['paths'][0]; e=boundaries(path)[0]
    assert (p,st,rr)==before and m['complete'] and not r['damage_scoring']
    assert e['nominal_tick_basis']=='606/25'
    assert [h['assumed_damage'] for h in e['conditional_tick_hits']]==[8,36]
    assert e['conditional_tick_hits'][0]['exact_damage_before_floor']=='100899/12500'
    assert path['projected_targets'][1]['stability']==2
    assert path['effective_hp_loss']==old['paths'][0]['effective_hp_loss']+44
    assert m['strong_acid_conditional_tick_expectations']==dict(assumed_damage='44',effective_hp_loss='44',overkill='0')
    assert r['skill_policy']['klukai_resource']['tick_damage_in_objective']


@pytest.mark.parametrize('order,grant,spread',[('tick_first',False,[]),('grant_first',True,[2])])
def test_tick_death_triggers_chain_and_prevents_postmortem_grant(order,grant,spread):
    p=enable(combined(acid=((1,2,2),),initial=((1,2),),boundaries=[tick(2,1,1,order,targets=(1,))]))
    st=states(); st[1]=state(100,1); st[2]=state(50,0)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=chain(active=(1,),damages=((1,2,60),(2,3,70)))))
    path=m['paths'][0]; e=boundaries(path)[0]
    assert m['complete'] and e['toxic_action_grant']==grant and e['toxic_spread_target_ids']==spread
    assert [b['origin'] for b in path['death_chains'][0]['bursts']]==[1,2]
    assert [d['target_id'] for d in path['projected_deaths']]==[1,2]
    assert path['projected_toxic_durations']=={3:2} and 1 not in path['projected_strong_acid_stacks']
    assert path['effective_hp_loss']==450 and path['projected_targets'][1]['stability']==1
    assert m['skill_policy']['expected_kills']=='2'


def test_all_dead_stops_before_cast_and_counts_terminal_receipt():
    p=enable(combined(acid=((1,3,2),),initial=(),boundaries=[tick(2,1,1,targets=(1,2,3))]))
    st={i:state(200,0) for i in range(1,4)}
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3))))
    path=m['paths'][0]
    assert m['complete'] and path['terminal_reason']=='all_declared_targets_dead'
    assert len(path['actions'])==path['completed_actions']==1 and path['requested_actions']==2
    assert len(path['terminal_strong_acid_boundaries'])==1
    assert m['skill_policy']['expected_kills']=='3' and path['effective_hp_loss']==600
    assert m['strong_acid_conditional_tick_expectations']==dict(assumed_damage='1080',effective_hp_loss='470',overkill='610')
    assert m['strong_acid_nominal_tick_basis_expectation']=='360'


def test_simultaneous_area_kills_are_not_hit_again_by_burst():
    p=enable(combined(acid=((1,2,2),),initial=((1,2),(2,2)),boundaries=[tick(2,1,1,'tick_first',targets=(2,1))]))
    st=states(); st[1]=state(100,0); st[2]=state(100,0)
    m=model(run(p,st,ch=chain(active=(1,2),damages=((2,3,20),))))
    path=m['paths'][0]; report=path['death_chains'][0]
    assert m['complete'] and report['projected_death_seeds']==[1,2]
    assert [b['targets'] for b in report['bursts']]==[[],[3]]
    assert len(path['projected_deaths'])==2


def test_missing_burst_stops_boundary_atomically():
    p=enable(combined(acid=((1,2,2),),initial=((1,2),),boundaries=[tick(2,1,1,'tick_first',targets=(1,)),tick(2,2,2,targets=(2,))]))
    st=states(); st[1]=state(100,0)
    c=p['klukai_resource']['strong_acid']; cfg=dict(c,cap=15,nominal_duration=2)
    acid,toxic,es=advance_combined_lifecycle(cfg,{1:(2,2)},((1,2),),st,1,2,_cfg(active=(1,),damages=()),2)
    assert len(es)==1 and not es[0]['conditional_tick_complete']
    assert es[0]['conditional_tick_chain']['missing_damage']==[dict(origin=1,target_id=2)]
    assert st[1]['hp']==0 and st[2]['hp']==1000 and es[0]['toxic_action_grant'] is False
    st=states(); st[1]=state(100,0)
    m=model(run(p,st,ch=chain(active=(1,),damages=())))
    assert not m['complete'] and m['strong_acid_conditional_tick_expectations']['assumed_damage'] is None


def test_branch_weighted_tick_damage_and_no_double_count_reordered():
    p=enable(combined(acid=((1,1,2),),initial=(),boundaries=[tick(2,1,1,targets=(2,))],reorder=True))
    st=states(); st[1]=state(150,0)
    rr=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=100),condition(3,attack=100)]
    m=model(run(p,st,rr,slots=((1,B,1),(2,ULT,3),(2,B,3))))
    assert m['complete'] and [r['probability'] for r in m['paths']]==['3/4','1/4']
    assert [r['strong_acid_conditional_tick_totals']['assumed_damage'] for r in m['paths']]==[360,0]
    assert m['strong_acid_conditional_tick_expectations']['assumed_damage']=='270'
    assert all(len(boundaries(r))==1 for r in m['paths'])
    for r in m['paths']:
        assert r['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in r['projected_targets'].items())


@pytest.mark.parametrize('mutate',[lambda c:c['tick_damage'].update(assume_no_tick_stability_damage=False),
    lambda c:c['boundaries'][0].pop('tick_target_ids'),lambda c:c['boundaries'][0]['tick_damage_factors'].clear(),
    lambda c:c['boundaries'][0]['tick_damage_factors'][0].update(factor_permille=True),
    lambda c:c['boundaries'][0]['tick_damage_factors'][0].update(factor_permille=10001),
    lambda c:c['boundaries'][0]['tick_damage_factors'][0].update(target_id=3),
    lambda c:c['boundaries'][0]['tick_damage_factors'][0].update(target_id=2)])
def test_invalid_damage_factors_fail_closed(mutate):
    p=enable(combined(boundaries=[tick(2,1,1,targets=(1,2))])); mutate(p['klukai_resource']['strong_acid'])
    with pytest.raises(ValueError): run(p)


def test_random_fractional_tick_oracle():
    rng=Random(379)
    for _ in range(100):
        n,attack=rng.randint(1,15),rng.randint(1,10000)
        st={i:state(rng.randint(1,3000),rng.randint(0,5)) for i in range(1,4)}
        before=deepcopy(st); factors={i:rng.randint(0,10000) for i in st}
        p=enable(combined(initial=(),boundaries=[dict(tick(2,1,1,targets=(3,2,1)),attack=attack)]),factors)
        cfg=dict(p['klukai_resource']['strong_acid'],cap=15,nominal_duration=2)
        a,t,es=advance_combined_lifecycle(cfg,{1:(n,2)},(),st,1,2,_cfg(active=(),damages=()),2)
        assert not t and len(es)==1 and es[0]['conditional_tick_complete']
        for i in st:
            expected=int(Fraction(attack*n*120*factors[i],1000000))
            assert st[i]['hp']==max(0,before[i]['hp']-expected)
            assert st[i]['stability']==before[i]['stability']
        assert (1 in a)==bool(st[1]['hp'])
