"""Explicit action-end sleepwalking grenades in the ranked roster objective."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_mechty_sleepwalking import enable
from test_combat_roster_acid_support import scenario, unit
from test_combat_roster_peritya_leap import replay, support_hits

END = 'mechty_nominal_grenade_action_end'


def with_grenades(d, rank=0, first='area', area=100, basic=40):
    d = enable(d,rank)
    d['templates'][1]['mechty_sleepwalking'].update(assume_omit_action_end_effects=False,
        grenades=dict(first_kind=first,area_damage=area,basic_damage=basic,
            assume_reset_each_action=True,assume_single_surviving_target=True,
            assume_final_damage_includes_bonuses=True,assume_omit_secondary_effects=True))
    return d


def result(d):
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert row['expected_damage']==r['expected_total']['after']+r['nominal_mechty_grenade_total']+r['nominal_acid_tick_total']
    return row,r


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('first',['area','basic'])
def test_rank_and_alternation(rank,first):
    d=with_grenades(scenario(),rank,first)
    original=deepcopy(d)
    row,r=result(d)
    assert d==original
    rec=r['mechty_nominal_grenade_events'][0]
    kinds=[first,'basic' if first=='area' else 'area']+([first] if rank>=3 else [])
    assert [x['kind'] for x in rec['shots']]==kinds
    area,basic=(1051090811,1051090813) if rank<4 else (1051090851,1051090853)
    assert [x['skill_id'] for x in rec['shots']]==[area if k=='area' else basic for k in kinds]
    assert rec['assumed_damage']==sum(100 if k=='area' else 40 for k in kinds)
    assert row['best_turns'][0]['nominal_mechty_grenade_damage']==rec['assumed_damage']
    assert len(support_hits(r))==1
    assert row['best_turns'][0]['resources'][1]['points']==1
    assert row['mechanic_coverage']['mechty_grenades'] is True
    assert rec['actual_application_confirmed'] is False


def test_turn_reset_and_separate_ledger():
    d=with_grenades(scenario(),3,first='basic')
    d.update(turns=3,path_budget=8,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row,r=result(d)
    assert [e['turn'] for e in r['mechty_nominal_grenade_events']]==[1,2,3]
    assert [e['assumed_damage'] for e in r['mechty_nominal_grenade_events']]==[180]*3
    assert [t['nominal_mechty_grenade_damage'] for t in row['best_turns']]==[180]*3
    assert r['nominal_mechty_grenade_total']==540
    assert len(r['hits'])==9
    assert len(support_hits(r))==3
    assert row['best_turns'][-1]['cumulative_damage']==row['expected_damage']
    assert row['best_turns'][-1]['resources'][1]['points']==3


def test_grenades_change_ranking():
    d=with_grenades(scenario(),area=500,basic=500)
    d['templates'][0].pop('peritya_support')
    d['pool'].append(1041)
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2400
    d['templates'].append(l)
    d['required']=[1021]
    old=deepcopy(d)
    old['templates'][1]['mechty_sleepwalking'].pop('grenades')
    old['templates'][1]['mechty_sleepwalking']['assume_omit_action_end_effects']=True
    assert search_roster(**old)['ranking'][0]==[1021,1041]
    assert search_roster(**d)['ranking'][0]==[1021,1051]


@pytest.mark.parametrize('fault',['negative','bool_damage','unknown_kind','false_flag','omit_conflict','missing'])
def test_invalid_configuration(fault):
    d=with_grenades(scenario())
    m=d['templates'][1]['mechty_sleepwalking']; g=m['grenades']
    if fault=='negative':g['area_damage']=-1
    elif fault=='bool_damage':g['basic_damage']=True
    elif fault=='unknown_kind':g['first_kind']='random'
    elif fault=='false_flag':g['assume_omit_secondary_effects']=False
    elif fault=='omit_conflict':m['assume_omit_action_end_effects']=True
    else:g.pop('basic_damage')
    with pytest.raises(ValueError):search_roster(**d)


@pytest.mark.parametrize('fault',['missing','duplicate','wrong_cast','early'])
def test_invalid_replay(fault):
    d=with_grenades(scenario())
    row,_=result(d)
    events=row['best_replay_events']
    i=next(i for i,e in enumerate(events) if e['event']==END)
    if fault=='missing':events.pop(i)
    elif fault=='duplicate':
        duplicate=deepcopy(events[i]); duplicate['occurrence']=events[-1]['occurrence']+1
        events.append(duplicate)
    elif fault=='wrong_cast':events[i]['cast_occurrence']=1
    else:
        e=events.pop(i); e['occurrence']=events[0]['occurrence']-1;events.insert(0,e)
    with pytest.raises(ValueError):replay(d,row)


def test_no_cast_no_grenades():
    d=with_grenades(scenario())
    d['templates'][1]['actions'][0]['candidate']['spent_points']=1
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_account_key_and_explicit_damage():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    _,session,d=account_data()
    m=with_grenades(scenario())['templates'][1]
    m['resource'].pop('key_ids')
    e=m['actions'][0]['events'][0]
    e['hit']['panel']=None
    e['hit_observations']=[key_obs()]
    d['templates']=[m]
    bundle=synthetic(1051,0,921051)
    bundle.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_turns'][0]['nominal_mechty_grenade_damage']==140
    bundle=synthetic(1051,0,None)
    bundle.archive_sha256=session['bundle_sha256']
    assert search_roster(**d,bundle=bundle,panel_session=session)['results'][0]['status']=='not_evaluated'


def test_acid_tick_and_grenade_ledgers():
    from test_combat_roster_klukai_lifecycle import lifecycle
    from test_combat_roster_klukai_counter import config
    d=lifecycle(config(),turns=2)
    m=with_grenades(scenario())['templates'][1]
    d['templates'][0]=m
    row,r=result(d)
    assert r['nominal_acid_tick_total']>0
    assert r['nominal_mechty_grenade_total']==280
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']
    old=deepcopy(d)
    old['templates'][0]['mechty_sleepwalking'].pop('grenades')
    old['templates'][0]['mechty_sleepwalking']['assume_omit_action_end_effects']=True
    other=search_roster(**old)['results'][0]
    assert row['expected_damage']-other['expected_damage']==280


def test_zero_damage_and_no_bonus_reapplication():
    d=with_grenades(scenario(),area=0,basic=40)
    _,r=result(d)
    assert r['nominal_mechty_grenade_total']==40
    d['templates'][1]['resource']['initial_points']=6
    _,r=result(d)
    assert r['nominal_mechty_grenade_total']==40
