"""One-action target comparison must not condition decisions on future crits."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from test_combat_acid_action_matrix_dynamic import condition, config, model, run
from test_combat_acid_action_matrix_branch import branch, chain, combined, uncertain
from test_combat_acid_action_matrix_retarget import alternate, retarget, share
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_action_matrix_followup import _setup
from test_combat_acid_action_matrix_buffs import kplan
from test_combat_acid_vitals import state


KILL='kill_probability_then_effective_hp_loss'
LOSS='effective_hp_loss_then_kill_probability'


def policy(cid=1, ids=(2,), objective=KILL):
    return dict(retarget(cid,ids),selection=dict(objective=objective,assume_all_declared_alive_targets_legal=True))


def preview(rows,states,objective=KILL,ids=(2,),**kw):
    return run(config(rows,retargeting=policy(ids=ids,objective=objective),critical_branching=share(),**kw),
               states,[_hit()],actions=(2,))


def receipt(m, path=0, action=0):
    return m['paths'][path]['actions'][action]['target_selection']


@pytest.mark.parametrize('objective,target',[(KILL,1),(LOSS,2)])
def test_objective_tradeoff(objective,target):
    rows=[condition(1,attack=100),alternate(1,2,attack=200)]
    states={1:state(25),2:state(500)}
    before=deepcopy((rows,states))
    r=preview(rows,states,objective); m=model(r); rec=receipt(m)
    assert rec['selected_target_id']==target
    assert rec['candidates']==[dict(target_id=1,complete=True,complete_probability='1',target_kill_probability='1',expected_effective_hp_loss='25',expected_kills='1'),
        dict(target_id=2,complete=True,complete_probability='1',target_kill_probability='0',expected_effective_hp_loss='200',expected_kills='0')]
    assert m['paths'][0]['actions'][0]['hits'][0]['target_id']==target
    assert (rows,states)==before and not r['retargeting']['global_optimality_confirmed'] and not r['damage_scoring']


def test_choice_before_critical_outcome():
    rows=[uncertain(1,rate=25),alternate(1,2,attack=110,critical=None,rate=50)]
    m=model(preview(rows,{1:state(125),2:state(150)}))
    assert m['path_count']==2 and m['complete_probability']=='1'
    assert all(receipt(m,i)['selected_target_id']==2 for i in range(2))
    assert receipt(m)['candidates'][0]['target_kill_probability']=='1/4'
    assert receipt(m)['candidates'][1]['target_kill_probability']=='1/2'
    assert m['conditional_expectations']['effective_hp_loss']=='130'
    assert {p['probability'] for p in m['paths']}=={'1/2'}


def test_distinct_prefix_observations_choose_distinct_targets():
    rows=[uncertain(1),condition(2,True,attack=10),alternate(2,2,attack=100)]
    cfg=config(rows,retargeting=policy(2),critical_branching=share())
    m=model(run(cfg,{1:state(110,2),2:state(500)},[_hit(),_hit(cid=2,action=3)]))
    assert m['complete'] and receipt(m,0,1)['selected_target_id']==1
    assert receipt(m,1,1)['selected_target_id']==2
    assert len(receipt(m,1,1)['candidates'])==1


def test_missing_candidate_is_atomic_and_not_ranked():
    m=model(preview([condition(1,attack=100)],{1:state(100),2:state(200)}))
    assert not m['complete'] and m['blocked_probability']=='1'
    assert m['conditional_expectations'] is None
    p=m['paths'][0]; rec=receipt(m)
    assert p['blocking']['reason']=='incomplete_target_comparison' and p['blocking']['target_ids']==[2]
    assert p['predicted_damage']==0 and p['projected_targets']=={1:state(100),2:state(200)}
    assert rec['selected_target_id'] is None and not rec['candidates'][1]['complete']


def test_tie_break_original_then_declared_order():
    rows=[condition(1,attack=10),alternate(1,2,attack=10),alternate(1,3,attack=10)]
    assert receipt(model(preview(rows,{i:state(100) for i in (1,2,3)},ids=(3,2))))['selected_target_id']==1
    assert receipt(model(preview(rows,{1:state(0),2:state(100),3:state(100)},ids=(3,2))))['selected_target_id']==3


def test_dead_domains_and_no_survivors():
    m=model(preview([],{1:state(0),2:state(0)}))
    assert m['paths'][0]['blocking']['reason']=='dead_or_unknown_target'
    m=model(preview([alternate(1,2,True,attack=20)],{1:state(0),2:state(100,0,True)}))
    assert m['complete'] and receipt(m)['selected_target_id']==2


def test_death_chain_participates_in_effective_loss():
    cfg=config([condition(1,attack=100),alternate(1,3,attack=180)],retargeting=policy(ids=(3,),objective=LOSS),
        critical_branching=share(),assume_no_death_effects=False,death_chain=chain(damages=((1,2,120),(2,3,120))))
    m=model(combined(cfg,{1:state(100),2:state(100),3:state(200)},[_hit()],actions=(2,)))
    rec=receipt(m)
    assert rec['selected_target_id']==1
    assert rec['candidates'][0]['expected_effective_hp_loss']=='320'
    assert rec['candidates'][0]['expected_kills']=='2'
    assert rec['candidates'][1]['expected_effective_hp_loss']=='180'
    assert m['paths'][0]['effective_hp_loss']==320


def test_missing_explosion_blocks_choice_without_trial_damage():
    cfg=config([condition(1,attack=100),alternate(1,3,attack=180)],retargeting=policy(ids=(3,),objective=LOSS),
        critical_branching=share(),assume_no_death_effects=False,death_chain=chain(damages=()))
    m=model(combined(cfg,{1:state(100),2:state(100),3:state(200)},[_hit()],actions=(2,)))
    assert m['blocked_probability']=='1' and m['paths'][0]['effective_hp_loss']==0
    assert receipt(m)['candidates'][0]['blocking_reasons']==['missing_death_burst_damage']


@pytest.mark.parametrize('critical,rate',[(True,50),(False,50)])
def test_no_clairvoyant_fixed_critical(critical,rate):
    with pytest.raises(ValueError,match='고정 치명타'):
        preview([condition(1,critical=critical,rate=rate),alternate(1,2)],{1:state(100),2:state(100)})


@pytest.mark.parametrize('bad',[None,{},dict(objective='other',assume_all_declared_alive_targets_legal=True),
    dict(objective=KILL,assume_all_declared_alive_targets_legal=False)])
def test_selection_validation(bad):
    with pytest.raises(ValueError):
        run(config(retargeting=dict(retarget(1),selection=bad),critical_branching=share()),
            {1:state(100),2:state(100)},[_hit()],actions=(2,))


@pytest.mark.parametrize('branching',[None,branch()])
def test_share_required(branching):
    kw={} if branching is None else dict(critical_branching=branching)
    with pytest.raises(ValueError,match='상태 공유'):
        run(config(retargeting=policy(),**kw),{1:state(100),2:state(100)},[_hit()],actions=(2,))


def test_all_candidate_branches_respect_budget():
    with pytest.raises(ValueError,match='상한'):
        run(config([condition(1),alternate(1,2,critical=None,rate=25)],retargeting=policy(),critical_branching=share(1)),
            {1:state(100),2:state(100)},[_hit()],actions=(2,))


def test_random_choice_matches_explicit_single_target_enumeration():
    rng=Random(368)
    for _ in range(30):
        states={i:state(rng.randint(10,300),rng.randint(0,5)) for i in (1,2,3)}
        rows=[condition(1,attack=rng.randint(10,200),critical=None,rate=rng.choice((0,25,50,75,100))) for i in states]
        inputs=[rows[0],dict(rows[1],target_id=2),dict(rows[2],target_id=3)]
        metrics=[]
        for tid,row in zip(states,rows,strict=True):
            baseline=model(run(config([row],critical_branching=branch()),states,[_hit(tid=tid)],actions=(2,)))
            kill=sum(Fraction(p['probability']) for p in baseline['paths'] if not p['projected_targets'][tid]['hp'])
            loss=Fraction(baseline['conditional_expectations']['effective_hp_loss'])
            metrics.append((kill,loss))
        for objective in (KILL,LOSS):
            rec=receipt(model(preview(inputs,states,objective,ids=(2,3))))
            assert [(Fraction(r['target_kill_probability']),Fraction(r['expected_effective_hp_loss'])) for r in rec['candidates']]==metrics
            best=max(range(3),key=lambda i:metrics[i] if objective==KILL else metrics[i][::-1])+1
            assert rec['selected_target_id']==best


def test_matrix_policy_preserves_observations_and_changes_token():
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    ref=baseline['target_vitals']['pairs'][0]['timeline'][1]
    cid=ref['case_id']
    assert ref['target_id']==2
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([condition(cid,attack=10),alternate(cid,3,attack=100)],
        critical_branching=share(),retargeting=policy(cid,(3,)))
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    preview=matrix['target_followup']['pairs'][0]['dynamic_preview']
    assert receipt(model(preview))['selected_target_id']==3
    assert not preview['pairs'][1]['all_models_complete']
    r['input_matrix_token']=baseline['matrix_token']
    with pytest.raises(ValueError,match='토큰'): kplan(b,r)


def test_rounding_hypotheses_choose_different_targets():
    rows=[condition(1,attack='100.5'),alternate(1,2,attack=90)]
    r=preview(rows,{1:state(101),2:state(90)})
    assert receipt(model(r,'additive_floor'))['selected_target_id']==2
    assert receipt(model(r,'additive_ceil'))['selected_target_id']==1


def test_policy_comparison_shared_without_losing_prior_history():
    first=uncertain(1); first['operands']['crit_damage_percent']=100
    cfg=config([first,condition(2,True,attack=10),alternate(2,2,attack=50)],
        retargeting=policy(2,objective=LOSS),critical_branching=share())
    m=model(run(cfg,{1:state(1000,2),2:state(500)},[_hit(),_hit(cid=2,action=3)]))
    assert m['path_count']==2 and m['action_state_sharing']['cache_hits']==1
    assert all(receipt(m,i,1)['selected_target_id']==2 for i in range(2))
    assert [p['actions'][0]['hits'][0]['assumed_critical'] for p in m['paths']]==[False,True]
    assert [p['probability'] for p in m['paths']]==['3/4','1/4']


def test_partial_candidate_probability_is_not_renormalized():
    cfg=config([uncertain(1),alternate(1,3,attack=180)],retargeting=policy(ids=(3,),objective=LOSS),
        critical_branching=share(),assume_no_death_effects=False,death_chain=chain(damages=()))
    m=model(combined(cfg,{1:state(125),2:state(100),3:state(200)},[_hit()],actions=(2,)))
    rec=receipt(m)
    assert rec['candidates'][0]['complete_probability']=='3/4'
    assert rec['candidates'][0]['expected_effective_hp_loss'] is None
    assert m['blocked_probability']=='1' and m['paths'][0]['predicted_damage']==0
