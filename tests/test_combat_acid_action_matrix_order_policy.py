"""Exact feedback over remaining same-turn primary slots and declared resource effects."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_action_matrix_dynamic import condition, config, model
from test_combat_acid_action_matrix_retarget import share
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_action_matrix_skill_policy import ULT, PRECISION, LOSS, KILL, rule, choice, policy, rec
from test_combat_acid_vitals import state

B=10510501


def setup_policy(*,points=2,initial=0,choices=(),effects=None,reorder=True,objective=LOSS):
    p=policy(choices=list(choices),points=points,rules=[rule(ULT,2,initial=initial),rule(PRECISION)],objective=objective)
    p['units'].append(dict(doll_id=1051,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(B)]))
    if reorder:
        p.update(action_order='within_turn',assume_order_independent_operands=True)
    if effects is not None:
        p['resource_effects']=effects
    return p


def effect(trigger='cast_complete',gain=2,reduction=0):
    return dict(source_doll_id=1051,source_skill_id=B,trigger=trigger,recipient_doll_id=1052,
        point_gain=gain,cooldown_skill_id=ULT if reduction else None,cooldown_reduction=reduction)


def run(rows,p,states=None,*,slots=((1,ULT,1),(1,B,1)),intermediate=False,limit=64,**kwargs):
    actions,refs=[],[]
    indices={1:1}
    for cid,(turn,sid,tid) in enumerate(slots,1):
        idx=indices.get(turn,0)+1; indices[turn]=idx
        actions.append(dict(turn=turn,action_index=idx,doll_id=sid//10000,skill_id=sid,kind='primary'))
        refs.append(dict(_hit(sid,cid=cid,action=idx,tid=tid),turn=turn))
    cfg=config(rows,critical_branching=share(limit),skill_policy=p,**kwargs)
    return compile_dynamic_preview(cfg,states if states is not None else {1:state(1000,0)},[dict(pair_id=1)],{1:refs},
        checkpoint=(1,1),future_actions={1:actions},compare_intermediate=intermediate,chain_rank=0)


def selected(m,path=0):
    return [a['skill_selection']['selected_case_id'] for a in m['paths'][path]['actions']]


def test_reorder_break_benefit_and_projected_boundaries():
    p=setup_policy(); rows=[condition(1,attack=100),condition(1,True,attack=300),condition(2,attack=100),condition(2,True,attack=100)]
    states={1:state(1000,2)}; before=deepcopy((rows,p,states)); r=run(rows,p,states); m=model(r)
    assert m['complete'] and selected(m)==[2,1]
    assert m['conditional_expectations']['effective_hp_loss']=='430'
    assert [c['expected_effective_hp_loss'] for c in rec(m)['candidates']]==['230','430']
    assert rec(m)['available_slot_case_ids']==[1,2] and rec(m)['selected_base_case_id']==2
    assert [(a['action_index'],a['doll_id'],a['hits'][0]['case_id']) for a in m['paths'][0]['actions']]==[(2,1051,2),(3,1052,1)]
    assert r['hit_catalog'][1]['action_index']==3 and r['skill_policy']['action_boundaries_are_projected']
    assert r['skill_policy']['automatic_action_order'] and not r['skill_policy']['extra_actions_generated']
    assert (rows,p,states)==before and not r['damage_scoring']


def test_same_turn_point_and_cooldown_unlock():
    p=setup_policy(points=0,initial=2,effects=[effect(reduction=2)])
    m=model(run([condition(1,attack=300),condition(2,attack=100)],p))
    assert m['complete'] and selected(m)==[2,1]
    assert rec(m)['candidates'][0]['blocking_reasons']==['cooldown_active','insufficient_points']
    assert rec(m,1)['resources_before'][1052]==dict(points=2,cooldowns={ULT:0,PRECISION:0})
    e=m['paths'][0]['actions'][0]['resource_effects'][0]
    assert (e['applied_point_gain'],e['applied_cooldown_reduction'])==(2,2)
    assert m['paths'][0]['projected_resources'][1052]['points']==0


def test_kill_conditional_resources_and_feedback():
    p=setup_policy(points=0,choices=[choice(1,101)],effects=[effect('direct_target_killed')])
    rows=[condition(1,attack=300),condition(101,attack=10),condition(2,attack=80,critical=None,rate=25)]
    m=model(run(rows,p,{1:state(500,0),2:state(125,0)},slots=((1,ULT,1),(1,B,2))))
    assert m['complete'] and [selected(m,i) for i in range(2)]==[[2,101],[2,1]]
    assert [p['probability'] for p in m['paths']]==['3/4','1/4']
    assert m['conditional_expectations']['effective_hp_loss']=='767/4'
    assert m['paths'][0]['actions'][0]['resource_effects']==[]
    assert m['paths'][1]['actions'][0]['resource_effects'][0]['applied_point_gain']==2
    assert rec(m,1,0)['resources_before'][1052]['points']==0
    assert rec(m,1,1)['resources_before'][1052]['points']==2


def test_effect_cap_and_self_receipt():
    e=effect(gain=100,reduction=100); p=setup_policy(points=5,initial=1,effects=[e])
    m=model(run([condition(1,attack=10),condition(2,attack=100)],p))
    assert selected(m)==[2,1]
    actual=m['paths'][0]['actions'][0]['resource_effects'][0]
    assert actual['applied_point_gain']==1 and actual['applied_cooldown_reduction']==1


def test_no_reordering_across_turn_boundary():
    p=setup_policy(points=0,effects=[effect()]); m=model(run([condition(1,attack=300),condition(2,attack=100)],p,
        slots=((1,ULT,1),(2,B,1))))
    assert not m['complete'] and rec(m)['available_slot_case_ids']==[1]
    assert m['paths'][0]['blocking']['reason']=='no_legal_declared_skill_target'


def test_same_turn_tie_preserves_declared_order():
    m=model(run([condition(1,attack=100),condition(2,attack=100)],setup_policy()))
    assert m['complete'] and selected(m)==[1,2]


def test_incomplete_legal_competitor_blocks_without_resources_spent():
    p=setup_policy(effects=[effect()]); m=model(run([condition(1,attack=100)],p))
    assert not m['complete'] and m['blocked_probability']=='1' and selected(m)==[None]
    assert m['paths'][0]['projected_resources'][1052]['points']==2


def test_effects_only_does_not_enable_order_change():
    p=setup_policy(points=0,effects=[effect()],reorder=False)
    m=model(run([condition(1,attack=300),condition(2,attack=100)],p))
    assert not m['complete'] and m['paths'][0]['blocking']['reason']=='no_legal_declared_skill_target'
    # When the declared order already supplies resources, the effect is usable.
    m=model(run([condition(1,attack=100),condition(2,attack=300)],p,slots=((1,B,1),(1,ULT,1))))
    assert m['complete'] and selected(m)==[1,2]


@pytest.mark.parametrize('mutate',[
    lambda p:p.update(action_order='across_turns'),lambda p:p.update(assume_order_independent_operands=False),
    lambda p:p.pop('assume_order_independent_operands'),lambda p:p.update(resource_effects=[]),
    lambda p:p['resource_effects'].append(deepcopy(p['resource_effects'][0])),
    lambda p:p['resource_effects'][0].update(source_doll_id=999),
    lambda p:p['resource_effects'][0].update(source_skill_id=PRECISION),
    lambda p:p['resource_effects'][0].update(recipient_doll_id=999),
    lambda p:p['resource_effects'][0].update(trigger='any_death'),
    lambda p:p['resource_effects'][0].update(point_gain=True),
    lambda p:p['resource_effects'][0].update(point_gain=0),
    lambda p:p['resource_effects'][0].update(cooldown_reduction=1),
    lambda p:p['resource_effects'][0].update(cooldown_skill_id=B,cooldown_reduction=1),
    lambda p:p['resource_effects'][0].update(cooldown_skill_id=ULT),
])
def test_invalid_config(mutate):
    p=setup_policy(effects=[effect()]); mutate(p)
    with pytest.raises(ValueError): run([],p)


def test_random_order_and_resource_against_independent_tree():
    rng=Random(371)
    for _ in range(25):
        gain=rng.randint(0,2); initial=rng.randint(0,2); cost=rng.randint(0,2); cd=rng.randint(0,2)
        p=setup_policy(points=initial,choices=[choice(1,101),choice(3,103)],effects=[effect(gain=gain,reduction=1)])
        p['units'][0]['skills'][0].update(cost=cost,cooldown=cd)
        amounts=[rng.randrange(10,101,10) for _ in range(6)]
        rows=[condition(i,attack=a) for i,a in zip((1,2,3,4,101,103),amounts)]
        damage=dict(zip((1,2,3,4,101,103),amounts)); damage[2]=damage[2]*13//10; damage[4]=damage[4]*13//10
        def brute(rem,points,cooldown,prev_turn):
            if not rem: return 0,[]
            turn=(rem[0]-1)//2+1
            cooldown=max(0,cooldown-(turn-prev_turn))
            options=[]
            for slot in rem:
                if (slot-1)//2+1!=turn: continue
                for cid in ([slot,100+slot] if slot%2 else [slot]):
                    if cid<100 and slot%2 and (points<cost or cooldown): continue
                    if not slot%2: np,nc=min(6,points+gain),max(0,cooldown-1)
                    elif cid<100: np,nc=points-cost,cd
                    else: np,nc=points,cooldown
                    total,seq=brute(tuple(i for i in rem if i!=slot),np,nc,turn)
                    options.append((damage[cid]+total,[cid]+seq))
            return max(options,key=lambda v:v[0])
        expected,sequence=brute((1,2,3,4),initial,0,1)
        m=model(run(rows,p,slots=((1,ULT,1),(1,B,1),(2,ULT,1),(2,B,1))))
        assert m['complete'] and int(m['conditional_expectations']['effective_hp_loss'])==expected
        assert selected(m)==sequence


def test_death_chain_updates_projected_execution_boundary():
    from test_combat_acid_action_matrix_branch import chain
    # A blocked until B acts; B kills infected target 2, then explosion kills 3.
    p=setup_policy(points=0,effects=[effect()]); rows=[condition(1,attack=100),condition(2,attack=100)]
    cfg=chain(damages=((2,3,120),)); cfg['active_toxic_ids']=[2]
    cfg['distances']=[dict(a=1,b=2,distance=5),dict(a=1,b=3,distance=5),dict(a=2,b=3,distance=1)]
    r=run(rows,p,{1:state(1000,0),2:state(100,0),3:state(100,0)},slots=((1,ULT,1),(1,B,2)),
          assume_no_death_effects=False,death_chain=cfg)
    m=model(r)
    assert m['complete'] and selected(m)==[2,1]
    assert all(d['action_index']==2 for d in m['paths'][0]['projected_deaths'])
    assert m['conditional_expectations']['effective_hp_loss']=='300'


def test_turn_tick_once_despite_reordered_slots():
    p=setup_policy(points=0,effects=[effect(gain=1)])
    p['units'][0].update(turn_gain=1)
    p['units'][0]['skills'][0].update(cost=1,cooldown=2)
    p['choices']=[choice(3,103)]
    rows=[condition(i,attack=100) for i in (1,2,3,4,103)]
    m=model(run(rows,p,slots=((1,ULT,1),(1,B,1),(2,ULT,1),(2,B,1))))
    assert m['complete'] and selected(m)==[2,1,103,4]
    assert rec(m,2)['resources_before'][1052]==dict(points=1,cooldowns={ULT:1,PRECISION:0})
    assert rec(m,3)['resources_before'][1052]['points']==1
    assert m['paths'][0]['projected_resources'][1052]['points']==2


def test_maximum_12_actions_54_models_with_explicit_effects():
    p=setup_policy(points=0,effects=[effect()]); p['units'][0]['skills'][0]['cost']=0
    slots=tuple((t,s,1) for t in range(1,7) for s in (ULT,B))
    rows=[condition(i,attack=10) for i in range(1,13)]
    r=run(rows,p,slots=slots,intermediate=True)
    assert r['joint_model_count']==54 and r['pairs'][0]['complete_model_count']==54
    assert model(r)['conditional_expectations']['effective_hp_loss']=='138'
    assert selected(model(r))==list(range(1,13))


def test_integration_keeps_observed_matrix_and_score():
    from test_combat_acid_action_matrix_followup import _setup
    from test_combat_acid_action_matrix_buffs import kplan
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    cid=baseline['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    p=policy(choices=[],points=2,rules=[rule(10520401,2)])
    p.update(action_order='within_turn',assume_order_independent_operands=True,
        resource_effects=[dict(source_doll_id=1052,source_skill_id=10520401,trigger='cast_complete',recipient_doll_id=1052,
            point_gain=1,cooldown_skill_id=None,cooldown_reduction=0)])
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(cid,attack=125)],critical_branching=share(),skill_policy=p)
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    report=matrix['target_followup']['pairs'][0]['dynamic_preview']; m=model(report)
    assert m['complete'] and m['paths'][0]['projected_resources'][1052]['points']==1
    assert report['skill_policy']['rank_specific_catalog_checked']
