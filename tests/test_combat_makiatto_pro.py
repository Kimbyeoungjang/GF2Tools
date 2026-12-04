"""Key-specific independent damage and callback comparisons."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_direct import proof
from test_combat_makiatto_imprint import run as imprint_run, prefix, spawn, ev


def run(events,rank,keys=None,did=1034):
    return resolve_doll_mechanics(revision='1216453',doll_id=did,rank=rank,mechanic='makiatto_pro_observations',state=dict(key_ids=[203403] if keys is None else keys,events=events))['result']


def attack(rank,high=False,critical=False):
    return ev(1,'pro_hit',skill_id=10340711 if rank<4 else 10340712,target_id=91,panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_defense=1000,weakness_count=0,cover_multiplier=1,effects=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0),direct_effects=proof(imprint=high,high=high),observed_critical=critical,damage_offered=650)


def callback(wrapper,child):
    return ev(2,'callback_observed',cast_occurrence=1,wrapper_buff_id=wrapper,child_buff_id=child,isolation_observed=True)


def slow(child,rank,count=1):
    return ev(3,'slow_grant_observed',cast_occurrence=1,child_buff_id=child,grant_occurrence=2,target_id=92,attack_kind='active',attack_skill_id=10340501 if rank==0 else 10340502,attack_count=count,buff_id=330102 if child==103407121 else 330101,stacks_granted=1 if child==103407111 else 2,duration_turns=2 if child==103407121 else 1,active_before_observed=True)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('high',[False,True])
@pytest.mark.parametrize('critical',[False,True])
def test_damage(rank,high,critical,did=1034):
    events=[attack(rank,high,critical)]; saved=deepcopy(events)
    out=run(events,rank,[203403,921034,92103401]); r=out['observations'][0]
    a=1300 if high else 1000; defense=700 if high else 1000
    raw=Fraction(a*a,a+defense)*Fraction(13,10)*(Fraction(18,10) if high else 1)
    assert r['before']['normal_hit']==650
    assert r['after']['normal_hit']==ceil(raw)
    assert r['after']['critical_hit']==ceil(raw*(Fraction(18,10) if high else Fraction(15,10)))
    assert r['observed_minus_nominal']==650-r['after']['critical_hit' if critical else 'normal_hit']
    assert events==saved and not out['damage_scoring']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('wrapper,child',[(10340711,103407111),(10340711,103407112),(10340712,103407121)])
def test_callbacks(rank,wrapper,child,did=1034):
    r=run([attack(rank),callback(wrapper,child),slow(child,rank)],rank)['observations']
    assert r[1]['raw_cast_wrapper_matches']==(wrapper==10340711)
    assert r[1]['display_rank_child_matches']==(child==(103407111 if rank<4 else 103407121))
    assert r[2]['raw_matches'] and r[2]['display_matches']==(child==103407111)
    assert not r[2]['trigger_predicate_confirmed']


@pytest.mark.parametrize('rank',range(1,7))
@pytest.mark.parametrize('key',[False,True])
def test_two_hit(rank,key,did=1034):
    e=slow(103407112,rank,2)
    if key: e['attack_skill_id']+=10
    r=run([attack(rank),callback(10340711,103407112),e],rank,[203403,203401] if key else [203403])['observations'][-1]
    assert r['raw_matches'] and r['display_matches']


@pytest.mark.parametrize('bad',['rank','missing_key','bool','wrong_wrapper','missing_cast','duplicate','replay','regrant','inactive','wrong_target_type','wrong_attack','count','grant_ref','fixed','imprint','prior','unknown'])
def test_bad(bad,did=1034):
    es=[attack(4),callback(10340711,103407111),slow(103407111,4)]; keys=[203403]
    if bad=='rank': es[0]['skill_id']=10340711
    elif bad=='missing_key': keys=[]
    elif bad=='bool': es[0]['observed_critical']=1
    elif bad=='wrong_wrapper': es[1]['wrapper_buff_id']=10340712
    elif bad=='missing_cast': es.pop(0)
    elif bad=='duplicate': es.insert(2,dict(es[1],occurrence=3)); es[-1]['occurrence']=4
    elif bad=='replay': es.append(dict(es[-1],occurrence=4))
    elif bad=='regrant': es.append(dict(es[1],occurrence=4))
    elif bad=='inactive': es[-1]['active_before_observed']=False
    elif bad=='wrong_target_type': es[-1]['target_id']=True
    elif bad=='wrong_attack': es[-1]['attack_skill_id']=103404011
    elif bad=='count': es[-1].update(attack_count=2,attack_skill_id=10340101)
    elif bad=='grant_ref': es[-1]['grant_occurrence']=1
    elif bad=='fixed': es[0]['effects']['fixed_damage']=1
    elif bad=='imprint': es[0]['direct_effects']['imprint_observed']=True
    elif bad=='prior': es[0]['direct_effects']['previous_stack_hit']=1
    else: es[-1]['extra']=True
    with pytest.raises(ValueError): run(es,4,keys)


@pytest.mark.parametrize('pre',[1,1999,2000,2001,100000])
@pytest.mark.parametrize('actual',[1,1999,2000,2001])
def test_summon_cap(pre,actual,did=1034):
    out=imprint_run(prefix()+[spawn(3),ev(4,'summon_status',summon_id=7,max_hp=actual,hp=actual,buff_received=False,displacement_received=False,control_received=False,pre_cap_hp_observed=pre)])['observations'][-1]
    assert out['nominal_max_hp']==min(pre,2000) and out['hp_minus_nominal']==actual-min(pre,2000)
    assert not out['owner_inheritance_confirmed']
