from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat import roster_search as rs
from test_combat_roster_cycles import cycle_data
from test_combat_roster_search import data, account_data
from test_combat_roster_mechty_auto_awaken import auto


def run(d, **options):
    kw=dict(path_budget=2,path_strategy='adaptive',refine_top=3,refine_path_budget=16,refine_total_budget=40)
    kw.update(options)
    return rs.search_roster(**{**d, **kw})


def check(r):
    f=r['refinement']
    assert f['charged_path_slots']+f['unused_path_slots']==f['requested_total_path_budget']
    assert sum(s['requested_path_budget'] for s in f['stages'])==f['charged_path_slots']
    assert f['stage_newly_evaluated_orders']+f['stage_reused_prior_orders']==f['stage_evaluated_orders']
    assert f['stage_evaluated_orders']<=f['charged_path_slots']
    assert all(s['newly_evaluated_orders']<=s['evaluated_orders']<=s['requested_path_budget'] for s in f['stages'])
    assert f['scope']=='shortlist_only_not_global_optimum'
    return f


def test_real_rank_recovery():
    d=cycle_data(); original=deepcopy(d)
    r=run(d); f=check(r); exact=rs.search_roster(**d)
    assert r['ranking'][0]!=exact['ranking'][0]
    assert f['combined_ranking']==exact['ranking']
    assert f['combined_ranked_scores'][0]['expected_damage']==exact['results'][0]['expected_damage']
    assert f['stage_count']>len(f['results']) and not r['candidate_coverage_complete']
    for row in f['results']:
        fresh=rs.search_roster(**{**d,'required':row['doll_ids']},path_strategy='adaptive',path_budget=row['refinement_requested_path_budget'])['results'][0]
        for k in ('expected_damage','best_orders','best_replay_events','best_turns','status_counts','sampled_path_indices'):
            assert row[k]==fresh[k]
    assert d==original and run(d)==r


@pytest.mark.parametrize('budget',[3,6,9,18,40,512])
def test_budget(budget):
    f=check(run(cycle_data(),refine_total_budget=budget))
    assert len(f['combined_ranking'])==3
    if budget>=9: assert len(f['results'])==3
    if budget==512: assert all(x['path_coverage_complete'] for x in f['combined_ranked_scores'])


def test_complete_screening_retained():
    f=check(run(data()))
    assert len(f['results'])==1 and len(f['combined_ranked_scores'])==3
    assert sum(not x['refined'] for x in f['combined_ranked_scores'])==2
    assert f['not_refined_ranked_teams']==2


def test_failure_and_recovery():
    initial=[dict(doll_ids=[i],status=status,path_coverage_complete=False,declared_orders=8,**({'expected_damage':Decimal(10)} if i==1 else {})) for i,status in [(1,'ranked'),(2,'no_complete_path')]]
    def evaluate(team,budget,memo,store):
        assert store
        if team==[1]: return dict(doll_ids=team,status='unresolved_paths',evaluated_orders=budget,path_coverage_complete=False,declared_orders=8)
        return dict(doll_ids=team,status='ranked',expected_damage=Decimal(20),evaluated_orders=budget,path_coverage_complete=budget==8,declared_orders=8)
    rows,stats=rs._dynamic_refinement([(x,None) for x in initial],evaluate,2,8,30)
    assert rows[0]['status']=='unresolved_paths' and 'expected_damage' not in rows[0]
    assert rows[1]['expected_damage']==20 and rows[1]['screening_status']=='no_complete_path'
    assert sum(x['doll_ids']==[1] for x in stats['stages'])==1


def test_blocked_reserve():
    d=data(); d['templates'][1]['resource']['initial_points']=0
    f=check(run(d,path_budget=1,refine_top=2,refine_total_budget=12))
    assert any(x['screening_status']=='no_complete_path' for x in f['results'])
    assert all('expected_damage' not in x for x in f['results'] if x['status']!='ranked')


def test_account_and_awaken():
    b,session,d=account_data()
    r=run(d,bundle=b,panel_session=session,path_budget=1,refine_top=1,refine_total_budget=8)
    assert check(r)['combined_ranking']==r['ranking']
    d=auto(); f=check(run(d,path_budget=5,refine_top=1,refine_path_budget=13,refine_total_budget=30))
    row=f['results'][0]
    fresh=rs.search_roster(**{**d, "path_budget":row["refinement_requested_path_budget"], "path_strategy":"adaptive"})['results'][0]
    for k in ('expected_damage','best_orders','best_awaken_turns'): assert row[k]==fresh[k]


@pytest.mark.parametrize('opts',[dict(refine_total_budget=True),dict(refine_total_budget=2),dict(refine_total_budget=513),dict(refine_top=None,refine_path_budget=None)])
def test_invalid(opts):
    with pytest.raises(ValueError): run(data(),**opts)
