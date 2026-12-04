"""Next-action stability research is isolated from observed data and scoring."""
from copy import deepcopy
from itertools import product

import pytest

from gfl2tool.services.doll_combat.acid_matrix_stability import compile_stability_preview
from gfl2tool.services.doll_combat.acid_schedule_vitals import _nominal_stability
from test_combat_acid_action_matrix_followup import _setup, _cfg
from test_combat_acid_action_matrix_buffs import kplan
from test_combat_acid_vitals import state


CONFIG = dict(assume_no_hp_change=True,assume_no_stability_recovery=True)


def _action(pid=1, *, turn=1, action=2, sid=10520401):
    return dict(pair_id=pid,next_action=dict(turn=turn,action_index=action,doll_id=1052,skill_id=sid,target_ids=[1]))


def _hit(sid=10520401,tid=1,*,cid=1,kind='direct',source='declared_cast',action=2):
    return dict(kind=kind,target_id=tid,skill_id=sid,case_id=cid,hit_source=source,turn=1,action_index=action)


def _run(hits, states=None):
    return compile_stability_preview(CONFIG,states if states is not None else {1:state(100,2)},[_action()],{1:hits})['groups'][0]


def test_immediate_vs_action_end_and_support_hit():
    states={1:state(100,2),2:state(100,3)}; before=deepcopy(states)
    r=_run([_hit(),_hit(102108011,cid=2,source='nominal_support'),_hit(tid=2,cid=3)],states)
    a,b=r['models']
    assert r['divergent_pre_hit_break_indices']==[2]
    assert a['hits'][0]['after']==dict(stability=0,broken=True)
    assert b['hits'][0]['after']==dict(stability=0,broken=False)
    assert b['action_end_break_target_ids']==[1]
    assert a['projected_stability']==b['projected_stability']=={1:dict(stability=0,broken=True),2:dict(stability=1,broken=False)}
    assert states==before


@pytest.mark.parametrize('stability,broken',list(product(range(7),(False,True))))
def test_capped_loss_and_preexisting_observation(stability,broken):
    r=_run([_hit()],{1:state(100,stability,broken)})
    for model in r['models']:
        end=model['projected_stability'][1]
        assert end['stability']==max(0,stability-2)
        assert end['broken']==(broken or 0<stability<=2)
        assert model['hits'][0]['capped_loss']==min(2,stability)
        assert model['hits'][0]['before']['broken']==broken


@pytest.mark.parametrize('sid,nominal',[(10520413,2),(10520703,1),(10510102,5),(10510512,5),
    (102108031,1),(102109081,2),(10210712,3)])
def test_reviewed_stability_sources(sid,nominal):
    r=_run([_hit(sid)],{1:state(100,10)})
    assert r['models'][0]['hits'][0]['nominal_stability_argument']==_nominal_stability(sid)==nominal
    assert r['models'][0]['projected_stability'][1]['stability']==10-nominal


@pytest.mark.parametrize('ref,reason',[(_hit(999),'unknown_nominal_stability'),
    (_hit(kind='special'),'unreviewed_special_or_recast_boundary'),(_hit(kind='death'),'unreviewed_special_or_recast_boundary'),
    (_hit(kind='recast_check'),'unreviewed_special_or_recast_boundary'),(_hit(tid=2),'dead_or_unknown_target')])
def test_atomic_blockers(ref,reason):
    r=_run([_hit(),ref])
    assert r['status']=='blocked_incomplete_or_dead_target'
    assert not r['models'] and r['blocking_refs'][0]['reason']==reason


def test_dead_target_and_no_hits():
    assert _run([_hit()],{1:state(0)})['blocking_refs'][0]['reason']=='dead_or_unknown_target'
    r=_run([])
    assert r['models'][0]['projected_stability']=={1:dict(stability=2,broken=False)}
    assert not r['models'][0]['hits']


def test_exact_grouping_preserves_all_candidates():
    alternatives=[_action(i) for i in range(1,7)]
    alternatives[-1]['next_action']=None
    timelines={1:[_hit(cid=1),_hit(action=3)],2:[_hit(cid=2)],3:[_hit(source='nominal_support')],
               4:[_hit(),_hit(cid=8)],5:[_hit(10520101)],6:[]}
    result=compile_stability_preview(CONFIG,{1:state(100,2)},alternatives,timelines)
    assert result['candidate_count']==6 and result['unique_preview_count']==5
    assert result['duplicate_preview_count']==1 and result['candidates_removed']==0
    assert result['groups'][0]['pair_ids']==[1,2]
    assert result['groups'][-1]['status']=='no_remaining_action'
    assert [r['pair_id'] for r in result['candidate_links']]==list(range(1,7))
    assert not result['all_battle_effects_included']


@pytest.mark.parametrize('cfg',[{},dict(CONFIG,assume_no_hp_change=False),dict(CONFIG,assume_no_stability_recovery=1),dict(CONFIG,extra=True)])
def test_explicit_assumptions_required(cfg):
    with pytest.raises(ValueError): compile_stability_preview(cfg,{1:state(100)},[_action()],{1:[]})


def test_matrix_checkpoint_dead_target_and_token():
    b,r=_setup(); original=kplan(b,r)['action_matrix']
    r['followup_plan']['pairs'][0]['stability_preview']=dict(CONFIG)
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    assert r==before and matrix['matrix_token']!=original['matrix_token']
    row=matrix['target_followup']['pairs'][0]; p=row['stability_preview']
    assert p['candidate_count']==2 and p['unique_preview_count']==2
    assert p['groups'][0]['status']=='conditional_next_action_only'
    assert p['groups'][1]['blocking_refs'][0]['reason']=='dead_or_unknown_target'
    assert p['initial_targets']==row['observed_targets']
    assert matrix['target_vitals']==original['target_vitals']
    assert matrix['evaluation']==original['evaluation']
    r['input_matrix_token']=original['matrix_token']
    with pytest.raises(ValueError,match='토큰'): kplan(b,r)


def test_chain_preview_not_mixed_with_observed_stability():
    b,r=_setup(); cfg=r['followup_plan']['pairs'][0]
    cfg.update(death_chain=_cfg(),stability_preview=dict(CONFIG))
    row=kplan(b,r)['action_matrix']['target_followup']['pairs'][0]
    assert row['death_chain']['complete'] and row['death_chain']['projected_hp'][2]==0
    p=row['stability_preview']; assert not p['death_chain_combined']
    assert p['initial_targets'][2]['hp']==100
    assert p['groups'][0]['status']=='conditional_next_action_only'
    assert row['alternatives'][0]['after_conditional_chain']['status']=='blocked_dead_target'


def test_shared_action_prefixes_and_later_state():
    alternatives=[_action(i) for i in range(1,4)]
    future={i:[_action(i)['next_action'],_action(i,action=3,sid=10520101 if i==3 else 10520401)['next_action']] for i in range(1,4)}
    timelines={i:[_hit(),_hit(10520101 if i==3 else 10520401,action=3)] for i in range(1,4)}
    r=compile_stability_preview(dict(CONFIG,max_actions=2),{1:state(100,3)},alternatives,timelines,
                                checkpoint=(1,1),future_actions=future)
    assert r['unique_preview_count']==2 and r['unique_action_prefix_count']==3
    assert r['requested_action_steps']==r['visited_action_steps']==6 and r['reused_action_steps']==3
    assert r['groups'][0]['step_node_ids']==[1,2] and r['groups'][1]['step_node_ids']==[1,3]
    assert r['groups'][0]['pair_ids']==[1,2]
    for node in r['action_prefix_nodes'][1:]:
        assert node['models'][0]['hits'][0]['before']==dict(stability=1,broken=False)
        assert node['models'][1]['projected_stability'][1]==dict(stability=0,broken=True)


def test_unknown_later_action_stops_only_its_path():
    alternatives=[_action(1),_action(2)]
    future={i:[_action(i,action=a)['next_action'] for a in (2,3,4)] for i in (1,2)}
    timelines={1:[_hit(),_hit(999,action=3),_hit(action=4)],2:[_hit(),_hit(action=3),_hit(action=4)]}
    r=compile_stability_preview(dict(CONFIG,max_actions=3),{1:state(100,5)},alternatives,timelines,
                                checkpoint=(1,1),future_actions=future)
    assert [g['completed_actions'] for g in r['groups']]==[1,3]
    assert [g['path_status'] for g in r['groups']]==['blocked','conditional_complete']
    assert r['requested_action_steps']==6 and r['visited_action_steps']==5
    assert r['unique_action_prefix_count']==4 and r['reused_action_steps']==1


def test_intervening_turn_start_special_blocks_projection():
    a=_action(turn=2,action=1)
    special=dict(_hit(kind='special',action=0),turn=2)
    direct=dict(_hit(action=1),turn=2)
    r=compile_stability_preview(CONFIG,{1:state(100)},[a],{1:[special,direct]},checkpoint=(1,2))
    assert r['groups'][0]['blocking_refs'][0]['kind']=='intervening_special'
    assert not r['groups'][0]['models']


def test_maximum_horizon_and_prefix_sharing():
    alternatives=[_action(i) for i in range(1,257)]
    future={i:[_action(i,action=a)['next_action'] for a in range(2,14)] for i in range(1,257)}
    timelines={i:[_hit(action=a,cid=i) for a in range(2,14)] for i in range(1,257)}
    r=compile_stability_preview(dict(CONFIG,max_actions=12),{1:state(100,100)},alternatives,timelines,
                                checkpoint=(1,1),future_actions=future)
    assert r['candidate_count']==256 and r['unique_action_prefix_count']==12
    assert r['visited_action_steps']==3072 and r['reused_action_steps']==3060
    assert r['action_prefix_nodes'][-1]['models'][0]['projected_stability'][1]['stability']==76
    assert r['groups'][0]['completed_actions']==12
    assert r['candidates_removed']==0


@pytest.mark.parametrize('limit',[0,13,True,1.5])
def test_bad_horizon(limit):
    with pytest.raises(ValueError): compile_stability_preview(dict(CONFIG,max_actions=limit),{1:state(100)},[_action()],{1:[]})


def test_matrix_multi_action_projection_from_start():
    b,r=_setup()
    r['target_vitals']['pairs'][0]['receipts']=[]
    r['target_vitals']['targets'][0].update(max_stability=3,initial=state(100,3))
    r['followup_plan']['pairs'][0].update(after_action=0,stability_preview=dict(CONFIG,max_actions=2))
    matrix=kplan(b,r)['action_matrix']; p=matrix['target_followup']['pairs'][0]['stability_preview']
    assert p['candidate_count']==2 and p['unique_action_prefix_count']==3
    assert p['reused_action_steps']==1 and p['visited_action_steps']==4
    assert all(g['completed_actions']==2 for g in p['groups'])
    assert p['action_prefix_nodes'][0]['models'][0]['projected_stability'][1]==dict(stability=0,broken=True)
    assert p['action_prefix_nodes'][2]['models'][0]['hits'][0]['before']==dict(stability=0,broken=True)
    assert matrix['target_vitals']['pairs'][0]['final_targets'][1]==state(100,3)
    assert matrix['evaluation']['status']=='blocked_target_vitals_research'


def test_randomized_prefix_sharing_equals_independent_paths():
    from random import Random
    rng=Random(364)
    alternatives=[_action(i) for i in range(1,101)]
    future={i:[_action(i,action=a)['next_action'] for a in range(2,6)] for i in range(1,101)}
    timelines={i:[_hit(rng.choice((10520401,10520101,102108011,999)),tid=rng.choice((1,2)),action=a,cid=i)
                  for a in range(2,6)] for i in range(1,101)}
    states={1:state(100,4),2:state(100,5)}; config=dict(CONFIG,max_actions=4)
    shared=compile_stability_preview(config,states,alternatives,timelines,checkpoint=(1,1),future_actions=future)
    def steps(report,group):
        return [{k:v for k,v in report['action_prefix_nodes'][nid-1].items() if k not in ('node_id','parent_node_id')}
                for nid in group['step_node_ids']]
    for alt,link in zip(alternatives,shared['candidate_links'],strict=True):
        single=compile_stability_preview(config,states,[alt],timelines,checkpoint=(1,1),future_actions=future)
        assert steps(shared,shared['groups'][link['group_id']-1])==steps(single,single['groups'][0])
    assert shared['reused_action_steps']>0
