"""Shared Springfield health, Talis, overflow and resource observations."""
from copy import deepcopy
import pytest
from test_combat_springfield_talis import run, attack


def scenario(rank):
    sid = 10470401 if rank < 2 else 10470402 if rank < 5 else 10470403
    gain = 2 if rank < 2 else 3
    bid = 104704012 if rank < 5 else 104704032
    duration = 2 if rank < 5 else 3
    rate = 400 if rank == 6 else 200
    hit = attack(rank)
    del hit['occurrence']
    hit.update(provider_max_hp=6000, hp_before=900, hp_after=1000, heal_offered=6*rate, damage_basis_observed=6*rate)
    return dict(provider_id=1, allies=[dict(id=1,hp=2500,max_hp=3000),dict(id=2,hp=900,max_hp=1000)], point_cap=6, initial_points=6-gain, events=[
        dict(event='action_start',occurrence=1,action_id=1,extra_action=False),
        dict(event='talis',occurrence=2,receipt=dict(event='turn_start',turn=1)),
        dict(event='talis',occurrence=3,receipt=dict(event='summon',instance_id=7,target_id=91,distance=9,duration=duration,isolated_observed=True)),
        dict(event='friendship_grant',occurrence=4,recipient_id=1,instance_id=8,buff_id=bid,duration=duration,hp_before=2500,max_hp_before=3000,hp_after=5000,max_hp_after=6000,isolated_observed=True),
        dict(event='overflow_grant',occurrence=5,recipient_id=2,instance_id=9,isolated_observed=True),
        dict(event='talis',occurrence=6,receipt=hit),
        dict(event='overflow',occurrence=7,recipient_id=2,instance_id=9,receipt=dict(trigger='after_receiving_damage',isolated_heal_observed=True,effective_healer_attack=1000,hp_before=1000,hp_after=1000,max_hp=1000,heal_offered=50 if rank==0 else 150,record_before=0,record_after=50 if rank==0 else 150,display_attack_basis=1000,raw_attack_operand=None,raw_record_operand=None,observed_bonus_percent=None)),
        dict(event='skill_gain',occurrence=8,action_id=1,skill_id=sid,before=6-gain,after=6),
        dict(event='talis_self_heal',occurrence=9,action_id=1,instance_id=7,hp_before=5000,hp_after=6000,max_hp=6000,heal_offered=1200),
        dict(event='action_end',occurrence=10,action_id=1,before=6,after=0,extra_action_granted=True),
        dict(event='action_start',occurrence=11,action_id=2,extra_action=True),
        dict(event='action_end',occurrence=12,action_id=2,before=0,after=0,extra_action_granted=False),
        dict(event='friendship_expire',occurrence=13,recipient_id=1,instance_id=8,hp_before=6000,max_hp_before=6000,hp_after_removal=2500,max_hp_after=3000,hp_after_heal=3000,heal_offered=1000,provider_attack=1000,isolated_observed=True),
        dict(event='overflow_remove',occurrence=14,recipient_id=2,instance_id=9,isolated_observed=True)])


@pytest.mark.parametrize('rank',range(7))
def test_full_cycle(rank):
    s=scenario(rank)
    original=deepcopy(s)
    r=run(rank,s,'cycle')
    rows=r['observations']
    assert rows[3]['exact_max_hp_error']=='0'
    assert rows[3]['damage_reduction_permille']==(150 if rank>=5 else 0)
    assert rows[5]['receipt']['exact_damage_basis_error']=='0'
    assert rows[5]['receipt']['exact_hp_recovered']=='100'
    assert rows[6]['receipt']['exact_hp_recovered']=='0'
    assert rows[8]['exact_hp_recovered']=='1000'
    assert rows[9]['consumed']==6 and rows[9]['extra_action_buff_id']==503000
    assert rows[12]['exact_hp_recovered']=='500' and rows[12]['exact_overflow']=='500'
    assert r['final_allies']=={'1':{'hp':'3000','max_hp':'3000'},'2':{'hp':'1000','max_hp':'1000'}}
    assert r['final_points']==0 and not r['extra_action_pending'] and not r['active_friendship'] and not r['active_overflow']
    assert s==original


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('idx,key,value',[(3,'buff_id',1),(3,'duration',1),(3,'max_hp_before',3001),(3,'hp_after',7000),(7,'after',5),(9,'extra_action_granted',False),(10,'extra_action',False),(12,'instance_id',99),(12,'max_hp_after',3001),(12,'hp_after_heal',2999),(13,'instance_id',99)])
def test_reject_state_conflicts(rank,idx,key,value):
    s=scenario(rank)
    s['events'][idx][key]=value
    with pytest.raises(ValueError):run(rank,s,'cycle')


@pytest.mark.parametrize('idx,key,value',[(5,'provider_max_hp',3000),(5,'hp_before',899),(6,'hp_before',900),(6,'max_hp',1001)])
def test_heal_continuity(idx,key,value):
    s=scenario(6)
    s['events'][idx]['receipt'][key]=value
    with pytest.raises(ValueError):run(6,s,'cycle')


def test_overflow_no_grant():
    s=scenario(6)
    del s['events'][4]
    with pytest.raises(ValueError):run(6,s,'cycle')


def test_incomplete_cycle_retains_pending():
    s=scenario(6)
    s['events']=s['events'][:10]
    r=run(6,s,'cycle')
    assert r['extra_action_pending'] and r['active_friendship']=={'1':8}


def test_explicit_non_nominal_max_hp():
    s=scenario(6)
    s['events']=s['events'][:4]
    s['events'][3]['max_hp_after']=5500
    r=run(6,s,'cycle')
    assert r['observations'][-1]['exact_max_hp_error']=='-500'
