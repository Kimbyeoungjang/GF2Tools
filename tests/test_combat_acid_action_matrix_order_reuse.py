"""Exact comparison reuse and multi-round order search regression tests."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat import acid_matrix_dynamic as dynamic
from test_combat_acid_action_matrix_order_policy import B, ULT, setup_policy, run, effect
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_vitals import state


def compare_with_full_baseline(monkeypatch, rows, policy, targets, slots):
    before = deepcopy((rows, policy, targets))
    actual = run(rows, policy, targets, slots=slots, compare_action_order=True)
    monkeypatch.setattr(dynamic, '_has_primary_order_choice', lambda steps: True)
    full = run(rows, policy, targets, slots=slots, compare_action_order=True)
    assert actual['pairs'] == full['pairs']
    assert (rows, policy, targets) == before
    return actual, full


@pytest.mark.parametrize('critical,rate', [(False,0),(None,25),(None,100)])
def test_three_round_reuse_exact(monkeypatch, critical, rate):
    slots = ((1,B,1),(2,ULT,1),(3,B,1))
    rows = [condition(i, attack=100, critical=critical, rate=rate) for i in (1,2,3)]
    actual, full = compare_with_full_baseline(monkeypatch, rows, setup_policy(), {1:state(10000,0)}, slots)
    meta = actual['action_order_comparison']
    assert meta['reused_baseline_models'] == actual['joint_model_count']
    assert meta['baseline_replay_calls'] == 0 < full['action_order_comparison']['baseline_logical_replay_calls']
    for m in actual['pairs'][0]['models']:
        c = m['action_order_comparison']
        assert c['complete_comparison'] and c['delta']==dict(expected_kills='0',expected_effective_hp_loss='0')
        assert sum(Fraction(p['probability']) for p in c['adaptive']['complete_order_paths']) == 1
        assert all([a['turn'] for a in p['actions']]==[1,2,3] for p in c['adaptive']['complete_order_paths'])


def test_incomplete_reused_not_promoted(monkeypatch):
    actual, full = compare_with_full_baseline(monkeypatch, [condition(1)], setup_policy(), {1:state(10000,0)}, ((1,B,1),(2,ULT,1)))
    c = model(actual)['action_order_comparison']
    assert not c['complete_comparison'] and c['delta'] is None
    assert actual['action_order_comparison']['baseline_replay_calls']==0
    assert full['action_order_comparison']['baseline_logical_replay_calls']>0


def test_multi_round_competing_slots_not_reused(monkeypatch):
    slots = ((1,ULT,1),(1,B,1),(2,ULT,1),(2,B,1))
    rows = [condition(i,attack=100) for i in range(1,5)]
    p=setup_policy(points=0,effects=[effect()])
    actual, full=compare_with_full_baseline(monkeypatch, rows, p, {1:state(10000,0)}, slots)
    assert actual['action_order_comparison']==full['action_order_comparison']
    assert actual['action_order_comparison']['reused_baseline_models']==0
    c=model(actual)['action_order_comparison']
    assert c['adaptive']['complete'] and not c['fixed_primary']['complete'] and c['delta'] is None
    assert [a['case_id'] for a in c['adaptive']['complete_order_paths'][0]['actions']]==[2,1,4,3]


def test_early_wipe_does_not_hide_declared_competition():
    r=run([condition(1,attack=100),condition(2,attack=100)],setup_policy(),{1:state(1,0)},compare_action_order=True)
    assert r['action_order_comparison']['reused_baseline_models']==0
    assert model(r)['action_order_comparison']['complete_comparison']


def test_no_comparison_metadata_without_opt_in():
    r=run([condition(1),condition(2)],setup_policy(),slots=((1,B,1),(2,ULT,1)))
    assert 'action_order_comparison' not in r
    assert all('action_order_comparison' not in m for m in r['pairs'][0]['models'])


def test_reuse_three_dolls_with_conditional_extra_and_terrain(monkeypatch):
    from test_combat_acid_action_matrix_terrain_projected import prepare, with_extra
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_toxic import chain
    import test_combat_acid_action_matrix_toxic as fixtures
    p,sid,ult,_ = prepare((1,3,(2,)),(2,1,(2,)))
    with_extra(p,sid,ult,'direct_target_killed')
    slots=((1,sid,1),(2,ult,3),(3,P,2))
    targets={1:state(180,20),2:state(10000,20),3:state(10000,20)}
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,3,210,211,201,202,203,230)]
    original=fixtures.config
    monkeypatch.setattr(fixtures,'config',lambda *a,**k:dict(original(*a,**k),compare_action_order=True))
    before=deepcopy((p,targets,rows))
    def execute():
        return fixtures.run(p,targets,rows,slots=slots,ch=chain(active=(),damages=()))
    actual=execute()
    monkeypatch.setattr(dynamic,'_has_primary_order_choice',lambda steps:True)
    full=execute()
    assert actual['pairs']==full['pairs'] and (p,targets,rows)==before
    assert actual['action_order_comparison']['baseline_replay_calls']==0
    assert full['action_order_comparison']['baseline_logical_replay_calls']>0
    m=model(actual)
    assert m['complete'] and m['action_order_comparison']['delta']==dict(expected_kills='0',expected_effective_hp_loss='0')
    assert sum(Fraction(path['probability']) for path in m['paths'])==1
    assert {path['completed_actions'] for path in m['paths']}=={3,4}
    for path in m['paths']:
        receipt=path['terrain_projected_schedule']
        assert receipt['blocked']==[]
        assert dict(turn=2,after_action_index=1) in receipt['executed']
        assert (dict(turn=1,after_action_index=3) in receipt['executed'])==(path['completed_actions']==4)
        assert path['effective_hp_loss']==sum(v['hp']-path['projected_targets'][i]['hp'] for i,v in targets.items())
