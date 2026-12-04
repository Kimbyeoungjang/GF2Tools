"""Terminal score sharing without path merging, and bounded replay overrides."""
from copy import deepcopy
from fractions import Fraction

import pytest

import test_combat_acid_action_matrix_order_policy as fixtures
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_horizon import two
from test_combat_acid_action_matrix_retarget import alternate
from test_combat_acid_vitals import state


def with_budget(monkeypatch, n):
    original = fixtures.share
    monkeypatch.setattr(fixtures, 'share', lambda limit: dict(original(limit), max_replays=n))


def test_terminal_values_shared_but_distinct_paths():
    rows = [condition(1, attack=100, critical=None, rate=25)]
    targets = {1: state(1000, 0)}
    p = fixtures.setup_policy()
    p['units'] = [u for u in p['units'] if u['doll_id']==1051]
    before = deepcopy((rows, targets, p))
    m = model(fixtures.run(rows, p, targets, slots=((1, fixtures.B, 1),)))
    assert m['complete'] and m['skill_policy']['unique_states'] == 1
    assert m['skill_policy']['terminal_calls_elided'] == 2
    assert [x['probability'] for x in m['paths']] == ['3/4', '1/4']
    assert len({x['projected_targets'][1]['hp'] for x in m['paths']}) == 2
    assert (rows, targets, p) == before
    m['paths'][0]['projected_targets'][1]['hp'] = 0
    assert m['paths'][1]['projected_targets'][1]['hp'] > 0


def test_early_wipe_retains_unexecuted_actions():
    m = model(fixtures.run([condition(1,attack=1000),condition(2,attack=100)],fixtures.setup_policy(),
                           {1:state(1,0)}, slots=((1,fixtures.B,1),(2,fixtures.ULT,1))))
    assert m['complete'] and m['skill_policy']['terminal_calls_elided'] == 1
    path = m['paths'][0]
    assert path['completed_actions'] == 1 and path['requested_actions'] == 2
    assert path['terminal_reason'] == 'all_declared_targets_dead'
    assert path['projected_targets'][1]['hp'] == 0


def test_target_lookahead_terminal_paths():
    rows = [condition(1,attack=150),alternate(1,2,attack=100),condition(2,attack=300)]
    m = model(two(rows,{1:state(300),2:state(300)}))
    assert m['complete'] and m['horizon_policy']['terminal_calls_elided'] > 0
    assert m['conditional_expectations']['effective_hp_loss'] == '400'


@pytest.mark.parametrize('n',[0,65537,True,1.5,'8192',None])
def test_replay_override_validation(monkeypatch,n):
    with_budget(monkeypatch,n)
    with pytest.raises(ValueError,match='재생 상한'):
        fixtures.run([condition(1)],fixtures.setup_policy(),slots=((1,fixtures.B,1),))


def test_low_budget_fails_closed(monkeypatch):
    with_budget(monkeypatch,1)
    p = fixtures.setup_policy()
    p['units'] = [u for u in p['units'] if u['doll_id']==1051]
    with pytest.raises(ValueError,match='재생 상한 초과'):
        fixtures.run([condition(1)],p,slots=((1,fixtures.B,1),))


def test_budget_override_keeps_comparison_and_counts(monkeypatch):
    rows=[condition(i,b,attack=100+i*10,critical=None,rate=25) for i in (1,2) for b in (False,True)]
    args=(rows,fixtures.setup_policy(),{1:state(10000,3),2:state(10000,2)})
    kwargs=dict(slots=((1,fixtures.ULT,1),(1,fixtures.B,2)),compare_action_order=True,cache_order_transitions=True)
    original=fixtures.run(*args,**kwargs)
    with_budget(monkeypatch,65536)
    actual=fixtures.run(*args,**kwargs)
    assert actual['critical_branching'].pop('max_replays') == 65536
    assert actual == original


def test_large_scenario_requires_explicit_budget(monkeypatch):
    slots=tuple((t,s,i) for t in (1,2,3) for s,i in ((fixtures.ULT,1),(fixtures.B,2)))
    rows=[condition(i,b,attack=100+i*10,critical=None,rate=25) for i in range(1,7) for b in (False,True)]
    def execute():
        return fixtures.run(rows,fixtures.setup_policy(points=6),{1:state(10000,3),2:state(10000,2)},
                            slots=slots,compare_action_order=True,limit=64,intermediate=True)
    with pytest.raises(ValueError,match='재생 상한 초과'):
        execute()
    with_budget(monkeypatch,32768)
    r=execute()
    assert 8192 < r['critical_branching']['replay_calls'] <= 32768
    assert 8192 < r['action_order_comparison']['baseline_logical_replay_calls'] <= 32768
    assert r['pairs'][0]['all_models_complete']
    for m in r['pairs'][0]['models']:
        assert m['path_count']==64 and m['complete']
        assert sum(Fraction(p['probability']) for p in m['paths']) == 1
        assert m['action_order_comparison']['complete_comparison']
        assert m['skill_policy']['terminal_calls_elided'] > 0
