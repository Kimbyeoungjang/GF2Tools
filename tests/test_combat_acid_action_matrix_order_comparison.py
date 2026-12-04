"""Compare primary ordering under identical conditional combat inputs."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_acid_action_matrix_order_policy import setup_policy, run, effect
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_terrain_projected import prepare, with_extra, projected_run
import test_combat_acid_action_matrix_toxic as fixtures


def test_exact_gain_and_original_result_preserved():
    p=setup_policy()
    rows=[condition(1,attack=100),condition(1,True,attack=300),condition(2,attack=100),condition(2,True,attack=100)]
    st={1:state(1000,2)}
    saved=deepcopy((p,rows,st))
    original=run(rows,p,st)
    actual=run(rows,p,st,compare_action_order=True)
    c=model(actual)['action_order_comparison']
    assert c['complete_comparison'] and c['delta']['expected_effective_hp_loss']=='200'
    assert c['adaptive']['expected_effective_hp_loss']=='430'
    assert c['fixed_primary']['expected_effective_hp_loss']=='230'
    assert [a['case_id'] for a in c['adaptive']['complete_order_paths'][0]['actions']]==[2,1]
    assert [a['case_id'] for a in c['fixed_primary']['complete_order_paths'][0]['actions']]==[1,2]
    del actual['action_order_comparison']
    for pair in actual['pairs']:
        for m in pair['models']:
            del m['action_order_comparison']
    assert actual==original and (p,rows,st)==saved


@pytest.mark.parametrize('bad',[False,None,1,'true',{}])
def test_explicit_opt_in(bad):
    with pytest.raises(ValueError,match='행동 순서 비교'):
        run([condition(1),condition(2)],setup_policy(),compare_action_order=bad)


def test_requires_reorder():
    with pytest.raises(ValueError,match='행동 순서 비교'):
        run([condition(1),condition(2)],setup_policy(reorder=False),compare_action_order=True)


def test_infeasible_baseline_is_not_zero():
    p=setup_policy(points=0,effects=[effect()])
    c=model(run([condition(1,attack=300),condition(2,attack=100)],p,compare_action_order=True))['action_order_comparison']
    assert c['adaptive']['complete'] and not c['fixed_primary']['complete']
    assert c['fixed_primary']['expected_effective_hp_loss'] is None and c['delta'] is None


def test_tie_and_model_boundaries():
    r=run([condition(1,attack=100),condition(2,attack=100)],setup_policy(),compare_action_order=True)
    for m in r['pairs'][0]['models']:
        c=m['action_order_comparison']
        assert c['delta']==dict(expected_kills='0',expected_effective_hp_loss='0')
        assert c['adaptive']['complete_order_paths']==c['fixed_primary']['complete_order_paths']


def test_projected_terrain_extra_probability(monkeypatch):
    p,sid,ult,t=prepare((1,4,(2,)))
    with_extra(p,sid,ult,'direct_target_killed')
    st={1:state(180,20),2:state(1000,20),3:state(1000,20)}
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,210,211,201,202,203,230)]
    original=fixtures.config
    monkeypatch.setattr(fixtures,'config',lambda *a,**k:dict(original(*a,**k),compare_action_order=True))
    saved=deepcopy((p,st,rows))
    m=projected_run(p,sid,ult,st,rows)
    c=m['action_order_comparison']
    assert c['complete_comparison'] and (p,st,rows)==saved
    for side in ('adaptive','fixed_primary'):
        variants=c[side]['complete_order_paths']
        assert sum(Fraction(v['probability']) for v in variants)==1
        assert {len(v['actions']) for v in variants}=={2,3}
    assert all([a['case_id'] for a in v['actions'] if a['case_id']!=230]==[1,2] for v in c['fixed_primary']['complete_order_paths'])
    assert Fraction(c['delta']['expected_effective_hp_loss'])>=0


def test_three_doll_primary_comparison(monkeypatch):
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_toxic import chain
    p,sid,ult,t=prepare((1,3,(2,)))
    st={i:state(10000,20) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    # Declare all three primary actions, including the support provider's own action.
    original=fixtures.config
    monkeypatch.setattr(fixtures,'config',lambda *a,**k:dict(original(*a,**k),compare_action_order=True))
    m=model(fixtures.run(p,st,rows,slots=((1,sid,1),(1,ult,3),(1,P,2)),ch=chain(active=(),damages=())))
    c=m['action_order_comparison']
    assert c['complete_comparison']
    assert [a['doll_id'] for a in c['fixed_primary']['complete_order_paths'][0]['actions']]==[1051,1052,1021]
    assert sorted(a['doll_id'] for a in c['adaptive']['complete_order_paths'][0]['actions'])==[1021,1051,1052]
    assert Fraction(c['delta']['expected_effective_hp_loss'])>=0
