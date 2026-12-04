"""Nominal Klukai counter enables legal actions in the shared roster search."""
from copy import deepcopy
import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_klukai_drift import scenario, replay
from test_combat_roster_acid_support import unit, scenario as support_scenario
from test_combat_roster_search import account_data
from test_team_account import synthetic
from test_integrated_search import key_obs


def config(rank=3, initial=2, cooldown=2):
    d=scenario(rank)
    k=d['templates'][0]
    k['klukai_counter']=dict(initial_counter=initial,assume_positive_hits=True)
    k['resource']['initial_cooldowns'][0]['remaining']=cooldown
    m=unit(1051,10510501,element='acid',attack_type='area')
    d.update(pool=[1051,1052],team_size=2,templates=[m,k])
    return d


@pytest.mark.parametrize('rank,cd',[(0,1),(1,1),(2,2),(3,2),(4,2),(5,2)])
def test_ally_unlocks_drift(rank,cd):
    d=config(rank,cooldown=cd)
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert d==old and row['status']=='ranked',row
    assert [a['action_id'] for a in row['best_orders'][0]]==['1051:basic','1052:basic']
    r=replay(d,row)
    events=r['klukai_nominal_counter_events']
    assert [e['cause'] for e in events]==['ally_acid_damage','own_active_damage']
    assert events[0]['cooldown_after']==0 and events[0]['thresholds']==1
    assert events[0]['extra_acid_grant_candidate']==(rank>=2)
    assert row['best_turns'][0]['klukai_counter'][2]['counter']==1
    assert r['expected_total']['after']==row['expected_damage']
    d['templates'][1].pop('klukai_counter')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_basic_and_non_acid_do_not_unlock():
    d=config()
    d['templates'][0]=unit(1051,10510101)
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'
    d=config(initial=0)
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_rank_one_insufficient_reduction():
    assert search_roster(**config(1,cooldown=2))['results'][0]['status']=='no_complete_path'


def test_counter_persists_and_turn_key():
    d=config(initial=1,cooldown=2)
    k=d['templates'][1]
    k['resource']['key_ids']=[205201]
    k['actions'][0]['candidate']['cooldown_on_use']=2
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=False,buffs_tick=False,external_gains=[]))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    events=replay(d,row)['klukai_nominal_counter_events']
    assert [(e['turn'],e['gain']) for e in events if e['cause']=='single_enemy_turn_start']==[(1,2),(2,2)]
    assert events[0]['cooldown_after']==0
    assert row['best_turns'][0]['klukai_counter'][2]['counter']==2
    assert row['best_turns'][1]['klukai_counter'][2]['counter']==0
    assert row['best_turns'][1]['resources'][2]['points']==0


def test_actual_support_key_unlocks():
    d=config(initial=1,cooldown=2)
    p=support_scenario()['templates'][0]
    k=d['templates'][1]
    k['resource']['key_ids']=[205204]
    d.update(pool=[1021,1051,1052],team_size=3,templates=[p,*d['templates']])
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    events=replay(d,row)['klukai_nominal_counter_events']
    assert [e['cause'] for e in events]==['ally_acid_damage','ally_support_key','own_active_damage']
    assert events[1]['cooldown_after']==0
    p.pop('peritya_support')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_duplicate_direct_components_count_once():
    d=config(initial=2,cooldown=2)
    a=d['templates'][0]['actions'][0]
    a['events'].append(deepcopy(a['events'][0]))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert len(replay(d,row)['klukai_nominal_counter_events'])==2


def test_ranking_changes_on_cooldown_unlock():
    d=config()
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=1500
    d['pool'].append(1041)
    d['templates'].append(l)
    d['required']=[1051]
    assert search_roster(**d)['ranking'][0]==[1051,1052]
    d['templates'][1].pop('klukai_counter')
    assert search_roster(**d)['ranking'][0]==[1041,1051]


@pytest.mark.parametrize('fault',['invalid_counter','no_opt_in','wrong_owner','narrow','missing_cd'])
def test_invalid_counter(fault):
    d=config()
    k=d['templates'][1]
    if fault=='invalid_counter':k['klukai_counter']['initial_counter']=3
    elif fault=='no_opt_in':k['klukai_counter']['assume_positive_hits']=False
    elif fault=='wrong_owner':d['templates'][0]['klukai_counter']=k.pop('klukai_counter')
    elif fault=='narrow':k['resource']['key_ids']=[205205]
    else:
        k['resource']['initial_cooldowns']=[]
        assert search_roster(**d)['results'][0]['status']=='not_evaluated'
        return
    with pytest.raises(ValueError):search_roster(**d)


def test_account_key_from_verified_loadout():
    d=scenario()
    d.pop('pool')
    k=d['templates'][0]
    k['klukai_counter']=dict(initial_counter=1,assume_positive_hits=True)
    k['resource']['initial_cooldowns'][0]['remaining']=2
    k['resource'].pop('key_ids')
    a=k['actions'][0]
    for e in (a['events'][0],a['klukai_drift']['recast_hit']):
        e['hit']['panel']=None
        e['hit_observations']=[key_obs()]
    _,session,_=account_data()
    session['panel']['private_results']={1052:session['panel']['private_results'][1051]}
    b=synthetic(1052,3,205201);b.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    assert replay(d,row)['klukai_nominal_counter_events'][0]['cause']=='single_enemy_turn_start'


def test_leap_support_acid_and_key_are_distinct():
    from test_combat_roster_peritya_leap import four_dolls
    d=four_dolls()
    k=config(initial=0,cooldown=0)['templates'][1]
    k['resource']['key_ids']=[205204]
    d['pool'].append(1052)
    d['templates'].append(k)
    d['team_size']=5
    row=search_roster(**d,path_budget=1)['results'][0]
    assert row['status']=='ranked',row
    events=replay(d,row)['klukai_nominal_counter_events']
    causes=[e['cause'] for e in events]
    assert causes.count('ally_support_key')==3
    assert causes.count('ally_acid_support_damage')==1
    assert causes.count('ally_acid_damage')==1
    assert causes.count('own_active_damage')==1
    assert row['best_turns'][0]['klukai_counter_events']==events
    assert row['best_turns'][0]['klukai_counter'][5]['counter']==0


def test_skipped_support_does_not_gain_counter():
    from test_combat_roster_peritya_leap import enable_leap
    from test_team_sequence import hit
    from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
    from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT
    d=support_scenario();p=d['templates'][0];enable_leap(p)
    k=config(initial=0,cooldown=6)['templates'][1]
    k['resource']['key_ids']=[205204]
    members=[dict(unit_id=1,doll_id=1021,rank=0),dict(unit_id=2,doll_id=1051,rank=0),dict(unit_id=3,doll_id=1052,rank=3)]
    events=[dict(event='team_resource_start',occurrence=1,unit_id=1,**p['resource']),dict(event='team_resource_start',occurrence=2,unit_id=3,**k['resource'])]
    target=hit(2,10510501,element='acid',attack_type='area')['target_id']
    events.extend([dict(event='klukai_nominal_counter_start',occurrence=3,unit_id=3,target_id=target,**k['klukai_counter']),dict(event='confirmed_turn_start',occurrence=4,turn=1)])
    for _ in range(7):
        n=len(events)+1
        events.append(dict(event='confirmed_hit',occurrence=n,hit=hit(2,10510501,element='acid',attack_type='area')))
        events.append(dict(event=ROSTER_SUPPORT_EVENT,occurrence=n+1,unit_id=1,trigger_hit=n,in_range=True,moved_before=False,remaining_movement=3,hit=hit(1,102108011),leap_hit=hit(1,102109081,element='acid',attack_type='area'),leap_gain=1,leap_movement_bonus_percent=0))
    r=replay_team_sequence(revision=d['revision'],members=members,model=SEQUENCE_MODEL,tololo_initial=[],events=events)
    causes=[e['cause'] for e in r['klukai_nominal_counter_events']]
    assert causes.count('ally_support_key')==6 and causes.count('ally_acid_support_damage')==2
    assert r['trace'][-1]['skipped']=='support_limit'
    assert not any(e['occurrence']==events[-1]['occurrence'] for e in r['klukai_nominal_counter_events'])
