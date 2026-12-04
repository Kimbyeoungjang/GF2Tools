"""Single-target Drift base component and conditional no-extra-cost hypothesis."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT
from test_combat_roster_acid_support import unit, scenario as support_scenario
from test_combat_roster_search import data, account_data
from test_team_account import synthetic
from test_integrated_search import key_obs


def drift(rank=3,boss=True):
    sid=10520401 if rank<3 else 10520402
    k=unit(1052,sid,rank,element='acid',attack_type='area',points=2,cost=1)
    a=k['actions'][0]
    e=a['events'][0]
    e['event']='klukai_drift_primary'
    e['hit']['selection']['skill_id']=sid*10+1
    a['klukai_drift']=dict(boss_hit=boss,assume_no_extra_cost=True,
        recast_hit=dict(event='klukai_recast_hit_if_available',hit=deepcopy(e['hit'])))
    return k


def scenario(rank=3,boss=True):
    d=data()
    d.update(pool=[1052],team_size=1,required=[],templates=[drift(rank,boss)])
    return d


def replay(d,row):
    return replay_team_sequence(revision=d['revision'],members=row['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=row['best_replay_events'])


@pytest.mark.parametrize('rank',range(6))
@pytest.mark.parametrize('boss',[False,True])
def test_rank_boss_gate(rank,boss):
    d=scenario(rank,boss)
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert d==old
    n=2 if rank>=3 and boss else 1
    assert row['expected_damage']==Decimal(1100)*n
    r=replay(d,row)
    assert len(r['hits'])==n and r['expected_total']['after']==row['expected_damage']
    assert r['klukai_recast_states'][1]['closed']
    assert r['hits'][0]['mechanic_receipt']['displayed_bonus_applied'] is False
    assert row['best_turns'][0]['resources'][1]['points']==1


def test_cooldown_and_cost_no_extra_payment_hypothesis():
    d=scenario()
    a=d['templates'][0]['actions'][0]
    a['candidate']['cooldown_on_use']=1
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]
    assert row['status']=='ranked',row
    assert row['expected_damage']==4400
    assert [t['resources'][1]['points'] for t in row['best_turns']]==[1,0]
    d['turn_boundary']['cooldowns_tick']=False
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'
    d['turn_boundary']['cooldowns_tick']=True
    d['templates'][0]['resource']['initial_points']=1
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_primary_support_and_no_inferred_recast_support():
    d=support_scenario()
    p=d['templates'][0]
    p['peritya_support']['eligible_source_skill_ids']=[10520402]
    p['actions'][0]['candidate']['spent_points']=1
    d.update(pool=[1021,1052],templates=[p,drift()])
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_orders'][0][0]['action_id']=='1052:basic'
    r=replay(d,row)
    assert [h['sequence_kind'] for h in r['hits']]==['klukai_drift_primary',ROSTER_SUPPORT_EVENT,'klukai_recast_hit_if_available','confirmed_hit']
    assert row['best_turns'][0]['peritya'][1]['used']==1
    assert r['expected_total']['after']==row['expected_damage']


def test_recast_changes_roster_ranking():
    d=scenario()
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=1600
    d['pool'].append(1041)
    d['templates'].append(l)
    assert search_roster(**d)['ranking'][0]==[1052]
    d['templates'][0]['actions'][0]['klukai_drift']['boss_hit']=False
    assert search_roster(**d)['ranking'][0]==[1041]


@pytest.mark.parametrize('fault',['no_opt_in','narrow','rank6','bad_child','bad_element','bad_boss','duplicate','missing','bad_recast','wrong_recast_component'])
def test_invalid_templates(fault):
    d=scenario()
    k=d['templates'][0]
    a=k['actions'][0]
    cfg=a['klukai_drift']
    if fault=='no_opt_in':cfg['assume_no_extra_cost']=False
    elif fault=='narrow':k['resource']['key_ids']=[205205]
    elif fault=='rank6':k['rank']=6
    elif fault=='bad_child':a['events'][0]['hit']['selection']['skill_id']=105204011
    elif fault=='bad_element':a['events'][0]['hit']['element']='fire'
    elif fault=='bad_boss':cfg['boss_hit']=1
    elif fault=='duplicate':a['events']*=2
    elif fault=='missing':a.pop('klukai_drift')
    elif fault=='bad_recast':cfg['recast_hit']['event']='confirmed_hit'
    else:cfg['recast_hit']['hit']['component_index']=1
    with pytest.raises(ValueError):search_roster(**d)


@pytest.mark.parametrize('fault',['duplicate_primary','fake_counts','second_result','other_target'])
def test_replay_binding(fault):
    d=scenario()
    row=search_roster(**d)['results'][0]
    events=row['best_replay_events']
    if fault=='duplicate_primary':
        pos=next(i for i,e in enumerate(events) if e['event']=='klukai_drift_primary')
        e=deepcopy(events[pos]);e['occurrence']=events[-1]['occurrence']+1;events.append(e)
    elif fault=='fake_counts':next(e for e in events if e['event']=='klukai_cast_result')['hit_count']=2
    elif fault=='second_result':
        e=deepcopy(next(e for e in events if e['event']=='klukai_cast_result'));e['occurrence']=events[-1]['occurrence']+1;events.append(e)
    else:next(e for e in events if e['event']=='klukai_recast_hit_if_available')['hit']['target_id']=98
    with pytest.raises(ValueError):replay(d,row)


def test_account_panels_and_key_gate():
    d=scenario()
    d.pop('pool')
    k=d['templates'][0]
    k['resource'].pop('key_ids')
    a=k['actions'][0]
    for e in (a['events'][0],a['klukai_drift']['recast_hit']):
        e['hit']['panel']=None
        e['hit_observations']=[key_obs()]
    _,session,_=account_data()
    session['panel']['private_results']={1052:session['panel']['private_results'][1051]}
    b=synthetic(1052,3,None);b.archive_sha256=session['bundle_sha256']
    r=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)
    row=r['results'][0]
    assert row['status']=='ranked',row
    assert row['panel_coverage'][0]['hit_templates']==2
    assert replay(d,row)['expected_total']['after']==row['expected_damage']
    b=synthetic(1052,3,205205);b.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='not_evaluated' and '좁은' in row['reason']
    a['klukai_drift']['recast_hit'].pop('hit_observations')
    with pytest.raises(ValueError):search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)


def test_boss_status_consistent_across_actions():
    d=scenario()
    actions=d['templates'][0]['actions']
    alternative=deepcopy(actions[0])
    alternative['id']='alternative'
    alternative['klukai_drift']['boss_hit']=False
    actions.append(alternative)
    with pytest.raises(ValueError,match='보스 여부'):search_roster(**d)


def test_fixed_peritya_two_member_rank_changes():
    d=support_scenario()
    p=d['templates'][0]
    p['peritya_support']['eligible_source_skill_ids']=[10520402]
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2200
    d.update(pool=[1021,1041,1052],templates=[p,l,drift()],required=[1021])
    r=search_roster(**d)
    assert r['ranking'][0]==[1021,1052],r
    d['templates'][-1]['actions'][0]['klukai_drift']['boss_hit']=False
    r=search_roster(**d)
    assert r['ranking'][0]==[1021,1041],r
