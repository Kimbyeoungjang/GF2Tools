"""Opt-in guardian support synergy, path-local expiry and replay provenance."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_mechty_dream import setup, replay
from test_combat_roster_mechty_high_rank import high
from test_combat_roster_peritya_leap import four_dolls, support_hits
from test_combat_roster_acid_support import unit

FLAG = 'assume_guardian_peritya_in_range_and_additive_excluded'


def enable(d):
    d['templates'][1]['mechty_dream'][FLAG] = True
    return d


def best(d):
    row = search_roster(**d)['results'][0]
    assert row['status'] == 'ranked', row
    result = replay(d,row)
    assert row['expected_damage'] == result['expected_total']['after']
    return row,result


@pytest.mark.parametrize('rank',range(7))
def test_guardian_rank_and_replay(rank):
    d = high(rank) if rank>=4 else setup(rank)
    if rank>=4:
        d['templates'][1]['actions'] = d['templates'][1]['actions'][:3]
    base,_ = best(d)
    enable(d)
    snapshot = deepcopy(d)
    row,result = best(d)
    assert d == snapshot
    assert row['expected_damage']-base['expected_damage'] == Decimal(165)
    support = support_hits(result)
    assert len(support)==1
    rec = support[0]['mechanic_receipt']
    assert rec['mechty_guardian_bonus_percent']==30 and rec['nominal_movement_bonus_percent']==30
    assert rec['actual_guardian_activation_confirmed'] is False
    assert rec['mechty_guardian_remaining']==2
    assert row['best_turns'][0]['mechty_dream'][2]['guardian_peritya_remaining']==2
    assert row['mechanic_coverage']['mechty_guardian_support'] is True


def test_expiry_after_dream():
    d=enable(setup(remaining=1))
    d['templates'][1]['resource']['initial_points']=6
    d.update(turns=3,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]),path_budget=32,path_strategy='adaptive')
    row,result=best(d)
    assert [t['mechty_dream'][2]['guardian_peritya_remaining'] for t in row['best_turns']]==[2,1,0]
    assert [h['mechanic_receipt'].get('mechty_guardian_bonus_percent',0) for h in support_hits(result)]==[30,30,0]
    assert [t['peritya'][1]['used'] for t in row['best_turns']]==[1,1,1]


def test_refresh_without_stacking():
    d=enable(setup(remaining=2))
    d['templates'][1]['resource']['initial_points']=6
    d['templates'][1]['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    d.update(turns=3,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]),path_budget=32,path_strategy='adaptive')
    row,result=best(d)
    assert [t['mechty_dream'][2]['guardian_peritya_remaining'] for t in row['best_turns']]==[2,2,1]
    assert [h['mechanic_receipt']['mechty_guardian_bonus_percent'] for h in support_hits(result)]==[30,30,30]


def test_four_doll_leap_and_order():
    d=four_dolls()
    d['templates'][1]=setup()['templates'][1]
    enable(d)
    d.update(path_budget=32,path_strategy='adaptive')
    row,result=best(d)
    supports=support_hits(result)
    assert len(supports)==3
    assert all(h['mechanic_receipt']['mechty_guardian_bonus_percent']==30 for h in supports)
    assert [h['mechanic_receipt']['enhanced'] for h in supports]==[False,False,True]
    assert row['best_orders'][0][0]['action_id']=='1051:night'
    assert row['best_turns'][0]['peritya'][1]['used']==3


def test_ranking_changes():
    d=setup(); d['required']=[1021]
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2510
    d['pool'].append(1041); d['templates'].append(l)
    assert search_roster(**d)['ranking'][0]==[1021,1041]
    assert search_roster(**enable(d))['ranking'][0]==[1021,1051]


@pytest.mark.parametrize('fault',['false','no_cast','wrong_source','expired'])
def test_invalid_or_unavailable(fault):
    d=enable(setup(remaining=0 if fault=='no_cast' else 1))
    if fault=='false':
        d['templates'][1]['mechty_dream'][FLAG]=False
        with pytest.raises(ValueError): search_roster(**d)
        return
    row,result=best(d)
    events=row['best_replay_events']
    support=next(e for e in events if 'trigger_hit' in e)
    if fault=='no_cast':
        assert 'mechty_guardian_source' not in support
        support['mechty_guardian_source']=2
    elif fault=='wrong_source': support['mechty_guardian_source']=1
    else:
        # Insert two confirmed turn advances before the support origin using
        # a real 3-turn selected path with an expired guardian.
        d['templates'][1]['resource']['initial_points']=6
        d.update(turns=3,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]),path_budget=32,path_strategy='adaptive')
        row,result=best(d)
        support=[e for e in row['best_replay_events'] if 'trigger_hit' in e][-1]
        assert 'mechty_guardian_source' not in support
        support['mechty_guardian_source']=2
    with pytest.raises(ValueError,match='꿈속 수호자'): replay(d,row)


def test_no_peritya_no_effect():
    d=enable(setup())
    d.update(team_size=1,required=[1051])
    row,result=best(d)
    assert not support_hits(result)
    assert row['mechanic_coverage']['mechty_guardian_support'] is False
    del d['templates'][1]['mechty_dream'][FLAG]
    assert best(d)[0]['expected_damage']==row['expected_damage']


@pytest.mark.parametrize('boss',[True,False])
def test_recast_support_and_no_phantom_bonus(boss):
    from test_combat_roster_recast_support import setup as recast
    from test_combat_roster_peritya_leap import enable_leap
    d=recast(boss=boss)
    p=d['templates'][0]
    enable_leap(p)
    p['peritya_support']['eligible_source_skill_ids'].append(10510501)
    d['templates'].insert(1,setup()['templates'][1])
    d.update(pool=[1021,1051,1052],team_size=3,path_budget=32,path_strategy='adaptive')
    row,result=best(enable(d))
    supports=support_hits(result)
    assert len(supports)==(3 if boss else 2)
    assert all(h['mechanic_receipt']['mechty_guardian_bonus_percent']==30 for h in supports)
    assert row['best_turns'][0]['resources'][1]['points']==len(supports)
    if not boss:
        skipped=[e for e in result['trace'] if e.get('skipped')=='recast_unavailable' and e['event']=='peritya_support_if_available']
        assert len(skipped)==1 and 'receipt' not in skipped[0]


def test_account_guardian():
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
    d=enable(setup())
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
    args=dict(bundle=p,panel_session=session,confirmed_account_panel_no_overlap=True)
    row=search_roster(**d,**args)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert support_hits(r)[0]['mechanic_receipt']['mechty_guardian_bonus_percent']==30
    assert r['expected_total']['after']==row['expected_damage']
    del d['templates'][1]['mechty_dream'][FLAG]
    assert search_roster(**d,**args)['results'][0]['expected_damage']<row['expected_damage']
