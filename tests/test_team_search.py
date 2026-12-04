from copy import deepcopy
from decimal import Decimal
from itertools import permutations
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.registry import BY_DOLL
from test_team_branches import SID, setup, node, reviewed_cases
from test_team_survival import m, start
from test_team_resources import init, h


def action(name, unit=1, cost=1, cooldown=4, events=None):
    n = node(name, unit, cost, cooldown)
    return dict(id=name, unit_id=unit, candidate=n['candidate'], events=events or [])


def hit(unit, sid=SID, target=99):
    row = h(1, unit, sid, target=target)
    row.pop('occurrence')
    return row


def config(actions, horizon=2, units=2):
    args = setup([])
    args.pop('branches')
    args.update(actions=actions, action_count=horizon, members=[m(i,1021) for i in range(1,units+1)],
                events=[init(i,i,[(SID,0)],points=3) for i in range(1,units+1)]+[start(units+1)])
    return args


def test_example_matches_manual_branch():
    data = json.loads((Path(__file__).resolve().parents[1]/'examples/team_search_SYNTHETIC.json').read_text())
    original = deepcopy(data)
    result = search_team_orders(**data)
    assert data == original
    assert result['declared_orders'] == result['ranked_orders'] == 2
    assert result['comparison_groups'][0]['best_orders'] == [['buff','attack']]
    assert {tuple(r['action_ids']):r['modeled_delta']['after'] for r in result['branches'] if r['leaf']} == {
        ('buff','attack'):Decimal('1138.6'), ('attack','buff'):Decimal('990.0')}


@pytest.mark.parametrize('units,horizon',[(1,1),(3,2),(3,3),(4,4),(5,5)])
def test_exhaustive_orders(units,horizon):
    actions = [action(str(i),i) for i in range(1,units+1)]
    result = search_team_orders(**config(actions,horizon,units))
    expected = set(permutations([a['id'] for a in actions],horizon))
    assert result['declared_orders'] == result['ranked_orders'] == len(expected)
    assert {tuple(x) for x in result['comparison_groups'][0]['best_orders']} == expected
    assert result['declared_nodes'] == sum(len(list(permutations(actions,d))) for d in range(1,horizon+1))


def test_alternatives_for_same_unit_are_exclusive():
    actions = [action('a'), action('a-alt',cost=2), action('b',2)]
    result = search_team_orders(**config(actions))
    assert result['declared_orders'] == 4
    assert {tuple(o) for o in result['comparison_groups'][0]['best_orders']} == {('a','b'),('b','a'),('a-alt','b'),('b','a-alt')}


def test_pruned_unready_order_is_not_ranked():
    result = search_team_orders(**config([action('blocked',cost=4),action('ready',2),action('alternative')]))
    assert result['declared_orders'] == 4 and result['ranked_orders'] == 2
    assert result['visited_nodes'] == 6
    assert all('blocked' not in order for order in result['comparison_groups'][0]['best_orders'])


def test_local_hit_and_cast_binding_with_peritya_reduction():
    a = action('attack', events=[hit(1,target=99),hit(1,target=99),hit(1,target=100),{'event':'team_resource_peritya_reduction'}])
    result = search_team_orders(**config([a,action('other',2)]))
    leaves = [r for r in result['branches'] if r['leaf']]
    assert len(leaves) == 2 and all(r['status']=='replayed' for r in leaves)
    assert all(r['snapshot']['resource_states'][1]['cooldowns']==[{'skill_id':SID,'remaining':2}] for r in leaves)
    assert all(r['snapshot']['hit_count']==3 for r in leaves)


def test_bad_order_does_not_affect_other_paths():
    a = action('bad',events=[hit(1,target=2)])
    result = search_team_orders(**config([a, action('good'), action('other',2)]))
    assert result['ranked_orders']==2
    assert any(r['status']=='invalid_branch' for r in result['branches'])


@pytest.mark.parametrize('actions,horizon',[
    ([],1),([action('a'),action('a')],1),([action('a'),action('b')],2),
    ([action('a',events=[{'event':'confirmed_turn_start','turn':2}])],1),
    ([action('a',events=[dict(hit(1),occurrence=3)])],1),
    ([action('a',events=[hit(2)])],1),
    ([action('a',events=[hit(1,1234)])],1),
    ([action('a',events=[{'event':'team_resource_cast_hits'},hit(1)])],1),
    ([action('a',events=[{'event':'team_resource_cast_hits'}]*2)],1),
    ([action('a',events=[{'event':'team_resource_cast_hits','cast_occurrence':1}])],1),
    ([action('a')],0),([action('a')],True),
])
def test_invalid_templates(actions,horizon):
    with pytest.raises(ValueError):
        search_team_orders(**config(actions,horizon))


def test_budget_rejects_not_truncates():
    with pytest.raises(ValueError,match='400'):
        search_team_orders(**config([action(str(i),i) for i in range(1,7)],6,6))


def test_event_budget():
    args = config([action('a',events=[hit(1)]*60)],1)
    with pytest.raises(ValueError,match='상한'):
        search_team_orders(**args)


@pytest.mark.parametrize('did,rank,sid',reviewed_cases())
def test_reviewed_casts(did,rank,sid):
    spend_all = BY_DOLL[did].SKILL_TERMS.get(sid,(None,))[0]=='spend_all'
    a = action('reviewed',cost=None if spend_all else 1)
    a['candidate']['skill_id'] = sid
    if sid in getattr(BY_DOLL[did], 'SKILL_CRITICAL_CHAINS', {}):
        from test_team_sequence import hit as sequence_hit
        a['events'] = [dict(event='makiatto_first_hit', hit=sequence_hit(1,sid,rank,'ice'))]
        if BY_DOLL[did].SKILL_CRITICAL_CHAINS[sid][1]:
            a['events'].append(dict(event='makiatto_second_hit', hit=sequence_hit(1,sid,rank,'ice')))
    args = config([a],1,1)
    args.update(members=[m(1,did,rank)],events=[init(1,1,[(sid,0)],points=4),start(2)])
    result = search_team_orders(**args)
    assert result['ranked_orders']==1
    assert result['branches'][0]['snapshot']['resource_states'][1]['remaining_points']==(0 if spend_all else 3)
