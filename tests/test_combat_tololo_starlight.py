"""Observed second leap summon and rank-bound ultimate integration."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_springfield_tololo_support import scenario, replay


def event(n, kind, **kw):
    return dict(event=kind,occurrence=n,isolated_observed=True,**kw)


def fixture(stacks=3, operand=1):
    return dict(keys=[921025,92102501],summon_cap=2,events=[
        event(1,'battle_start',energy_after=3),event(2,'turn_start',turn=1),
        event(3,'action_end',action_id=1,energy_before=3,energy_after=2,instance_id=11,duration=2,advantage_observed=True),
        event(4,'active_hit',skill_id=10250502,target_id=91,hit_id=3,orbit_before=0,orbit_after=0,refraction_granted=0),
        event(5,'star_call',instance_id=11,target_id=91,phase='allied_turn_end',candidates=[dict(target_id=91,distance=7),dict(target_id=92,distance=1)],attack=1000,advantage_stacks=stacks,raw_operand=operand,observed_basis=1900,positive_damage_observed=True,orbit_before=0,orbit_after=1,refraction_granted=1)])


def calc(state,rank=6,mechanic='tololo_starlight_observations'):
    return resolve_doll_mechanics(revision='1216453',doll_id=1025,rank=rank,mechanic=mechanic,state=state)['result']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',range(4))
@pytest.mark.parametrize('operand',[None,0,1])
def test_star_call(rank,stacks,operand):
    s=fixture(stacks,operand)
    if rank==0:
        s['events'][3]['skill_id']=10250501
    original=deepcopy(s)
    r=calc(s,rank)
    d=r['events'][-1]['detail']
    assert r['energy']==2 and r['orbit']==1 and r['active_instances']==[11]
    assert d['exact_displayed_basis']==str(1300+600*int(stacks==3))
    assert d['exact_raw_operand_basis']==(None if operand is None else str(1300+600*operand))
    assert d['displayed_advantage_attack_percent']==5*stacks+10*int(stacks==3)
    assert not d['damage_scoring'] and s==original


@pytest.mark.parametrize('bad',['keys','cap','energy','duration','duplicate','wrong_mark','distance','phase','zero_damage','orbit','wrong_skill','refraction','removed','duplicate_hit','wrong_mark_remove','bad_operand','bad_observed','nearest'])
def test_invalid(bad):
    s=fixture()
    es=s['events']
    if bad=='keys':
        s['keys']=[921025]
    elif bad=='cap':
        s['summon_cap']=0
    elif bad=='energy':
        es[2]['energy_after']=1
    elif bad=='duration':
        es[2]['duration']=3
    elif bad=='duplicate':
        es.append(dict(es[-1],occurrence=6,orbit_before=1,orbit_after=2))
    elif bad=='wrong_mark':
        es[-1]['target_id']=92
    elif bad=='distance':
        es[-1]['candidates'][0]['distance']=8
    elif bad=='phase':
        es[-1]['phase']='enemy_turn_end'
    elif bad=='zero_damage':
        es[-1]['positive_damage_observed']=False
    elif bad=='orbit':
        es[-1]['orbit_after']=3
    elif bad=='wrong_skill':
        es[3]['skill_id']=10250101
    elif bad=='refraction':
        es[-1]['refraction_granted']=0
    elif bad=='removed':
        es.insert(4,event(5,'remove',instance_id=11))
        es[-1]['occurrence']=6
    elif bad=='duplicate_hit':
        es.append(dict(es[3],occurrence=6,orbit_before=1,orbit_after=1))
    elif bad=='wrong_mark_remove':
        es.append(event(6,'mark_remove',target_id=92))
    elif bad=='bad_operand':
        es[-1]['raw_operand']=2
    elif bad=='bad_observed':
        es[-1]['isolated_observed']=False
    else:
        es.pop(3)
    with pytest.raises(ValueError):
        calc(s)


def test_multi_instance_and_orbit_spend():
    s=fixture()
    es=s['events']
    es.append(event(6,'turn_start',turn=2))
    es.append(event(7,'energy_refresh',energy_before=2,energy_after=3))
    es.append(event(8,'action_end',action_id=2,energy_before=3,energy_after=2,instance_id=12,duration=2,advantage_observed=True))
    es.append(event(9,'action_end',action_id=3,energy_before=2,energy_after=2,instance_id=None,duration=None,advantage_observed=True))
    es.append(dict(es[4],occurrence=10,orbit_before=1,orbit_after=2))
    es.append(dict(es[4],occurrence=11,instance_id=12,orbit_before=2,orbit_after=3))
    es.append(event(12,'turn_start',turn=3))
    es.append(event(13,'remove',instance_id=11))
    es.append(dict(es[3],occurrence=14,hit_id=9,target_id=92,orbit_before=3,orbit_after=0,refraction_granted=3))
    r=calc(s)
    assert r['orbit']==0 and r['mark_target_id']==92 and r['active_instances']==[12]
    assert r['events'][-1]['detail']['refraction_granted']==3


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[0,2,3,5])
@pytest.mark.parametrize('killed',[False,True])
def test_ultimate(rank,count,killed):
    sid=10250401 if rank<3 else 10250402 if rank<6 else 10250403
    reduction=(2 if rank<3 else 3) if count>=3 else 0
    gain=int(rank==6 and killed)
    state=dict(skill_id=sid,own_buff_count=count,target_killed=killed,points_before=5,points_after_gain=5+gain,cooldown_after_cast=3,cooldown_after_effect=3-reduction,isolated_observed=True)
    r=calc(state,rank,'tololo_ultimate_cooldown_observations')
    assert r['cooldown_candidate_error']==r['point_candidate_error']==0
    assert r['nominal_damage_bonus_percent']==((15 if rank<3 else 30) if count>=3 else 0)
    assert not r['automatic_recast']
    s=scenario(6,rank)
    a=s['tololo']['events'][2]
    a['hit']['selection']['skill_id']=sid
    a.update(own_buff_count=count,target_killed=killed)
    # A killed target cannot trigger Talis; remove its attack and damage receipt.
    if killed:
        s['springfield']['state']['events']=s['springfield']['state']['events'][:4]
        s['springfield']['damage_receipts']=[]
    out=replay(s)
    assert out['hits'][0]['skill_id']==sid
    assert out['resource_by_unit'][2]['tololo']['points']==gain


@pytest.mark.parametrize('rank',range(7))
def test_ultimate_stability_candidate(rank):
    from test_combat_springfield_tololo_stacks import observation
    s=scenario(6,rank)
    s['tololo']['events'][2]['hit']['selection']['skill_id']=10250401 if rank<3 else 10250402 if rank<6 else 10250403
    s['tololo']['water_effect_observations']=[observation(stability_before=10,stability_after=4)]
    r=replay(s)
    candidate=r['hits'][0]['springfield_water_candidate']
    assert candidate['nominal_stability_damage']==4
    assert candidate['stability_candidates']['false_info_error']==0
