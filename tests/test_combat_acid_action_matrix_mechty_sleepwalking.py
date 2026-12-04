"""Opt-in partial leap turn-start and Mechty basic imprint research."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_night import prepare, add_klukai_basic
from test_combat_acid_action_matrix_mechty_night_buffs import enable
from test_combat_acid_action_matrix_mechty_dream import multi_turn, basic, dream
from test_combat_acid_action_matrix_mechty_area import setup, execute
from gfl2tool.services.doll_combat.mechty_night import sleepwalking_turn_start, night_tick


def leap_config(rank=4,points=3):
    p,sid,ult,g,n=prepare(rank=rank)
    n['casts']=[]
    enable(n)
    n['sleepwalking']=dict(assume_active_through_horizon=True,assume_turn_start_after_resource_gain=True,
        assume_operands_exclude_excitement=True,assume_excitement_one_round=True,assume_omit_action_end_effects=True)
    p['units'][-1]['initial_points']=points
    return p,sid,ult,g,n


@pytest.mark.parametrize('rank,points,stacks,damage',[(0,0,2,156),(2,1,2,162),(3,2,3,182),(4,3,3,188),(6,6,3,208)])
def test_turn_start(rank,points,stacks,damage):
    p,sid,ult,g,n=leap_config(rank,points)
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]
    a,b=path['actions']
    e=a['preceding_mechty_sleepwalking']
    assert e['points_consumed']==points and e['points_after']==0
    assert e['removed_self_debuff_ids']==[1,2][:points]
    assert e['recipient_ids']==[1021,1051,1052]
    assert e['action_end_effects_omitted']
    assert 'preceding_mechty_sleepwalking' not in b
    assert path['projected_mechty_night']['sweet_sleep_stacks']==stacks
    assert path['projected_mechty_night']['excitement_stacks']==points
    assert path['projected_resources'][1051]['points']==0
    assert [h['predicted_damage'] for h in a['hits'][:2]]==[damage,damage]
    assert a['hits'][-1]['predicted_damage']==65
    assert b['hits'][0]['predicted_damage']==130+int(130*points*.05)


def test_refresh_and_turn_gain():
    p,sid,ult,g,n=leap_config(points=2)
    p['units'][-1]['turn_gain']=1
    add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10520101,3),(4,10520101,3)])
    assert m['complete']
    a=m['paths'][0]['actions']
    assert [a[i]['preceding_mechty_sleepwalking']['points_consumed'] for i in (0,2,3)]==[3,1,1]
    assert a[2]['hits'][0]['predicted_damage']==80
    assert a[3]['preceding_mechty_sleepwalking']['before']['excitement_stacks']==0


@pytest.mark.parametrize('bad',['flag','gap','night','damage'])
def test_reject_unsupported_inputs(bad):
    p,sid,ult,g,n=leap_config()
    slots=[(2,sid,1),(2,ult,3)]
    if bad=='flag': n['sleepwalking']['assume_omit_action_end_effects']=False
    if bad=='gap': slots=[(3,sid,1),(3,ult,3)]
    if bad=='night': n['casts']=[dict(turn=2,skill_id=10510702,point_cost=0)]
    if bad=='damage': n.pop('damage_buffs')
    with pytest.raises(ValueError): multi_turn(p,sid,ult,slots)


def test_imprint_basic_only_and_legacy():
    p,sid,ult,g=setup(rank=4)
    dream(p)
    basic(p,g,10510102)
    p['mechty_area']['imprint']=dict(equipped=True,assume_operands_exclude_imprint=True)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete']
    a=m['paths'][0]['actions']
    assert a[0]['hits'][0]['predicted_damage']==130
    assert a[2]['hits'][0]['predicted_damage']==176
    assert a[2]['hits'][0]['target_modifier_hypothesis']['mechty_imprint_bonus_permille']==200
    p['mechty_area']['imprint']['equipped']=False
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['paths'][0]['actions'][2]['hits'][0]['predicted_damage']==160


def test_imprint_physical_basic():
    p,sid,ult,g=setup(rank=0)
    basic(p,g,10510101)
    p['mechty_area']['imprint']=dict(equipped=True,assume_operands_exclude_imprint=True)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510101,3)])
    assert m['complete'] and m['paths'][0]['actions'][2]['hits'][0]['predicted_damage']==96


@pytest.mark.parametrize('bad',[{'equipped':1,'assume_operands_exclude_imprint':True},{'equipped':True,'assume_operands_exclude_imprint':False}])
def test_imprint_invalid(bad):
    p,sid,ult,g=setup()
    p['mechty_area']['imprint']=bad
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_leap_zero_points_still_grants_stacks_and_tick():
    s=((),(4,5),0,0,0,(),0)
    resources={1051:(0,()),1052:(2,())}
    after,r,e=sleepwalking_turn_start(dict(rank=3),s,resources,1)
    assert after==((),(4,5),0,3,2,(),0) and r==resources
    assert night_tick(after,1,1)==((),(4,5),0,3,1,(),0)
    assert e['recipient_ids']==[1051,1052]


def test_excitement_cap_and_full_consumption():
    s=((),(4,5),0,0,0,(),0)
    after,r,e=sleepwalking_turn_start(dict(rank=0),s,{1051:(1000,())},2)
    assert after[6]==999 and r[1051][0]==0 and e['points_consumed']==1000


def test_leap_equipped_support_resets_and_physical_excluded():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run, chain
    from test_combat_acid_vitals import state
    p,sid,ult,g=setup(rank=4,leap=True,used=2)
    template,_,_,_,n=leap_config(points=4)
    p['mechty_area']['dream_state']=deepcopy(template['mechty_area']['dream_state'])
    p['units'][-1]['initial_points']=4
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203,221,222,223)]
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=[(2,sid,1),(2,ult,3)],ch=chain(active=(),damages=())))
    assert m['complete']
    hits=m['paths'][0]['actions'][0]['hits']
    assert len(hits)==3
    assert all(h['target_modifier_hypothesis']['mechty_excitement_acid_bonus_permille']==200 for h in hits[:2])
    assert hits[-1]['predicted_damage']==65
    assert 'mechty_excitement_acid_bonus_permille' not in hits[-1].get('target_modifier_hypothesis',{})
