from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL, replay_team_sequence
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from gfl2tool.services.doll_combat.profile import _rank_catalog

REV='1216453'
ZERO=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0)
def event(n,kind,**kw): return dict(occurrence=n,event=kind,**kw)
def turn(n=1,t=1): return event(n,'confirmed_turn_start',turn=t)
def hit(u,sid,rank,element,typ='single',**kw):
    return dict(attacker_id=u,target_id=9,selection=dict(rank=rank,skill_id=sid),component_index=0,element=element,attack_type=typ,panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_base_defense=0,weakness_count=0,cover_multiplier=1,other_effects=ZERO.copy())|kw
def member(u,doll,rank):return dict(unit_id=u,doll_id=doll,rank=rank)
def run(events,members):return replay_team_sequence(revision=REV,members=members,model=SEQUENCE_MODEL,tololo_initial=[],events=events)
def maki(n,rank,first=None,**kw):
    return event(n,'makiatto_first_hit' if first is None else 'makiatto_second_hit',unit_id=1,hit=hit(1,10340501 if rank==0 else 10340502,rank,'ice',**kw),**({} if first is None else {'first_hit':first}))
def critbuff(n):return event(n,'observe_active',source_unit_id=2,skill_id=10700501,source_skill_id=10700501,command_index=4,buff_id=10700501,recipient_id=1,observed_stacks=1,remaining_confirmed_ticks=None)
def recast_parent(n,rank,**kw):return event(n,'klukai_cast_result',unit_id=1,skill_id=10520401 if rank<3 else 10520402 if rank<6 else 10520403,hit_count=2,kill_count=2,boss_hit=False)|kw
def recast(n,rank,cast=2,**kw):return event(n,'klukai_recast_hit',unit_id=1,cast_occurrence=cast,hit=hit(1,105204011 if rank<3 else 105204021 if rank<6 else 105204031,rank,'acid','area',**kw))
def end(n,cast=2):return event(n,'klukai_recast_end',unit_id=1,cast_occurrence=cast)
def vector(n,rank,**kw):return event(n,'vector_fixed_splash',unit_id=1,hit=hit(1,10440501 if rank<3 else 10440502,rank,'fire'),burn_debuff_confirmed=True,fixed_target_ids=[9,10],effective_attack_at_fixed_event=1250)|kw

@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('rate',[0,20,50,100,120])
def test_maki_matches_existing_mechanic(rank,rate):
    panel=dict(attack=3000,crit_rate=rate,crit_damage=150)
    es=[turn(),maki(2,rank,panel=panel)]
    if rank: es.append(maki(3,rank,2,panel=panel))
    orig=deepcopy(es);out=run(es,[member(1,1034,rank)])
    state=dict(skill_id=es[1]['hit']['selection']['skill_id'],panel=panel,hits=[dict(target_defense=0,weakness_count=0,cover_multiplier=1,effects=ZERO.copy()) for _ in es[1:]])
    old=resolve_doll_mechanics(revision=REV,doll_id=1034,rank=rank,mechanic='critical_chain',state=state)['result']
    assert out['expected_total']==dict(before=old['expected_total'],after=old['expected_total'])
    assert not out['makiatto_pending_first_hits'] and orig==es

@pytest.mark.parametrize('placement',[1,2,3])
def test_critical_probability_uses_first_snapshot_not_second(placement):
    members=[member(1,1034,5),member(2,1070,0)]
    es=[turn()]
    if placement==1: es.append(critbuff(2))
    es.append(maki(3,5))
    if placement==2:es.append(critbuff(4))
    if placement==3:
        es.insert(1,critbuff(2));es.append(event(4,'observe_remove',recipient_id=1,buff_id=10700501))
    es.append(maki(5,5,3))
    out=run(es,members); a,b=out['hits'];branches=b['conditional_critical_branches']
    assert branches['before']['first_critical_probability']==Decimal('.2')
    p=Fraction(2,5) if placement in (1,3) else Fraction(1,5)
    assert Fraction(branches['after']['first_critical_probability'])==p
    first_attack=1500 if placement in (1,3) else 1000
    second_attack=1500 if placement in (1,2) else 1000
    second_p=Fraction(2,5) if placement in (1,2) else Fraction(1,5)
    first=first_attack*(1-p)+ceil(first_attack*Fraction(3,2))*p
    ordinary=second_attack*(1-second_p)+ceil(second_attack*Fraction(3,2))*second_p
    second=ordinary*(1-p)+ceil(second_attack*Fraction(23,10))*p
    assert Fraction(out['expected_total']['after'])==first+second
    assert b['after']['normal_hit'] is None and b['after']['critical_hit'] is None

@pytest.mark.parametrize('events',[
    [turn(),maki(2,1,1)], [turn(),maki(2,1),maki(3,1)],
    [turn(),maki(2,1),maki(3,1,2,target_id=8)], [turn(),maki(2,1),turn(3,2)],
    [turn(),maki(2,1),maki(3,1,2),maki(4,1,2)], [turn(),maki(2,0)],
    [turn(),maki(2,1)|{'hit':hit(1,10340502,1,'physical')}],
])
def test_invalid_maki(events):
    with pytest.raises(ValueError):run(events,[member(1,1034,1)])

def test_maki_pending_visible():
    r=run([turn(),maki(2,1)],[member(1,1034,1)])
    assert r['makiatto_pending_first_hits']=={1:2}

@pytest.mark.parametrize('rank',range(7))
def test_recast_multitarget_rank(rank):
    r=run([turn(),recast_parent(2,rank),recast(3,rank),recast(4,rank,target_id=10),end(5)], [member(1,1052,rank)])
    assert r['expected_total']==dict(before=2200,after=2200)
    assert r['klukai_recast_states'][1]['closed'] and r['klukai_recast_states'][1]['targets']==[9,10]
    for h in r['hits']:
        assert h['skill_multiplier']==1 and not h['mechanic_receipt']['displayed_bonus_applied']
        assert h['mechanic_receipt']['displayed_damage_bonus_percent']==(0 if rank<3 else 20)

@pytest.mark.parametrize('events',[
    [turn(),recast(2,3,1)], [turn(),recast_parent(2,3,hit_count=1,kill_count=0),recast(3,3)],
    [turn(),recast_parent(2,3),recast(3,3),recast(4,3)],
    [turn(),recast_parent(2,3),recast(3,3),end(4),recast(5,3,target_id=10)],
    [turn(),recast_parent(2,3),turn(3,2),recast(4,3)],
    [turn(),recast_parent(2,3),recast(3,3),turn(4,2)],
    [turn(),recast_parent(2,3),end(3)],
    [turn(),recast_parent(2,3),recast(3,2)],
    [turn(),recast_parent(2,3),recast(3,3,target_id=1)],
])
def test_recast_invalid(events):
    with pytest.raises(ValueError):run(events,[member(1,1052,3)])

@pytest.mark.parametrize('rank',range(7))
def test_vector_direct_and_fixed_not_combined(rank):
    r=run([turn(),vector(2,rank)],[member(1,1044,rank)])
    assert r['expected_total']==dict(before=1320 if rank<3 else 1650,after=1320 if rank<3 else 1650)
    assert r['vector_nominal_fixed_total']==(1250 if rank<3 else 2000)
    assert len(r['vector_nominal_fixed_receipts'][0]['fixed_targets'])==2

@pytest.mark.parametrize('rank,patch',[(0,{'burn_debuff_confirmed':False}),(3,{'fixed_target_ids':[9,9]}),(3,{'fixed_target_ids':[1]}),(3,{'effective_attack_at_fixed_event':-1}),(3,{'hit':hit(1,10440502,3,'fire',other_effects=ZERO|{'fixed_damage':100})})])
def test_vector_invalid(rank,patch):
    with pytest.raises(ValueError):run([turn(),vector(2,rank,**patch)],[member(1,1044,rank)])

def test_vector_burn_absent_high_rank_and_buff():
    e=[turn(),event(2,'observe_active',source_unit_id=2,skill_id=10410701,source_skill_id=10410701,command_index=1,buff_id=201103,recipient_id=1,observed_stacks=1,remaining_confirmed_ticks=2),vector(3,3,burn_debuff_confirmed=False)]
    r=run(e,[member(1,1044,3),member(2,1041,0)])
    assert r['expected_total']==dict(before=1650,after=1815)
    assert r['vector_nominal_fixed_total']==2000

def daiyan_start(n,ordinary,permanent):return event(n,'daiyan_state_start',unit_id=1,ordinary=ordinary,permanent=permanent)
def daiyan_stack(n,kind,**kw):return event(n,'daiyan_stack_event',unit_id=1,stack_event=dict(event=kind,**kw))
def daiyan_attack(n,rank,count=0,sid=10320101,**kw):return event(n,'daiyan_attack',unit_id=1,hit=hit(1,sid,rank,'physical',**kw)|{'selection':dict(rank=rank,skill_id=sid,source_buff_counts={'103209094':count})})

@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('ordinary',[0,3,4,5,6,10])
def test_daiyan_thresholds(rank,ordinary):
    r=run([turn(),daiyan_start(2,ordinary,0),daiyan_attack(3,rank,1)],[member(1,1032,rank)])
    row=r['hits'][0]; bonus=40 if rank>=4 and ordinary>=6 else 20 if ordinary>=4 else 0
    assert row['skill_multiplier']==Decimal('2.3') and row['resolved_effects']['damage_bonus_percent']==bonus
    normal=ceil(Fraction(2300)*(1+Fraction(bonus,100)))
    crit=ceil(Fraction(2300)*(1+Fraction(bonus,100))*Fraction(3,2))
    assert Fraction(row['after']['expected_damage'])==normal*Fraction(4,5)+crit*Fraction(1,5)
    assert row['affine_source']['confirmed_raw_input']==1

@pytest.mark.parametrize('rank',range(7))
def test_daiyan_state_changes(rank):
    sid=10320401 if rank<3 else 10320402 if rank<6 else 10320403
    es=[turn(),daiyan_start(2,3,0),daiyan_attack(3,rank),daiyan_stack(4,'confirmed_action_start'),daiyan_attack(5,rank),daiyan_stack(6,'confirmed_ultimate',skill_id=sid),daiyan_attack(7,rank)]
    r=run(es,[member(1,1032,rank)])
    assert [h['resolved_effects']['damage_bonus_percent'] for h in r['hits']]==[0,20,0]
    assert r['daiyan_states'][1]['ordinary']==0 and r['daiyan_states'][1]['permanent']==1
    assert r['daiyan_states'][1]['nominal_point_gain']==1

@pytest.mark.parametrize('es',[
    [turn(),daiyan_attack(2,0)], [turn(),daiyan_start(2,0,4),daiyan_attack(3,0)],
    [turn(),daiyan_start(2,0,0),daiyan_start(3,0,0),daiyan_attack(4,0)],
    [turn(),daiyan_start(2,0,0),daiyan_stack(3,'confirmed_enemy_death'),daiyan_attack(4,0)],
    [turn(),daiyan_start(2,0,0),daiyan_attack(3,0,-1)],
    [turn(),daiyan_start(2,0,0),event(3,'confirmed_hit',hit=daiyan_attack(3,0)['hit'])],
])
def test_daiyan_invalid(es):
    with pytest.raises(ValueError):run(es,[member(1,1032,0)])


def test_daiyan_sixth_death_gain_and_cap():
    r=run([turn(),daiyan_start(2,0,5),daiyan_stack(3,'confirmed_enemy_death'),daiyan_stack(4,'confirmed_enemy_death'),daiyan_attack(5,6)],[member(1,1032,6)])
    assert r['daiyan_states'][1]['permanent']==6
    assert r['hits'][0]['resolved_effects']['damage_bonus_percent']==40
