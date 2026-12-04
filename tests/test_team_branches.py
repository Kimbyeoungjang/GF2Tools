from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.team_branches import compare_team_branches
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
from test_team_survival import REV, e, m, start
from test_team_resources import init, h, receipt
from test_team_readiness import candidate, reviewed_cases
from gfl2tool.services.doll_combat.registry import BY_DOLL

SID = 10210701


def node(name, unit=1, cost=1, cooldown=4, events=None, children=None):
    return dict(id=name, unit_id=unit, candidate=candidate(SID,cost,cooldown),
                events=events or [], children=children or [])


def setup(branches, events=None):
    return dict(revision=REV, members=[m(1,1021),m(2,1021)], model=SEQUENCE_MODEL,
                tololo_initial=[], events=events if events is not None else [init(1,1,[(SID,0)],points=2),init(2,2,[(SID,0)],points=3),start(3)], branches=branches)


def test_branch_independence_and_pruning():
    branches=[node('A',events=[h(6,1,SID)],children=[node('A-again',children=[node('unvisited')]),node('A-B',2,events=[h(9,2,SID)])]),
              node('B',2,events=[h(6,2,SID)],children=[node('B-A',events=[h(9,1,SID)])])]
    args=setup(branches); original=deepcopy(args)
    out=compare_team_branches(**args); rows={r['id']:r for r in out['branches']}
    assert args==original and out['declared_nodes']==6 and out['visited_nodes']==5
    assert rows['A-again']['status']=='blocked' and 'unvisited' not in rows
    assert rows['A']['snapshot']['resource_states'][1]['remaining_points']==1
    assert rows['B']['snapshot']['resource_states'][1]['remaining_points']==2
    assert rows['A-B']['snapshot']['expected_total']==rows['B-A']['snapshot']['expected_total']
    assert out['comparison_groups']==[dict(action_count=2,final_turn=1,ordered_ids=['A-B','B-A'],best_ids=['A-B','B-A'])]


def test_invalid_branch_does_not_contaminate_sibling():
    out=compare_team_branches(**setup([node('bad',events=[e(6,'not_a_real_event')]),node('good',events=[h(6,1,SID)])]))
    assert [r['status'] for r in out['branches']]==['invalid_branch','replayed']
    assert out['branches'][1]['snapshot']['resource_states'][1]['remaining_points']==1
    assert out['comparison_groups'][0]['best_ids']==['good']


@pytest.mark.parametrize('cost,cd,expected',[(3,4,'blocked'),(None,4,'unknown'),(1,None,'unknown'),(0,0,'replayed')])
def test_status(cost,cd,expected):
    out=compare_team_branches(**setup([node('x',cost=cost,cooldown=cd)]))
    assert out['branches'][0]['status']==expected


def test_explicit_cooldown_elapsed_and_turn_groups():
    out=compare_team_branches(**setup([node('a',events=[start(6,2),receipt(7,1,'confirmed_cooldown_elapsed',skill_id=SID,units=4)],children=[node('next')]),node('b')]))
    assert out['branches'][1]['status']=='replayed'
    assert [(r['action_count'],r['final_turn']) for r in out['comparison_groups']]==[(1,1),(2,2)]


def test_no_implicit_cooldown_tick():
    out=compare_team_branches(**setup([node('a',events=[start(6,2)],children=[node('next')])]))
    assert out['branches'][1]['status']=='blocked' and not out['comparison_groups']


@pytest.mark.parametrize('branches',[
    [], [node('x'),node('x')], [node('x',events=[h(5,1,SID)])],
    [node('x',events=[receipt(6,1,'confirmed_skill_cast',skill_id=SID,spent_points=1,cooldown_on_use=4,other_requirements_confirmed=True)])],
    [node(str(i)) for i in range(33)], [node('x',children='wrong')],
])
def test_invalid_tree(branches):
    with pytest.raises(ValueError): compare_team_branches(**setup(branches))


def test_depth_limit():
    root=node('7')
    for i in range(6,0,-1): root=node(str(i),children=[root])
    with pytest.raises(ValueError,match='깊이'): compare_team_branches(**setup([root]))


def test_event_limit():
    with pytest.raises(ValueError,match='64'): compare_team_branches(**setup([node('x')],[start(i,i) for i in range(1,64)]))


def test_example_order_effect():
    example=Path(__file__).resolve().parents[1]/'examples/team_branches_SYNTHETIC.json'
    data=json.loads(example.read_text())
    out=compare_team_branches(**data); rows={r['id']:r for r in out['branches']}
    assert all(r['status']=='replayed' for r in rows.values())
    assert rows['attack-after-buff']['modeled_delta']['after'] > rows['buff-after-attack']['modeled_delta']['after']
    assert rows['attack-after-buff']['modeled_delta']['before']==rows['buff-after-attack']['modeled_delta']['before']
    assert out['comparison_groups'][0]['best_ids']==['attack-after-buff']
    assert isinstance(rows['attack-after-buff']['modeled_delta']['after'],Decimal)


@pytest.mark.parametrize('did,rank,sid', reviewed_cases())
def test_all_reviewed_casts_branch_receipt(did,rank,sid):
    spend_all=BY_DOLL[did].SKILL_TERMS.get(sid,(None,))[0]=='spend_all'
    branch=node('reviewed',cost=None if spend_all else 1)
    branch['candidate']['skill_id']=sid
    args=setup([branch],[init(1,1,[(sid,0)],points=4),start(2)])
    args['members']=[m(1,did,rank)]
    out=compare_team_branches(**args)
    row=out['branches'][0]
    assert row['status']=='replayed'
    assert row['snapshot']['resource_states'][1]['remaining_points']==(0 if spend_all else 3)
    assert row['readiness']['receipt_preview']['skill_id']==sid
    assert out['baseline']['resource_states'][1]['remaining_points']==4


def test_baseline_damage_excluded_from_delta():
    args=setup([node('x',events=[h(7,1,SID)])], [init(1,1,[(SID,0)],points=2),init(2,2,[(SID,0)]),start(3),h(4,2,SID)])
    out=compare_team_branches(**args)
    assert out['baseline']['expected_total']['after']>0
    row=out['branches'][0]
    assert row['modeled_delta']['after']==out['baseline']['expected_total']['after']
    assert row['snapshot']['hit_count']==2
