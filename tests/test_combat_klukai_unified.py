"""Unified Klukai life, passive, and fieldwide cast receipts."""
from copy import deepcopy

import pytest

from test_combat_klukai_acid import calc, event
from test_combat_klukai_chain import target, dist, loss, hit
from test_combat_klukai_key_cycle import cast, obs


def direct(n, source, sid, i, before, after):
    return event(n,'direct_attack',source_id=source,skill_id=sid,hits=[dict(target_id=i,**loss(before,after))])


def tick(n,i,before,after,stacks=3,trigger='fieldwide',source=1):
    return event(n,'acid_tick',target_id=i,trigger=trigger,source_id=source,attack='1000.125',stacks_observed=stacks,observed_basis=None,**loss(before,after))


def fixture():
    chain = dict(keys=[205205,921052],passive_initial=dict(zeal=4,tusk_counter=0),
                 targets=[target(91,1000,True,3),target(92,1000,False,2),target(93,1000,True)],events=[
                     tick(2,91,1000,520),tick(3,92,1000,680,2),
                     event(4,'burst',target_id=91,source_id=1,trigger='forced',skill_id=10520413,attack=1000,
                           candidates=[dist(91,0),dist(92,3),dist(93,5)],hits=[hit(91,520,420)],grants=[],parent_occurrence=None,
                           candidate_list_complete=True,survival_grants=[]),
                     direct(5,1,10520413,91,420,320),event(6,'zeal_gain',source_occurrence=5,zeal_after=5),
                     event(7,'acid_grant',target_id=91,source_occurrence=5,stacks_after=5),
                     event(8,'tusk_counter',source_occurrence=2,counter_after=1),
                     event(9,'tusk_counter',source_occurrence=3,counter_after=2),
                     event(10,'tusk_attack',source_occurrence=5,child_skill_id=105209081,attack='1000.125',counter_observed=2,
                           candidates=[dist(91,1),dist(92,2),dist(93,3)],hits=[hit(91,320,220),hit(92,680,580),hit(93,1000,900)])])
    return dict(chain=chain,initial_counter=0,initial_cooldown=0,events=[cast(1,hit_count=1,kill_count=0,boss_hit=True),
                    obs(11,'close_recast',cast_occurrence=1,action_id=1)])


def run(s,rank=6):
    return calc(s,rank,'klukai_key_cycle_observations')


def test_unified():
    s=fixture()
    old=deepcopy(s)
    r=run(s)
    c=r['chain']
    assert s==old
    assert c['exact_direct_applied_total']=='100' and c['exact_acid_tick_applied_total']=='800'
    assert c['exact_tusk_applied_total']=='300' and c['exact_observed_burst_applied_total']=='100'
    assert c['exact_own_observed_applied_total']=='1300' and c['final_zeal']==5 and c['final_tusk_counter']==2
    assert c['events'][0]['detail']['leap_display_candidate']['exact_basis']=='24003/50'
    assert c['events'][-1]['detail']['hits'][0]['exact_basis']=='24003/20'
    assert c['targets'][91]['hp']=='220' and c['targets'][91]['acid_stacks']==5
    assert r['linked_drift_direct_attacks'][0]['target_ids']==[91]
    f=r['fieldwide_observation_comparison'][0]
    assert f['precast_acid_ids']==[91,92] and f['observed_acid_tick_ids']==[91,92]
    assert f['precast_acid_without_tick']==[] and f['precast_toxic_without_burst']==[93]
    assert not f['coverage_confirmed'] and not f['activation_snapshot_confirmed']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('leap',[False,True])
def test_rank_tick_and_grant(rank,leap):
    sid=10520501 if rank<4 else 10520502
    s=dict(keys=[921052] if leap else [],passive_initial=dict(zeal=3,tusk_counter=0),targets=[target(91,1000,False,1)],events=[
        direct(1,9,sid,91,1000,900),event(2,'zeal_gain',source_occurrence=1,zeal_after=4),
        event(3,'acid_grant',target_id=91,source_occurrence=1,stacks_after=2 if rank<2 else 3),
        tick(4,91,900,800,2 if rank<2 else 3,'action_end')])
    r=calc(s,rank,'klukai_chain_observations')
    d=r['events'][-1]['detail']
    assert d['leap_display_candidate']['exact_permille']==str((2 if rank<2 else 3)*(120+40*leap))
    assert d['outgoing_acid_bonus_percent']==20 and not d['outgoing_bonus_applied']
    assert r['exact_own_observed_applied_total']=='200'


@pytest.mark.parametrize('index,field,value',[(0,'stacks_observed',2),(0,'source_id',99),(0,'hp_before',999),(0,'trigger','bad'),
    (2,'source_id',99),(3,'source_id',99),(3,'skill_id',10520403),(4,'source_occurrence',2),(4,'zeal_after',6),
    (5,'source_occurrence',2),(5,'stacks_after',6),(6,'source_occurrence',4),(6,'counter_after',2),
    (7,'source_occurrence',2),(8,'counter_observed',1),(8,'source_occurrence',2),(8,'child_skill_id',105209082)])
def test_invalid(index,field,value):
    s=fixture()
    s['chain']['events'][index][field]=value
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('field,value',[('hit_count',2),('kill_count',1)])
def test_cast_counts(field,value):
    s=fixture()
    s['events'][0][field]=value
    with pytest.raises(ValueError):
        run(s)


def test_tusk_unknown_target():
    s=fixture()
    e=s['chain']['events'][-1]
    e['candidates'][-1]['target_id']=94
    e['hits'][-1]['target_id']=94
    with pytest.raises(ValueError):
        run(s)


def test_death_chain_from_acid():
    s=fixture()
    s['chain']['events']=[tick(2,91,1000,0),event(3,'burst',target_id=91,source_id=3,trigger='death',skill_id=None,attack=1000,
        candidates=[dist(91,0),dist(92,3),dist(93,5)],hits=[hit(92,1000,900)],grants=[92],parent_occurrence=2,candidate_list_complete=True,survival_grants=[])]
    r=run(s)
    assert r['chain']['exact_own_observed_applied_total']=='1100'
    assert r['chain']['targets'][91]['acid_stacks']==0 and r['chain']['all_observed_deaths_resolved']
    assert r['fieldwide_observation_comparison'][0]['precast_acid_without_tick']==[92]
    assert r['fieldwide_observation_comparison'][0]['precast_toxic_without_burst']==[91,93]


def test_no_leap():
    s=fixture()
    s['chain']['keys'].remove(921052)
    with pytest.raises(ValueError):
        run(s)


def test_next_cast_no_late_link():
    s=fixture()
    s['chain']['events']=[tick(3,91,1000,900)]
    s['events'][1]=cast(2,recast_of=1,recast_permission_observed=True,cooldown_before=3,hit_count=1,boss_hit=True)
    with pytest.raises(ValueError,match='다음 결전기 이후'):
        run(s)
    s['chain']['events'][0]['source_id']=2
    assert run(s)['fieldwide_observation_comparison'][1]['observed_acid_tick_ids']==[91]


def test_external_loss_excluded():
    s=fixture()
    s['chain']['events'].append(event(12,'external_loss',target_id=93,**loss(900,800)))
    r=run(s)['chain']
    assert r['exact_own_observed_applied_total']=='1300' and r['targets'][93]['hp']=='800'


def test_direct_kill_pending():
    s=fixture()
    s['chain']['events']=[direct(2,1,10520413,91,1000,0)]
    s['events'][0]['kill_count']=1
    r=run(s)['chain']
    assert r['pending_deaths']=={91:2} and r['exact_own_observed_applied_total']=='1000'
    assert not r['all_observed_deaths_resolved']


def test_zero_damage_not_source():
    s=fixture()
    s['chain']['events']=[direct(2,1,10520413,91,1000,1000),event(3,'zeal_gain',source_occurrence=2,zeal_after=5)]
    with pytest.raises(ValueError,match='선행 액티브'):
        run(s)


def test_no_retroactive_zeal():
    s=fixture()
    r=run(s)['chain']['events']
    assert r[0]['detail']['zeal']==4 and r[-1]['detail']['zeal_before']==5


def test_partial_hit_list():
    s=fixture()
    s['events'][0]['hit_count']=2
    s['events'][0]['hit_list_complete']=False
    r=run(s)
    assert not r['linked_drift_direct_attacks'][0]['declared_hit_count_matches']
    assert r['events'][0]['detail']['hit_count_bonus_percent'] is None
