"""Test roster selection against the actual round engine, not a panel sum."""
from copy import deepcopy
from decimal import Decimal
from itertools import combinations
from pathlib import Path
import json

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster, _combination_at
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_observed_search import account_panel_input


def data():
    return json.loads((Path(__file__).parents[1]/'examples/roster_search_SYNTHETIC.json').read_text())


def test_full_roster_synergy_and_replay():
    d=data()
    old=deepcopy(d)
    r=search_roster(**d)
    assert d==old
    assert r['candidate_teams']==r['ranked_teams']==3 and r['candidate_coverage_complete']
    assert r['ranking']==[[1021,1024],[1021,1041],[1024,1041]]
    winner=r['results'][0]
    assert winner['expected_damage']==Decimal('1138.6')
    assert [x['action_id'] for x in winner['best_orders'][0]]==['1024:buff','1021:attack']
    assert {a['skill_id'] for a in winner['action_catalog']}=={10210701,10240401,10240101}
    replay=replay_team_sequence(revision=d['revision'], model=SEQUENCE_MODEL,
        members=[dict(unit_id=i,doll_id=did,rank=0) for i,did in enumerate(winner['doll_ids'],1)],
        tololo_initial=[], events=winner['best_replay_events'])
    assert replay['expected_total']['after']==winner['expected_damage']


def test_required_excluded_and_single_doll():
    d=data()
    d.update(required=[1021],excluded=[1024])
    r=search_roster(**d)
    assert r['candidate_teams']==1 and r['ranking']==[[1021,1041]]
    d.update(team_size=1,excluded=[])
    r=search_roster(**d)
    assert r['ranking']==[[1021]] and r['results'][0]['expected_damage']==990


def test_page_coverage_and_determinism():
    d=data()
    first=search_roster(**d,max_teams=1)
    second=search_roster(**d,offset=first['next_offset'],max_teams=1)
    third=search_roster(**d,offset=second['next_offset'],max_teams=1)
    assert [r['results'][0]['doll_ids'] for r in (first,second,third)]==[[1021,1024],[1021,1041],[1024,1041]]
    assert third['next_offset'] is None and not any(r['candidate_coverage_complete'] for r in (first,second,third))
    assert search_roster(**d,offset=3)['results']==[]
    with pytest.raises(ValueError):search_roster(**d,offset=4)


@pytest.mark.parametrize('n',range(1,9))
def test_combination_index(n):
    for k in range(n+1):
        for i,c in enumerate(combinations(list(range(n)),k)):
            assert _combination_at(list(range(n)),k,i)==list(c)


def test_missing_template_never_scored_zero():
    d=data()
    d['templates'].pop()
    r=search_roster(**d)
    assert r['candidate_teams']==3 and r['template_ready_teams']==1
    assert r['missing_templates']==[dict(doll_id=1041,reason='missing_template')]
    assert not r['candidate_coverage_complete']
    d['required']=[1041]
    r=search_roster(**d)
    assert r['template_ready_teams']==0 and r['results']==[] and r['best_teams_on_page']==[]


def test_buff_absent_recipient_without_fallback_not_ranked():
    d=data()
    d['templates'][0]['actions'].pop()
    r=search_roster(**d)
    assert r['results'][-1]['status']=='not_evaluated'
    assert 'expected_damage' not in r['results'][-1] and not r['candidate_coverage_complete']


def test_blocked_action_not_zero_or_error():
    d=data()
    d['templates'][1]['resource']['initial_points']=0
    r=search_roster(**d)
    assert r['results'][0]['status']=='no_complete_path' and r['results'][1]['status']=='no_complete_path'
    assert r['ranking']==[[1024,1041]]


def test_unresolved_branch_not_ranked_even_if_other_path_works():
    d=data()
    d['templates'][0]['actions'][1]['events'][0]['hit']['component_index']=99
    r=search_roster(**d)
    assert r['results'][0]['status']=='unresolved_paths'
    assert 'expected_damage' not in r['results'][0]


@pytest.mark.parametrize('fault',['duplicate','locked_excluded','unknown_pool','bool_size','target_collision','rank_conflict','panel_none','foreign_event','unconfirmed','duplicate_action','budget'])
def test_bad_contract(fault):
    d=data()
    if fault=='duplicate':d['templates'].append(deepcopy(d['templates'][0]))
    elif fault=='locked_excluded':d.update(required=[1021],excluded=[1021])
    elif fault=='unknown_pool':d['required']=[99999]
    elif fault=='bool_size':d['team_size']=True
    elif fault=='target_collision':d['target']['target_id']=1
    elif fault=='rank_conflict':d['templates'][1]['rank']=1
    elif fault=='panel_none':d['templates'][1]['actions'][0]['events'][0]['hit']['panel']=None
    elif fault=='foreign_event':d['templates'][1]['actions'][0]['events'][0]={'event':'arbitrary'}
    elif fault=='unconfirmed':d['templates'][1]['actions'][0]['candidate']['other_requirements_confirmed']=False
    elif fault=='duplicate_action':d['templates'][1]['actions']*=2
    else:d['max_teams']=33
    with pytest.raises(ValueError):search_roster(**d)


def account_data():
    b,a=account_panel_input()
    row=a['rounds'][0]['actions'][0]
    row.pop('unit_id')
    hit=row['events'][0]['hit']
    target={k:hit.pop(k) for k in ('target_id','target_base_defense','cover_multiplier')}
    hit.pop('attacker_id')
    resource={k:v for k,v in a['events'][0].items() if k not in ('event','occurrence','unit_id')}
    d=dict(revision=a['revision'],team_size=1,required=[],excluded=[],templates=[dict(doll_id=1051,rank=0,resource=resource,actions=[row])],target=target,
        confirmed_account_panel_no_overlap=True)
    return b,a['panel_session'],d


def test_account_actual_panel_binding():
    b,session,d=account_data()
    r=search_roster(**d,bundle=b,panel_session=session)
    assert r['account_mode'] and r['ranking']==[[1051]]
    row=r['results'][0]
    assert row['panel_coverage'][0]['panel']['attack']=='228.766'
    assert row['loadout_coverage'][0]['key_ids']==[]
    assert next(e for e in row['best_replay_events'] if e['event']=='confirmed_hit')['hit']['panel']['attack']=='228.766'


def test_account_missing_or_wrong_rank_and_unowned():
    b,session,d=account_data()
    b.rows['dolls.csv'][0]['rank']='1'
    r=search_roster(**d,bundle=b,panel_session=session)
    assert r['missing_templates']==[dict(doll_id=1051,reason='account_rank_mismatch')]
    assert not r['ranking']
    d['pool']=[1021]
    with pytest.raises(ValueError):search_roster(**d,bundle=b,panel_session=session)


def test_account_no_synthetic_fallback():
    b,session,d=account_data()
    b.archive_sha256='b'*64
    r=search_roster(**d,bundle=b,panel_session=session)
    assert r['results'][0]['status']=='not_evaluated' and not r['ranking']
    d['templates'][0]['actions'][0]['events'][0]['hit']['panel']=dict(attack=1000,crit_rate=20,crit_damage=150)
    with pytest.raises(ValueError):search_roster(**d,bundle=b,panel_session=session)


def test_budgeted_full_paths_matches_exhaustive():
    d=data()
    old=search_roster(**d)
    new=search_roster(**d,path_budget=4)
    assert new['candidate_coverage_complete'] and new['team_coverage_complete']
    assert new['ranking']==old['ranking']
    for a,b in zip(old['results'],new['results']):
        assert a['expected_damage']==b['expected_damage']
        assert a['ranked_orders']==b['ranked_orders']==b['evaluated_orders']
        assert a['best_orders']==b['best_orders']
        assert b['path_coverage_complete']


def test_bounded_search_is_deterministic_and_not_complete():
    d=data()
    a=search_roster(**d,path_budget=1)
    b=search_roster(**d,path_budget=1)
    assert a==b and a['team_coverage_complete'] and not a['candidate_coverage_complete']
    assert a['ranking_scope']=='partial_path_comparison'
    assert all(r['evaluated_orders']==1 and not r['path_coverage_complete'] for r in a['results'])


def test_path_unranking_is_complete_and_unique():
    from itertools import product, permutations
    from gfl2tool.services.doll_combat.roster_search import _path_at
    groups=[[dict(id=f'{u}:{i}',unit_id=u) for i in range(n)] for u,n in enumerate([2,3,1,2],1)]
    expected=[tuple(a['id'] for a in order) for selected in product(*groups) for order in permutations(selected)]
    actual=[tuple(a['action_id'] for a in _path_at(groups,i)) for i in range(len(expected))]
    assert actual==expected and len(set(actual))==len(expected)
    with pytest.raises(ValueError):_path_at(groups,len(expected))


@pytest.mark.parametrize('size,options,orders',[(5,2,3840),(6,1,720)])
def test_large_team_budgeted_path_replay(size,options,orders):
    d=data()
    templates=[]
    for did in (1021,1022,1024,1035,1041,1051)[:size]:
        t=deepcopy(d['templates'][2])
        t['doll_id']=did
        sid=did*10000+101
        t['resource']['initial_cooldowns']=[dict(skill_id=sid,remaining=0)]
        a=t['actions'][0]
        a['candidate'].update(skill_id=sid,spent_points=0,cooldown_on_use=0)
        a['events'][0]['hit']['selection']['skill_id']=sid
        # Synthetic alternatives, not an assertion of actual game variants.
        if options==2:
            alternate=deepcopy(a)
            alternate['id']='alternate'
            alternate['events'][0]['hit']['other_effects']['damage_bonus_percent']=10
            t['actions'].append(alternate)
        templates.append(t)
    d.update(team_size=size,pool=[t['doll_id'] for t in templates],templates=templates)
    exact=search_roster(**d)
    assert exact['results'][0]['status']=='not_evaluated' and '1000' in exact['results'][0]['reason']
    result=search_roster(**d,path_budget=4)
    row=result['results'][0]
    assert row['status']=='ranked' and row['declared_orders']==orders and row['ranked_orders']==4
    assert len(row['best_orders'][0])==size and not row['path_coverage_complete']
    replay=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=[],events=row['best_replay_events'])
    assert replay['expected_total']['after']==row['expected_damage']


@pytest.mark.parametrize('budget',[0,33,True])
def test_invalid_path_budget(budget):
    with pytest.raises(ValueError):search_roster(**data(),path_budget=budget)
