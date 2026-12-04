"""Bounded adaptive roster and action search, with real replay verification."""
from copy import deepcopy
from itertools import combinations

import pytest

from gfl2tool.services.doll_combat.roster_search import (
    _adaptive_indices, _combination_at, _combination_index, _neighbors,
    _path_at, _path_index, _team_neighbors, search_roster)
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_search import data
from test_combat_roster_templates import inputs, search


def large_data():
    d = data()
    templates = []
    for i, did in enumerate((1021,1022,1024,1035,1041,1051)):
        t = deepcopy(d['templates'][2])
        t['doll_id'] = did
        sid = did*10000+101
        t['resource']['initial_cooldowns'] = [dict(skill_id=sid,remaining=0)]
        a = t['actions'][0]
        a['candidate'].update(skill_id=sid,spent_points=0,cooldown_on_use=0)
        a['events'][0]['hit']['selection']['skill_id'] = sid
        alt = deepcopy(a)
        alt['id'] = 'alternate'
        stronger = alt if i%2==0 else a
        stronger['events'][0]['hit']['other_effects']['damage_bonus_percent'] = 100
        t['actions'].append(alt)
        templates.append(t)
    d.update(team_size=5,pool=[t['doll_id'] for t in templates],templates=templates)
    return d


def test_path_indices_and_neighbors():
    groups = [[dict(id=f'{u}:{i}',unit_id=u) for i in range(n)] for u,n in enumerate([2,3,1,2],1)]
    for index in range(288):
        assert _path_index(groups,_path_at(groups,index)) == index
    for index in (0,17,287):
        neighbors = list(_neighbors(groups,index))
        assert len(neighbors) == len(set(neighbors)) == 10
        assert index not in neighbors
        for n in neighbors:
            assert index in list(_neighbors(groups,n))


def test_team_indices_and_neighbors():
    values = [1,3,5,7,9,11]
    for size in range(7):
        for i,c in enumerate(combinations(values,size)):
            assert _combination_index(values,list(c)) == i
            assert _combination_at(values,size,i) == list(c)
            neighbors = list(_team_neighbors(values,size,i))
            assert len(neighbors) == len(set(neighbors)) == size*(6-size)
            assert all(len(set(c)^set(_combination_at(values,size,n)))==2 for n in neighbors)


def test_adaptive_uses_scores_and_prefix_with_no_duplicates():
    def run(count):
        scores = {}
        visited = []
        for i in _adaptive_indices(20,count,scores,lambda x: ((x+1)%20,(x-1)%20)):
            visited.append(i)
            scores[i] = i if i<10 else -i
        return visited
    assert run(4)==[0,19,9,10]
    assert run(9)[:4]==run(4)
    assert len(set(run(20)))==20
    assert len(set(_adaptive_indices(20,20,{},lambda _: ())))==20


def test_real_replay_and_budget_prefix():
    d=large_data()
    d['required']=[1021,1022,1024,1035,1041]
    a=search_roster(**d,path_strategy='adaptive',path_budget=8)['results'][0]
    b=search_roster(**d,path_strategy='adaptive',path_budget=24)['results'][0]
    assert a['status']==b['status']=='ranked'
    assert a['sampled_path_indices']==b['sampled_path_indices'][:8]
    assert b['expected_damage']>=a['expected_damage']
    assert b['declared_orders']==3840 and len(set(b['sampled_path_indices']))==24
    assert not b['path_coverage_complete']
    assert replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=b['members'],
        tololo_initial=[],events=b['best_replay_events'])['expected_total']['after']==b['expected_damage']


def test_refinement_separate_and_exact_small_search():
    d=data()
    result=search_roster(**d,team_budget=3,team_strategy='adaptive',path_budget=1,path_strategy='adaptive',refine_top=2,refine_path_budget=4)
    assert result['team_coverage_complete'] and not result['candidate_coverage_complete']
    assert result['next_offset'] is None and result['evaluated_team_indices']==[0,1,2]
    assert result['refinement']['scope']=='shortlist_only_not_global_optimum'
    assert len(result['refinement']['results'])==2
    exact=search_roster(**d)
    for row in result['refinement']['results']:
        full=next(r for r in exact['results'] if r['doll_ids']==row['doll_ids'])
        assert row['expected_damage']==full['expected_damage']>=row['screening_expected_damage']
        assert row['path_coverage_complete']


def test_global_team_budget_constraints_and_determinism():
    d=large_data()
    d.update(team_size=3,required=[1021],excluded=[1051])
    kw=dict(team_budget=4,team_strategy='adaptive',path_strategy='adaptive',path_budget=4)
    a=search_roster(**d,**kw)
    b=search_roster(**d,**kw)
    assert a==b and a['candidate_teams']==6 and a['evaluated_teams']==4
    assert a['next_offset'] is None and not a['team_coverage_complete']
    assert len(set(a['evaluated_team_indices']))==4
    assert all(1021 in r['doll_ids'] and 1051 not in r['doll_ids'] for r in a['results'])


def test_unresolved_not_ranked_or_refined():
    d=data()
    d['templates'][0]['actions'][1]['events'][0]['hit']['component_index']=99
    r=search_roster(**d,path_budget=4,path_strategy='adaptive',team_budget=3)
    assert r['results'][0]['status']=='unresolved_paths' and [1021,1024] not in r['ranking']


def test_account_review_passes_adaptive_options():
    b,s,d,review=inputs()
    second=deepcopy(review['skills'][0])
    second.update(skill_id=10510501,cooldown_on_use=2)
    review['skills'].append(second)
    r=search(b,s,d,[review],path_budget=1,path_strategy='adaptive',team_budget=1,team_strategy='adaptive',refine_top=1,refine_path_budget=2)
    assert r['refinement']['ranking']==[[1051]]
    assert r['refinement']['results'][0]['path_coverage_complete']
    assert not r['full_combat_coverage']


@pytest.mark.parametrize('kwargs',[dict(path_strategy='adaptive'),dict(team_strategy='adaptive'),dict(team_budget=0),dict(team_budget=129),dict(team_budget=2,offset=1),dict(refine_path_budget=4),dict(refine_top=1),dict(path_strategy='adaptive',path_budget=4,refine_top=1,refine_path_budget=3),dict(path_budget=1,refine_top=1,refine_path_budget=4),dict(path_strategy='wrong'),dict(team_strategy='wrong')])
def test_invalid_budgets(kwargs):
    with pytest.raises(ValueError):search_roster(**data(),**kwargs)


def test_equal_budget_comparison_on_mixed_skill_fixture():
    d=large_data()
    d['required']=[1021,1022,1024,1035,1041]
    uniform=search_roster(**d,path_strategy='stratified',path_budget=24)['results'][0]
    adaptive=search_roster(**d,path_strategy='adaptive',path_budget=24)['results'][0]
    assert uniform['expected_damage']==792 and adaptive['expected_damage']==880
    assert uniform['evaluated_orders']==adaptive['evaluated_orders']==24
    # A smaller budget is a counterexample to universal superiority.
    small_uniform=search_roster(**d,path_strategy='stratified',path_budget=4)['results'][0]
    small_adaptive=search_roster(**d,path_strategy='adaptive',path_budget=4)['results'][0]
    assert small_uniform['expected_damage']==880 and small_adaptive['expected_damage']==704


def test_global_full_range_ignores_page_size_but_reports_missing_templates():
    d=data()
    r=search_roster(**d,team_budget=3,max_teams=1,path_budget=4)
    assert r['evaluated_teams']==3 and r['candidate_coverage_complete']
    assert r['template_ready_selection_complete'] and r['screening_evaluated_orders']==8
    d['templates'].pop()
    r=search_roster(**d,team_budget=3,max_teams=1,path_budget=4)
    assert r['template_ready_selection_complete'] and not r['candidate_coverage_complete']
    assert r['missing_templates'] and r['evaluated_teams']==1
    d['required']=[1041]
    r=search_roster(**d,team_budget=3,team_strategy='adaptive',path_strategy='adaptive',path_budget=1,refine_top=1,refine_path_budget=4)
    assert r['evaluated_teams']==0 and r['refinement']['ranking']==[]
