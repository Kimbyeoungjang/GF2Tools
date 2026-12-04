"""Explicit rank-bound Springfield Talis and water scalar comparisons."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics


def run(rank,state,mechanic='talis'):
    return resolve_doll_mechanics(revision='1216453',doll_id=1047,rank=rank,mechanic=f'springfield_{mechanic}_observations',state=state)['result']


def scenario(rank):
    return dict(provider_id=1,ally_ids=[1,2,3],skill_id=10470401 if rank<2 else 10470402 if rank<5 else 10470403,
                events=[dict(event='turn_start',occurrence=1,turn=1),dict(event='summon',occurrence=2,instance_id=7,target_id=91,distance=9,duration=2 if rank<5 else 3,isolated_observed=True)])


def attack(rank,occ=3,mode='counter'):
    rate=400 if rank==6 else 200
    return dict(event='attack',occurrence=occ,instance_id=7,target_id=91,recipient_id=2,trigger_id=occ,trigger=mode,trigger_element='water',active_attack=True,trigger_damage_observed=True,isolated_observed=True,provider_max_hp=3000,hp_before=900,hp_after=1000,max_hp=1000,heal_offered=rate*3,damage_basis_observed=rate*3,stability_before=5,stability_after=3 if rank==6 else 4)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('mode',['counter','support'])
def test_rank_limits(rank,mode):
    s=scenario(rank); limit=4 if rank==6 else 2
    s['events'] += [attack(rank,i+3,mode) for i in range(limit)]
    if rank<3 and mode=='support':
        with pytest.raises(ValueError):run(rank,s)
        return
    original=deepcopy(s); r=run(rank,s); row=r['observations'][-1]
    assert row['turn_counts'][mode]==limit and row['exact_damage_basis_error']=='0'
    assert row['exact_heal_offered_error']=='0' and row['exact_hp_recovered']=='100'
    assert row['exact_overflow']==str((1200 if rank==6 else 600)-100)
    assert row['stability_candidate_error']==0 and s==original
    s['events'].append(attack(rank,3+limit,mode))
    with pytest.raises(ValueError):run(rank,s)
    s['events'].insert(-1,dict(event='turn_start',occurrence=3+limit,turn=2));s['events'][-1]['occurrence']+=1
    assert run(rank,s)['observations'][-1]['turn_counts'][mode]==1


@pytest.mark.parametrize('rank',[3,4,5,6])
def test_separate_counters(rank):
    s=scenario(rank); limit=4 if rank==6 else 2
    s['events'] += [attack(rank,3+i,'support' if i%2 else 'counter') for i in range(limit*2)]
    assert run(rank,s)['observations'][-1]['turn_counts']==dict(counter=limit,support=limit)


@pytest.mark.parametrize('patch',[dict(target_id=92),dict(instance_id=8),dict(recipient_id=99),dict(trigger='other'),dict(trigger_element='fire'),dict(active_attack=False),dict(trigger_damage_observed=False),dict(isolated_observed=1),dict(provider_max_hp=0),dict(hp_after=999),dict(stability_after=6),dict(damage_basis_observed=-1)])
def test_invalid_support(patch):
    s=scenario(6);s['events'].append(attack(6,mode='support')|patch)
    with pytest.raises(ValueError):run(6,s)


def test_duplicate_trigger_and_removal():
    s=scenario(6);s['events'] += [attack(6),attack(6,4)|dict(trigger_id=3)]
    with pytest.raises(ValueError):run(6,s)
    s['events'][-1]=dict(event='remove',occurrence=4,instance_id=7,isolated_observed=True)
    assert run(6,s)['observations'][-1]['active_instance_id'] is None
    s['events'].append(attack(6,5))
    with pytest.raises(ValueError):run(6,s)


def retarget():
    return dict(event='retarget',occurrence=3,instance_id=7,dead_target_id=91,dead_target_hp=0,new_target_id=93,eligible_enemies=[dict(target_id=92,hp=100),dict(target_id=93,hp=200)],complete_eligible_observed=True,provider_attack=1250,splash_hits=[dict(target_id=92,distance=4,damage_offered=500)],isolated_observed=True)


@pytest.mark.parametrize('rank',range(7))
def test_retarget(rank):
    s=scenario(rank);e=retarget();s['events'].append(e)
    if rank<5:
        with pytest.raises(ValueError):run(rank,s)
        e['splash_hits']=[]
    r=run(rank,s)['observations'][-1];assert r['tracked_target_id']==93
    if rank>=5:assert r['splash_observations'][0]['exact_error']=='0'
    s['events'].append(attack(rank,4)|dict(target_id=91))
    with pytest.raises(ValueError):run(rank,s)
    s['events'][-1]['target_id']=93
    assert run(rank,s)['observations'][-1]['target_id']==93


@pytest.mark.parametrize('patch',[dict(dead_target_hp=1),dict(new_target_id=92),dict(complete_eligible_observed=False),dict(eligible_enemies=[dict(target_id=91,hp=100)]),dict(splash_hits=[dict(target_id=92,distance=5,damage_offered=500)]),dict(splash_hits=[dict(target_id=92,distance=4,damage_offered=500)]*2)])
def test_invalid_retarget(patch):
    s=scenario(6);s['events'].append(retarget()|patch)
    with pytest.raises(ValueError):run(6,s)


def test_no_eligible_target_and_explicit_remove():
    s=scenario(6);s['events'].append(retarget()|dict(new_target_id=None,eligible_enemies=[]))
    r=run(6,s)['observations'][-1];assert r['active_instance_id']==7 and r['tracked_target_id'] is None
    s['events'].append(dict(event='remove',occurrence=4,instance_id=7,isolated_observed=True))
    assert run(6,s)['observations'][-1]['active_instance_id'] is None


def water(rank,**patch):
    e=dict(occurrence=1,element='water',false_info_active=True,broken_before=True,talis_active=True,distance_to_tracked=3,out_of_turn=True,talis_debuff_stacks=3 if rank==6 else 0,base_stability_damage=4,stability_before=10,stability_after=4,observed_water_vulnerability_percent=None,observed_out_of_turn_bonus_percent=None)
    return dict(skill_id=10470501 if rank<4 else 10470502,events=[e|patch])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('broken',[True,False])
@pytest.mark.parametrize('element',['water','physical'])
def test_water_conditions(rank,broken,element):
    r=run(rank,water(rank,broken_before=broken,element=element),'water')['observations'][0]
    c=r['vulnerability_components_percent']
    assert c['false_info']==((10 if rank<4 else 20) if broken and element=='water' else 0)
    assert c['tracked_area']==(10 if rank>=3 and element=='water' else 0)
    assert c['talis_debuff']==(15 if rank==6 and element=='water' else 0)
    assert r['out_of_turn_candidate']['exact_percent']==str(40 if rank>=3 and element=='water' else 0)
    assert r['stability_candidates']['false_info_error']==0


@pytest.mark.parametrize('patch,expected',[(dict(distance_to_tracked=4),0),(dict(talis_active=False,distance_to_tracked=None),0),(dict(out_of_turn=False),10)])
def test_water_range_and_turn(patch,expected):
    r=run(6,water(6,**patch),'water')['observations'][0];assert r['vulnerability_components_percent']['tracked_area']==expected
    assert r['out_of_turn_candidate']['exact_percent']==('40' if patch.get('talis_active',True) and patch.get('out_of_turn',True) else '0')


def test_stability_floor():
    r=run(6,water(6,stability_before=2,stability_after=0),'water')['observations'][0]
    assert r['stability_candidates']==dict(base_error=0,false_info_error=0)


@pytest.mark.parametrize('patch',[dict(talis_debuff_stacks=4),dict(talis_active=False),dict(distance_to_tracked=None),dict(element='bad'),dict(broken_before=1),dict(stability_after=11)])
def test_invalid_water(patch):
    with pytest.raises(ValueError):run(6,water(6,**patch),'water')
