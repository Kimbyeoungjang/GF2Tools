"""Explicit leap-area support and isolated rank-2 strong-acid grant ledger."""
from copy import deepcopy
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from test_combat_acid_action_matrix_leap_resource import leap_policy, klukai, policy, execute, rows, ULT, P, B, SLOTS
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_vitals import state


def area(used=2, rank=0, extra=((231,2),(232,3)), **kw):
    p=leap_policy(used=used,rank=rank,**kw)
    s=p['peritya_support']
    del s['assume_leap_primary_only']
    s['assume_leap_declared_area']=True
    for r in s['rules']:
        r['leap_area_hits']=[dict(case_id=cid,target_id=tid) for cid,tid in extra]
    return p


def acid(p, initial=((1,2),(2,14)), counter=2, key=False, rank=2):
    klukai(p,rank=rank,counter=counter,key=key)
    c=p['klukai_resource']; del c['assume_no_extra_acid_damage']
    c['strong_acid']=dict(initial_stacks=[dict(target_id=tid,stacks=n) for tid,n in initial],
        assume_same_turn_no_enemy_actions=True,assume_hit_grants_before_thresholds=True,
        assume_no_other_stack_changes=True,assume_new_own_grant_one=True)
    return p


def states():
    return {i:state(1000,0) for i in range(1,4)}


@pytest.mark.parametrize('rank,gain',[(0,1),(5,3),(6,3)])
def test_multi_hit_one_occurrence(rank,gain):
    p=klukai(area(rank=rank),counter=0,key=True)
    r=rows(1,2,3,221,231,232); st=states(); before=deepcopy((p,r,st))
    report=execute(p,r,st); m=model(report); a=m['paths'][0]['actions'][0]
    assert m['complete'] and [h['case_id'] for h in a['hits']]==[1,221,231,232]
    assert [h['nominal_stability_argument'] for h in a['hits'][1:]]==[2,2,2]
    assert a['peritya_support']['hit_case_ids']==[221,231,232]
    assert a['peritya_support']['used_after']==3 and a['peritya_support']['nominal_gain']==gain
    assert [e['cause'] for e in a['klukai_resource']['events']]==['own_active_damage','ally_acid_support_damage','ally_support_key']
    assert a['klukai_resource']['counter_after']==0
    assert m['conditional_expectations']['effective_hp_loss']=='480'
    assert report['skill_policy']['peritya_support']['leap_declared_area_assumed'] and (p,r,st)==before


def test_secondary_critical_paths_independent():
    p=area(); r=[*rows(1,2,3,221),condition(231,attack=100,critical=None,rate=25),condition(232,attack=100,critical=None,rate=40)]
    m=model(execute(p,r,states()))
    expected={(a,b):Fraction(25 if a else 75,100)*Fraction(40 if b else 60,100) for a,b in product((False,True),repeat=2)}
    assert m['complete'] and {tuple(h['assumed_critical'] for h in p['actions'][0]['hits'][2:]):Fraction(p['probability']) for p in m['paths']}==expected
    assert Fraction(m['conditional_expectations']['effective_hp_loss'])==Fraction(1985,4)


def test_secondary_zero_primary_positive_counter():
    p=klukai(area(),key=True)
    m=model(execute(p,[*rows(1,2,3,231,232),condition(221,attack=1,defense=1000)],states()))
    a=m['paths'][0]['actions'][0]
    assert m['complete'] and a['hits'][1]['predicted_damage']==0
    assert [e['cause'] for e in a['klukai_resource']['events']]==['own_active_damage','ally_acid_support_damage','ally_support_key']


@pytest.mark.parametrize('used,hit',[(0,201),(1,201)])
def test_normal_support_ignores_area_operands(used,hit):
    m=model(execute(area(used=used),rows(1,2,3,hit),states()))
    assert m['complete'] and m['paths'][0]['actions'][0]['peritya_support']['hit_case_ids']==[hit]


def test_missing_area_input_blocks_complete_comparison():
    m=model(execute(area(),rows(1,2,3,221,231),states()))
    assert not m['complete'] and m['paths'][0]['blocking']['reason']=='incomplete_skill_policy_comparison'


def test_initial_dead_secondary_skips_operands():
    st=states(); st[3]['hp']=0
    m=model(execute(area(),rows(1,2,3,221,231),st))
    assert m['complete'] and m['paths'][0]['actions'][0]['peritya_support']['hit_case_ids']==[221,231]


def test_primary_support_kill_does_not_cancel_area():
    st=states(); st[1]=state(125,0)
    m=model(execute(area(),rows(1,2,3,221,231,232),st,slots=((1,ULT,1),(1,B,2),(1,P,3))))
    assert m['complete'] and [h['case_id'] for h in m['paths'][0]['actions'][0]['hits']]==[1,221,231,232]
    assert m['paths'][0]['projected_deaths'][0]['case_id']==221


def test_direct_kill_suppresses_whole_support():
    st=states(); st[1]=state(100,0)
    m=model(execute(area(),rows(1,2,3),st,slots=((1,ULT,1),(1,B,2),(1,P,3))))
    assert m['complete'] and m['paths'][0]['actions'][0]['peritya_support']['hit_case_ids']==[]


def test_area_death_can_seed_chain():
    from test_combat_acid_action_matrix_branch import chain
    cfg=chain(damages=((2,3,120),)); cfg['active_toxic_ids']=[2]
    cfg['distances']=[dict(a=1,b=2,distance=5),dict(a=1,b=3,distance=5),dict(a=2,b=3,distance=1)]
    st=states(); st[2]=state(50,0); st[3]=state(150,0)
    m=model(execute(area(),rows(1,2,3,221,231,232),st,assume_no_death_effects=False,death_chain=cfg))
    assert m['complete'] and [(d.get('case_id'),d['target_id']) for d in m['paths'][0]['projected_deaths']]==[(231,2),(None,3)]


def test_threshold_adds_one_to_all_existing_living_targets():
    p=acid(policy(reorder=False))
    m=model(execute(p,rows(1,2,3,201),states()))
    a=m['paths'][0]['actions'][0]
    assert m['complete'] and a['strong_acid']['stacks_after']=={1:5,2:15}
    assert [(x['target_id'],x['cause'],x['nominal_gain']) for x in a['strong_acid']['events']]==[(1,'own_active_damage',2),(1,'resource_threshold',1),(2,'resource_threshold',1)]
    assert m['paths'][0]['projected_strong_acid_stacks']=={1:9,2:15}
    assert m['conditional_expectations']['effective_hp_loss']=='380'


def test_new_target_one_then_threshold_and_ally_cannot_create():
    p=acid(policy(reorder=False),initial=())
    m=model(execute(p,rows(1,2,3,201),states(),slots=((1,ULT,1),(1,B,2),(1,P,3))))
    assert m['complete'] and m['paths'][0]['projected_strong_acid_stacks']=={1:2}


def test_leap_area_stack_grant_and_threshold_cap():
    p=acid(area(),initial=((1,2),(2,13),(3,15)),key=True)
    m=model(execute(p,rows(1,2,3,221,231,232),states()))
    a=m['paths'][0]['actions'][0]; assert m['complete']
    assert a['strong_acid']['stacks_after']=={1:7,2:15,3:15}
    assert a['klukai_resource']['counter_after']==2
    assert len([e for e in a['strong_acid']['events'] if e['cause']=='resource_threshold'])==3


def test_deaths_remove_stacks_and_no_threshold_grant_to_dead():
    p=acid(area(),initial=((1,2),(2,2),(3,2)))
    st=states(); st[2]=state(50,0)
    m=model(execute(p,rows(1,2,3,221,231,232),st))
    a=m['paths'][0]['actions'][0]
    assert m['complete'] and 2 not in a['strong_acid']['stacks_after']
    assert all(e['target_id']!=2 for e in a['strong_acid']['events'])


def test_critical_death_produces_different_stack_states():
    p=acid(area(),initial=((1,2),(2,2),(3,2)))
    st=states(); st[2]=state(60,0)
    m=model(execute(p,[*rows(1,2,3,221,232),condition(231,attack=100,critical=None,rate=25)],st))
    assert m['complete'] and [x['probability'] for x in m['paths']]==['3/4','1/4']
    assert 2 in m['paths'][0]['projected_strong_acid_stacks'] and 2 not in m['paths'][1]['projected_strong_acid_stacks']


@pytest.mark.parametrize('mutate',[
    lambda p:p['peritya_support'].update(assume_leap_declared_area=False),
    lambda p:p['peritya_support'].update(assume_leap_primary_only=True),
    lambda p:p['peritya_support']['rules'][0]['leap_area_hits'][0].update(case_id=221),
    lambda p:p['peritya_support']['rules'][0]['leap_area_hits'][0].update(target_id=1),
    lambda p:p['peritya_support']['rules'][0]['leap_area_hits'][0].update(target_id=3),
    lambda p:p['peritya_support']['rules'][0]['leap_area_hits'][0].update(target_id=99),
    lambda p:p['peritya_support']['rules'][0]['leap_area_hits'][0].update(case_id=3),
    lambda p:p['klukai_resource']['strong_acid'].update(assume_new_own_grant_one=False),
    lambda p:p['klukai_resource']['strong_acid'].update(assume_no_other_stack_changes=False),
    lambda p:p['klukai_resource']['strong_acid'].update(assume_hit_grants_before_thresholds=False),
    lambda p:p['klukai_resource']['strong_acid']['initial_stacks'][0].update(stacks=16),
    lambda p:p['klukai_resource']['strong_acid']['initial_stacks'][0].update(target_id=99),
    lambda p:p['klukai_resource'].update(rank=1),
    lambda p:p['klukai_resource'].update(assume_no_extra_acid_damage=True),
])
def test_invalid_config(mutate):
    p=acid(area()); mutate(p)
    with pytest.raises(ValueError): execute(p,rows(1,2,3,221,231,232),states())


def test_acid_same_turn_only():
    p=acid(policy(reorder=False)); p['units'][0]['skills'][0]['cost']=0
    with pytest.raises(ValueError,match='동일 턴'): execute(p,rows(1,2,3,4,201),states(),slots=(*SLOTS,(2,ULT,1)))


def test_random_stack_oracle():
    rng=Random(375)
    for _ in range(30):
        start={i:rng.randrange(1,16) for i in range(1,4)}; counter=rng.randrange(3); key=bool(rng.randrange(2))
        p=acid(area(),initial=tuple(start.items()),counter=counter,key=key)
        m=model(execute(p,rows(1,2,3,221,231,232),states()))
        assert m['complete']
        for a in m['paths'][0]['actions']:
            for h in a['hits']:
                tid=h['target_id']; start[tid]=min(15,start[tid]+2)
            gains=1+(1+int(key) if a['peritya_support']['fired'] else 0)
            thresholds,counter=divmod(counter+gains,3)
            start={tid:min(15,n+thresholds) for tid,n in start.items()}
            assert a['strong_acid']['stacks_after']==start
        assert m['paths'][0]['projected_strong_acid_stacks']==start
