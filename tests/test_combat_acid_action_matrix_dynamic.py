"""Deterministic conditional damage paths never become observations or scores."""
from copy import deepcopy
from itertools import product

import pytest

from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_action_matrix_stability import _action, _hit
from test_combat_acid_action_matrix_followup import _setup
from test_combat_acid_action_matrix_buffs import kplan
from test_combat_acid_vitals import state


def condition(cid, broken=False, *, attack='100.5', defense=0, critical=False, rate=0):
    return dict(case_id=cid,broken=broken,critical=critical,operands=dict(final_attack=attack,
        target_defense=defense,weakness_count=0,cover_reduction_permille=0,base_bonus_percent=0,
        terms=[],effective_resistance_raw=None,crit_rate_percent=rate,crit_damage_percent=150))


def config(conditions=(), **kw):
    return dict(dict(assume_no_external_changes=True,assume_no_death_effects=True,
        max_actions=12,conditions=list(conditions)),**kw)


def run(cfg, states, hits, *, actions=(2,3), intermediate=False):
    alt=_action()
    return compile_dynamic_preview(cfg,states,[alt],{1:hits},checkpoint=(1,1),
        future_actions={1:[_action(action=a)['next_action'] for a in actions]},compare_intermediate=intermediate)


def model(report, name='additive_floor', timing='immediate_zero'):
    return next(m for m in report['pairs'][0]['models'] if m['model']==name and m['break_timing']==timing)


def test_rounding_can_change_death_and_next_action():
    states={1:state(101,2)}
    cfg=config([condition(1),condition(2,True,attack=100)])
    original=deepcopy((states,cfg))
    r=run(cfg,states,[_hit(cid=1),_hit(cid=2,action=3)])
    floor=model(r); ceil=model(r,'additive_ceil')
    assert floor['complete'] and floor['completed_actions']==2
    assert floor['predicted_damage']==200 and floor['effective_hp_loss']==101 and floor['overkill']==99
    assert floor['projected_deaths'][0]['case_id']==2
    assert not ceil['complete'] and ceil['completed_actions']==1
    assert ceil['projected_deaths'][0]['case_id']==1
    assert ceil['blocking']['reason']=='dead_or_unknown_target'
    assert ceil['predicted_damage']==101 and ceil['overkill']==0
    assert r['joint_model_count']==18 and not r['damage_scoring'] and (states,cfg)==original


def test_break_timing_selects_independent_operands():
    states={1:state(1000,2)}
    hits=[_hit(cid=1),_hit(102108011,cid=2,source='nominal_support'),_hit(cid=3,action=3)]
    r=run(config([condition(1,attack=100),condition(2,attack=100,defense=100),
                  condition(2,True,attack=100),condition(3,True,attack=100)]),states,hits,intermediate=True)
    a=model(r); b=model(r,timing='action_end_zero')
    assert a['actions'][0]['hits'][1]['predicted_damage']==50
    assert b['actions'][0]['hits'][1]['predicted_damage']==25
    assert a['actions'][1]['hits'][0]['before']['broken'] and b['actions'][1]['hits'][0]['before']['broken']
    assert a['predicted_damage']==250 and b['predicted_damage']==225
    assert r['joint_model_count']==54 and r['pairs'][0]['complete_model_count']==54


def test_missing_branch_blocks_only_affected_path():
    r=run(config([condition(1,attack=100),condition(2,True,attack=100)]),{1:state(1000,2)},
          [_hit(cid=1),_hit(cid=2)],actions=(2,))
    a=model(r); b=model(r,timing='action_end_zero')
    assert a['complete'] and not b['complete']
    assert b['blocking']==dict(reason='missing_break_specific_operands',case_id=2,broken=False)
    assert b['actions'][0]['pending_break_target_ids']==[1]
    assert b['projected_targets'][1]==state(900,0,False)
    assert r['pairs'][0]['complete_model_count']==9


@pytest.mark.parametrize('critical,rate,expected',[(True,50,150),(False,50,100),(True,100,150),(False,0,100)])
def test_conditional_hit_not_expectation(critical,rate,expected):
    r=run(config([condition(1,attack=100,critical=critical,rate=rate)]),{1:state(1000,3)},[_hit()],actions=(2,))
    assert model(r)['predicted_damage']==expected


@pytest.mark.parametrize('critical,rate',[(True,0),(False,100),(False,200)])
def test_impossible_critical_rejected(critical,rate):
    with pytest.raises(ValueError,match='치명타'):
        run(config([condition(1,critical=critical,rate=rate)]),{1:state(1000)},[_hit()],actions=(2,))


@pytest.mark.parametrize('stability,broken',list(product((0,1,2,3),(False,True))))
def test_stability_boundary(stability,broken):
    r=run(config([condition(1,broken,attack=100)]),{1:state(1000,stability,broken)},[_hit()],actions=(2,))
    for m in r['pairs'][0]['models']:
        assert m['projected_targets'][1]==state(900,max(0,stability-2),broken or 0<stability<=2)


@pytest.mark.parametrize('bad',[dict(assume_no_death_effects=False),dict(assume_no_external_changes=1),dict(max_actions=0),dict(max_actions=13),dict(max_actions=True),dict(extra=True)])
def test_explicit_assumptions_and_limits(bad):
    with pytest.raises(ValueError): run(config(**bad),{1:state(100)},[],actions=())


@pytest.mark.parametrize('conditions',[[condition(1),condition(1)],[condition(2)],
    [dict(condition(1),broken=0)],[dict(condition(1),critical=None)],
    [dict(condition(1),operands=dict(condition(1)['operands'],coefficient_permille=999))]])
def test_condition_identity_and_source_coefficient(conditions):
    with pytest.raises(ValueError): run(config(conditions),{1:state(1000)},[_hit()],actions=(2,))


@pytest.mark.parametrize('kind',['special','death','recast_check'])
def test_unreviewed_action_atomic(kind):
    r=run(config([condition(1)]),{1:state(1000)},[_hit(),_hit(cid=2,kind=kind)],actions=(2,))
    m=model(r)
    assert not m['complete'] and not m['actions'][0]['hits']
    assert m['projected_targets'][1]==state(1000)


def test_empty_path_and_no_inputs():
    r=run(config(),{1:state(100)},[],actions=())
    assert r['pairs'][0]['all_models_complete'] and model(r)['requested_actions']==0
    r=run(config(),{1:state(100)},[_hit()],actions=(2,))
    assert not r['pairs'][0]['all_models_complete']
    assert model(r)['blocking']['reason']=='missing_break_specific_operands'


def test_matrix_integration_token_and_observation_isolation():
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    refs=baseline['target_vitals']['pairs'][0]['timeline']
    cid=refs[1]['case_id']
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(cid,attack=200)])
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['matrix_token']!=baseline['matrix_token']
    row=matrix['target_followup']['pairs'][0]['dynamic_preview']
    assert row['pairs'][0]['all_models_complete']
    assert not row['pairs'][1]['all_models_complete']
    assert row['pairs'][1]['models'][0]['blocking']['reason']=='dead_or_unknown_target'
    assert row['pairs'][0]['models'][0]['projected_targets'][2]['hp']==0
    assert matrix['target_vitals']==baseline['target_vitals']
    assert matrix['evaluation']==baseline['evaluation']
    r['input_matrix_token']=baseline['matrix_token']
    with pytest.raises(ValueError,match='토큰'): kplan(b,r)


def test_catalog_exposes_missing_inputs_and_reviewed_coefficients():
    r=run(config([condition(1)]),{1:state(1000)},[_hit(),_hit(102108011,cid=2)],actions=(2,))
    a,b=r['hit_catalog']
    assert a['coefficient_permille']==1000 and a['supplied_break_states']==[False]
    assert b['coefficient_permille']==500 and b['supplied_break_states']==[]
    assert model(r)['blocking']['case_id']==2


def test_unknown_coefficient_blocks_action_without_damage():
    r=run(config([condition(1)]),{1:state(1000)},[_hit(),_hit(999,cid=2)],actions=(2,))
    m=model(r)
    assert m['blocking']['reason']=='unknown_nominal_hit' and not m['actions'][0]['hits']


def test_candidate_local_operands_and_hp_independent():
    alt=[_action(i) for i in (1,2)]
    timelines={1:[_hit(cid=1)],2:[_hit(cid=2)]}
    r=compile_dynamic_preview(config([condition(1,attack=100),condition(2,attack=200)]),
        {1:state(500)},alt,timelines,checkpoint=(1,1),
        future_actions={a['pair_id']:[a['next_action']] for a in alt},compare_intermediate=True)
    assert [p['models'][0]['projected_targets'][1]['hp'] for p in r['pairs']]==[400,300]


def test_intervening_turn_start_special_blocks_before_direct():
    a=_action(turn=2,action=1)
    timeline=[dict(_hit(kind='special',action=0),turn=2),dict(_hit(action=1),turn=2)]
    r=compile_dynamic_preview(config([condition(1)]),{1:state(500)},[a],{1:timeline},
        checkpoint=(1,2),future_actions={1:[a['next_action']]},compare_intermediate=False)
    assert model(r)['blocking']['reason']=='unreviewed_special_or_recast_boundary'
    assert model(r)['predicted_damage']==0


def test_chain_and_dynamic_preview_remain_independent():
    from test_combat_acid_action_matrix_followup import _cfg
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    cid=baseline['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    r['followup_plan']['pairs'][0].update(death_chain=_cfg(),dynamic_preview=config([condition(cid,attack=10)]))
    row=kplan(b,r)['action_matrix']['target_followup']['pairs'][0]
    assert row['death_chain']['projected_hp'][2]==0
    assert row['dynamic_preview']['initial_targets'][2]['hp']==100
    assert row['dynamic_preview']['pairs'][0]['all_models_complete']
    assert not row['dynamic_preview']['death_chain_combined']
