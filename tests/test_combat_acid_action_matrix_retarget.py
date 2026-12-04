"""Exact conditional retargeting and boundary transition cache regressions."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from test_combat_acid_action_matrix_dynamic import condition, config, model, run
from test_combat_acid_action_matrix_branch import branch, chain, combined, uncertain
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_action_matrix_followup import _setup
from test_combat_acid_action_matrix_buffs import kplan
from test_combat_acid_vitals import state


def retarget(cid=2, ids=(2,)):
    return dict(assume_declared_single_hit_retarget_legal=True,assume_no_retarget_trigger_changes=True,
                choices=[dict(case_id=cid,target_ids=list(ids))])


def alternate(cid=2, tid=2, broken=False, **kw):
    return dict(condition(cid,broken,**kw),target_id=tid)


def share(limit=64):
    return dict(branch(limit),share_action_states=True)


def test_critical_death_retargets_only_dead_path():
    cfg=config([uncertain(1),condition(2,True,attack=10),alternate(attack=200,defense=200)],
               critical_branching=share(),retargeting=retarget())
    states={1:state(125,2),2:state(500)}; hits=[_hit(),_hit(cid=2,action=3)]
    original=deepcopy((cfg,states,hits))
    r=run(cfg,states,hits); m=model(r)
    a,b=m['paths']
    assert m['complete_probability']=='1' and m['path_count']==2
    assert a['actions'][1]['hits'][0]['target_id']==1
    assert b['actions'][1]['hits'][0]['retargeted_from']==1
    assert b['actions'][1]['hits'][0]['target_id']==2
    assert b['projected_targets'][2]['hp']==400
    assert m['conditional_expectations']['effective_hp_loss']=='555/4'
    assert (cfg,states,hits)==original
    assert not r['retargeting']['actual_legality_confirmed']


def test_priority_skips_dead_but_not_missing_operands():
    states={1:state(0),2:state(0),3:state(100),4:state(100)}
    cfg=config([alternate(1,4,attack=10)],retargeting=retarget(1,(2,3,4)))
    m=model(run(cfg,states,[_hit()],actions=(2,)))
    assert m['blocking']==dict(reason='missing_break_specific_operands',case_id=1,broken=False,target_id=3)
    cfg['conditions'].append(alternate(1,3,attack=20))
    m=model(run(cfg,states,[_hit()],actions=(2,)))
    assert m['projected_targets'][3]['hp']==80 and m['projected_targets'][4]['hp']==100


def test_no_alive_targets_preserves_blocker():
    m=model(run(config(retargeting=retarget(1)),{1:state(0),2:state(0)},[_hit()],actions=(2,)))
    assert m['blocking']['reason']=='dead_or_unknown_target'


def test_alternate_broken_state_not_original_state():
    cfg=config([alternate(1,2,True,attack=100)],retargeting=retarget(1))
    m=model(run(cfg,{1:state(0),2:state(200,0,True)},[_hit()],actions=(2,)))
    assert m['complete'] and m['projected_targets'][2]['hp']==100


@pytest.mark.parametrize('refs',[
    [_hit(),_hit(cid=2)],[_hit(source='nominal_support')],[_hit(),_hit(cid=2,kind='special')],
    [_hit(10520101)],[_hit(kind='special')]])
def test_retarget_rejects_non_single_declared_action(refs):
    with pytest.raises(ValueError,match='단일 직접'):
        run(config(retargeting=retarget(1)),{1:state(0),2:state(100)},refs,actions=(2,))


@pytest.mark.parametrize('ids',[(1,),(2,2),(3,),(True,),()])
def test_bad_target_domain(ids):
    with pytest.raises(ValueError,match='대체 대상'):
        run(config(retargeting=retarget(1,ids)),{1:state(0),2:state(100)},[_hit()],actions=(2,))


@pytest.mark.parametrize('flag',['assume_declared_single_hit_retarget_legal','assume_no_retarget_trigger_changes'])
def test_retarget_assumptions(flag):
    cfg=config(retargeting=dict(retarget(1),**{flag:False}))
    with pytest.raises(ValueError,match='가정'):
        run(cfg,{1:state(0),2:state(100)},[_hit()],actions=(2,))


def test_bad_alternate_condition():
    with pytest.raises(ValueError,match='미등록'):
        run(config([alternate(1,3)],retargeting=retarget(1)),{1:state(0),2:state(100),3:state(100)},[_hit()],actions=(2,))


def _compare(cfg,states,hits,actions=(2,3),death=False,intermediate=False):
    invoke=combined if death else run
    kw={} if death else dict(intermediate=intermediate)
    baseline=invoke(cfg,states,hits,actions=actions,**kw)
    cfg2=deepcopy(cfg); cfg2['critical_branching']['share_action_states']=True
    shared=invoke(cfg2,states,hits,actions=actions,**kw)
    for a,b in zip(baseline['pairs'],shared['pairs'],strict=True):
        for x,y in zip(a['models'],b['models'],strict=True):
            assert x=={k:v for k,v in y.items() if k!='action_state_sharing'}
    return baseline,shared


def test_equal_states_share_but_preserve_distinct_critical_history():
    first=uncertain(1); first['operands']['crit_damage_percent']=100
    cfg=config([first,uncertain(2,True)],critical_branching=branch())
    a,b=_compare(cfg,{1:state(1000,2)},[_hit(),_hit(cid=2,action=3)],intermediate=True)
    m=model(b)
    assert m['path_count']==4 and m['action_state_sharing']==dict(cache_hits=1,unique_transitions=2,paths_removed=0)
    assert m['paths'][0]['actions'][0]['hits'][0]['assumed_critical'] is False
    assert m['paths'][2]['actions'][0]['hits'][0]['assumed_critical'] is True
    assert b['critical_branching']['replay_calls']<a['critical_branching']['replay_calls']


def test_shared_death_chain_and_retarget_equivalence():
    cfg=config([uncertain(1),condition(2,True,attack=10),alternate(tid=3,attack=20)],critical_branching=branch(),
        assume_no_death_effects=False,death_chain=chain(damages=((1,2,120),(2,3,10))),retargeting=retarget(2,(2,3)))
    _,b=_compare(cfg,{1:state(125,2),2:state(100),3:state(100)},[_hit(),_hit(cid=2,action=3)],death=True)
    m=model(b)
    assert m['complete'] and m['paths'][1]['actions'][1]['hits'][0]['target_id']==3
    assert m['paths'][1]['projected_targets'][3]['hp']==70


def test_shared_incomplete_paths_and_empty_paths():
    _compare(config([uncertain(1)],critical_branching=branch()),{1:state(125,2)},[_hit(),_hit(cid=2,action=3)])
    _compare(config(critical_branching=branch()),{1:state(100)},[],actions=())


def test_shared_path_limit_preserved():
    cfg=config([uncertain(1),uncertain(2)],critical_branching=share(3))
    with pytest.raises(ValueError,match='상한'):
        run(cfg,{1:state(1000)},[_hit(),_hit(cid=2,action=3)])


def test_blocked_path_count_counts_toward_limit():
    cfg=config([uncertain(1),uncertain(2,True),uncertain(3)],critical_branching=share(4))
    with pytest.raises(ValueError,match='상한'):
        run(cfg,{1:state(150,2),2:state(1000)},[_hit(),_hit(cid=2,action=3),_hit(cid=3,tid=2,action=4)],actions=(2,3,4))


def test_shared_random_equivalence():
    rng=Random(367)
    for _ in range(25):
        rows=[]
        for cid in (1,2,3):
            for broken in (False,True):
                row=condition(cid,broken,attack=rng.randint(1,120),critical=None,rate=rng.choice((0,25,50,75,100)))
                row['operands']['crit_damage_percent']=rng.choice((100,150,200))
                rows.append(row)
        cfg=config(rows,critical_branching=branch())
        _,r=_compare(cfg,{1:state(rng.randint(50,500),rng.randint(0,6))},
            [_hit(cid=i,action=i+1) for i in (1,2,3)],actions=(2,3,4))
        assert sum(Fraction(p['probability']) for p in model(r)['paths'])==1


def test_matrix_integration_token_and_existing_observation():
    b,r=_setup(); baseline=kplan(b,r)['action_matrix']
    ref=baseline['target_vitals']['pairs'][0]['timeline'][1]
    cid=ref['case_id']
    # Sharing is exercised through the public matrix path without changing observations.
    r['followup_plan']['pairs'][0]['dynamic_preview']=config([uncertain(cid)],critical_branching=share())
    matrix=kplan(b,r)['action_matrix']
    assert matrix['target_vitals']==baseline['target_vitals'] and matrix['evaluation']==baseline['evaluation']
    assert matrix['matrix_token']!=baseline['matrix_token']
    preview=matrix['target_followup']['pairs'][0]['dynamic_preview']
    assert preview['critical_branching']['share_action_states']
