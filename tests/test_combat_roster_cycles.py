"""Multi-turn roster ranking is based on legal complete replayed cycles."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster, _cycle_at, _cycle_neighbors, _compile
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_search import data
from test_combat_roster_adaptive import large_data
from test_combat_roster_templates import inputs, search


def cycle_data():
    d = data()
    d.update(turns=2, turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    for t in d['templates']:
        for a in t['actions']:
            if a['id']!='buff':
                a['candidate']['cooldown_on_use']=1
    return d


def test_buff_cycle_and_replay():
    d=cycle_data()
    original=deepcopy(d)
    r=search_roster(**d)
    assert d==original and r['candidate_coverage_complete'] and r['turns']==2
    win=r['results'][0]
    assert r['ranking'][0]==[1021,1024] and win['expected_damage']==Decimal('2347.6')
    assert win['declared_orders']==16 and win['ranked_orders']==12
    assert [t['expected_damage'] for t in win['best_turns']]==[Decimal('1138.6'),Decimal('1209')]
    assert [a['action_id'] for a in win['best_turns'][0]['actions']]==['1024:buff','1021:attack']
    assert {a['action_id'] for a in win['best_turns'][1]['actions']}=={'1024:basic','1021:attack'}
    assert win['best_turns'][1]['resources'][1]['points']==1
    assert replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=win['members'],
        tololo_initial=[],events=win['best_replay_events'])['expected_total']['after']==win['expected_damage']


def test_exhaustive_selected_cycle_matches():
    d=cycle_data()
    a=search_roster(**d)
    b=search_roster(**d,path_budget=16,path_strategy='adaptive')
    assert b['candidate_coverage_complete'] and a['ranking']==b['ranking']
    assert [t['expected_damage'] for t in a['results']]==[t['expected_damage'] for t in b['results']]
    assert [t['ranked_orders'] for t in a['results']]==[t['ranked_orders'] for t in b['results']]


def test_no_legal_cycle_without_cooldown_tick():
    d=cycle_data()
    d['turn_boundary']['cooldowns_tick']=False
    r=search_roster(**d)
    assert not r['ranking'] and all(t['status']=='no_complete_path' for t in r['results'])


def test_external_gain_changes_legality_and_caps():
    d=cycle_data()
    d.update(team_size=1,required=[1021],turns=3)
    d['templates'][1]['resource']['initial_points']=1
    assert not search_roster(**d)['ranking']
    d['turn_boundary']['external_gains']=[dict(doll_id=1021,points=64)]
    row=search_roster(**d)['results'][0]
    assert row['expected_damage']==2970 and [t['resources'][1]['points'] for t in row['best_turns']]==[0,5,5]


def test_buff_expiration_changes_third_turn():
    d=cycle_data()
    d.update(required=[1021,1024],turns=3)
    tick=search_roster(**d)['results'][0]
    d['turn_boundary']['buffs_tick']=False
    hold=search_roster(**d)['results'][0]
    assert tick['expected_damage']==Decimal('3408') and hold['expected_damage']==Decimal('3556.6')
    assert [t['expected_damage'] for t in tick['best_turns']]==[Decimal('1060.4'),Decimal('1138.6'),Decimal('1209')]
    assert tick['best_turns'][1]['actions'][0]['action_id']=='1024:buff'


def test_cycle_indices_and_neighbors():
    groups=[[dict(id=f'{u}:{i}',unit_id=u) for i in range(2)] for u in (1,2)]
    paths=[_cycle_at(groups,i,2) for i in range(64)]
    assert len({tuple((a['turn'],a['action_id']) for a in p) for p in paths})==64
    for i in (0,17,63):
        n=list(_cycle_neighbors(groups,i,2))
        assert len(set(n))==len(n)==6 and i not in n
        assert all(i in _cycle_neighbors(groups,x,2) for x in n)


def test_large_cycle_selected_path_bypasses_only_exhaustive_node_limit():
    d=large_data()
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    r=search_roster(**d,path_budget=3,path_strategy='adaptive')
    row=r['results'][0]
    assert row['status']=='ranked' and row['declared_orders']==3840**2
    assert row['evaluated_orders']==3 and not row['path_coverage_complete']
    assert len(row['best_turns'])==2 and len(row['best_orders'][0])==10
    scenario,members=_compile(row['doll_ids'],{t['doll_id']:t for t in d['templates']},d['target'],d['turns'],d['turn_boundary'])
    with pytest.raises(ValueError,match='1000'):
        search_team_rounds(revision=d['revision'],members=members,**scenario)


def test_account_review_cycle():
    b,s,d,review=inputs()
    r=search(b,s,d,[review],turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]),path_budget=1)
    row=r['results'][0]
    assert row['status']=='ranked' and row['path_coverage_complete'] and len(row['best_turns'])==2
    assert row['expected_damage']==2*search(b,s,d,[review])['results'][0]['expected_damage']


@pytest.mark.parametrize('fault',['missing','wrong_type','extra','duplicates','unknown','zero','turn_limit','one_turn'])
def test_invalid_boundaries(fault):
    d=cycle_data()
    if fault=='missing':d.pop('turn_boundary')
    elif fault=='wrong_type':d['turn_boundary']['cooldowns_tick']=1
    elif fault=='extra':d['turn_boundary']['unknown']=True
    elif fault=='duplicates':d['turn_boundary']['external_gains']=[dict(doll_id=1021,points=1)]*2
    elif fault=='unknown':d['turn_boundary']['external_gains']=[dict(doll_id=9999,points=1)]
    elif fault=='zero':d['turn_boundary']['external_gains']=[dict(doll_id=1021,points=0)]
    elif fault=='turn_limit':d['turns']=5
    elif fault=='one_turn':d['turns']=1
    with pytest.raises(ValueError):search_roster(**d)


def test_blocked_prefix_guides_adaptive_repair():
    b,s,d,review=inputs()
    review['skills'][0]['cooldown_on_use']=2
    alt=deepcopy(review['skills'][0])
    alt['skill_id']=10510501
    review['skills'].append(alt)
    kw=dict(turns=3,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]),path_strategy='adaptive')
    blocked=search(b,s,d,[review],path_budget=3,**kw)['results'][0]
    assert blocked['status']=='no_complete_path' and blocked['sampled_path_indices']==[0,7,3]
    repaired=search(b,s,d,[review],path_budget=4,**kw)['results'][0]
    assert repaired['status']=='ranked' and repaired['sampled_path_indices']==[0,7,3,2]
    assert repaired['ranked_orders']==1 and not repaired['path_coverage_complete']
    path=repaired['best_orders'][0]
    assert path[0]['action_id']==path[2]['action_id']!=path[1]['action_id']


def test_four_turn_resource_trace():
    d=cycle_data()
    d.update(team_size=1,required=[1021],turns=4)
    d['turn_boundary']['external_gains']=[dict(doll_id=1021,points=1)]
    row=search_roster(**d,path_budget=1)['results'][0]
    assert row['expected_damage']==3960 and len(row['best_turns'])==4
    assert all(t['resources'][1]['points']==2 for t in row['best_turns'])
