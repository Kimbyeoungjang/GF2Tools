"""Explicit sleepwalking recovery and reserved awakening research."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from gfl2tool.services.doll_combat.mechty_night import sleepwalking_active, sleepwalking_recovery, night_tick


def recovery(n, attack=101):
    spec=n['sleepwalking']
    spec['assume_omit_action_end_effects']=False
    spec['action_end_recovery']=dict(effective_attack=attack,assume_single_heal_after_declared_action=True,assume_omit_grenade_damage=True)


def awaken(n,turn=3,destination=(4,2)):
    spec=n['sleepwalking']
    spec['assume_active_through_horizon']=False
    spec['awakening']=dict(turn=turn,skill_id=105109089,destination=list(destination),assume_before_turn_start=True,
                           assume_separate_five_cost_walk=True,assume_keep_existing_buffs=True)


@pytest.mark.parametrize('rank,stacks',[(0,2),(2,2),(3,3),(4,3),(6,3)])
def test_recovery_once_per_mechty_cast(rank,stacks):
    p,sid,ult,g,n=leap_config(rank=rank)
    recovery(n); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]; a,b=path['actions']
    r=a['mechty_sleepwalking_recovery']
    assert r['nominal_grenade_count']==stacks and r['grenade_damage_omitted']
    assert not a['preceding_mechty_sleepwalking']['action_end_effects_omitted']
    assert [h['applied_hp'] for h in r['heals']]==[10]*3
    assert [h['applied_stability'] for h in r['heals']]==[1]*3
    assert 'mechty_sleepwalking_recovery' not in b
    assert path['projected_mechty_night']['vitals'][1051]['hp']==510
    assert path['projected_mechty_night']['vitals'][1021]['hp']==110
    assert path['projected_mechty_night']['vitals'][1052]['stability']==3


@pytest.mark.parametrize('attack,hp',[(0,0),(9,0),(19,1),(10**9,1)])
def test_floor_and_caps(attack,hp):
    s=(((1051,(100,99,10,10)),(1052,(100,99,0,0))),(),0,3,2,(),0)
    updated,r=sleepwalking_recovery(s,attack)
    assert all(h['applied_hp']==hp and h['applied_stability']==0 for h in r['heals'])
    assert updated[1:]==s[1:]


def test_awakening_stops_turn_start_and_recovery():
    p,sid,ult,g,n=leap_config(points=3)
    recovery(n); awaken(n); add_klukai_basic(p)
    p['units'][-1]['turn_gain']=1
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3),(4,10520101,3)])
    assert m['complete']
    path=m['paths'][0]; a,b,c,d=path['actions']; e=c['preceding_mechty_awakening']
    assert e['movement']['cost']==2 and e['after']['sleepwalking'] is False
    assert e['after']['sweet_sleep_stacks']==3 and e['after']['excitement_stacks']==0
    assert 'preceding_mechty_sleepwalking' not in c and 'preceding_mechty_sleepwalking' not in d
    assert 'mechty_sleepwalking_recovery' not in c
    assert path['projected_mechty_night']['vitals'][1051]['hp']==510
    assert path['projected_mechty_night']['sleepwalking'] is False
    assert path['projected_mechty_night']['sweet_sleep_stacks']==0
    assert path['projected_resources'][1051]['points']==2
    assert path['projected_ally_tiles'][1051]==[4,2]


def test_awaken_before_first_turn_skips_consumption():
    p,sid,ult,g,n=leap_config(points=3)
    recovery(n); awaken(n,turn=2,destination=(2,2))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']; path=m['paths'][0]; a=path['actions'][0]
    assert a['preceding_mechty_awakening']['movement']['cost']==0
    assert 'preceding_mechty_sleepwalking' not in a
    assert 'mechty_sleepwalking_recovery' not in a
    assert path['projected_resources'][1051]['points']==3
    assert a['hits'][0]['predicted_damage']==130


@pytest.mark.parametrize('destination',[(11,11),(3,4),(2,4)])
def test_awakening_unreachable_or_occupied(destination):
    p,sid,ult,g,n=leap_config(); awaken(n,turn=2,destination=destination)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert not m['complete']
    assert m['paths'][0]['blocking']['reason']=='mechty_awakening_infeasible'


@pytest.mark.parametrize('bad',['heal_flag','negative','bool','omit','turn','skill','active','tile','walk_flag'])
def test_invalid_config(bad):
    p,sid,ult,g,n=leap_config(); recovery(n); awaken(n,turn=2)
    s=n['sleepwalking']; r=s['action_end_recovery']; a=s['awakening']
    if bad=='heal_flag': r['assume_single_heal_after_declared_action']=False
    if bad=='negative': r['effective_attack']=-1
    if bad=='bool': r['effective_attack']=True
    if bad=='omit': s['assume_omit_action_end_effects']=True
    if bad=='turn': a['turn']=3
    if bad=='skill': a['skill_id']=10510908
    if bad=='active': s['assume_active_through_horizon']=True
    if bad=='tile': a['destination']=[-1,0]
    if bad=='walk_flag': a['assume_separate_five_cost_walk']=False
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_inactive_state_survives_turn_tick():
    s=((),(),0,3,2,(),4,False)
    assert not sleepwalking_active(s)
    assert night_tick(s,1,1)==((),(),0,3,1,(),0,False)


def test_awakening_weighted_detour():
    from test_combat_acid_action_matrix_movement import walking
    p,sid,ult,g,n=leap_config(); awaken(n,turn=2)
    walking(g,budget=0,costs=(((3,2),8),))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    e=m['paths'][0]['actions'][0]['preceding_mechty_awakening']
    assert e['movement']['cost']==4 and [3,2] not in e['movement']['path']


def test_recovery_repeats_on_later_own_action():
    p,sid,ult,g,n=leap_config(); recovery(n)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']; path=m['paths'][0]
    assert sum('mechty_sleepwalking_recovery' in a for a in path['actions'])==2
    assert path['projected_mechty_night']['vitals'][1051]['hp']==520
