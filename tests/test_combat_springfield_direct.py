"""Rank-bound direct casts and observed healing/stability continuity."""
from copy import deepcopy
import pytest
from test_combat_springfield_talis import run


def scenario(rank, mode='ultimate', keys=()):
    sid = (10470401 if rank < 2 else 10470402 if rank < 5 else 10470403) if mode == 'ultimate' else (10470701 if rank == 0 else 10470702) if mode == 'heal' else (10470501 if rank < 4 else 10470502) if mode == 'info' else 10470101
    gain = (2 if rank < 2 else 3) if mode == 'ultimate' else 0 if mode == 'basic' else 1
    amount = (1000 if rank < 2 else 1200) if mode == 'ultimate' else (1000 if rank == 0 else 1300)
    stable = (2 if rank < 2 else 6) if mode == 'ultimate' else 3
    hits = [] if mode == 'heal' else [dict(target_id=91,distance_to_center=0,damage_basis_observed=800 if mode in ('ultimate','basic') else 1300 if rank < 4 else 1500,stability_before=10,stability_after=8 if mode in ('ultimate','basic') else 6)]
    if mode == 'ultimate':
        hits.append(dict(hits[0],target_id=92,distance_to_center=4 if rank >= 5 else 3))
    heals = []
    if mode in ('ultimate','heal'):
        recipients = [1,2] if mode == 'ultimate' or 921047 in keys else [2]
        for recipient in recipients:
            before = 2500 if recipient == 1 else 500
            maximum = 3000 if recipient == 1 else 1000
            offered = amount*115//100 if 204704 in keys and recipient == 2 else amount
            heals.append(dict(recipient_id=recipient,distance=None if mode=='ultimate' else 9,hp_before=before,hp_after=min(maximum,before+offered),max_hp=maximum,heal_offered=offered,stability_before=1,stability_after=min(10,1+stable+(2 if 204706 in keys else 0)),broken_before=True,isolated_observed=True))
    events = [dict(event='action_start',occurrence=1,action_id=1,extra_action=False),dict(event='direct_skill',occurrence=2,action_id=1,skill_id=sid,effective_attack=1000,center_id=2 if mode=='heal' else 91,center_distance=9,hits=hits,heals=heals,isolated_observed=True)]
    if gain:
        events.append(dict(event='skill_gain',occurrence=3,action_id=1,skill_id=sid,before=0,after=gain))
    events.append(dict(event='action_end',occurrence=4,action_id=1,before=gain,after=gain,extra_action_granted=False))
    return dict(provider_id=1,allies=[dict(id=1,hp=2500,max_hp=3000),dict(id=2,hp=500,max_hp=1000)],point_cap=6,initial_points=0,key_ids=list(keys),ally_stability=[dict(recipient_id=i,before=1,cap=10) for i in (1,2)],events=events)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('mode',['ultimate','heal','info','basic'])
def test_direct_skill(rank,mode):
    s=scenario(rank,mode,(204701,204702,204704,204705,204706))
    original=deepcopy(s)
    result=run(rank,s,'cycle')
    direct=result['observations'][1]['direct']
    assert all(h['exact_damage_basis_error']=='0' and h['stability_candidate_error']==0 for h in direct['hit_observations'])
    assert all(h['exact_key_heal_error']=='0' and h['stability_candidate_error']==0 for h in direct['heal_observations'])
    assert direct['nominal_pull_distance']==(3 if mode=='ultimate' else 0)
    assert s==original


@pytest.mark.parametrize('rank',range(7))
def test_leap_heals_multiple(rank):
    s=scenario(rank,'heal',(921047,))
    r=run(rank,s,'cycle')
    assert len(r['observations'][1]['direct']['heal_observations'])==2
    s['key_ids']=[]
    with pytest.raises(ValueError):run(rank,s,'cycle')


@pytest.mark.parametrize('field,value',[('skill_id',10470401),('center_distance',10),('action_id',2),('isolated_observed',1),('center_id',99),('hits',[]),('heals',[])])
def test_invalid_direct(field,value):
    s=scenario(6)
    s['events'][1][field]=value
    with pytest.raises(ValueError):run(6,s,'cycle')


@pytest.mark.parametrize('field,value',[('hp_before',499),('stability_before',0),('stability_after',11),('broken_before',1),('distance',0),('recipient_id',99)])
def test_invalid_heal(field,value):
    s=scenario(6)
    s['events'][1]['heals'][1][field]=value
    with pytest.raises(ValueError):run(6,s,'cycle')


@pytest.mark.parametrize('field,value',[('target_id',91),('distance_to_center',5),('stability_after',11),('damage_basis_observed',-1)])
def test_invalid_hit(field,value):
    s=scenario(6)
    s['events'][1]['hits'][1][field]=value
    with pytest.raises(ValueError):run(6,s,'cycle')


def test_gain_binding():
    s=scenario(6)
    s['events'][2].update(skill_id=10470502,after=1)
    with pytest.raises(ValueError):run(6,s,'cycle')
    s=scenario(6)
    del s['events'][2]
    with pytest.raises(ValueError):run(6,s,'cycle')


@pytest.mark.parametrize('rank',range(7))
def test_insight_range(rank):
    s=scenario(rank)
    s['events'][:0]=[dict(event='talis',occurrence=1,receipt=dict(event='turn_start',turn=1)),dict(event='insight_grant',occurrence=2,buff_id=301502,isolated_observed=True)]
    s['events'][3]['center_distance']=10
    s['events'].insert(4,dict(event='talis',occurrence=5,receipt=dict(event='summon',instance_id=7,target_id=91,distance=10,duration=2 if rank<5 else 3,isolated_observed=True,insight_active=True)))
    for i,e in enumerate(s['events'],1):
        e['occurrence']=i
    r=run(rank,s,'cycle')
    assert r['insight_active'] and r['observations'][1]['nominal_duration']==2
    s['allies'][0]['hp']=2400
    with pytest.raises(ValueError):run(rank,s,'cycle')


def test_insight_removal_and_external_stability():
    s=scenario(6,'basic')
    s['events'][:0]=[dict(event='talis',occurrence=1,receipt=dict(event='turn_start',turn=1)),dict(event='insight_grant',occurrence=2,buff_id=301502,isolated_observed=True),dict(event='insight_remove',occurrence=3,buff_id=301502,isolated_observed=True),dict(event='external_stability',occurrence=4,recipient_id=2,before=1,after=8)]
    for i,e in enumerate(s['events'],1):
        e['occurrence']=i
    r=run(6,s,'cycle')
    assert not r['insight_active'] and r['final_ally_stability']['2']['value']==8
    s['events'][3]['before']=0
    with pytest.raises(ValueError):run(6,s,'cycle')


@pytest.mark.parametrize('before_direct',[True,False])
@pytest.mark.parametrize('target',[91,92])
def test_summon_binding(before_direct,target):
    s=scenario(6)
    s['events'].insert(0,dict(event='talis',occurrence=1,receipt=dict(event='turn_start',turn=1)))
    s['events'].insert(2 if before_direct else 3,dict(event='talis',occurrence=1,receipt=dict(event='summon',instance_id=7,target_id=target,distance=9,duration=3,isolated_observed=True)))
    for i,e in enumerate(s['events'],1):
        e['occurrence']=i
    if target==92:
        with pytest.raises(ValueError):run(6,s,'cycle')
    else:
        assert run(6,s,'cycle')['observations'][-1]['direct_summon_link_observed']
