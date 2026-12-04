"""Shared key loadout and explicit recast/imprint continuity."""
from copy import deepcopy

import pytest

from test_combat_klukai_acid import calc, event
from test_combat_klukai_chain import target, chain_state


def run(s,rank=6):
    return calc(s,rank,'klukai_key_cycle_observations')


def obs(n,kind,turn=1,**kw):
    return event(n,kind,turn=turn,**kw)


def cast(n,rank=6,narrow=True,**kw):
    sid = (10520401 if rank<3 else 10520402 if rank<6 else 10520403)+10*narrow
    e = obs(n,'drift_cast',action_id=1,skill_id=sid,hit_count=2,kill_count=2 if rank<3 else 0,boss_hit=False,
            hit_list_complete=True,recast_of=None,recast_permission_observed=False,cooldown_before=0,cooldown_after=3,
            imprint_consumed=False,observed_imprint_bonus_percent=0)
    e.update(kw)
    return e


def fixture(rank=6,narrow=True):
    keys = [205202,901052]+([205205] if narrow else [])
    return dict(chain=dict(keys=keys,targets=[target(91),target(92),target(93),target(94)],events=[]),initial_counter=0,initial_cooldown=0,
                events=[obs(1,'imprint_turn_start',points=6,point_cap=6,prepared_observed=True),
                        cast(2,rank,narrow,imprint_consumed=True,observed_imprint_bonus_percent=10),
                        cast(3,rank,narrow,recast_of=2,recast_permission_observed=True,cooldown_before=3)])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('narrow',[False,True])
def test_recast(rank,narrow):
    s = fixture(rank,narrow)
    old = deepcopy(s)
    r = run(s,rank)
    a,b = [e['detail'] for e in r['events'][1:]]
    assert a['narrowed_bonus_percent']==(40 if rank==6 else 20) if narrow else a['narrowed_bonus_percent']==0
    assert a['nominal_imprint_bonus_percent']==10 and b['nominal_imprint_bonus_percent']==0
    assert a['recast_available'] and not b['recast_available'] and r['pending_recast'] is None
    assert r['final_cooldown']==3 and not r['damage_scoring'] and s==old
    assert a['fieldwide_acid_toxic_trigger_candidate']==(rank==6)


@pytest.mark.parametrize('field,value',[('recast_of',1),('recast_of',True),('action_id',2),('recast_permission_observed',False),('cooldown_before',0),('turn',2),('skill_id',10520403),('imprint_consumed',True)])
def test_recast_invalid(field,value):
    s=fixture()
    s['events'][2][field]=value
    with pytest.raises(ValueError):
        run(s)


def test_third_cast():
    s=fixture()
    s['events'].append(cast(4,recast_of=2,recast_permission_observed=True,cooldown_before=3))
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('rank',range(7))
def test_single_and_boss(rank):
    s=fixture(rank)
    s['events']= [cast(1,rank,hit_count=1,kill_count=0,boss_hit=True)]
    d=run(s,rank)['events'][0]['detail']
    assert d['single_target_key_bonus_percent']==30 and d['recast_available']==(rank>=3)
    s['events'][0]['hit_list_complete']=False
    d=run(s,rank)['events'][0]['detail']
    assert d['single_target_key_bonus_percent'] is None and d['hit_count_bonus_percent'] is None


def test_close_and_cooldown():
    s=fixture()
    s['events'].pop()
    s['events'] += [obs(3,'close_recast',cast_occurrence=2,action_id=1),obs(4,'cooldown_observation',turn=2,cooldown_before=3,cooldown_after=0),cast(5,turn=2,action_id=2)]
    assert run(s)['pending_recast']==dict(cast_occurrence=5,action_id=2)
    s['events'][3]['cooldown_before']=2
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('rank',range(7))
def test_resource_and_keys(rank):
    s=fixture(rank)
    s['chain']['keys']=[205201,205204,205206,901052]
    s['chain']['targets']=[target(91)]
    s['initial_counter']=1
    s['initial_cooldown']=3
    s['events']=[obs(1,'resource',trigger='single_enemy_turn_start',source_id=1,observed_gain=2,counter_after=0,cooldown_after=2 if rank<2 else 1,enemy_count=1),
                 obs(2,'resource',trigger='ally_support_attack',source_id=2,observed_gain=1,counter_after=1,cooldown_after=2 if rank<2 else 1,enemy_count=None)]
    r=run(s,rank)
    assert r['events'][0]['detail']['single_enemy_acid_grant_candidate'] and r['final_counter']==1
    assert r['events'][0]['detail']['cooldown_error']==0 and r['events'][1]['detail']['gain_error']==0
    s['events'][0]['enemy_count']=2
    with pytest.raises(ValueError):
        run(s,rank)


def test_shared_key_limit():
    s=fixture()
    s['chain']['keys'] += [205201,205204]
    with pytest.raises(ValueError):
        run(s)


def test_imprint_other_skill():
    s=fixture()
    s['events']=[s['events'][0],obs(2,'imprint_attack',source_id=2,skill_id=10520502,area_observed=True,imprint_consumed=True,observed_imprint_bonus_percent=9),cast(3)]
    r=run(s)
    assert r['events'][1]['detail']['imprint_error']==-1 and r['events'][2]['detail']['nominal_imprint_bonus_percent']==0


def test_chain_death_and_collision():
    s=fixture()
    s['chain']=chain_state()
    s['events']=[obs(4,'imprint_turn_start',points=6,point_cap=6,prepared_observed=False)]
    assert run(s)['chain']['exact_observed_burst_applied_total']=='1200'
    s['events'][0]['occurrence']=3
    with pytest.raises(ValueError):
        run(s)
    s['events'][0]['occurrence']=5
    s['chain']['events'].append(event(4,'provider_death'))
    with pytest.raises(ValueError):
        run(s)


def test_imprint_unobserved_no_fabrication():
    s=fixture()
    s['events']=[obs(1,'imprint_turn_start',points=6,point_cap=6,prepared_observed=False),cast(2)]
    r=run(s)
    assert not r['events'][0]['detail']['preparation_matches'] and r['events'][1]['detail']['nominal_imprint_bonus_percent']==0


def test_imprint_turn_duplicate():
    s=fixture()
    s['events']=[s['events'][0],obs(2,'imprint_turn_start',points=6,point_cap=6,prepared_observed=True)]
    with pytest.raises(ValueError):
        run(s)


def test_no_unrelated_attack_during_recast():
    s=fixture()
    s['events'][2]=obs(3,'imprint_attack',source_id=3,skill_id=10520502,area_observed=True,imprint_consumed=False,observed_imprint_bonus_percent=0)
    with pytest.raises(ValueError):
        run(s)


def test_late_imprint_start():
    s=fixture()
    s['events']=[cast(1,hit_count=1),obs(2,'imprint_turn_start',points=6,point_cap=6,prepared_observed=True)]
    with pytest.raises(ValueError):
        run(s)


def test_resource_mismatch_preserved():
    s=fixture()
    s['chain']['keys']=[205204]
    s['initial_cooldown']=3
    s['events']=[obs(1,'resource',trigger='ally_support_attack',source_id=1,observed_gain=0,counter_after=0,cooldown_after=2,enemy_count=None),
                 obs(2,'cooldown_observation',cooldown_before=2,cooldown_after=0),cast(3,narrow=False)]
    r=run(s)
    assert r['events'][0]['detail']['gain_error']==-1 and r['events'][0]['detail']['cooldown_error']==-1
    assert r['events'][1]['detail']['cooldown_before']==2


@pytest.mark.parametrize('narrow',[False,True])
def test_rank6_linked_forced_burst(narrow):
    from test_combat_klukai_chain import burst, dist, hit
    s=fixture(6,narrow)
    s['chain']['targets']=[target(91,toxic=True)]
    s['events'].pop()
    s['events'][1].update(hit_count=1,boss_hit=True)
    e=burst(3,91,None,[dist(91,0)],[hit(91,1000,500)],[91])
    e.update(trigger='forced',skill_id=10520413 if narrow else 10520403,source_id=2)
    s['chain']['events']=[e]
    r=run(s)
    assert r['linked_drift_bursts']==[dict(cast_occurrence=2,burst_occurrence=3,target_id=91)]
    assert r['chain']['exact_observed_burst_applied_total']=='500'
    e['source_id']=1
    with pytest.raises(ValueError):
        run(s)


def test_single_enemy_count_crosscheck():
    s=fixture()
    s['chain']['keys']=[205201]
    s['chain']['targets']=[target(91),target(92)]
    s['events']=[obs(1,'resource',trigger='single_enemy_turn_start',source_id=1,observed_gain=2,counter_after=2,cooldown_after=0,enemy_count=1)]
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('rank',range(7))
def test_narrow_active_support(rank):
    s=fixture(rank)
    s['events']=[]
    s['chain']['targets']=[target(91,toxic=True)]
    s['chain']['events']=[event(1,'active_support',target_id=91,source_id=1,skill_id=cast(2,rank)['skill_id'],base_damage=1000,observed_damage=1300,confirmed_no_overlap=True)]
    assert run(s,rank)['chain']['events'][0]['detail']['nominal_bonus_percent']==(30 if rank>=5 else 0)
    s['chain']['keys'].remove(205205)
    with pytest.raises(ValueError):
        run(s,rank)


def test_hit_count_exceeds_alive_roster():
    s=fixture()
    s['chain']['targets']=[target(91)]
    with pytest.raises(ValueError):
        run(s)
