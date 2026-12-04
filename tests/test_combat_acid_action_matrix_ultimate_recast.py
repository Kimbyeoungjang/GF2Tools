"""Same-turn, bounded ultimate recast using explicit second-cast operands."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_acid_action_matrix_ultimate_area import make, area_config
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_action_matrix_global_ultimate import global_setup
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def enable(p,sid,mode='normal_cost_ignore_cooldown',tid=1,secondary=((2,100),),source=1,cid=201):
    p.update(action_order='within_turn',assume_order_independent_operands=True,
        assume_extra_actions_required_normal_cost=True)
    p.setdefault('extra_actions',[]).append(dict(source_base_case_id=source,source_skill_id=sid,
        trigger='ultimate_recast',recipient_doll_id=1052,recast_resource_mode=mode,
        choices=[dict(case_id=cid,skill_id=sid,target_id=tid)]))
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=cid,dash_distance=4,
        secondary_targets=[dict(target_id=i,base_damage=d) for i,d in secondary]))
    return p


def execute(p,sid,st=None,rr=None,**kwargs):
    return run(p,st,rr if rr is not None else [condition(1,attack=100),condition(201,attack=100)],
        slots=((1,sid,1),),**kwargs)


@pytest.mark.parametrize('rank,narrow',[(3,False),(4,True),(5,False),(6,True)])
def test_once_and_resource(rank,narrow):
    p,sid=make(rank,narrow); enable(p,sid)
    u=p['units'][0]; u['initial_points']=2; u['skills'][0].update(cost=1,gain=2,cooldown=8)
    original=deepcopy(p); r=execute(p,sid); m=model(r); path=m['paths'][0]; a,b=path['actions']
    assert m['complete'] and p==original and not r['damage_scoring']
    assert [(x['turn'],x['action_index']) for x in (a,b)]==[(1,2),(1,3)]
    assert a['ultimate_area']['recast_granted'] and b['ultimate_area']['recast_executed']
    assert b['ultimate_area']['nominal_recast_eligible'] and not b['ultimate_area']['recast_granted']
    assert path['completed_actions']==path['requested_actions']==2
    assert path['projected_resources'][1052]['points']==4
    assert path['projected_resources'][1052]['cooldowns'][sid]==8
    assert m['ultimate_area_expectations']['recast_executed']=='1'
    assert r['skill_policy']['klukai_resource']['ultimate_area_automatic_recast']


def test_rank_zero_two_direct_kills_only_and_no_recursive_grant():
    p,sid=make(0); enable(p,sid,tid=3,secondary=())
    st=states(); st[1]=state(50,0); st[2]=state(50,0)
    m=model(execute(p,sid,st)); path=m['paths'][0]
    assert m['complete'] and path['actions'][0]['ultimate_area']['direct_killed_target_ids']==[1,2]
    assert path['actions'][1]['hits'][0]['target_id']==3
    assert path['actions'][1]['ultimate_area']['recast_executed']


def test_rank_two_probability_specific_grant():
    p,sid=make(2,targets=((2,100),)); enable(p,sid,tid=3,secondary=())
    st=states(); st[1]=state(125,0); st[2]=state(50,0)
    m=model(execute(p,sid,st,[condition(1,attack=100,critical=None,rate=25),condition(201,attack=100)]))
    assert m['complete']
    assert sorted((Fraction(x['probability']),len(x['actions'])) for x in m['paths'])==[(Fraction(1,4),2),(Fraction(3,4),1)]
    assert m['ultimate_area_expectations']['recast_executed']=='1/4'


def test_no_grant_does_not_need_second_operands():
    p,sid=make(3,targets=()); enable(p,sid,secondary=())
    m=model(execute(p,sid,rr=[condition(1,attack=100)]))
    assert m['complete'] and m['ultimate_area_expectations']['recast_executed']=='0'


def test_boss_recast_without_other_targets():
    p,sid=make(5,targets=(),bosses=(1,)); enable(p,sid,secondary=())
    m=model(execute(p,sid)); assert m['complete'] and m['ultimate_area_expectations']['recast_granted']=='1'


@pytest.mark.parametrize('mode,points,cost,cd', [('normal_cost',2,1,8),('normal_cost_ignore_cooldown',1,1,8)])
def test_illegal_required_recast_blocks(mode,points,cost,cd):
    p,sid=make(3); enable(p,sid,mode); p['units'][0]['initial_points']=points
    p['units'][0]['skills'][0].update(cost=cost,gain=0,cooldown=cd)
    m=model(execute(p,sid)); assert not m['complete'] and m['ultimate_area_expectations']['recast_executed'] is None


def test_missing_second_operands_blocks():
    p,sid=make(3); enable(p,sid)
    m=model(execute(p,sid,rr=[condition(1,attack=100)])); assert not m['complete']


def test_all_dead_does_not_execute():
    p,sid=make(0); enable(p,sid)
    st={i:state(10,0) for i in (1,2,3)}
    m=model(execute(p,sid,st)); path=m['paths'][0]
    assert m['complete'] and len(path['actions'])==1
    assert path['unspent_extra_slot_case_ids']==[201]
    assert m['ultimate_area_expectations']['recast_executed']=='0'


def test_global_tusk_recast_both_casts():
    p,sid=global_setup(attack=100,count=True); area_config(p,targets=((2,100),)); enable(p,sid)
    tusk(p,counter=1)
    m=model(execute(p,sid)); path=m['paths'][0]
    assert m['complete'] and len(path['actions'])==2
    assert all('global_ultimate' in a and 'tusk' in a for a in path['actions'])
    assert path['actions'][1]['tusk']['counter']>path['actions'][0]['tusk']['counter']
    assert path['projected_toxic_durations'][1]==2


@pytest.mark.parametrize('change',[lambda p:p['extra_actions'][0].update(recast_resource_mode='unknown'),
    lambda p:p['extra_actions'][0].update(recipient_doll_id=1021),
    lambda p:p['extra_actions'].append(deepcopy(p['extra_actions'][0])),
    lambda p:p['klukai_resource'].pop('ultimate_area'),
    lambda p:p['klukai_resource']['ultimate_area']['casts'].pop(),
    lambda p:p['extra_actions'][0]['choices'][0].update(target_id=999)])
def test_invalid_recast(change):
    p,sid=make(3); enable(p,sid); change(p)
    with pytest.raises(ValueError): execute(p,sid)


def test_recast_target_choice_uses_updated_survival():
    p,sid=make(0); enable(p,sid,tid=1,secondary=())
    p['extra_actions'][0]['choices'].append(dict(case_id=202,skill_id=sid,target_id=3))
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=202,dash_distance=4,secondary_targets=[]))
    st=states(); st[1]=state(50,0); st[2]=state(50,0)
    m=model(execute(p,sid,st,[condition(i,attack=100) for i in (1,201,202)]))
    assert m['complete'] and m['paths'][0]['actions'][1]['skill_selection']['selected_case_id']==202


def test_recast_immediately_before_other_primary():
    from test_combat_acid_action_matrix_order_policy import B
    from test_combat_acid_action_matrix_skill_policy import rule
    p,sid=make(3); enable(p,sid)
    p['units'].append(dict(doll_id=1051,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(B)]))
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,201)],slots=((1,sid,1),(1,B,3))))
    assert m['complete']
    assert [a['hits'][0]['case_id'] for a in m['paths'][0]['actions']]==[1,201,2]
    assert m['paths'][0]['actions'][1]['skill_selection']['available_slot_case_ids']==[201]


def test_later_turn_new_cast_qualifies_independently():
    p,sid=make(3); enable(p,sid)
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=2,dash_distance=4,secondary_targets=[dict(target_id=2,base_damage=100)]))
    enable(p,sid,source=2,cid=202)
    p['units'][0]['skills'][0]['cooldown']=1
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,201,202)],slots=((1,sid,1),(2,sid,1))))
    assert m['complete'] and m['ultimate_area_expectations']['recast_executed']=='2'
    assert [(a['turn'],a['action_index']) for a in m['paths'][0]['actions']]==[(1,2),(1,3),(2,1),(2,2)]


def test_rank_six_recast_recalculates_live_hit_count():
    p,sid=make(6); enable(p,sid,secondary=((2,100),(3,100)))
    st=states(); st[2]=state(50,0)
    m=model(execute(p,sid,st,ch=chain(active=(),damages=((2,1,0),(2,3,0)))))
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['ultimate_area']['count_bonus_percent']==30 and b['ultimate_area']['count_bonus_percent']==20
