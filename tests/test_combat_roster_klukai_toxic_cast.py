"""Isolated toxic cast direct bonus and explicit forced burst in ranked routes."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_klukai_toxic import enable
from test_combat_roster_klukai_lifecycle import basic
from test_combat_roster_acid_support import unit
from test_combat_roster_klukai_drift import replay


def scenario(rank=5,turns=2,stacks=2,duration=0,forced=800):
    d=enable(basic(turns,stacks=stacks,duration=2 if stacks else 0,mode='none'),duration)
    k=d['templates'][0]
    other=unit(1052,10520703 if rank==5 else 10520702,rank,element='acid',attack_type='area')
    k.update(rank=rank,actions=other['actions'])
    k['resource']['initial_cooldowns']+=other['resource']['initial_cooldowns']
    k['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']=dict(forced_damage=forced,
        assume_center_hit_final_damage=True,assume_rank5_pregrant_from_tracked_acid=True,
        assume_additive_bonus_excluded=True,assume_posthit_force_retains_toxic_no_callbacks=True)
    return d


def ranked(d):
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert d==old
    return row,replay(d,row)


@pytest.mark.parametrize('rank,stacks,toxic,bonus,pregrant',[
    (3,0,0,0,False),(3,2,0,0,False),(4,0,2,30,False),(5,0,0,0,False),
    (5,2,0,30,True),(5,0,2,30,True)])
def test_conditional_bonus(rank,stacks,toxic,bonus,pregrant):
    row,r=ranked(scenario(rank,1,stacks,toxic))
    h=r['hits'][0]; event=r['klukai_nominal_toxic_events'][0]
    assert h['skill_multiplier']==Decimal('1.1' if rank==5 else '.9')
    assert event['damage_bonus_percent']==bonus and event['pregrant']==pregrant
    assert h['mechanic_receipt']['nominal_damage_bonus_percent']==bonus
    assert r['nominal_toxic_burst_total']==800 and r['nominal_acid_tick_total']==0
    assert row['expected_damage']==r['expected_total']['after']+800
    assert row['unit_damage'][1]['after']==row['expected_damage']
    assert row['unit_damage'][1]['hits']==1
    assert row['mechanic_coverage']['klukai_nominal_toxic_cast']
    assert len(r['klukai_nominal_counter_events'])==1


def test_two_turn_lifecycle():
    row,r=ranked(scenario(3))
    assert [x['damage_bonus_percent'] for x in r['klukai_nominal_toxic_events'] if x['cause']=='toxic_cast']==[0,30]
    assert [t['nominal_toxic_burst_damage'] for t in row['best_turns']]==[800,800]
    assert r['nominal_toxic_burst_total']==1600
    assert r['nominal_acid_tick_total']==480
    assert row['expected_damage']==r['expected_total']['after']+2080
    assert row['expected_damage']==sum(t['expected_damage'] for t in row['best_turns'])
    assert len(set(x['cast_occurrence'] for x in r['klukai_nominal_toxic_bursts']))==2


def test_zero_damage_and_other_skill_no_bonus():
    d=scenario(forced=0)
    k=d['templates'][0]
    a=unit(1052,10520101,5)['actions'][0];a['id']='normal'
    k['actions'].append(a)
    row,r=ranked(d)
    assert r['nominal_toxic_burst_total']==0
    assert all(x['assumed_damage']==0 for x in r['klukai_nominal_toxic_bursts'])
    # Force the toxic cast unavailable after turn one, then check normal attack.
    k['actions'][0]['candidate']['cooldown_on_use']=3
    row,r=ranked(d)
    assert [x['mechanic_receipt']['nominal_damage_bonus_percent'] for x in r['hits'] if 'mechanic_receipt' in x]==[30]
    assert len(r['klukai_nominal_toxic_bursts'])==1


def test_rank_changes_and_budget():
    d=scenario()
    l=unit(1041,10410101);l['actions'][0]['events'][0]['hit']['panel']['attack']=2000
    d['pool'].append(1041);d['templates'].append(l)
    r=search_roster(**d)
    assert r['ranking'][0]==[1052],r['ranking']
    assert search_roster(**d,path_budget=4,path_strategy='adaptive')['ranking']==r['ranking']
    d['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']['forced_damage']=0
    assert search_roster(**d)['ranking'][0]==[1041]


@pytest.mark.parametrize('fault',['negative','bool','assumption','rank','element','type','multi','missing'])
def test_invalid(fault):
    d=scenario(); k=d['templates'][0]; a=k['actions'][0];c=k['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']
    if fault=='negative':c['forced_damage']=-1
    if fault=='bool':c['forced_damage']=True
    if fault=='assumption':c['assume_center_hit_final_damage']=False
    if fault=='rank':k['rank']=2
    if fault=='element':a['events'][0]['hit']['element']='physical'
    if fault=='type':a['events'][0]['hit']['attack_type']='single'
    if fault=='multi':a['events']*=2
    if fault=='missing':k['actions']=[unit(1052,10520101,5)['actions'][0]]
    with pytest.raises(ValueError):search_roster(**d)


def test_account_panel():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    d=scenario(3,1);d.pop('pool')
    k=d['templates'][0];k['resource'].pop('key_ids')
    e=k['actions'][0]['events'][0];e['hit']['panel']=None;e['hit_observations']=[key_obs()]
    _,session,_=account_data();session['panel']['private_results']={1052:session['panel']['private_results'][1051]}
    b=synthetic(1052,3,None);b.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    assert row['panel_coverage'][0]['hit_templates']==1
    r=replay(d,row);assert row['expected_damage']==r['expected_total']['after']+800
