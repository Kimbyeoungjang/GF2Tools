"""Reuse only identical screening paths; maintain exact ranking semantics."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat import roster_search as rs
from test_combat_roster_search import data, account_data
from test_combat_roster_cycles import cycle_data
from test_combat_roster_replay_memo import scenario
from test_combat_roster_mechty_auto_awaken import auto


def substantive(value):
    if isinstance(value, dict):
        return {k: substantive(v) for k,v in value.items() if k not in (
            'replay_cache','refinement_path_reuse','reused_screening_orders',
            'newly_evaluated_orders','avoided_logical_replay_requests')}
    if isinstance(value, list):
        return [substantive(v) for v in value]
    return value


@pytest.mark.parametrize('initial,final', [(3,8),(5,16),(16,32)])
def test_blocked_and_exact_path_refinement(initial,final):
    s = scenario(cycle_data(), [1021,1024])
    memo = rs._PathRefinementMemo()
    screening = rs._evaluate_paths(s,initial,'adaptive',_refinement_memo=memo,_store_screening=True)
    refined = rs._evaluate_paths(s,final,'adaptive',_refinement_memo=memo)
    fresh = rs._evaluate_paths(s,final,'adaptive')
    assert substantive(refined)==substantive(fresh)
    reused = refined['refinement_path_reuse']
    assert reused['reused_paths']==len(set(screening['sampled_path_indices']) & set(fresh['sampled_path_indices']))
    assert reused['newly_evaluated_paths']+reused['reused_paths']==fresh['evaluated_orders']
    assert reused['avoided_logical_replay_requests']>0


def test_full_roster_shortlist_and_ties(monkeypatch):
    d = cycle_data()
    kw = dict(path_budget=4,path_strategy='adaptive',refine_top=2,refine_path_budget=16)
    a=rs.search_roster(**d,**kw)
    assert a['refinement']['reused_screening_orders']>0
    assert a['refinement']['newly_evaluated_orders']+a['refinement']['reused_screening_orders']==a['refinement']['evaluated_orders']
    monkeypatch.setattr(rs._PathRefinementMemo,'remember',lambda *args:None)
    b=rs.search_roster(**d,**kw)
    assert substantive(a)==substantive(b)
    assert b['refinement']['reused_screening_orders']==0


def test_scenario_and_memory_isolation():
    s=scenario(cycle_data(),[1021,1024]); memo=rs._PathRefinementMemo()
    first=rs._evaluate_paths(s,3,'adaptive',_refinement_memo=memo,_store_screening=True)
    first['best_orders'].clear()
    hit=rs._evaluate_paths(s,3,'adaptive',_refinement_memo=memo)
    assert hit['best_orders'] and hit['refinement_path_reuse']['reused_paths']==3
    altered=deepcopy(s); altered['revision']='invalid'
    assert memo.scenario(altered,store=False) is None
    tiny=rs._PathRefinementMemo(max_bytes=1)
    rs._evaluate_paths(s,3,'adaptive',_refinement_memo=tiny,_store_screening=True)
    assert tiny.retained_bytes==0 and not tiny.scenarios
    assert rs._evaluate_paths(s,3,'adaptive',_refinement_memo=tiny)['refinement_path_reuse']['reused_paths']==0


def test_awakening_variants_isolated(monkeypatch):
    d=auto(); d.update(path_budget=5,path_strategy='adaptive',refine_top=1,refine_path_budget=13)
    a=rs.search_roster(**d)
    assert a['refinement']['reused_screening_orders']==5
    monkeypatch.setattr(rs._PathRefinementMemo,'remember',lambda *args:None)
    assert substantive(a)==substantive(rs.search_roster(**d))


def test_account_path_reuse():
    b,session,d=account_data()
    r=rs.search_roster(**d,bundle=b,panel_session=session,path_strategy='adaptive',path_budget=1,refine_top=1,refine_path_budget=2)
    assert r['refinement']['reused_screening_orders']==1
    assert r['refinement']['newly_evaluated_orders']==0
    assert r['refinement']['results'][0]['panel_coverage']==r['results'][0]['panel_coverage']
