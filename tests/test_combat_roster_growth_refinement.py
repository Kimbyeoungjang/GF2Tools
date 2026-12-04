from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat import roster_search as rs
from test_combat_roster_cycles import cycle_data
from test_combat_roster_dynamic_refinement import run, check
from test_combat_roster_search import data, account_data


def test_opportunity_edges_only_declared_cross_doll():
    bank = {t['doll_id']: t for t in data()['templates']}
    assert rs._support_opportunities([1021, 1024], bank) == [(1024, 1021, 'explicit_buff')]
    assert not rs._support_opportunities([1024, 1041], bank)
    bank[1021]['peritya_support'] = {'eligible_source_skill_ids': [999]}
    assert not rs._support_opportunities([1021, 1041], bank)
    a = bank[1041]['actions'][0]
    a['events'][0]['hit']['attack_type'] = 'area'
    bank[1021]['peritya_support']['eligible_source_skill_ids'] = [a['candidate']['skill_id']]
    assert rs._support_opportunities([1021, 1041], bank) == [(1021, 1041, 'peritya_support')]


def test_growth_policy_allocates_to_observed_improvement():
    initial = [(dict(doll_ids=[i], status='ranked', expected_damage=Decimal(v),
                path_coverage_complete=False, declared_orders=32), None) for i,v in [(1,100),(2,40)]]
    def evaluate(team, budget, memo, store):
        v = 100 if team==[1] else (50 if budget<=6 else 150)
        return dict(doll_ids=team,status='ranked',expected_damage=Decimal(v),
                    evaluated_orders=budget,path_coverage_complete=False,declared_orders=32)
    fixed, a = rs._dynamic_refinement(initial,evaluate,2,16,22)
    growth, b = rs._dynamic_refinement(initial,evaluate,2,16,22,'growth_diversity')
    assert a['charged_path_slots']==b['charged_path_slots']==22
    assert a['stages'][2]['doll_ids']==[1]
    assert b['stages'][2]['doll_ids']==[2]
    assert b['stages'][2]['selection_reason']=='observed_growth'
    assert max(x['expected_damage'] for x in growth)==150
    assert max(x['expected_damage'] for x in fixed)==100


def test_reserve_replaces_only_nonleader():
    d=cycle_data()
    for t in d['templates']:
        if t['doll_id']==1041:
            for a in t['actions']:
                for e in a['events']:
                    if 'hit' in e: e['hit']['panel']['attack']=4000
    a=run(d,refine_top=2,refine_total_budget=12)['refinement']
    b=check(run(d,refine_top=2,refine_total_budget=12,refine_policy='growth_diversity'))
    assert b['support_reserved_team']==[1021,1024]
    assert a['shortlisted_teams'][0]==b['shortlisted_teams'][0]
    assert len(b['shortlisted_teams'])==2


@pytest.mark.parametrize('budget',[6,12,22,40])
def test_equal_budget_against_exhaustive(budget):
    d=cycle_data(); before=deepcopy(d)
    exact=max(r['expected_damage'] for r in rs.search_roster(**d)['results'] if r['status']=='ranked')
    for policy in ('score','growth_diversity'):
        r=run(d,refine_total_budget=budget,refine_policy=policy)
        f=check(r)
        assert f['combined_ranked_scores'][0]['expected_damage']<=exact
        for row in f['results']:
            fresh=rs.search_roster(**{**d,'required':row['doll_ids']},path_strategy='adaptive',path_budget=row['refinement_requested_path_budget'])['results'][0]
            assert row['status']==fresh['status']
            if row['status']=='ranked':
                assert row['expected_damage']==fresh['expected_damage'] and row['best_orders']==fresh['best_orders']
        assert not r['candidate_coverage_complete']
    assert d==before


def test_default_unchanged_and_policy_validation():
    d=data(); assert run(d)==run(d,refine_policy='score')
    for opts in ({'refine_policy':'unknown'}, {'refine_policy':'growth_diversity','refine_total_budget':None}):
        with pytest.raises(ValueError): run(d,**opts)


def test_account_policy():
    b,s,d=account_data()
    f=check(run(d,bundle=b,panel_session=s,path_budget=1,refine_top=1,refine_total_budget=8,refine_policy='growth_diversity'))
    assert f['policy']=='growth_diversity'


@pytest.mark.parametrize('attack,exact',[(1000,Decimal('3740.0')),(4000,Decimal('9020.0'))])
def test_altered_panels_exact_oracle(attack,exact):
    d=cycle_data()
    for t in d['templates']:
        if t['doll_id']==1041:
            for a in t['actions']:
                for e in a['events']:
                    if 'hit' in e: e['hit']['panel']['attack']=attack
    exhaustive=rs.search_roster(**d)
    assert exhaustive['candidate_coverage_complete']
    assert max(r['expected_damage'] for r in exhaustive['results'])==exact
    for budget in (6,12,22,40):
        for policy in ('score','growth_diversity'):
            f=check(run(d,refine_top=2,refine_total_budget=budget,refine_policy=policy))
            assert f['combined_ranked_scores'][0]['expected_damage']==exact
