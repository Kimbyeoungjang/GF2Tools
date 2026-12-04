"""Reviewed single-target Drift recast may trigger a separate Peritya support."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT
from test_combat_roster_klukai_drift import drift, replay
from test_combat_roster_acid_support import scenario, unit
from test_combat_roster_peritya_leap import enable_leap, support_hits
from test_combat_roster_klukai_lifecycle import lifecycle


def setup(rank=3, boss=True, opt_in=True):
    d = scenario()
    p = d['templates'][0]
    p['peritya_support']['eligible_source_skill_ids'] = [10520401 if rank < 3 else 10520402]
    if opt_in:
        p['peritya_support']['assume_recast_triggers_support'] = True
    d.update(pool=[1021,1052], templates=[p,drift(rank,boss)])
    return d


@pytest.mark.parametrize('rank,boss,count', [(0,True,1),(2,True,1),(3,False,1),(3,True,2),(5,True,2)])
def test_recast_gate(rank,boss,count):
    d=setup(rank,boss)
    before=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert d==before
    r=replay(d,row)
    assert len(support_hits(r))==count
    assert row['best_turns'][0]['peritya'][1]['used']==count
    assert row['best_turns'][0]['resources'][1]['points']==count
    assert r['expected_total']['after']==row['expected_damage']
    assert row['mechanic_coverage']['peritya_recast_support'] is True
    support_events=[e for e in row['best_replay_events'] if e['event']==ROSTER_SUPPORT_EVENT]
    assert len(support_events)==2
    child=next(e for e in row['best_replay_events'] if e['event']=='klukai_recast_hit_if_available')
    assert support_events[-1]['trigger_hit']==child['occurrence']
    if count==1:
        assert next(e for e in r['trace'] if e['occurrence']==support_events[-1]['occurrence'])['skipped']=='recast_unavailable'


def test_opt_in_unlocks_action():
    d=setup()
    d['templates'][0]['actions'][0]['candidate']['spent_points']=2
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_orders'][0][0]['action_id']=='1052:basic'
    assert row['best_turns'][0]['resources'][1]['points']==0
    d['templates'][0]['peritya_support'].pop('assume_recast_triggers_support')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_leap_third_support_and_multiturn():
    d=setup()
    p=d['templates'][0]
    enable_leap(p)
    p['peritya_support']['eligible_source_skill_ids'].append(10510501)
    p['peritya_support']['leap_gain']=2
    p['actions'][0]['candidate']['spent_points']=4
    d['templates'].append(unit(1051,10510501,element='acid',attack_type='area'))
    d.update(pool=[1021,1051,1052],team_size=3,turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert [h['mechanic_receipt']['enhanced'] for h in support_hits(r)]==[False,False,True]*2
    assert [t['peritya'][1]['used'] for t in row['best_turns']]==[3,3]
    assert [t['resources'][1]['points'] for t in row['best_turns']]==[0,0]
    assert all(t[-1]['action_id']=='1021:basic' for t in row['best_orders'])


def test_rank_and_acid_lifecycle():
    d=setup()
    d['templates'][1]['klukai_counter']=dict(initial_counter=0,assume_positive_hits=True)
    d=lifecycle(d,turns=2)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert len(support_hits(r))==4
    assert r['expected_total']['after']+r['nominal_acid_tick_total']==row['expected_damage']
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']
    assert r['nominal_acid_tick_total']>0
    assert search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]['expected_damage']==row['expected_damage']


@pytest.mark.parametrize('fault',['wrong_ref','wrong_target','not_opted_in','duplicate','false','after_close'])
def test_replay_rejects_invalid_recast_support(fault):
    d=setup()
    row=search_roster(**d)['results'][0]
    events=row['best_replay_events']
    e=next(e for e in events if e.get('reviewed_recast_source'))
    if fault=='wrong_ref':
        e['trigger_hit']=next(e['occurrence'] for e in events if e['event']=='klukai_drift_primary')
    elif fault=='wrong_target':e['hit']['target_id']=98
    elif fault=='not_opted_in':e.pop('reviewed_recast_source')
    elif fault=='false':e['reviewed_recast_source']=False
    elif fault=='duplicate':
        pos=events.index(e)
        dup=deepcopy(e);dup['occurrence']+=1
        # occurrence identifiers must remain ordered; the duplicated event precedes the end.
        for later in events[pos+1:]:later['occurrence']+=1
        events.insert(pos+1,dup)
    else:
        end=next(e for e in events if e['event']=='klukai_recast_end_if_available')
        e['occurrence'],end['occurrence']=end['occurrence'],e['occurrence']
        events.sort(key=lambda e:e['occurrence'])
    with pytest.raises(ValueError):replay(d,row)


@pytest.mark.parametrize('value',[False,1,'true',None])
def test_explicit_opt_in(value):
    d=setup()
    d['templates'][0]['peritya_support']['assume_recast_triggers_support']=value
    with pytest.raises(ValueError):search_roster(**d)


def test_ranking_change():
    d=setup()
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=3500
    d.update(pool=[1021,1041,1052],required=[1021],templates=[*d['templates'],l])
    r=search_roster(**d)
    assert r['ranking'][0]==[1021,1052],r['ranking']
    d['templates'][0]['peritya_support'].pop('assume_recast_triggers_support')
    assert search_roster(**d)['ranking'][0]==[1021,1041]


@pytest.mark.parametrize('boss',[True,False])
def test_account_optional_key_observations(boss):
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_search import account_data
    d=setup(boss=boss);d.pop('pool')
    p,k=d['templates'];enable_leap(p)
    b=synthetic(1021,0,921021);other=synthetic(1052,3,None)
    for name,rows in other.rows.items():b.rows[name].extend(rows)
    _,session,_=account_data();b.archive_sha256=session['bundle_sha256']
    metrics=session['panel']['private_results'][1051]
    session['panel']['private_results']={did:deepcopy(metrics) for did in (1021,1052)}
    for t in (p,k):
        t['resource'].pop('key_ids')
        for a in t['actions']:
            for e in a['events']+([a['klukai_drift']['recast_hit']] if 'klukai_drift' in a else []):
                e['hit']['panel']=None
                e['hit_observations']=[key_obs({'921021:102109082':0} if t is p else {})]
    s=p['peritya_support'];s['hit']['panel']=s['leap_hit']['panel']=None
    s['hit_observations']=[key_obs({'921021:102109082':0})]
    s['leap_hit_observations']=[key_obs({'921021:102109082':5})]
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert len(support_hits(r))== (2 if boss else 1)
    assert r['expected_total']['after']==row['expected_damage']
    assert {x['doll_id']:x['hit_templates'] for x in row['panel_coverage']}=={1021:5,1052:2}
    if not boss:
        assert any(t.get('skipped')=='origin_hit_skipped' for t in r['trace'])


def test_recast_uses_shared_support_cap():
    from test_team_sequence import hit
    d=setup()
    row=search_roster(**d)['results'][0]
    events=row['best_replay_events']
    template=deepcopy(next(e for e in events if e['event']==ROSTER_SUPPORT_EVENT))
    start=next(i for i,e in enumerate(events) if e['event']=='confirmed_turn_start')
    n=events[start]['occurrence']
    added=[]
    for _ in range(5):
        n+=1
        added.append(dict(event='confirmed_hit',occurrence=n,hit=hit(3,10510501,element='acid',attack_type='area',target_id=99)))
        added.append(dict(deepcopy(template),occurrence=n+1,trigger_hit=n))
        n+=1
    for event in events[start+1:]:
        for key in ('occurrence','cast_occurrence','trigger_hit'):
            if key in event:event[key]+=10
    events[start+1:start+1]=added
    row['members'].append(dict(unit_id=3,doll_id=1051,rank=0))
    r=replay(d,row)
    assert len(support_hits(r))==6
    assert r['peritya_support_states'][1]['used']==6
    recast=next(e for e in events if e.get('reviewed_recast_source'))
    assert next(e for e in r['trace'] if e['occurrence']==recast['occurrence'])['skipped']=='support_limit'
