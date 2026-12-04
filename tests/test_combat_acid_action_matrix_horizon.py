"""Finite horizon policy: compare before crits, preserve histories and uncertainty."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from test_combat_acid_action_matrix_dynamic import condition, config, model, run
from test_combat_acid_action_matrix_retarget import alternate, retarget, share
from test_combat_acid_action_matrix_target_policy import policy, receipt, LOSS
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_action_matrix_branch import chain, combined, uncertain
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_followup import _setup
from test_combat_acid_action_matrix_buffs import kplan

LOSS_H='effective_hp_loss_then_expected_kills'
KILL_H='expected_kills_then_effective_hp_loss'


def horizon(objective=LOSS_H, choices=((1,(2,)),)):
    return dict(retarget(),choices=[dict(case_id=cid,target_ids=list(ids)) for cid,ids in choices],
        selection=dict(objective=objective,assume_all_declared_alive_targets_legal=True,horizon='remaining_actions'))


def two(rows,states,*,objective=LOSS_H,choices=((1,(2,)),),limit=64,**kwargs):
    return run(config(rows,retargeting=horizon(objective,choices),critical_branching=share(limit),**kwargs),
        states,[_hit(),_hit(cid=2,action=3)])


def test_greedy_is_not_horizon_optimal():
    rows=[condition(1,attack=150),alternate(1,2,attack=100),condition(2,attack=300)]
    states={1:state(300),2:state(300)}
    before=deepcopy((rows,states))
    greedy=model(run(config(rows,retargeting=policy(objective=LOSS),critical_branching=share()),states,[_hit(),_hit(cid=2,action=3)]))
    m=model(two(rows,states)); rec=receipt(m)
    assert receipt(greedy)['selected_target_id']==1
    assert greedy['conditional_expectations']['effective_hp_loss']=='300'
    assert rec['selected_target_id']==2
    assert [r['expected_effective_hp_loss'] for r in rec['candidates']]==['300','400']
    assert m['conditional_expectations']['effective_hp_loss']=='400'
    assert m['horizon_policy']['finite_horizon_optimality_confirmed']
    assert m['horizon_policy']['expected_kills']=='1'
    assert (rows,states)==before


@pytest.mark.parametrize('objective,chosen',[(LOSS_H,1),(KILL_H,2)])
def test_objectives_can_differ(objective,chosen):
    # Both actions have a choice only in the first action. B kill versus A loss.
    rows=[condition(1,attack=200),alternate(1,2,attack=25),condition(2,attack=10)]
    m=model(two(rows,{1:state(500),2:state(25)},objective=objective))
    assert receipt(m)['selected_target_id']==chosen
    assert receipt(m)['candidates'][0]['expected_effective_hp_loss']=='210'
    assert receipt(m)['candidates'][1]['expected_kills']=='1'


def test_feedback_uses_only_observed_prefix():
    rows=[uncertain(1),condition(2,True,attack=10),alternate(2,2,attack=100)]
    m=model(two(rows,{1:state(110,2),2:state(500)},objective=KILL_H,choices=((2,(2,)),)))
    assert m['complete'] and m['path_count']==2
    assert [receipt(m,i,1)['selected_target_id'] for i in range(2)]==[1,2]
    assert m['horizon_policy']['expected_kills']=='1'
    assert [p['probability'] for p in m['paths']]==['3/4','1/4']


def test_incomplete_future_trial_is_atomic():
    rows=[condition(1,attack=100),alternate(1,2,attack=10),condition(2,attack=20)]
    m=model(two(rows,{1:state(100),2:state(500)}))
    assert not m['complete'] and m['blocked_probability']=='1'
    assert receipt(m)['selected_target_id'] is None
    assert receipt(m)['candidates'][0]['complete_probability']=='0'
    assert receipt(m)['candidates'][1]['complete_probability']=='1'
    p=m['paths'][0]
    assert p['blocking']['reason']=='incomplete_horizon_comparison'
    assert p['predicted_damage']==0 and not p['projected_deaths']


def test_partial_future_trial_is_not_renormalized():
    rows=[uncertain(1),alternate(1,2,attack=10),condition(2,attack=5)]
    m=model(two(rows,{1:state(125),2:state(500)}))
    assert receipt(m)['candidates'][0]['complete_probability']=='3/4'
    assert receipt(m)['candidates'][0]['expected_kills'] is None
    assert not m['complete']


def test_all_dead_is_terminal_not_a_failed_future_cast():
    rows=[condition(1,attack=100),condition(2,attack=10)]
    m=model(two(rows,{1:state(100),2:state(0)}))
    assert m['complete'] and m['horizon_policy']['expected_kills']=='1'
    p=m['paths'][0]
    assert p['terminal_reason']=='all_declared_targets_dead'
    assert p['completed_actions']==1 and p['requested_actions']==2
    assert p['effective_hp_loss']==100


def test_initial_all_dead_is_terminal():
    m=model(two([],{1:state(0),2:state(0)}))
    assert m['complete'] and m['horizon_policy']['expected_kills']=='0'
    assert m['paths'][0]['completed_actions']==0


def test_shared_state_value_does_not_remove_paths():
    first=uncertain(1); first['operands']['crit_damage_percent']=100
    rows=[first,condition(2,True,attack=10),alternate(2,2,attack=50)]
    m=model(two(rows,{1:state(1000,2),2:state(500)},choices=((2,(2,)),)))
    assert m['horizon_policy']['cache_hits']>=1
    assert m['path_count']==2 and m['complete']
    assert [p['actions'][0]['hits'][0]['assumed_critical'] for p in m['paths']]==[False,True]
    assert [p['probability'] for p in m['paths']]==['3/4','1/4']


def test_all_declared_choices_checked_even_if_first_is_complete():
    m=model(two([condition(1,attack=10),condition(2,attack=10)],{1:state(500),2:state(500)}))
    assert m['blocked_probability']=='1' and receipt(m)['selected_target_id'] is None


@pytest.mark.parametrize('objective',[LOSS_H,KILL_H])
def test_random_deterministic_two_step_matches_explicit_enumeration(objective):
    rng=Random(369)
    for _ in range(20):
        # HP large enough to avoid infeasible fixed targets; vary second action's
        # target-specific coefficients and allow every candidate in both steps.
        hp={1:state(500),2:state(500)}
        a,b,c,d=[rng.randint(1,200) for _ in range(4)]
        rows=[condition(1,attack=a),alternate(1,2,attack=b),condition(2,attack=c),alternate(2,2,attack=d)]
        m=model(two(rows,hp,objective=objective,choices=((1,(2,)),(2,(2,)))))
        assert m['complete']
        expected=max(a,b)+max(c,d)
        assert Fraction(m['conditional_expectations']['effective_hp_loss'])==expected
        assert receipt(m)['selected_target_id']==(1 if a>=b else 2)


@pytest.mark.parametrize('bad',[None,'all','one_action',12,True])
def test_horizon_validation(bad):
    p=horizon(); p['selection']['horizon']=bad
    with pytest.raises(ValueError,match='범위'):
        run(config(retargeting=p,critical_branching=share()),{1:state(500),2:state(500)},[_hit()],actions=(2,))


def test_no_uncertain_fixed_crit_even_in_nonselectable_future_action():
    with pytest.raises(ValueError,match='고정 치명타'):
        two([condition(1),alternate(1,2),condition(2,critical=True,rate=50)],{1:state(500),2:state(500)})


def test_legacy_objective_is_not_silently_reinterpreted():
    with pytest.raises(ValueError,match='목적'):
        two([],{1:state(500),2:state(500)},objective=LOSS)


def test_path_limit_applies_to_unselected_trial():
    with pytest.raises(ValueError,match='상한'):
        two([condition(1),alternate(1,2,critical=None,rate=50),condition(2,critical=None,rate=50)],
            {1:state(1000),2:state(1000)},limit=2)


def test_chain_participates_in_horizon():
    cfg=config([condition(1,attack=100),alternate(1,3,attack=180)],retargeting=horizon(choices=((1,(3,)),)),
        critical_branching=share(),assume_no_death_effects=False,death_chain=chain(damages=((1,2,120),(2,3,120))))
    m=model(combined(cfg,{1:state(100),2:state(100),3:state(200)},[_hit()],actions=(2,)))
    assert receipt(m)['selected_target_id']==1
    assert m['horizon_policy']['expected_kills']=='2'
    assert m['conditional_expectations']['effective_hp_loss']=='320'


def test_matrix_horizon_is_hypothesis_only():
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']; cid=baseline['target_vitals']['pairs'][0]['timeline'][1]['case_id']
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(cid,attack=10),alternate(cid,3,attack=100)],
        critical_branching=share(),retargeting=horizon(choices=((cid,(3,)),)))
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    m=model(matrix['target_followup']['pairs'][0]['dynamic_preview'])
    assert receipt(m)['selected_target_id']==3


@pytest.mark.parametrize('objective',[LOSS_H,KILL_H])
def test_random_stochastic_three_step_against_independent_tree(objective):
    """Reference uses only HP, integer damage and explicit outcome probabilities."""
    rng=Random(3690)
    for _ in range(30):
        hp=tuple(rng.randint(40,180) for _ in range(2))
        # Even base damage ensures exact critical result at 150%.
        specs=[[(rng.randrange(10,101,2),Fraction(rng.choice((0,25,50,75,100)),100))
                for _ in range(2)] for _ in range(3)]
        def brute(index, health):
            if index==3 or not any(health):
                return Fraction(0),Fraction(0),None
            options=[]
            for tid,h in enumerate(health):
                if not h:
                    continue
                damage,rate=specs[index][tid]
                kills=loss=Fraction(0)
                for d,p in ((damage,1-rate),(damage*3//2,rate)):
                    if not p:
                        continue
                    after=list(health); after[tid]=max(0,h-d)
                    k,l,_=brute(index+1,after)
                    kills+=p*(int(after[tid]==0)+k)
                    loss+=p*(h-after[tid]+l)
                options.append((kills,loss,tid))
            return max(options,key=lambda v:v[:2] if objective==KILL_H else v[1::-1])
        rows=[]
        for idx,spec in enumerate(specs,1):
            for tid,(damage,rate) in enumerate(spec,1):
                rows.append((condition(idx,attack=damage,critical=None,rate=int(rate*100)) if tid==1 else
                             alternate(idx,tid,attack=damage,critical=None,rate=int(rate*100))))
        cfg=config(rows,retargeting=horizon(objective,((1,(2,)),(2,(2,)),(3,(2,)))),critical_branching=share())
        m=model(run(cfg,{1:state(hp[0],10),2:state(hp[1],10)},
            [_hit(cid=i,action=i+1) for i in range(1,4)],actions=(2,3,4)))
        k,l,tid=brute(0,hp)
        assert m['complete'] and m['total_probability']=='1'
        assert Fraction(m['horizon_policy']['expected_kills'])==k
        assert Fraction(m['conditional_expectations']['effective_hp_loss'])==l
        assert all(receipt(m,p)['selected_target_id']==tid+1 for p in range(m['path_count']))
        # Independently recompute aggregates from committed path history.
        assert sum(Fraction(p['probability'])*len(p['projected_deaths']) for p in m['paths'])==k
        assert sum(Fraction(p['probability'])*p['effective_hp_loss'] for p in m['paths'])==l


def test_twelve_action_horizon_and_model_grid():
    rows=[condition(1,attack=20),alternate(1,2,attack=10)]+[condition(i,attack=20) for i in range(2,13)]
    cfg=config(rows,retargeting=horizon(),critical_branching=share())
    result=run(cfg,{1:state(1000,30),2:state(1000,30)},
        [_hit(cid=i,action=i+1) for i in range(1,13)],actions=tuple(range(2,14)),intermediate=True)
    assert result['joint_model_count']==54
    for m in result['pairs'][0]['models']:
        assert m['complete'] and m['path_count']==1
        assert m['paths'][0]['completed_actions']==12
        assert m['conditional_expectations']['effective_hp_loss']=='240'
        assert receipt(m)['remaining_actions']==12


def test_all_dead_in_one_critical_path_preserves_probability():
    rows=[uncertain(1),condition(2,attack=30)]
    m=model(two(rows,{1:state(125),2:state(0)}))
    assert m['complete'] and m['horizon_policy']['expected_kills']=='1'
    assert m['conditional_expectations']['effective_hp_loss']=='125'
    assert [(p['probability'],p.get('terminal_reason')) for p in m['paths']]==[
        ('3/4',None),('1/4','all_declared_targets_dead')]
