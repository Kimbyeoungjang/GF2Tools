"""Explicit same-turn additional action grants in the probability policy."""
from copy import deepcopy
from random import Random

import pytest

from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_order_policy import B, effect, run, selected, setup_policy
from test_combat_acid_action_matrix_skill_policy import ULT, PRECISION, choice, rec, rule
from test_combat_acid_vitals import state


def grant(source=2,sid=B,trigger='cast_complete',recipient=1052,cid=201,skill=PRECISION,tid=1):
    return dict(source_base_case_id=source,source_skill_id=sid,trigger=trigger,recipient_doll_id=recipient,
                choices=[dict(case_id=cid,skill_id=skill,target_id=tid)])


def extra_policy(*,grants=None,**kwargs):
    p=setup_policy(**kwargs)
    p.update(extra_actions=[grant()] if grants is None else grants,assume_extra_actions_required_normal_cost=True)
    return p


def test_grant_is_consumed_after_source_same_turn():
    p=extra_policy(); rows=[condition(1,attack=100),condition(2,attack=100),condition(201,attack=50)]
    before=deepcopy((p,rows)); r=run(rows,p); m=model(r); path=m['paths'][0]
    assert m['complete'] and selected(m)==[1,2,201]
    assert path['requested_actions']==path['completed_actions']==3
    assert [a['action_index'] for a in path['actions']]==[2,3,4]
    assert [a['action_kind'] for a in path['actions']]==['primary','primary','extra']
    assert path['actions'][1]['granted_extra_slot_case_ids']==[201]
    assert path['actions'][2]['granted_extra_slot_case_ids']==[]
    assert path['actions'][2]['consumed_extra_slot_case_id']==201
    assert path['unspent_extra_slot_case_ids']==[]
    assert m['conditional_expectations']['effective_hp_loss']=='280'
    assert r['skill_policy']['extra_actions_generated'] and not r['skill_policy']['extra_action_triggers_confirmed']
    assert not r['damage_scoring'] and (p,rows)==before


def test_grant_is_critical_path_specific():
    p=extra_policy(grants=[grant(trigger='direct_target_killed')]); rows=[condition(1,attack=100),condition(2,attack=80,critical=None,rate=25),condition(201,attack=50)]
    m=model(run(rows,p,{1:state(1000,0),2:state(125,0)},slots=((1,ULT,1),(1,B,2))))
    assert m['complete'] and [selected(m,i) for i in range(2)]==[[1,2],[1,2,201]]
    assert [p['probability'] for p in m['paths']]==['3/4','1/4']
    assert [p['requested_actions'] for p in m['paths']]==[2,3]
    assert m['conditional_expectations']['effective_hp_loss']=='887/4'


def test_extra_before_next_turn_and_tick_once():
    p=extra_policy(points=2); p['units'][0]['turn_gain']=1
    p['units'][0]['skills'][1].update(cost=1,gain=2)
    rows=[condition(1,attack=100),condition(2,attack=100),condition(3,attack=100),condition(201,attack=50)]
    # Ultimate can be used first only if extra can be paid; instead, grant before ultimate.
    m=model(run(rows,p,slots=((1,ULT,1),(1,B,1),(2,ULT,1))))
    assert m['complete'] and selected(m)==[2,201,1,3]
    path=m['paths'][0]
    assert [(a['turn'],a['action_index']) for a in path['actions']]==[(1,2),(1,3),(1,4),(2,1)]
    assert rec(m,3)['resources_before'][1052]['points']==2
    assert path['projected_resources'][1052]['points']==0


def test_skill_choice_controls_grant():
    p=extra_policy(grants=[grant(source=1,sid=PRECISION,cid=201,skill=PRECISION)],choices=[choice(1,101)])
    m=model(run([condition(1,attack=150),condition(101,attack=100),condition(2,attack=100),condition(201,attack=100)],p))
    assert m['complete'] and selected(m)==[101,2,201]
    assert m['conditional_expectations']['effective_hp_loss']=='330'


def test_extra_can_receive_resource_effect_and_spend_normal_cost():
    p=extra_policy(points=0,initial=2,choices=[choice(1,101)],effects=[effect(reduction=2)],grants=[grant(skill=ULT)])
    p['units'][0]['skills'][1]['gain']=2
    m=model(run([condition(1,attack=100),condition(101,attack=10),condition(2,attack=100),condition(201,attack=200)],p))
    assert m['complete'] and selected(m)==[101,2,201]
    assert rec(m,2)['resources_before'][1052]['points']==4
    assert m['paths'][0]['projected_resources'][1052]['points']==2


def test_missing_extra_operands_blocks_comparison():
    m=model(run([condition(1,attack=100),condition(2,attack=100)],extra_policy()))
    assert not m['complete'] and m['blocked_probability']=='1'
    assert m['paths'][0]['predicted_damage']==0
    assert m['paths'][0]['blocking']['reason']=='incomplete_skill_policy_comparison'


def test_extra_not_granted_does_not_require_damage():
    p=extra_policy(grants=[grant(trigger='direct_target_killed')]); m=model(run([condition(1,attack=100),condition(2,attack=100)],p))
    assert m['complete'] and selected(m)==[1,2]


def test_early_terminal_preserves_unspent_granted_slot():
    m=model(run([condition(1,attack=100),condition(2,attack=100)],extra_policy(),{1:state(120,0)}))
    assert m['complete'] and selected(m)==[1,2]
    path=m['paths'][0]; assert path['completed_actions']==2 and path['requested_actions']==3
    assert path['terminal_reason']=='all_declared_targets_dead'
    assert path['unspent_extra_slot_case_ids']==[201]


def test_two_grants_no_recursion_and_candidate_choices():
    g=grant(); g['choices'].append(dict(case_id=202,skill_id=ULT,target_id=1))
    p=extra_policy(grants=[g,grant(source=1,sid=ULT,recipient=1051,cid=203,skill=B)])
    rows=[condition(i,attack=10) for i in (1,2,201,202,203)]
    m=model(run(rows,p)); assert m['complete'] and selected(m)==[1,2,201,203]
    assert m['paths'][0]['completed_actions']==4


@pytest.mark.parametrize('mutate',[
    lambda p:p.pop('assume_extra_actions_required_normal_cost'),
    lambda p:p.update(assume_extra_actions_required_normal_cost=False),
    lambda p:p.pop('extra_actions'),lambda p:p.update(extra_actions=[]),
    lambda p:p['extra_actions'].append(deepcopy(p['extra_actions'][0])),
    lambda p:p['extra_actions'][0].update(source_base_case_id=201),
    lambda p:p['extra_actions'][0].update(source_skill_id=ULT),
    lambda p:p['extra_actions'][0].update(trigger='any_death'),
    lambda p:p['extra_actions'][0].update(recipient_doll_id=999),
    lambda p:p['extra_actions'][0]['choices'][0].update(case_id=1),
    lambda p:p['extra_actions'][0]['choices'][0].update(skill_id=B),
    lambda p:p['extra_actions'][0]['choices'][0].update(target_id=999),
    lambda p:p['extra_actions'][0].update(choices=[]),
])
def test_invalid_grants(mutate):
    p=extra_policy(); mutate(p)
    with pytest.raises(ValueError): run([],p)


def test_action_limit_preflight():
    p=extra_policy()
    # Twelve primary slots plus a declared extra exceed the global limit.
    with pytest.raises(ValueError,match='최대 행동 수'):
        run([],p,slots=tuple((t,s,1) for t in range(1,7) for s in (ULT,B)))


def test_random_granted_slot_against_independent_order_tree():
    rng=Random(372)
    for _ in range(20):
        amounts=[rng.randrange(10,101,10) for _ in range(3)]
        # First primary ULT, second B grants extra PRECISION. No resource costs.
        p=extra_policy(); p['units'][0]['skills'][0]['cost']=0
        rows=[condition(i,attack=a) for i,a in zip((1,2,201),amounts)]
        damage=dict(zip((1,2,201),amounts)); damage[2]=damage[2]*13//10
        hp=rng.randrange(100,401,10)
        def brute(pending,hp):
            if not pending or not hp: return 0,[]
            vals=[]
            for cid in pending:
                rest=tuple(i for i in pending if i!=cid)+( (201,) if cid==2 else ())
                d=min(hp,damage[cid]); loss,seq=brute(rest,hp-d)
                vals.append((d+loss,[cid]+seq))
            return max(vals,key=lambda v:v[0])
        expected,seq=brute((1,2),hp)
        m=model(run(rows,p,{1:state(hp,0)}))
        assert m['complete'] and int(m['conditional_expectations']['effective_hp_loss'])==expected
        assert selected(m)==seq


def test_proven_infeasible_future_is_not_missing_input():
    p=extra_policy(); p['units'][0]['skills'][1]['cost']=1
    p['choices']=[choice(1,101)]; p['units'][0]['skills'][1]['gain']=1
    rows=[condition(i,attack=100) for i in (1,2,101,201)]
    m=model(run(rows,p)); assert m['complete'] and selected(m)==[101,2,201]
    first=rec(m)['candidates'][0]
    assert first['legal_under_supplied_rules'] and first['proven_infeasible_continuation']
    assert not first['complete']


def test_maximum_12_actions_54_models():
    p=extra_policy(grants=[grant(source=2,sid=B)])
    p['units'][0]['skills'][0]['cost']=0
    slots=tuple((t,ULT if t%2 else B,1) for t in range(1,12))
    r=run([condition(i,attack=10) for i in (*range(1,12),201)],p,slots=slots,intermediate=True)
    assert r['joint_model_count']==54 and r['pairs'][0]['complete_model_count']==54
    m=model(r); assert selected(m)==[1,2,201,*range(3,12)]
    assert m['paths'][0]['completed_actions']==12
    assert m['conditional_expectations']['effective_hp_loss']=='135'


def test_grant_after_death_chain_and_no_duplicate_slot():
    from test_combat_acid_action_matrix_branch import chain
    p=extra_policy(grants=[grant(trigger='direct_target_killed')])
    cfg=chain(damages=((2,3,120),)); cfg['active_toxic_ids']=[2]
    cfg['distances']=[dict(a=1,b=2,distance=5),dict(a=1,b=3,distance=5),dict(a=2,b=3,distance=1)]
    m=model(run([condition(1,attack=100),condition(2,attack=100),condition(201,attack=50)],p,
        {1:state(1000,0),2:state(100,0),3:state(100,0)},slots=((1,ULT,1),(1,B,2)),
        assume_no_death_effects=False,death_chain=cfg))
    assert m['complete'] and selected(m)==[1,2,201]
    path=m['paths'][0]; assert len(path['projected_deaths'])==2
    assert all(d['action_index']==3 for d in path['projected_deaths'])
    assert path['actions'][1]['granted_extra_slot_case_ids']==[201]
    assert path['effective_hp_loss']==350


def test_matrix_integration_preserves_observations_and_recommendation():
    from test_combat_acid_action_matrix_followup import _setup
    from test_combat_acid_action_matrix_buffs import kplan
    from test_combat_acid_action_matrix_dynamic import config
    from test_combat_acid_action_matrix_retarget import share
    from test_combat_acid_action_matrix_skill_policy import policy
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    cid=baseline['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    sid=10520401
    p=policy(choices=[],points=2,rules=[rule(sid)])
    p.update(action_order='within_turn',assume_order_independent_operands=True,
             extra_actions=[grant(source=cid,sid=sid,skill=sid,tid=3)],assume_extra_actions_required_normal_cost=True)
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(cid,attack=10),condition(201,attack=10)],critical_branching=share(),skill_policy=p)
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    report=matrix['target_followup']['pairs'][0]['dynamic_preview']; m=model(report)
    assert m['complete'] and selected(m)==[cid,201]
    assert report['skill_policy']['rank_specific_catalog_checked']
