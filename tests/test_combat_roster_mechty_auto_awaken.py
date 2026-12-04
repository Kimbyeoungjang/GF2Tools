"""Compare independent awakening schedules under a shared replay budget."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_mechty_awaken import scheduled
from test_combat_roster_mechty_grenades import result
from test_combat_roster_acid_support import unit, scenario
from test_combat_roster_mechty_sleepwalking import enable


def auto(rank=3):
    d=scheduled(rank)
    cfg=d['templates'][1]['mechty_sleepwalking']
    cfg.pop('awaken_turn')
    cfg['assume_active_through_horizon']=True
    d['auto_mechty_awaken']=True
    d['path_budget']=32
    return d


@pytest.mark.parametrize('rank',range(7))
def test_equal_to_manual_schedule_search(rank):
    d=auto(rank)
    before=deepcopy(d)
    row,r=result(d)
    assert d==before
    assert row['declared_orders']==32
    assert row['evaluated_orders']==32
    assert row['path_coverage_complete']
    assert row['selected_awaken_turn'] is None
    assert row['best_awaken_turns']==[None]
    assert len(r['mechty_nominal_grenade_events'])==3
    for variant in row['awakening_variants']:
        manual=deepcopy(d)
        manual.pop('auto_mechty_awaken')
        manual['path_budget']=variant['path_budget']
        a=variant['awaken_turn']
        if a is not None:
            manual['templates'][1]['mechty_sleepwalking'].update(assume_active_through_horizon=False,awaken_turn=a)
        other=search_roster(**manual)['results'][0]
        assert variant['status']==other['status']
        assert variant['expected_damage']==other['expected_damage']


def test_paid_cast_chooses_first_turn():
    d=auto()
    d['templates'][1]['actions'][0]['candidate']['spent_points']=2
    row,r=result(d)
    assert row['selected_awaken_turn']==1
    assert [v['status'] for v in row['awakening_variants']]==['no_complete_path','ranked','no_complete_path','no_complete_path']
    assert [e['points_after'] for e in r['mechty_nominal_sleepwalking_events']]==[4,4,4]
    assert not r['mechty_nominal_grenade_events']


def test_shared_budget_adaptive_and_refinement():
    d=auto()
    d.update(path_budget=5,path_strategy='adaptive',refine_top=1,refine_path_budget=13)
    out=search_roster(**d)
    a=out['results'][0]; b=out['refinement']['results'][0]
    assert [v['path_budget'] for v in a['awakening_variants']]==[2,1,1,1]
    assert [v['path_budget'] for v in b['awakening_variants']]==[4,3,3,3]
    assert out['screening_evaluated_orders']==5
    assert out['refinement']['evaluated_orders']==13
    assert not a['path_coverage_complete'] and not b['path_coverage_complete']
    assert b['expected_damage']>=a['expected_damage']
    for x,y in zip(a['awakening_variants'],b['awakening_variants']):
        assert y['sampled_path_indices'][:len(x['sampled_path_indices'])]==x['sampled_path_indices']


def test_other_team_unchanged():
    d=auto(); d['templates'].append(unit(1041,10410101)); d['pool'].append(1041)
    a=search_roster(**d); d.pop('auto_mechty_awaken'); b=search_roster(**d)
    get=lambda out:next(r for r in out['results'] if r['doll_ids']==[1021,1041])
    assert get(a)==get(b)


@pytest.mark.parametrize('budget',[None,1,3])
def test_budget_minimum(budget):
    d=auto(); d['path_budget']=budget
    with pytest.raises(ValueError,match='경로 예산'):search_roster(**d)


def test_manual_schedule_conflict():
    d=scheduled(); d['auto_mechty_awaken']=True
    with pytest.raises(ValueError,match='독립 몽유'):search_roster(**d)


def test_account_key_and_schedule():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    _,session,d=account_data()
    m=enable(scenario())['templates'][1]
    m['resource'].pop('key_ids')
    e=m['actions'][0]['events'][0]; e['hit']['panel']=None; e['hit_observations']=[key_obs()]
    d['templates']=[m]; d.update(auto_mechty_awaken=True,path_budget=2)
    bundle=synthetic(1051,0,921051); bundle.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    assert row['status']=='ranked',row
    assert len(row['awakening_variants'])==2
    assert row['path_coverage_complete']
    assert row['panel_coverage']
    bundle=synthetic(1051,0,None); bundle.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    assert row['status']=='not_evaluated' and not row['path_coverage_complete']
