"""Paired normal/enhanced support templates and reviewed non-acid sources."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT
from test_combat_roster_acid_support import scenario, unit
from test_combat_roster_mechanics import local_hit
from test_team_sequence import hit


def enable_leap(p):
    p['resource']['key_ids']=[921021]
    h=local_hit(102109081,p['rank'],'acid')
    h['attack_type']='area'
    p['peritya_support'].update(leap_hit=h,leap_gain=1,leap_movement_bonus_percent=0)


def four_dolls():
    d=scenario()
    p=d['templates'][0]
    enable_leap(p)
    extra=[10410501,10440401]
    p['peritya_support']['eligible_source_skill_ids']+=extra
    p['peritya_support']['reviewed_additional_area_skill_ids']=extra
    d['templates'] += [unit(1041,10410501,element='ice',attack_type='area'),unit(1044,10440401,element='fire',attack_type='area')]
    d['pool'] += [1041,1044]
    d['team_size']=4
    return d


def replay(d,row):
    return replay_team_sequence(revision=d['revision'],members=row['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=row['best_replay_events'])


def support_hits(r):
    return [h for h in r['hits'] if h['sequence_kind']==ROSTER_SUPPORT_EVENT]


def test_four_doll_leap_reachable():
    d=four_dolls(); before=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert d==before
    r=replay(d,row)
    h=support_hits(r)
    assert [x['mechanic_receipt']['skill_id'] for x in h]==[102108011,102108011,102109081]
    assert [x['mechanic_receipt']['nominal_movement_bonus_percent'] for x in h]==[30,30,0]
    assert [x['mechanic_receipt']['enhanced'] for x in h]==[False,False,True]
    assert r['expected_total']['after']==row['expected_damage']
    assert row['mechanic_coverage']['peritya_leap_support'] is True
    assert row['best_turns'][0]['resources'][1]['points']==3


def test_leap_gain_unlocks_late_action():
    d=four_dolls(); p=d['templates'][0]
    p['actions'][0]['candidate']['spent_points']=4
    p['peritya_support']['leap_gain']=2
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_orders'][0][-1]['action_id']=='1021:basic'
    p['peritya_support']['leap_gain']=1
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_leap_can_change_rank():
    d=four_dolls(); p=d['templates'][0]
    p['peritya_support']['leap_movement_bonus_percent']=30
    p['peritya_support']['leap_hit']['other_effects']['damage_bonus_percent']=25
    d['templates'].append(unit(1024,10240101))
    d['pool'].append(1024)
    d['required']=[1021,1051,1041]
    d['templates'][-1]['actions'][0]['events'][0]['hit']['panel']['attack']=1600
    r=search_roster(**d)
    assert r['ranked_teams']==2,r
    with_leap=r['ranking'][0]
    p['resource']['key_ids']=[]
    for field in ('leap_hit','leap_gain','leap_movement_bonus_percent'):
        p['peritya_support'].pop(field)
    without=search_roster(**d)['ranking'][0]
    assert with_leap!=without,(with_leap,without)


@pytest.mark.parametrize('rank,limit',[(0,6),(5,6),(6,10)])
def test_leap_support_cycle_cap_reset(rank,limit):
    d=scenario(rank); p=d['templates'][0]; enable_leap(p)
    members=[dict(unit_id=1,doll_id=1021,rank=rank),dict(unit_id=2,doll_id=1051,rank=0)]
    events=[dict(event='team_resource_start',occurrence=1,unit_id=1,**p['resource']),dict(event='confirmed_turn_start',occurrence=2,turn=1)]
    def add():
        n=len(events)+1
        events.append(dict(event='confirmed_hit',occurrence=n,hit=hit(2,10510501,element='acid',attack_type='area')))
        events.append(dict(event=ROSTER_SUPPORT_EVENT,occurrence=n+1,unit_id=1,trigger_hit=n,in_range=True,moved_before=False,remaining_movement=3,hit=hit(1,102108031 if rank==6 else 102108011,rank),leap_hit=hit(1,102109081,rank,element='acid',attack_type='area'),leap_gain=1,leap_movement_bonus_percent=0))
    for _ in range(limit+1):add()
    r=replay_team_sequence(revision=d['revision'],members=members,model=SEQUENCE_MODEL,tololo_initial=[],events=events)
    assert r['peritya_support_states'][1]==dict(used=limit,limit=limit)
    assert [x['mechanic_receipt']['enhanced'] for x in support_hits(r)]==[i%3==0 for i in range(1,limit+1)]
    assert r['trace'][-1]['skipped']=='support_limit'
    events.append(dict(event='confirmed_turn_start',occurrence=len(events)+1,turn=2));add()
    r=replay_team_sequence(revision=d['revision'],members=members,model=SEQUENCE_MODEL,tololo_initial=[],events=events)
    assert r['peritya_support_states'][1]['used']==1 and support_hits(r)[-1]['mechanic_receipt']['enhanced'] is False


@pytest.mark.parametrize('fault',['no_key','no_variant','wrong_element','wrong_type','wrong_rank','wrong_sid','no_gain','bad_bonus','extra_not_listed','extra_duplicate','not_area'])
def test_invalid_templates(fault):
    d=four_dolls(); p=d['templates'][0]; s=p['peritya_support']
    if fault=='no_key':p['resource']['key_ids']=[]
    elif fault=='no_variant':s.pop('leap_hit')
    elif fault=='wrong_element':s['leap_hit']['element']='physical'
    elif fault=='wrong_type':s['leap_hit']['attack_type']='single'
    elif fault=='wrong_rank':s['leap_hit']['selection']['rank']=1
    elif fault=='wrong_sid':s['leap_hit']['selection']['skill_id']=102108011
    elif fault=='no_gain':s.pop('leap_gain')
    elif fault=='bad_bonus':s['leap_movement_bonus_percent']=31
    elif fault=='extra_not_listed':s['eligible_source_skill_ids'].pop()
    elif fault=='extra_duplicate':s['reviewed_additional_area_skill_ids']*=2
    else:
        d['templates'][2]['actions'][0]['events'][0]['hit']['attack_type']='single'
        assert search_roster(**d)['results'][0]['status']=='not_evaluated'
        return
    with pytest.raises(ValueError):search_roster(**d)


def test_account_variant_specific_observations():
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_search import account_data
    _,session,_=account_data()
    d=four_dolls(); d.pop('pool')
    ids=[1021,1041,1044,1051]
    bundle=synthetic(1021,0,921021)
    for did in ids[1:]:
        b=synthetic(did,0,None)
        for name,rows in b.rows.items():bundle.rows[name].extend(rows)
    bundle.archive_sha256=session['bundle_sha256']
    metrics=session['panel']['private_results'][1051]
    session['panel']['private_results']={did:deepcopy(metrics) for did in ids}
    for t in d['templates']:
        t['resource'].pop('key_ids')
        confirmations={'921021:102109082':0} if t['doll_id']==1021 else {}
        for a in t['actions']:
            for e in a['events']:
                e['hit']['panel']=None
                e['hit_observations']=[key_obs(confirmations)]
        if 'peritya_support' in t:
            s=t['peritya_support'];s['hit']['panel']=s['leap_hit']['panel']=None
            s['hit_observations']=[key_obs(confirmations)]
            s['leap_hit_observations']=[key_obs({'921021:102109082':5})]
    row=search_roster(**d,bundle=bundle,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row); h=support_hits(r)
    assert [x['mechanic_receipt']['enhanced'] for x in h]==[False,False,True]
    assert {p['doll_id']:p['hit_templates'] for p in row['panel_coverage']}=={1021:7,1041:1,1044:1,1051:1}
    assert h[-1]['resolved_effects']['damage_bonus_percent']==25
    assert [x['resolved_effects']['damage_bonus_percent'] for x in h[:2]]==[30,30]
    assert len([t for t in r['trace'] if t.get('skipped')=='support_variant_not_selected'])==3
    # Both forms require independent reviewed key confirmations in account mode.
    d['templates'][0]['peritya_support'].pop('leap_hit_observations')
    with pytest.raises(ValueError):search_roster(**d,bundle=bundle,panel_session=session,confirmed_account_panel_no_overlap=True)


def test_leap_multiturn_adaptive_replay():
    d=four_dolls(); d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    d['templates'][0]['peritya_support']['leap_gain']=0
    row=search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]
    assert row['status']=='ranked',row
    assert [t['peritya'][1]['used'] for t in row['best_turns']]==[3,3]
    assert [t['resources'][1]['points'] for t in row['best_turns']]==[2,4]
    r=replay(d,row)
    assert [h['mechanic_receipt']['enhanced'] for h in support_hits(r)]==[False,False,True]*2
    assert r['expected_total']['after']==row['expected_damage']


def test_invalid_variant_observation_rejected_even_if_not_selected():
    d=four_dolls(); row=search_roster(**d)['results'][0]
    events=row['best_replay_events']
    trigger=next(x['occurrence'] for x in events if x['event']==ROSTER_SUPPORT_EVENT)
    events.append(dict(event='optional_hit_observation',occurrence=events[-1]['occurrence']+1,hit_occurrence=trigger,skill_id=10410101,observation=dict(event='team_key_hit',confirmations={},guard_state={})))
    with pytest.raises(ValueError,match='변형 지원'):replay(d,row)
