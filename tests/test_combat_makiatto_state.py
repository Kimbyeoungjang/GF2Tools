"""Makiatto ambush scalar projection and independent defensive observations."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.sentinel_makiatto import ambush_effects, AMBUSH_EFFECT_FIELD
from test_combat_makiatto_effects import setup, effects


def defense(rank, *events):
    return resolve_doll_mechanics(revision='1216453',doll_id=1034,rank=rank,
        mechanic='makiatto_defensive_observations',state={'events':list(events)})['result']['observations']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',range(4))
@pytest.mark.parametrize('attack_type',['single','area'])
@pytest.mark.parametrize('positive',[False,True])
def test_defense_stack(rank,stacks,attack_type,positive,did=1034):
    bid=10340701 if rank<4 else 10340702
    cast=dict(event='cast',occurrence=1,buff_id=bid,skill_id=bid,stacks_before=stacks,stacks_after=min(3,stacks+2),isolated_observed=True)
    dmg=dict(event='damage',occurrence=2,buff_id=bid,stacks_before=stacks,stacks_after=max(0,stacks-1),isolated_observed=True,attack_type=attack_type,positive_damage_observed=positive)
    a,b=defense(rank,cast,dmg)
    assert a['nominal_after']==min(3,stacks+2)
    assert b['nominal_pre_hit_reduction_permille']==(250*(stacks if rank>=4 else int(stacks>0)) if attack_type=='area' else 0)
    assert b['nominal_after']==(None if attack_type=='area' and not positive else max(0,stacks-1) if attack_type=='area' else stacks)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('hp,expected',[('79.999',False),(80,False),('80.001',True),(100,True),(0,False)])
def test_hp_threshold(rank,hp,expected,did=1034):
    row,=defense(rank,dict(event='turn_start',occurrence=1,hp=hp,max_hp=100,range_buff_observed=expected,movement_buff_observed=not expected))
    assert row['nominal_active'] is expected and not row['matches']
    assert row['nominal_range_bonus']==row['nominal_movement_bonus']==int(expected)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('target',[None,330101,330202,103409051])
@pytest.mark.parametrize('high',[False,True])
@pytest.mark.parametrize('ally',[False,True])
def test_ambush_extended(rank,target,high,ally,did=1034):
    args=setup(rank=rank,key=True,ally=ally)
    args['events'][0]['key_ids']=[921034,92103401,203405]
    hit=args['events'][-2]
    spec=effects(key=True,boss=True,critical=True)
    spec.update(passive_observed=True,imprint_observed=True,high_ground_observed=high)
    if target==103409051: spec['ice_mark_buff_id']=target
    elif target: spec['passive_target_buff_id']=target
    hit[AMBUSH_EFFECT_FIELD]=spec
    before=deepcopy(args)
    ledger=replay_damage_ledger(**args)
    row,=ledger['hits']; projection=row['makiatto_effect_projection']
    attack=Fraction('1000.125')*Fraction(13,10)
    base=attack*Fraction(9,10)*attack/(attack+700)
    bonus=Fraction(15,100)+Fraction(80,100)*high+(Fraction(30,100) if target==330202 or (target==330101 and rank>=5) else Fraction(20,100) if target else 0)
    crit=Fraction(17,10)+Fraction(3,10)*high
    assert Fraction(projection['projected_attack'])==attack
    assert projection['after']['normal_hit']==ceil(base*(1+bonus))
    assert projection['after']['critical_hit']==ceil(base*(1+bonus)*crit)
    if ally:
        bonus+=Fraction(26,100); crit+=Fraction(6,100)
    assert row['research_comparison']['model']['critical_hit']==ceil(base*(1+bonus)*crit)
    assert row['expected_damage'] is None and args==before


@pytest.mark.parametrize('bad',['high','key','bool','mark_key','weakness','double','overlap'])
def test_ambush_reject(bad,did=1034):
    event=dict(occurrence=1,damage_context=dict(weakness_count=0))
    keys=[921034,92103401,203405]; spec=effects(); active=set()
    if bad=='high': spec['high_ground_observed']=True
    elif bad=='key': keys.remove(92103401); spec['imprint_observed']=True
    elif bad=='bool': spec['passive_observed']=1
    elif bad=='mark_key': keys.remove(203405); spec['ice_mark_buff_id']=103409051
    elif bad=='weakness': event['damage_context']['weakness_count']=1; spec['ice_mark_buff_id']=103409051
    elif bad=='double': spec.update(ice_mark_buff_id=103409051,passive_target_buff_id=330101)
    else: spec['passive_target_buff_id']=330101; active.add(1034080141)
    with pytest.raises(ValueError): ambush_effects(spec,6,[],event,1,keys,active)


@pytest.mark.parametrize('bad',['buff','stack','skill','isolated','duplicate','attack_type','positive'])
def test_defense_reject(bad,did=1034):
    e=dict(event='damage',occurrence=1,buff_id=10340702,stacks_before=2,stacks_after=1,isolated_observed=True,attack_type='area',positive_damage_observed=True)
    if bad=='buff': e['buff_id']=10340701
    elif bad=='stack': e['stacks_before']=4
    elif bad=='skill': e.pop('attack_type'); e.pop('positive_damage_observed'); e.update(event='cast',skill_id=10340701)
    elif bad=='isolated': e['isolated_observed']=1
    elif bad=='attack_type': e['attack_type']='aoe'
    elif bad=='positive': e['positive_damage_observed']=1
    with pytest.raises(ValueError): defense(6,e,*([deepcopy(e)] if bad=='duplicate' else []))
