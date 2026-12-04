"""Opt-in single-target toxic lifecycle on the common roster path."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_klukai_lifecycle import basic, lifecycle
from test_combat_roster_klukai_drift import scenario, replay


def enable(d, duration=0):
    k=next(t for t in d['templates'] if t['doll_id']==1052)
    k['klukai_counter']['strong_acid']['toxic_lifecycle']=dict(initial_duration=duration,
        assume_drift_primary_grants=True,assume_tick_then_toxic_grant_then_duration=True,
        assume_single_surviving_target_no_other_toxic_effects=True)
    return d


def test_initial_toxic_expiry_and_ticks():
    d=enable(basic(),2)
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert d==old
    assert [x['assumed_damage'] for x in r['klukai_nominal_acid_ticks']]==[240,360,480]
    assert [x['duration_after'] for x in r['klukai_nominal_toxic_events']]==[1,0]
    assert [x['stacks_after'] for x in r['klukai_nominal_toxic_events']]==[3,4]
    assert row['expected_damage']==r['expected_total']['after']+1080
    assert [t['klukai_acid'][1]['toxic_duration'] for t in row['best_turns']]==[2,1,0,0]
    assert row['mechanic_coverage']['klukai_nominal_toxic_lifecycle']


@pytest.mark.parametrize('rank,buff',[(3,340702),(4,340702),(5,340703)])
@pytest.mark.parametrize('boss',[False,True])
def test_primary_grants_once(rank,buff,boss):
    d=scenario(rank,boss)
    k=d['templates'][0]
    k['klukai_counter']=dict(initial_counter=0,assume_positive_hits=True)
    d=enable(lifecycle(d,turns=2,stacks=0,duration=0))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    events=r['klukai_nominal_toxic_events']
    assert [e['cause'] for e in events]==['drift_primary','target_action_end','drift_primary']
    assert all(e['buff_id']==buff for e in events)
    assert [e['duration_after'] for e in events]==[2,1,2]
    assert r['nominal_acid_tick_total']==120
    assert row['expected_damage']==r['expected_total']['after']+120


def test_empty_acid_and_toxic_grants():
    d=enable(basic(2,stacks=0,duration=0),1)
    row=search_roster(**d)['results'][0]
    r=replay(d,row)
    assert r['nominal_acid_tick_total']==0
    assert r['klukai_nominal_acid_states'][1]['stacks']==1
    assert r['klukai_nominal_acid_states'][1]['duration']==1
    assert r['klukai_nominal_toxic_events'][0]['stacks_before']==0


def test_cap_and_no_final_boundary():
    d=enable(basic(2,stacks=15,duration=2),2)
    r=replay(d,search_roster(**d)['results'][0])
    assert r['nominal_acid_tick_total']==1800
    assert r['klukai_nominal_toxic_events'][0]['stacks_after']==15
    assert len(r['klukai_nominal_toxic_events'])==1


@pytest.mark.parametrize('fault',['duration','bool','order','scope','rank','no_lifecycle'])
def test_invalid(fault):
    d=enable(basic(2),2)
    k=d['templates'][0];a=k['klukai_counter']['strong_acid'];t=a['toxic_lifecycle']
    if fault=='duration':t['initial_duration']=3
    if fault=='bool':t['initial_duration']=True
    if fault=='order':t['assume_tick_then_toxic_grant_then_duration']=False
    if fault=='scope':t['assume_single_surviving_target_no_other_toxic_effects']=False
    if fault=='rank':k['rank']=2
    if fault=='no_lifecycle':a.pop('lifecycle');a['assume_same_turn_no_enemy_actions']=True
    with pytest.raises(ValueError):search_roster(**d)


def test_refresh_before_expiry():
    d=enable(basic(2,stacks=5,duration=1),1)
    row=search_roster(**d)['results'][0]
    r=replay(d,row)
    assert r['nominal_acid_tick_total']==600
    assert r['klukai_nominal_acid_states'][1]['stacks']==6
    assert r['klukai_nominal_acid_states'][1]['duration']==1
    assert len(row['best_turns'][1]['klukai_toxic_events'])==1
    assert not row['best_turns'][0]['klukai_toxic_events']


def test_toggle_ranking():
    from test_combat_roster_acid_support import unit
    d=enable(basic(4,mode='none'),2)
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=1300
    d['pool'].append(1041)
    d['templates'].append(l)
    r=search_roster(**d)
    assert r['ranking'][0]==[1052],r['ranking']
    d['templates'][0]['klukai_counter']['strong_acid'].pop('toxic_lifecycle')
    assert search_roster(**d)['ranking'][0]==[1041]
