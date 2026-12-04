"""Guided paths use only declared actions, and preserve exact replay scoring."""
from copy import deepcopy
from decimal import Decimal
from math import factorial, prod

import pytest

from gfl2tool.services.doll_combat import roster_search as rs
from test_combat_roster_friendship import case, sf
from test_combat_roster_springfield import replay
from test_combat_roster_cycles import cycle_data
from test_combat_roster_refinement import substantive
from test_combat_roster_search import account_data


def friendship_case():
    d = case(6, turns=2)
    s = d['templates'][1]
    s.pop(sf.FIELD)
    s['actions'] = [a for a in s['actions'] if a['candidate']['skill_id'] in (sf.talis_skill(6), sf.overflow_skill(6))]
    for c in s['resource']['initial_cooldowns']:
        if c['skill_id'] == sf.talis_skill(6):
            c['remaining'] = 1
    for a in s['actions']:
        if a['candidate']['skill_id'] == sf.overflow_skill(6):
            a['candidate']['cooldown_on_use'] = 2
    return d


def compile_case(d, team=None):
    sc, members = rs._compile(team or d['pool'], {a['doll_id']: a for a in d['templates']},
                              d['target'], d.get('turns',1), d.get('turn_boundary'))
    return dict(revision=d['revision'], members=members, **sc)


def test_regression_first_seed_and_prefix():
    d = friendship_case()
    original = deepcopy(d)
    a = rs.search_roster(**d, path_budget=1, path_strategy='guided')['results'][0]
    b = rs.search_roster(**d, path_budget=8, path_strategy='guided')['results'][0]
    exact = rs.search_roster(**d)['results'][0]
    assert d == original
    assert a['expected_damage'] == b['expected_damage'] == exact['expected_damage'] == Decimal('18953.04')
    assert b['sampled_path_indices'][:1] == a['sampled_path_indices'] == [25]
    assert not a['path_coverage_complete'] and not b['path_coverage_complete']
    assert a['path_search_mode'] == 'guided_selected_paths'
    assert replay(d, a)['expected_total']['after'] == a['expected_damage']
    assert [x['action_id'] for x in a['best_orders'][0]][::2] == ['1047:heal','1047:summon']


def test_regression_stratified_alias_and_legacy_adaptive():
    d = friendship_case()
    a = rs.search_roster(**d, path_budget=32)['results'][0]
    b = rs.search_roster(**d, path_budget=32, path_strategy='adaptive')['results'][0]
    assert a['expected_damage'] == Decimal('5510.70')
    assert b['expected_damage'] == Decimal('18953.04')
    assert a['sampled_path_indices'][:-1] == list(range(0,62,2))


@pytest.mark.parametrize('turns', [1,2,4])
def test_seed_and_neighbor_indices(turns):
    groups = [[dict(id=f'{u}:{i}', unit_id=u, events=[]) for i in range(n)] for u,n in enumerate([2,3,1],1)]
    groups[1][1]['events'] = [dict(event='observe_active',recipient_id=1)]
    scenario = dict(members=[dict(unit_id=u,doll_id=1000+u,rank=0) for u in range(1,4)], events=[])
    base = factorial(len(groups))*prod(map(len,groups))
    seeds = list(rs._guided_seeds(groups,scenario,turns))
    assert seeds and all(0 <= i < base**turns for i in seeds)
    path = rs._cycle_at(groups,seeds[0],turns)
    assert all(path[t*len(groups)]['action_id']=='2:1' for t in range(turns))
    for index in [0,base**turns-1,seeds[0]]:
        ns = list(rs._guided_neighbors(groups,index,turns,turns-1))
        assert set(ns) == set(rs._cycle_neighbors(groups,index,turns))
        assert len(ns) == len(set(ns)) and index not in ns
        assert all(0 <= n < base**turns for n in ns)
        assert ns[0]//base == index//base
        if turns>1:
            assert ns[1]%base == index%base  # next turn gets a chance immediately


def test_refinement_reuse_and_exact_transition():
    d = friendship_case(); sc = compile_case(d)
    memo = rs._PathRefinementMemo()
    a = rs._evaluate_paths(sc, 4, 'guided', _refinement_memo=memo, _store_screening=True)
    b = rs._evaluate_paths(sc, 12, 'guided', _refinement_memo=memo)
    fresh = rs._evaluate_paths(sc, 12, 'guided')
    assert substantive(b) == substantive(fresh)
    assert b['sampled_path_indices'][:4] == a['sampled_path_indices']
    assert b['refinement_path_reuse']['reused_paths'] > 0
    # Smaller case where a requested budget can cover the full declared space.
    sc = compile_case(case(6,turns=1))
    guided = rs._evaluate_paths(sc,32,'guided')
    legacy = rs._evaluate_paths(sc,32,'adaptive')
    assert guided == legacy and guided['path_coverage_complete']
    assert guided['sampled_path_indices'] == list(range(guided['declared_orders']))


def test_dynamic_refinement_and_constraints():
    d = cycle_data()
    r = rs.search_roster(**d, path_budget=2, path_strategy='guided', refine_top=2,
                         refine_path_budget=8, refine_total_budget=20)
    assert r['path_strategy']=='guided'
    assert r['refinement']['results']
    for row in r['refinement']['results']:
        fresh = rs.search_roster(**{**d,'required':row['doll_ids']},path_strategy='guided',
                                 path_budget=row['refinement_requested_path_budget'])['results'][0]
        assert fresh['expected_damage']==row['expected_damage']


def test_account_and_invalid_option():
    bundle, session, d = account_data()
    a = rs.search_roster(**d,bundle=bundle,panel_session=session,path_strategy='guided',
                         path_budget=1,refine_top=1,refine_path_budget=2)
    assert a['refinement']['results'][0]['panel_coverage']==a['results'][0]['panel_coverage']
    with pytest.raises(ValueError): rs.search_roster(**friendship_case(),path_strategy='guided')


def test_ordinary_team_small_budget_retains_anchor_coverage():
    d = cycle_data()
    a = rs.search_roster(**d,path_budget=4,path_strategy='guided')
    b = rs.search_roster(**d,path_budget=8,path_strategy='guided')
    exact = rs.search_roster(**d)
    for small,large,full in zip(a['results'],b['results'],exact['results']):
        assert small['doll_ids']==large['doll_ids']==full['doll_ids']
        assert small['expected_damage']==large['expected_damage']==full['expected_damage']
        assert small['sampled_path_indices']==large['sampled_path_indices'][:len(small['sampled_path_indices'])]
