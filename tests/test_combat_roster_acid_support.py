"""Nominal Peritya support changes ranked routes and resource availability."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT
from test_combat_roster_mechanics import action, local_hit
from test_combat_roster_search import data


def unit(did, sid, rank=0, element='physical', attack_type='single', points=0, cost=0):
    h=local_hit(sid,rank,element)
    h['attack_type']=attack_type
    return dict(doll_id=did,rank=rank,resource=dict(initial_points=points,point_cap=6,initial_cooldowns=[dict(skill_id=sid,remaining=0)],key_ids=[]),actions=[dict(action(sid,[dict(event='confirmed_hit',hit=h)]),candidate=dict(skill_id=sid,spent_points=cost,cooldown_on_use=0,other_requirements_confirmed=True))])


def scenario(rank=0):
    d=data()
    p=unit(1021,10210101,rank)
    p['peritya_support']=dict(eligible_source_skill_ids=[10510501],confirmed_in_range=True,moved_before=False,remaining_movement=3,hit=local_hit(102108031 if rank==6 else 102108011,rank))
    m=unit(1051,10510501,element='acid',attack_type='area')
    d.update(pool=[1021,1051],templates=[p,m])
    return d


@pytest.mark.parametrize('rank,gain',[(0,1),(5,3),(6,3)])
def test_support_damage_gain_replay(rank,gain):
    d=scenario(rank)
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert d==old
    r=replay_team_sequence(revision=d['revision'],members=row['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=row['best_replay_events'])
    support=next(h for h in r['hits'] if h['sequence_kind']==ROSTER_SUPPORT_EVENT)
    assert support['skill_multiplier']==Decimal('.5')
    assert support['mechanic_receipt']['nominal_gain']==gain
    assert support['mechanic_receipt']['nominal_movement_bonus_percent']==30
    assert row['best_turns'][0]['resources'][1]['points']==gain
    assert row['expected_damage']==r['expected_total']['after']
    assert row['best_turns'][0]['peritya'][1]['used']==1


def test_gain_unlocks_action_order():
    d=scenario()
    d['templates'][0]['actions'][0]['candidate']['spent_points']=1
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert [a['action_id'] for a in row['best_orders'][0]]==['1051:basic','1021:basic']
    assert row['best_turns'][0]['resources'][1]['points']==0
    d['templates'][0].pop('peritya_support')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_support_changes_ranking():
    d=scenario()
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=1600
    d['pool'].append(1041)
    d['templates'].append(l)
    d['required']=[1051]
    r=search_roster(**d)
    assert r['ranking'][0]==[1021,1051],r
    d['templates'][0].pop('peritya_support')
    assert search_roster(**d)['ranking'][0]==[1041,1051]


def test_turn_reset_and_provider_absence():
    d=scenario()
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d,path_budget=4)['results'][0]
    assert row['status']=='ranked',row
    assert [t['peritya'][1]['used'] for t in row['best_turns']]==[1,1]
    assert [t['resources'][1]['points'] for t in row['best_turns']]==[1,2]
    d['team_size']=1
    assert all(not any(e['event']==ROSTER_SUPPORT_EVENT for e in r['best_replay_events']) for r in search_roster(**d,path_budget=4)['results'])


@pytest.mark.parametrize('fault',['range','duplicate','skill','element','leap','movement'])
def test_invalid_support(fault):
    d=scenario()
    p=d['templates'][0];s=p['peritya_support']
    if fault=='range':s['confirmed_in_range']=False
    elif fault=='duplicate':s['eligible_source_skill_ids']*=2
    elif fault=='skill':s['eligible_source_skill_ids']=[10410101]
    elif fault=='element':s['hit']['element']='acid'
    elif fault=='leap':p['resource']['key_ids']=[921021]
    else:s['remaining_movement']=-1
    with pytest.raises(ValueError):search_roster(**d)


def test_multiple_cause_hits_are_not_guessed():
    d=scenario()
    d['templates'][1]['actions'][0]['events']*=2
    row=search_roster(**d)['results'][0]
    assert row['status']=='not_evaluated'
    assert 'expected_damage' not in row


@pytest.mark.parametrize('rank,limit',[(0,6),(6,10)])
def test_cap_and_turn_reset_raw_replay(rank,limit):
    from test_team_sequence import hit
    p=unit(1021,10210101,rank)
    members=[dict(unit_id=1,doll_id=1021,rank=rank),dict(unit_id=2,doll_id=1051,rank=0)]
    events=[dict(event='team_resource_start',occurrence=1,unit_id=1,**p['resource']),dict(event='confirmed_turn_start',occurrence=2,turn=1)]
    for i in range(limit+1):
        n=len(events)+1
        events.append(dict(event='confirmed_hit',occurrence=n,hit=hit(2,10510501,element='acid',attack_type='area')))
        events.append(dict(event=ROSTER_SUPPORT_EVENT,occurrence=n+1,unit_id=1,trigger_hit=n,in_range=True,moved_before=True,remaining_movement=0,hit=hit(1,102108031 if rank==6 else 102108011,rank)))
    def run(): return replay_team_sequence(revision='1216453',members=members,model=SEQUENCE_MODEL,tololo_initial=[],events=events)
    r=run()
    assert r['peritya_support_states'][1]==dict(used=limit,limit=limit)
    assert len([h for h in r['hits'] if h['sequence_kind']==ROSTER_SUPPORT_EVENT])==limit
    assert r['team_resource_states'][1]['remaining_points']==6
    assert r['trace'][-1]['skipped']=='support_limit'
    events.append(dict(event='confirmed_turn_start',occurrence=len(events)+1,turn=2))
    assert run()['peritya_support_states'][1]['used']==0


def test_account_support_panel_binding():
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_search import account_data
    _,session,_=account_data()
    p=synthetic(1021,0,None)
    m=synthetic(1051,0,None)
    for name,rows in m.rows.items():
        p.rows[name].extend(rows)
    p.archive_sha256=session['bundle_sha256']
    metrics=session['panel']['private_results'][1051]
    session['panel']['private_results']={1021:deepcopy(metrics),1051:deepcopy(metrics)}
    d=scenario()
    d.pop('pool')
    for t in d['templates']:
        t['resource'].pop('key_ids')
        for a in t['actions']:
            for e in a['events']:
                e['hit']['panel']=None
                e['hit_observations']=[key_obs()]
        if 'peritya_support' in t:
            t['peritya_support']['hit']['panel']=None
            t['peritya_support']['hit_observations']=[key_obs()]
    row=search_roster(**d,bundle=p,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    assert {p['doll_id']:p['hit_templates'] for p in row['panel_coverage']}=={1021:2,1051:1}
    assert row['best_turns'][0]['peritya'][1]['used']==1


def test_damage_bonus_and_resource_gain_differ_by_movement():
    d=scenario(5)
    a=search_roster(**d)['results'][0]
    d['templates'][0]['peritya_support'].update(moved_before=True,remaining_movement=0)
    b=search_roster(**d)['results'][0]
    assert a['expected_damage']-b['expected_damage']==Decimal(165)
    assert a['best_turns'][0]['resources'][1]['points']==3
    assert b['best_turns'][0]['resources'][1]['points']==1
