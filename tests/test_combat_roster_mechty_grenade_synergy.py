"""Opt-in auxiliary grenade triggers, never duplicate the grenade damage ledger."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_mechty_grenades import with_grenades, result
from test_combat_roster_mechty_grenade_formula import formula
from test_combat_roster_acid_support import scenario, unit
from test_combat_roster_peritya_leap import replay, support_hits, enable_leap
from test_combat_roster_klukai_counter import config


def enable(d, *, support=True, counter=True):
    g=next(t for t in d['templates'] if t['doll_id']==1051)['mechty_sleepwalking']['grenades']
    if support:g['assume_area_grenade_triggers_support']=True
    if counter:g['assume_positive_grenades_count_for_klukai']=True
    return d


@pytest.mark.parametrize('rank,first,indices',[(0,'area',[1]),(0,'basic',[2]),(3,'area',[1,3]),(3,'basic',[2]),(6,'area',[1,3])])
def test_area_only_and_shared_leap(rank,first,indices):
    d=enable(with_grenades(scenario(),rank,first))
    enable_leap(d['templates'][0])
    old=deepcopy(d)
    row,r=result(d)
    assert d==old
    hits=support_hits(r)
    assert len(hits)==1+len(indices)
    assert [h['mechanic_receipt'].get('reviewed_grenade_index') for h in hits]==[None,*indices]
    assert [h['mechanic_receipt']['support_index'] for h in hits]==list(range(1,len(hits)+1))
    assert sum(h['mechanic_receipt']['enhanced'] for h in hits)==(len(hits)==3)
    assert r['nominal_mechty_grenade_total']==sum(s['assumed_damage'] for s in r['mechty_nominal_grenade_events'][0]['shots'])
    assert row['best_turns'][0]['resources'][1]['points']==len(hits)
    assert row['mechanic_coverage']['mechty_grenade_support']


def test_formula_and_resource_unlock():
    d=enable(formula(scenario(),rank=3,points=0))
    p=d['templates'][0];enable_leap(p)
    p['actions'][0]['candidate']['spent_points']=3
    row,r=result(d)
    assert row['best_orders'][0][-1]['action_id']=='1021:basic'
    assert len(support_hits(r))==3
    assert r['nominal_mechty_grenade_total']>0
    d['templates'][1]['mechty_sleepwalking']['grenades'].pop('assume_area_grenade_triggers_support')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_zero_damage_not_a_trigger():
    d=enable(with_grenades(scenario(),rank=3,area=0,basic=40))
    row,r=result(d)
    assert len(support_hits(r))==1
    assert len([x for x in r['trace'] if x.get('skipped')=='grenade_nonpositive'])==2
    assert row['best_turns'][0]['resources'][1]['points']==1


def test_counter_unlock_by_grenades():
    d=config(initial=0,cooldown=2)
    d['templates'][0]=enable(formula(scenario(),points=0))['templates'][1]
    row,r=result(d)
    assert [x['action_id'] for x in row['best_orders'][0]]==['1051:basic','1052:basic']
    events=r['klukai_nominal_counter_events']
    assert [e['cause'] for e in events]==['ally_acid_damage','ally_acid_grenade_damage','ally_acid_grenade_damage','own_active_damage']
    assert events[2]['cooldown_after']==0
    assert row['mechanic_coverage']['mechty_grenade_counter']
    d['templates'][0]['mechty_sleepwalking']['grenades'].pop('assume_positive_grenades_count_for_klukai')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


@pytest.mark.parametrize('fault',['wrong_index','duplicate','stale','false_flag'])
def test_replay_rejects_wrong_grenade_source(fault):
    d=enable(with_grenades(scenario(),rank=3))
    if fault=='false_flag':
        d['templates'][1]['mechty_sleepwalking']['grenades']['assume_area_grenade_triggers_support']=False
        with pytest.raises(ValueError):search_roster(**d)
        return
    row,_=result(d)
    events=row['best_replay_events']
    e=next(x for x in events if 'reviewed_grenade_index' in x)
    if fault=='wrong_index':e['reviewed_grenade_index']=2
    elif fault=='duplicate':
        i=events.index(e);events.insert(i+1,deepcopy(e))
        for j,x in enumerate(events):
            if j>i:x['occurrence']+=1
    else:e['trigger_hit']=1
    with pytest.raises(ValueError):replay(d,row)


def test_combined_acid_snapshot_and_turn_boundary():
    from test_combat_roster_klukai_lifecycle import lifecycle
    d=lifecycle(config(initial=0,cooldown=2),turns=2)
    m=enable(formula(scenario(),rank=3,points=0))['templates'][1]
    p=scenario()['templates'][0];enable_leap(p)
    d.update(pool=[1021,1051,1052],team_size=3,templates=[p,m,d['templates'][1]],path_budget=24)
    row,r=result(d)
    assert len(r['mechty_nominal_grenade_events'])==2
    assert r['nominal_acid_tick_total']>0
    for rec in r['mechty_nominal_grenade_events']:
        supports=[h for h in support_hits(r) if h['mechanic_receipt'].get('trigger_hit')==rec['occurrence']]
        assert len(supports)==2
        assert all(h['base_target_defense']==rec['shots'][0]['formula']['base_target_defense'] for h in supports)
    assert [e['grenade_index'] for e in r['klukai_nominal_counter_events'] if e['cause']=='ally_acid_grenade_damage']==[1,2,3,1,2,3]
    assert any(e['cause']=='ally_acid_grenade_damage' for e in r['klukai_nominal_acid_events'])
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']


def test_account_variant_specific_observations():
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_search import account_data
    _,session,_=account_data()
    d=enable(formula(scenario(),rank=3)); d.pop('pool')
    p=d['templates'][0];enable_leap(p)
    bundle=synthetic(1021,0,921021)
    b=synthetic(1051,3,921051)
    for name,rows in b.rows.items():bundle.rows[name].extend(rows)
    bundle.archive_sha256=session['bundle_sha256']
    metrics=session['panel']['private_results'][1051]
    session['panel']['private_results']={did:deepcopy(metrics) for did in (1021,1051)}
    for t in d['templates']:
        t['resource'].pop('key_ids')
        confirmations={'921021:102109082':0} if t['doll_id']==1021 else {}
        for a in t['actions']:
            for e in a['events']:
                e['hit']['panel']=None
                e['hit_observations']=[key_obs(confirmations)]
    s=p['peritya_support'];s['hit']['panel']=s['leap_hit']['panel']=None
    s['hit_observations']=[key_obs({'921021:102109082':0})]
    s['leap_hit_observations']=[key_obs({'921021:102109082':5})]
    row=search_roster(**d,bundle=bundle,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row);hits=support_hits(r)
    assert [h['mechanic_receipt']['enhanced'] for h in hits]==[False,False,True]
    assert hits[-1]['mechanic_receipt']['reviewed_grenade_index']==3
    assert hits[-1]['resolved_effects']['damage_bonus_percent']==25+20 # initial 4 consumed by Mechty


def test_support_can_change_team_ranking():
    d=enable(with_grenades(scenario(),rank=3))
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2200
    d['pool'].append(1041);d['templates'].append(l);d['required']=[1051]
    old=deepcopy(d)
    old['templates'][1]['mechty_sleepwalking']['grenades'].pop('assume_area_grenade_triggers_support')
    assert search_roster(**old)['ranking'][0]==[1041,1051]
    assert search_roster(**d)['ranking'][0]==[1021,1051]


def test_support_cap_shared_with_other_actors():
    d=enable(with_grenades(scenario(),rank=3))
    p=d['templates'][0];enable_leap(p)
    extra=[(1041,10410501,'ice'),(1044,10440401,'fire'),(1052,10520701,'acid'),(1024,10240101,'physical')]
    # The last two are only explicitly reviewed synthetic area hypotheses.
    for did,sid,element in extra:
        d['pool'].append(did)
        d['templates'].append(unit(did,sid,element=element,attack_type='area'))
    from gfl2tool.services.doll_combat.acid_schedule_nominal import AREA
    s=p['peritya_support'];s['eligible_source_skill_ids'] += [sid for _,sid,_ in extra]
    s['reviewed_additional_area_skill_ids'] = [sid for _,sid,_ in extra if sid not in AREA]
    d.update(team_size=6,path_budget=4)
    row,r=result(d)
    assert len(support_hits(r))==6
    assert row['best_turns'][0]['peritya'][1]['used']==6
    assert len([e for e in r['trace'] if e.get('skipped')=='support_limit'])==1


def test_zero_grenades_do_not_unlock_counter():
    d=config(initial=0,cooldown=2)
    d['templates'][0]=enable(with_grenades(scenario(),area=0,basic=40))['templates'][1]
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'
