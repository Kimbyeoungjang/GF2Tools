"""Bounded conditional critical outcomes and assumed death-chain damage."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_action_matrix_dynamic import condition, config, model, run
from test_combat_acid_action_matrix_followup import _cfg, _setup
from test_combat_acid_action_matrix_stability import _action, _hit
from test_combat_acid_action_matrix_buffs import kplan
from test_combat_acid_vitals import state


def branch(limit=64):
    return dict(assume_independent_conditional_hits=True,max_paths=limit)


def uncertain(cid, broken=False, rate=25):
    return condition(cid,broken,attack=100,critical=None,rate=rate)


def chain(**kw):
    return dict(_cfg(**kw),assume_action_end_bursts=True,assume_no_other_toxic_changes=True,
                assume_no_burst_stability_damage=True)


def combined(cfg, states, hits, actions=(2,3), rank=0):
    a = _action()
    return compile_dynamic_preview(cfg,states,[a],{1:hits},checkpoint=(1,1),
        future_actions={1:[_action(action=x)['next_action'] for x in actions]},
        compare_intermediate=False,chain_rank=rank)


def test_fractional_distribution_and_exact_expectations():
    cfg=config([uncertain(1),uncertain(2,True,50)],critical_branching=branch())
    states={1:state(1000,2)}
    before=deepcopy((cfg,states))
    m=model(run(cfg,states,[_hit(),_hit(cid=2,action=3)]))
    assert m['complete'] and m['path_count']==4 and m['total_probability']=='1'
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,8)]*2+[Fraction(3,8)]*2
    assert m['conditional_expectations']==dict(predicted_damage='475/2',effective_hp_loss='475/2',overkill='0')
    assert (cfg,states)==before


def test_death_blocks_probability_mass_not_average_damage():
    cfg=config([uncertain(1),condition(2,True,attack=100)],critical_branching=branch())
    m=model(run(cfg,{1:state(125,2)},[_hit(),_hit(cid=2,action=3)]))
    assert m['complete_probability']=='3/4' and m['blocked_probability']=='1/4'
    assert m['conditional_expectations'] is None
    assert [r['predicted_damage'] for r in m['paths']]==[200,150]
    assert m['paths'][1]['blocking']['reason']=='dead_or_unknown_target'


@pytest.mark.parametrize('rate,damage',[(0,100),(100,150)])
def test_certainty_no_branch(rate,damage):
    m=model(run(config([uncertain(1,rate=rate)],critical_branching=branch(1)),{1:state(1000)},[_hit()],actions=(2,)))
    assert m['path_count']==1 and m['paths'][0]['predicted_damage']==damage


@pytest.mark.parametrize('limit',[0,65,True,1])
def test_branch_limit(limit):
    with pytest.raises(ValueError,match='분기'):
        run(config([uncertain(1)],critical_branching=branch(limit)),{1:state(1000)},[_hit()],actions=(2,))


def test_rate_validation_and_independence_required():
    with pytest.raises(ValueError,match='확률'):
        run(config([uncertain(1,rate=101)],critical_branching=branch()),{1:state(1000)},[_hit()],actions=(2,))
    with pytest.raises(ValueError,match='독립'):
        run(config(critical_branching=dict(branch(),assume_independent_conditional_hits=False)),{1:state(1000)},[],actions=())


def test_fixed_outcome_is_conditioned_not_weighted():
    m=model(run(config([condition(1,attack=100,critical=True,rate=25)],critical_branching=branch()),
        {1:state(1000)},[_hit()],actions=(2,)))
    assert m['paths'][0]['probability']=='1' and m['conditional_expectations']['predicted_damage']=='150'


@pytest.mark.parametrize('order,damages,expected',[
    ('spread_before_damage',((1,2,120),(2,3,120)),0),
    ('spread_after_damage',((1,2,120),),100)])
def test_chain_combined_with_death_and_next_action(order,damages,expected):
    cfg=config([condition(1,attack=100)],assume_no_death_effects=False,death_chain=chain(order=order,damages=damages))
    states={i:state(100,2) for i in (1,2,3)}
    original=deepcopy((cfg,states))
    r=combined(cfg,states,[_hit(),_hit(tid=2,cid=2,action=3)])
    m=model(r)
    assert r['death_chain_combined'] and m['projected_targets'][3]['hp']==expected
    assert m['blocking']['reason']=='dead_or_unknown_target'
    assert m['projected_targets'][2]['stability']==2
    assert m['death_chains'][0]['projected_death_seeds']==[1]
    assert 'observed_death_seeds' not in m['death_chains'][0]
    assert m['effective_hp_loss']==300-expected and m['overkill']==(40 if expected==0 else 20)
    assert (cfg,states)==original


def test_missing_burst_damage_and_break_state():
    cfg=config([condition(1,attack=100)],assume_no_death_effects=False,death_chain=chain(damages=()))
    m=model(combined(cfg,{i:state(100,2) for i in (1,2,3)},[_hit()],actions=(2,)),timing='action_end_zero')
    assert m['blocking']['reason']=='missing_death_burst_damage'
    assert m['predicted_damage']==100 and m['actions'][0]['action_end_break_target_ids']==[1]
    assert m['actions'][0]['pending_break_target_ids']==[]
    assert m['projected_targets'][2]['hp']==100


def test_critical_branch_triggers_chain_only_when_lethal():
    cfg=config([uncertain(1)],critical_branching=branch(),assume_no_death_effects=False,death_chain=chain())
    m=model(combined(cfg,{1:state(125),2:state(100),3:state(100)},[_hit()],actions=(2,)))
    a,b=m['paths']
    assert a['projected_targets'][1]['hp']==25 and not a['death_chains']
    assert b['projected_targets'][3]['hp']==0 and len(b['projected_deaths'])==3
    assert m['conditional_expectations']['effective_hp_loss']=='625/4'
    assert m['conditional_expectations']['predicted_damage']=='345/2'


def test_chain_carries_spread_to_later_death():
    cfg=config([condition(1,attack=100),condition(2,attack=100)],assume_no_death_effects=False,
        death_chain=chain(damages=((1,2,10),(2,3,120))))
    m=model(combined(cfg,{i:state(100) for i in (1,2,3)},[_hit(),_hit(tid=2,cid=2,action=3)]))
    assert m['complete'] and len(m['death_chains'])==2 and m['projected_targets'][3]['hp']==0
    assert m['projected_active_toxic_ids']==[]


@pytest.mark.parametrize('flag',['assume_action_end_bursts','assume_no_other_toxic_changes','assume_no_burst_stability_damage'])
def test_chain_requires_explicit_assumptions(flag):
    cfg=config(assume_no_death_effects=False,death_chain=dict(chain(),**{flag:False}))
    with pytest.raises(ValueError,match='가정'):
        combined(cfg,{i:state(100) for i in (1,2,3)},[],actions=())


def test_chain_requires_provider_and_live_initial_toxic():
    cfg=config(assume_no_death_effects=False,death_chain=chain())
    with pytest.raises(ValueError,match='클루카이'):
        combined(cfg,{i:state(100) for i in (1,2,3)},[],actions=(),rank=None)
    with pytest.raises(ValueError,match='활성'):
        combined(cfg,{1:state(0),2:state(100),3:state(100)},[],actions=())


def test_integration_observations_unchanged_and_token_invalidated():
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    cid=baseline['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([uncertain(cid)],critical_branching=branch(),
        assume_no_death_effects=False,death_chain=chain(active=(2,),damages=((2,3,120),)))
    matrix=kplan(b,r)['action_matrix']
    assert matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    preview=matrix['target_followup']['pairs'][0]['dynamic_preview']
    assert preview['death_chain_combined'] and preview['critical_branching']['actual_distribution_confirmed'] is False
    assert preview['pairs'][0]['models'][0]['paths'][0]['projected_targets'][3]['hp']==0
