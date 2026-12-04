from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL, replay_team_sequence

REV='1216453'
ZERO=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0)
MEMBERS=[dict(unit_id=1,doll_id=1041,rank=0),dict(unit_id=2,doll_id=1027,rank=0),dict(unit_id=3,doll_id=1025,rank=2)]
INITIAL=[dict(unit_id=3,initial_points=0,initial_stacks=2)]

def hit(u=1,sid=10410101,rank=0,element='physical',**kw):
    return dict(attacker_id=u,target_id=9,selection=dict(rank=rank,skill_id=sid),component_index=0,element=element,attack_type='single',panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_base_defense=0,weakness_count=0,cover_multiplier=1,other_effects=ZERO.copy())|kw

def event(n,kind,**kw): return dict(occurrence=n,event=kind,**kw)
def turn(n=1,t=1):return event(n,'confirmed_turn_start',turn=t)
def regular(n,**kw):return event(n,'confirmed_hit',hit=hit(**kw))
def support(n,trigger,**kw):return event(n,'qiongjiu_support',unit_id=2,trigger_hit=trigger,in_range=True,hit=hit(2,102701011,**kw))
def action(n,extra=False):return event(n,'tololo_action_start',unit_id=3,extra_action=extra)
def attack(n,buffs=3,element='water',sid=10250702,rank=2,**kw):return event(n,'tololo_attack',unit_id=3,hit=hit(3,sid,rank,element),own_buff_count=buffs,weakness_hit=False,target_killed=False,other_confirmed_gain=0)|kw

def run(events,members=MEMBERS,initial=INITIAL):return replay_team_sequence(revision=REV,members=members,model=SEQUENCE_MODEL,tololo_initial=initial,events=events)

def buff(n,target):return event(n,'observe_active',source_unit_id=1,skill_id=10410701,source_skill_id=10410701,command_index=1,buff_id=201103,recipient_id=target,observed_stacks=1,remaining_confirmed_ticks=2)

def test_support_damage_and_buff_timing():
    e=[turn(),regular(2),buff(3,2),support(4,2)]
    copy=deepcopy(e);r=run(e)
    a,b=r['hits'];assert a['after_occurrence']==0 and b['after_occurrence']==3
    assert b['skill_multiplier']==Decimal('.9')
    assert b['before']['expected_damage']==990 and b['after']['expected_damage']==1089
    assert b['mechanic_receipt']['nominal_point_gain']==1 and b['mechanic_receipt']['nominal_stability_damage']==2
    assert b['mechanic_receipt']['trigger_hit']==2 and r['qiongjiu_states'][2]['used']==1
    assert r['expected_total']['after']==a['after']['expected_damage']+b['after']['expected_damage'] and e==copy

@pytest.mark.parametrize('rank,sid',[(0,10270401),(1,10270401),(2,10270401),(3,10270402),(4,10270402),(5,10270402),(6,10270403)])
def test_support_all_ranks(rank,sid):
    members=deepcopy(MEMBERS);members[1]['rank']=rank
    # Source grades vary; choose the actual ultimate reference rather than extrapolate.
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    grades,_=_rank_catalog();allowed={s['skill_id'] for s in grades[1027,rank]}
    sid=next(s for s in (10270401,10270402,10270403) if s in allowed)
    e=[turn(),event(2,'qiongjiu_ultimate',unit_id=2,skill_id=sid,full_potential=True)]
    for n in (3,5,7,9):
        s=support(n+1,n);s['hit']['selection']['rank']=rank;e.extend([regular(n),s])
    e.extend([turn(11,2),regular(12)])
    r=run(e,members)
    assert r['hits'][7]['mechanic_receipt']['remaining']==0
    assert r['qiongjiu_states'][2]['used']==0 and r['qiongjiu_states'][2]['limit']==3

@pytest.mark.parametrize('events',[
    [turn(),regular(2),support(3,2),support(4,2)],
    [turn(),regular(2,attack_type='area'),support(3,2)],
    [turn(),regular(2),support(3,2,target_id=8)],
    [turn(),regular(2),turn(3,2),support(4,2)],
    [turn(),regular(2),support(3,2)|{'in_range':False}],
    [turn(),support(2,1)],
    [turn(),regular(2,u=2,sid=10270101),support(3,2)],
    [turn(),regular(2),support(3,2)|{'unit_id':1}],
    [turn(),regular(2),support(3,2,target_id=1)],
    [turn(),regular(2),support(3,2,component_index=1)],
    [turn(),regular(2),support(3,2,rank=1)],
    [turn(),regular(2),support(3,2),regular(4),support(5,4),regular(6),support(7,6),regular(8),support(9,8)],
    [regular(1)],
    [turn(),regular(2),regular(2)],
])
def test_invalid_support(events):
    with pytest.raises(ValueError):run(events)

def test_tololo_extra_action_and_crit():
    e=[event(1,'tololo_battle_start',unit_id=3),turn(2),regular(3,element='water'),event(4,'tololo_water_stack',unit_id=3,trigger_hit=3),action(5),attack(6),support(7,6),action(8,True),attack(9,buffs=2,element='physical')]
    r=run(e);a,b=r['hits'][1],r['hits'][3]
    assert a['mechanic_receipt']['pre_hit_stacks']==3 and a['mechanic_receipt']['pre_hit_crit_bonus_pp']==9
    assert a['mechanic_receipt']['extra_action_granted'] and a['mechanic_receipt']['consumed']==6
    assert a['skill_multiplier']==Decimal('1.3') and a['resolved_effects']['damage_bonus_percent']==20
    assert a['resolved_effects']['crit_rate_bonus_pp']==9 and a['resolved_effects']['crit_damage_bonus_pp']==9
    assert a['after']['expected_damage']==Decimal('1827.09') # ceil(1560*1.59)=2481; weighted at 29%
    assert b['mechanic_receipt']['points_after']==2 and not r['tololo_states'][3]['extra_action_pending']
    assert r['open_action_ids']==[]

@pytest.mark.parametrize('rank',range(7))
def test_tololo_all_ranks(rank):
    m=deepcopy(MEMBERS);m[2]['rank']=rank
    sid=10250701 if rank<2 else 10250702
    e=[turn(),action(2),attack(3,3,'physical' if rank<2 else 'water',sid,rank)]
    r=run(e,m,[dict(unit_id=3,initial_points=0,initial_stacks=8)])
    assert r['hits'][0]['resolved_effects']['crit_rate_bonus_pp']==(24 if rank<5 else 40)
    assert r['tololo_states'][3]['points']==(2 if rank<2 else 3)

@pytest.mark.parametrize('events',[
    [turn(),attack(2)], [turn(),action(2,True),attack(3)], [turn(),action(2),action(3),attack(4)],
    [turn(),action(2),attack(3,element='physical')], [turn(),action(2),attack(3,rank=1)],
    [turn(),action(2),attack(3,sid=10250402)], [turn(),action(2),turn(3,2),attack(4)],
    [turn(),regular(2,u=3,sid=10250101,rank=2)],
    [turn(),regular(2),event(3,'tololo_water_stack',unit_id=3,trigger_hit=2),action(4),attack(5)],
    [turn(),regular(2,element='water'),event(3,'tololo_water_stack',unit_id=3,trigger_hit=2),event(4,'tololo_water_stack',unit_id=3,trigger_hit=2),action(5),attack(6)],
    [event(1,'tololo_battle_start',unit_id=3),turn(2),action(3),attack(4),turn(5,2),regular(6)],
])
def test_invalid_tololo(events):
    with pytest.raises(ValueError):run(events)

def test_ordinary_equivalent_to_rc161():
    from gfl2tool.services.doll_combat.buff_damage import compare_team_buff_damage, MODEL
    e=[turn(),regular(2),buff(3,1),regular(4)]
    a=run(e);b=compare_team_buff_damage(revision=REV,members=MEMBERS,model=MODEL,events=[e[2]],hits=[hit()|dict(after_occurrence=0),hit()|dict(after_occurrence=3)])
    assert a['expected_total']==b['expected_total']
    for x,y in zip(a['hits'],b['hits']):assert {k:x[k] for k in y}==y

@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('weak',[False,True])
def test_blackhole_and_buff(rank,weak):
    from fractions import Fraction
    from math import ceil
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    members=deepcopy(MEMBERS);members[2]['rank']=rank
    grades,_=_rank_catalog(); sid=next(s['skill_id'] for s in grades[1025,rank] if s['skill_id'] in (10250501,10250502))
    a=attack(4,0,'water',sid,rank,weakness_hit=weak);a['hit']['weakness_count']=int(weak)
    r=run([turn(),action(2),buff(3,3),a],members,[dict(unit_id=3,initial_points=1,initial_stacks=4)])
    row=r['hits'][0];rate=12 if rank<5 else 20
    expected=Fraction(1100)*Fraction(13,10)*(1+Fraction(int(weak),10))
    crit=ceil(expected*Fraction(150+rate,100));norm=ceil(expected);p=Fraction(20+rate,100)
    assert Fraction(row['after']['expected_damage'])==norm*(1-p)+crit*p
    assert r['tololo_states'][3]['points']==(3 if weak else 1)


def test_two_supporters_independent():
    members=MEMBERS+[dict(unit_id=4,doll_id=1027,rank=6)]
    other=support(4,2);other['unit_id']=4;other['hit']['attacker_id']=4;other['hit']['selection']['rank']=6
    r=run([turn(),regular(2),support(3,2),other],members)
    assert [r['qiongjiu_states'][u]['used'] for u in (2,4)]==[1,1]
    assert r['hits'][1]['after']==r['hits'][2]['after']


def test_pending_action_reported():
    r=run([event(1,'tololo_battle_start',unit_id=3),turn(2),action(3),attack(4)])
    assert r['tololo_states'][3]['extra_action_pending'] is True
    assert r['open_action_ids']==[]
    r=run([turn(),regular(2),action(3)])
    assert r['open_action_ids']==[3]
