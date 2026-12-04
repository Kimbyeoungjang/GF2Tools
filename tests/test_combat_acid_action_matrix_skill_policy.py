"""Conditional skill and target choices with exact resource-aware horizon search."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_action_matrix_dynamic import condition, config, model
from test_combat_acid_action_matrix_retarget import share
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_action_matrix_followup import _setup
from test_combat_acid_action_matrix_buffs import kplan
from test_combat_acid_vitals import state

ULT=10520402
PRECISION=10520502  # reviewed 1000-permille literal for unambiguous synthetic operands
LOSS='effective_hp_loss_then_expected_kills'
KILL='expected_kills_then_effective_hp_loss'


def rule(sid,cost=0,gain=0,cooldown=0,initial=0):
    return dict(skill_id=sid,initial_cooldown=initial,cost=cost,gain=gain,cooldown=cooldown)


def choice(base,cid,sid=PRECISION,tid=1):
    return dict(base_case_id=base,case_id=cid,skill_id=sid,target_id=tid)


def policy(*,choices=None,rules=None,points=2,cap=6,gain=0,tick=1,objective=LOSS):
    return dict(objective=objective,assume_fixed_primary_slots=True,assume_no_other_resource_or_trigger_changes=True,
        units=[dict(doll_id=1052,point_cap=cap,initial_points=points,turn_gain=gain,turn_cooldown_tick=tick,
            skills=rules if rules is not None else [rule(ULT,2,cooldown=2),rule(PRECISION)])],
        choices=choices if choices is not None else [choice(1,101),choice(2,102)])


def run(rows,pol,states=None,*,turns=(1,2),targets=None,intermediate=False,limit=64,**kwargs):
    actions=[]
    refs=[]
    for i,t in enumerate(turns,1):
        idx=2 if t==1 else 1
        actions.append(dict(turn=t,action_index=idx,doll_id=1052,skill_id=ULT,kind='primary'))
        refs.append(dict(_hit(ULT,cid=i,action=idx,tid=targets[i-1] if targets else 1),turn=t))
    cfg=config(rows,critical_branching=share(limit),skill_policy=pol,**kwargs)
    return compile_dynamic_preview(cfg,states if states is not None else {1:state(1000,0)},[dict(pair_id=1)],{1:refs},
        checkpoint=(1,1),future_actions={1:actions},compare_intermediate=intermediate)


def rec(m,index=0,path=0):
    return m['paths'][path]['actions'][index]['skill_selection']


def test_save_points_and_cooldown_for_future_ultimate():
    p=policy(); rows=[condition(1,attack=150),condition(101,attack=100),condition(2,attack=300),condition(102,attack=100)]
    before=deepcopy((p,rows)); r=run(rows,p); m=model(r)
    assert m['complete'] and m['conditional_expectations']['effective_hp_loss']=='400'
    assert rec(m)['selected_case_id']==101 and rec(m,1)['selected_case_id']==2
    assert [c['expected_effective_hp_loss'] for c in rec(m)['candidates']]==['250','400']
    assert rec(m,1)['resources_before'][1052]['points']==2
    assert m['paths'][0]['projected_resources'][1052]==dict(points=0,cooldowns={ULT:2,PRECISION:0})
    assert r['skill_policy']['checkpoint_resources_assumed'] and not r['damage_scoring'] and (p,rows)==before


def test_exclude_illegal_choice_without_damage_input():
    m=model(run([condition(101,attack=50)],policy(choices=[choice(1,101)],points=0),turns=(1,)))
    assert m['complete'] and rec(m)['selected_case_id']==101
    assert rec(m)['candidates'][0]['blocking_reasons']==['insufficient_points']


def test_turn_tick_for_unused_skill_and_cap():
    p=policy(choices=[choice(1,101),choice(2,102)],points=0,cap=3,gain=4,
             rules=[rule(ULT,2,cooldown=2,initial=2),rule(PRECISION,gain=2)])
    m=model(run([condition(101,attack=10),condition(2,attack=300),condition(102,attack=1)],p,turns=(1,3)))
    assert m['complete'] and rec(m)['selected_case_id']==101
    assert rec(m,1)['resources_before'][1052]==dict(points=3,cooldowns={ULT:0,PRECISION:0})
    assert rec(m,1)['selected_case_id']==2 and m['paths'][0]['projected_resources'][1052]['points']==1


def test_all_cost_and_gain():
    p=policy(choices=[choice(1,101)],points=5,rules=[rule(ULT,'all',gain=1),rule(PRECISION)])
    m=model(run([condition(1,attack=50),condition(101,attack=1)],p,turns=(1,)))
    assert rec(m)['resources_after_cast'][1052]['points']==1


def test_resource_state_part_of_cache_key():
    p=policy(points=2,rules=[rule(ULT,2),rule(PRECISION)])
    m=model(run([condition(1,attack=100),condition(101,attack=100),condition(2,attack=300),condition(102,attack=10)],p))
    assert [c['expected_effective_hp_loss'] for c in rec(m)['candidates']]==['110','400']
    assert rec(m)['selected_case_id']==101


def test_legal_missing_competitor_blocks_atomically():
    m=model(run([condition(1,attack=10)],policy(choices=[choice(1,101)]),turns=(1,)))
    assert not m['complete'] and m['blocked_probability']=='1' and rec(m)['selected_case_id'] is None
    assert m['paths'][0]['predicted_damage']==0 and m['paths'][0]['projected_resources'][1052]['points']==2
    assert m['paths'][0]['blocking']['reason']=='incomplete_skill_policy_comparison'


def test_no_legal_cast():
    p=policy(choices=[choice(1,101)],points=0,rules=[rule(ULT,2),rule(PRECISION,1)])
    m=model(run([],p,turns=(1,)))
    assert not m['complete'] and m['paths'][0]['blocking']['reason']=='no_legal_declared_skill_target'


def test_feedback_and_probability():
    p=policy(choices=[choice(2,102,tid=2)],points=2,rules=[rule(ULT),rule(PRECISION)])
    rows=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=50),condition(102,attack=10)]
    m=model(run(rows,p,{1:state(125,0),2:state(500,0)}))
    assert m['complete'] and m['path_count']==2
    assert [rec(m,1,i)['selected_case_id'] for i in range(2)]==[2,102]
    assert [x['probability'] for x in m['paths']]==['3/4','1/4']
    assert Fraction(m['conditional_expectations']['effective_hp_loss'])==Fraction(255,2)


def test_all_dead_terminal_preserves_unspent_resources():
    p=policy(choices=[choice(1,101)],points=2,rules=[rule(ULT,2),rule(PRECISION)])
    m=model(run([condition(1,attack=100),condition(101,attack=10)],p,{1:state(100,0)}))
    # Competing basic path is incomplete without future operands; provide them.
    assert not m['complete']
    m=model(run([condition(1,attack=100),condition(101,attack=10),condition(2,attack=100)],p,{1:state(100,0)}))
    assert m['complete'] and rec(m)['selected_case_id']==1
    assert m['paths'][0]['terminal_reason']=='all_declared_targets_dead'
    assert m['paths'][0]['completed_actions']==1


@pytest.mark.parametrize('change',[lambda p:p.update(assume_fixed_primary_slots=False),lambda p:p.update(objective='guess'),
    lambda p:p['units'][0].update(initial_points=99),lambda p:p['units'][0]['skills'].pop(),
    lambda p:p['choices'][0].update(skill_id=10510501),lambda p:p['choices'][0].update(case_id=1),
    lambda p:p['choices'][0].update(target_id=99),lambda p:p['choices'].append(deepcopy(p['choices'][0])),
    lambda p:p['units'][0]['skills'][0].update(cost=True),lambda p:p['units'].append(deepcopy(p['units'][0]))])
def test_invalid_config(change):
    p=policy(); change(p)
    with pytest.raises(ValueError): run([],p)


def test_fixed_outcome_with_uncertain_probability_rejected():
    with pytest.raises(ValueError,match='고정 치명타'):
        run([condition(1,critical=True,rate=25)],policy())


def test_one_slot_per_doll_per_turn():
    with pytest.raises(ValueError,match='주 행동'):
        run([],policy(),turns=(1,1))


def test_integrated_report_does_not_change_observations_or_scores():
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    cid=baseline['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    p=policy(choices=[choice(cid,101,sid=10520501,tid=3)],points=0,rules=[rule(10520401,2),rule(10520501)])
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(101,attack=125)],critical_branching=share(),skill_policy=p)
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    report=matrix['target_followup']['pairs'][0]['dynamic_preview']
    assert len(report['pairs'])==1 and rec(model(report))['selected_case_id']==101
    assert report['skill_policy']['rank_specific_catalog_checked']
    # Historical actual hit IDs cannot be reused as hypothetical IDs.
    r['followup_plan']['pairs'][0]['dynamic_preview']['skill_policy']['choices'][0]['case_id']=1
    with pytest.raises(ValueError): kplan(b,r)


def test_random_against_independent_resource_tree():
    rng=Random(370)
    for _ in range(25):
        cost=rng.randint(0,2); initial=rng.randint(0,2); gain=rng.randint(0,1); cooldown=rng.randint(0,2)
        amounts=[[rng.randrange(20,101,2) for j in range(2)] for i in range(3)]
        rates=[[Fraction(rng.choice((0,25,50,100)),100) for j in range(2)] for i in range(3)]
        # Keep both targets alive for the comparison; if a later declared target
        # is dead, the runtime deliberately withholds incomplete competitors.
        hp=(1000,1000)
        p=policy(choices=[choice(i,100+i,tid=2) for i in range(1,4)],points=initial,cap=3,
                 rules=[rule(ULT,cost,cooldown=cooldown),rule(PRECISION,gain=gain)])
        rows=[condition(i+1+(100 if j else 0),attack=amounts[i][j],critical=None,rate=int(rates[i][j]*100))
              for i in range(3) for j in range(2)]
        def brute(i,points,cd):
            if i==3: return Fraction(0),None
            options=[]
            for j in range(2):
                if j==0 and (points<cost or cd): continue
                after=min(3,points-cost if j==0 else points+gain)
                next_cd=max(0,(cooldown if j==0 else cd)-1)
                value=Fraction(amounts[i][j])*(1+rates[i][j]/2)+brute(i+1,after,next_cd)[0]
                options.append((value,j))
            return max(options,key=lambda x:x[0])
        m=model(run(rows,p,{1:state(hp[0],0),2:state(hp[1],0)},turns=(1,2,3)))
        expected,j=brute(0,initial,0)
        assert m['complete'] and Fraction(m['conditional_expectations']['effective_hp_loss'])==expected
        assert rec(m)['selected_case_id']==(1 if j==0 else 101)


def test_duplicate_skill_family_cannot_get_separate_cooldown():
    p=policy(rules=[rule(ULT,2),rule(PRECISION),rule(10520403)])
    with pytest.raises(ValueError,match='중복 계열'):
        run([],p)


def test_account_rank_specific_skill_rejected():
    b,r=_setup(); cid=kplan(b,r)['action_matrix']['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    p=policy(choices=[choice(cid,101,sid=10520502,tid=3)],points=0,rules=[rule(10520401,2),rule(10520502)])
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(101,attack=100)],critical_branching=share(),skill_policy=p)
    with pytest.raises(ValueError,match='돌파'):
        kplan(b,r)


def test_maximum_twelve_turns_and_54_models():
    p=policy(choices=[choice(1,101)],points=0,rules=[rule(ULT),rule(PRECISION)])
    rows=[condition(i,attack=1) for i in range(1,13)]+[condition(101,attack=2)]
    r=run(rows,p,turns=tuple(range(1,13)),intermediate=True)
    assert r['joint_model_count']==54 and r['pairs'][0]['complete_model_count']==54
    assert model(r)['conditional_expectations']['effective_hp_loss']=='13'


@pytest.mark.parametrize('objective,selected',[(LOSS,1),(KILL,101)])
def test_skill_objectives(objective,selected):
    p=policy(choices=[choice(1,101,tid=2)],objective=objective)
    r=run([condition(1,attack=200),condition(101,attack=25)],p,{1:state(500,0),2:state(25,0)},turns=(1,))
    assert rec(model(r))['selected_case_id']==selected
    assert r['hit_catalog'][1]['hit_source']=='hypothetical_skill_choice'


def test_chain_influences_skill_choice():
    from test_combat_acid_action_matrix_branch import chain
    p=policy(choices=[choice(1,101,tid=3)],rules=[rule(ULT),rule(PRECISION)])
    rows=[condition(1,attack=100),condition(101,attack=180)]
    cfg=config(rows,critical_branching=share(),skill_policy=p,assume_no_death_effects=False,
               death_chain=chain(damages=((1,2,120),(2,3,120))))
    r=compile_dynamic_preview(cfg,{1:state(100),2:state(100),3:state(200)},[dict(pair_id=1)],{1:[_hit(ULT)]},
        checkpoint=(1,1),future_actions={1:[dict(turn=1,action_index=2,doll_id=1052,skill_id=ULT,kind='primary')]},
        compare_intermediate=False,chain_rank=0)
    m=model(r)
    assert rec(m)['selected_case_id']==1 and m['conditional_expectations']['effective_hp_loss']=='320'
    assert m['skill_policy']['expected_kills']=='2'


def test_resource_state_is_per_doll():
    p=policy(choices=[choice(1,101)],points=2,rules=[rule(ULT,2),rule(PRECISION)])
    p['units'].append(dict(doll_id=1051,point_cap=5,initial_points=1,turn_gain=0,turn_cooldown_tick=1,
        skills=[rule(10510501,1)]))
    cfg=config([condition(1,attack=100),condition(101,attack=10),condition(2,attack=100)],
        critical_branching=share(),skill_policy=p)
    refs=[_hit(ULT),_hit(10510501,cid=2,action=3)]
    actions=[dict(turn=1,action_index=2,doll_id=1052,skill_id=ULT,kind='primary'),
             dict(turn=1,action_index=3,doll_id=1051,skill_id=10510501,kind='primary')]
    r=compile_dynamic_preview(cfg,{1:state(1000,0)},[dict(pair_id=1)],{1:refs},checkpoint=(1,1),
        future_actions={1:actions},compare_intermediate=False)
    m=model(r)
    assert m['complete'] and rec(m,1)['resources_before'][1051]['points']==1
    assert m['paths'][0]['projected_resources'][1051]['points']==0
    assert m['paths'][0]['projected_resources'][1052]['points']==0


def test_unselected_trial_respects_path_limit():
    rows=[condition(1,attack=200),condition(101,attack=10,critical=None,rate=25),
          condition(2,attack=200,critical=None,rate=50),condition(102,attack=10)]
    with pytest.raises(ValueError,match='상한'):
        run(rows,policy(rules=[rule(ULT),rule(PRECISION)]),limit=2)
