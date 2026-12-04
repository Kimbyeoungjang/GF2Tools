"""Selected path capacity must not weaken validation or exhaustive bounds."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat import roster_search as rs, roster_springfield as sf
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds, MAX_SELECTED_TEMPLATES
from test_combat_roster_multi_health import case, compile_case, two_turn_case
from test_combat_roster_springfield_cycle import enable
from test_combat_roster_mechanics import action, local_hit, qiongjiu
from test_combat_roster_talis_multi import replay


def expanded_case():
    d=enable(case(),points=3)
    s=d['templates'][1]
    s[sf.CYCLE_FIELD][sf.BASIC_FLAG]=True
    s['actions'].append(action(sf.BASIC,[dict(event='confirmed_hit',hit=local_hit(sf.BASIC,6))],name='basic_physical'))
    s['resource']['initial_cooldowns'].append(dict(skill_id=sf.BASIC,remaining=0))
    d['templates'].append(qiongjiu([10550701,10250702]))
    d['pool'].append(1027); d['pool'].sort(); d['team_size']=4
    s[sf.OVERFLOW_FIELD][sf.MULTI_HEALTH_FIELD]['recipient_panels'].append(dict(doll_id=1027,initial_hp=7000,max_hp=9000))
    return d


def test_large_conditional_catalog_and_selected_replay():
    d=expanded_case(); old=deepcopy(d); sc=compile_case(d)
    assert len(sc['rounds'][0]['actions'])>24
    r=rs.search_roster(**d,path_budget=8,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    assert r['evaluated_orders']==8 and not r['path_coverage_complete']
    assert replay(d,r)['expected_total']['after']==r['expected_damage'] and d==old
    with pytest.raises(ValueError,match='24'):
        search_team_rounds(**sc)
    with pytest.raises(ValueError,match='24'):
        search_team_rounds(**sc,selected_path=r['best_orders'][0])


def test_tololo_large_multi_round_selected_only():
    d=two_turn_case(1000); d['turns']=3; sc=compile_case(d)
    with pytest.raises(ValueError,match='1000'):
        search_team_rounds(**sc)
    r=rs.search_roster(**d,path_budget=8,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    assert replay(d,r)['expected_total']['after']==r['expected_damage']
    assert len(r['best_turns'])==3


def test_selected_validation_still_checks_unused_actions():
    d=expanded_case(); sc=compile_case(d)
    r=rs.search_roster(**d,path_budget=4,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    path=r['best_orders'][0]; used={x['action_id'] for x in path}
    a=next(a for a in sc['rounds'][0]['actions'] if a['id'] not in used and 'springfield_cycle' in a)
    a['springfield_followup']['candidate']['skill_id']=123
    with pytest.raises(ValueError):search_team_rounds(**sc,selected_path=path,selected_path_only=True)


def test_selected_catalog_upper_bound():
    sc=compile_case(expanded_case()); a=sc['rounds'][0]['actions'][0]
    while len(sc['rounds'][0]['actions'])<=MAX_SELECTED_TEMPLATES:
        sc['rounds'][0]['actions'].append(dict(deepcopy(a),id=f"overflow{len(sc['rounds'][0]['actions'])}"))
    with pytest.raises(ValueError,match='64'):
        search_team_rounds(**sc,selected_path=[],selected_path_only=True)


def test_inactive_cycle_reuse_preserves_declared_paths_and_damage():
    d=expanded_case(); d['templates'][1]['resource']['initial_points']=0
    sc=compile_case(d)
    a=rs._evaluate_paths(sc,16,'guided',_reuse_replays=False)
    b=rs._evaluate_paths(sc,16,'guided')
    stats=b.pop('replay_cache'); a.pop('replay_cache')
    assert a==b
    assert stats.get('inactive_cycle_hits',0)>0,stats
    assert stats['inactive_cycle_retained_bytes']<=1024*1024
