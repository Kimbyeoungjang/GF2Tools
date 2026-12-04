"""Bounded continuation stability hypotheses, separate from observed vitals.

Only reviewed direct/support stability arguments are used. No HP prediction,
recovery, unreviewed special effect, or actual break timing is inferred.
"""
from copy import deepcopy

from .acid_schedule_vitals import _nominal_stability
from .receipts import _int, _shape


def _signature(next_action, timeline, previous=None):
    if next_action is None:
        return (None, ())
    boundary = (next_action['turn'], next_action['action_index'])
    # Case IDs are pair-local. Preserve ordered hit semantics, including
    # direct/support distinction and unsupported special/recast markers.
    refs = []
    for r in timeline:
        at = (r['turn'],r['action_index'])
        if at==boundary or (previous is not None and previous<at<boundary):
            kind = r['kind'] if at==boundary else 'intervening_'+r['kind']
            refs.append((kind,r.get('target_id'),r.get('skill_id'),r.get('hit_source'),
                         r.get('special_kind'),r.get('occurrence')))
    refs = tuple(refs)
    return ((next_action['doll_id'],next_action['skill_id'],boundary),refs)


def _project(states, refs, timing):
    projected = {i:dict(stability=s['stability'],broken=s['broken']) for i,s in states.items()}
    pending, hits = set(), []
    for kind,tid,sid,source,_,_ in refs:
        # Caller prevalidates every hit so the action is atomic.
        assert kind=='direct'
        before = dict(projected[tid])
        nominal = _nominal_stability(sid)
        after = dict(before,stability=max(0,before['stability']-nominal))
        crossed = before['stability']>0 and after['stability']==0
        if crossed and not before['broken']:
            if timing=='immediate_zero':
                after['broken'] = True
            else:
                pending.add(tid)
        projected[tid] = after
        hits.append(dict(hit_index=len(hits)+1,target_id=tid,skill_id=sid,hit_source=source,
                         before=before,after=dict(after),nominal_stability_argument=nominal,
                         capped_loss=before['stability']-after['stability'],crossed_zero=crossed,
                         entered_break=not before['broken'] and after['broken']))
    for tid in pending:
        projected[tid]['broken'] = True
    return dict(break_timing=timing,hits=hits,action_end_break_target_ids=sorted(pending),
                projected_stability=projected)


def _preview(states, signature):
    action, refs = signature
    if action is None:
        return dict(status='no_remaining_action',models=[],blocking_refs=[])
    blockers = []
    for index,(kind,tid,sid,source,special,occurrence) in enumerate(refs,1):
        if kind!='direct':
            reason = 'unreviewed_special_or_recast_boundary'
        elif tid not in states or not states[tid]['hp']:
            reason = 'dead_or_unknown_target'
        elif _nominal_stability(sid) is None:
            reason = 'unknown_nominal_stability'
        else:
            continue
        blockers.append(dict(ref_index=index,kind=kind,target_id=tid,skill_id=sid,
                             hit_source=source,special_kind=special,occurrence=occurrence,reason=reason))
    if blockers:
        return dict(status='blocked_incomplete_or_dead_target',models=[],blocking_refs=blockers)
    models = [_project(states,refs,timing) for timing in ('immediate_zero','action_end_zero')]
    disagreements = [a['hit_index'] for a,b in zip(models[0]['hits'],models[1]['hits'],strict=True)
                     if a['before']['broken']!=b['before']['broken']]
    return dict(status='conditional_next_action_only',models=models,blocking_refs=[],
                divergent_pre_hit_break_indices=disagreements)


def _path(actions, timeline, checkpoint, limit):
    path = []
    previous = checkpoint
    for action in actions[:limit]:
        path.append(_signature(action,timeline,previous))
        previous = (action['turn'],action['action_index'])
    return tuple(path)


def _next_states(states, result):
    # Both timing hypotheses differ only within an action; their final
    # state is identical. Carry that shared boundary to the next action.
    a,b = result['models']
    if a['projected_stability']!=b['projected_stability']:
        raise ValueError('안정 붕괴 가설 경계 상태 불일치')
    return {i:dict(s,**a['projected_stability'][i]) for i,s in states.items()}


def compile_stability_preview(config, states, alternatives, timelines, *, checkpoint=None, future_actions=None):
    """Share exact action prefixes; retain every continuation candidate."""
    optional = ('max_actions',) if isinstance(config,dict) and 'max_actions' in config else ()
    _shape(config, ('assume_no_hp_change','assume_no_stability_recovery')+optional)
    if config['assume_no_hp_change'] is not True or config['assume_no_stability_recovery'] is not True:
        raise ValueError('안정 전이 가설에는 명시적 체력 불변 및 안정 회복 없음 조건 필요')
    limit = _int(config.get('max_actions',1),1,12,'안정 전이 후속 행동 수')
    if future_actions is None and limit!=1:
        raise ValueError('복수 후속 행동 경로 필요')
    groups, indexed, links = [], {}, []
    nodes, node_index, end_states = [], {}, {0:deepcopy(states)}
    requested = visited = 0
    for alt in alternatives:
        pid = alt['pair_id']
        actions = future_actions[pid] if future_actions is not None else ([alt['next_action']] if alt['next_action'] else [])
        path = _path(actions,timelines[pid],checkpoint,limit)
        requested += len(path)
        if path not in indexed:
            gid = len(groups)+1
            indexed[path] = gid
            parent = 0
            node_ids = []
            complete_actions = 0
            for signature in path:
                key = (parent,signature)
                if key not in node_index:
                    nid = len(nodes)+1
                    node_index[key] = nid
                    result = _preview(end_states[parent],signature)
                    actor,skill,boundary = signature[0]
                    nodes.append(dict(node_id=nid,parent_node_id=parent or None,doll_id=actor,
                                      skill_id=skill,turn=boundary[0],action_index=boundary[1],**result))
                    if result['models']:
                        end_states[nid] = _next_states(end_states[parent],result)
                nid = node_index[key]
                node_ids.append(nid)
                if nid not in end_states:
                    break
                complete_actions += 1
                parent = nid
            first = _preview(states,(None,())) if not node_ids else {
                k:v for k,v in nodes[node_ids[0]-1].items() if k in
                ('status','models','blocking_refs','divergent_pre_hit_break_indices')}
            groups.append(dict(group_id=gid,pair_ids=[],next_action=deepcopy(alt['next_action']),
                               requested_actions=len(path),completed_actions=complete_actions,step_node_ids=node_ids,
                               path_status='no_remaining_action' if not path else (
                                   'conditional_complete' if complete_actions==len(path) else 'blocked'),
                               **first))
        gid = indexed[path]
        group = groups[gid-1]
        group['pair_ids'].append(pid)
        visited += len(group['step_node_ids'])
        links.append(dict(pair_id=pid,group_id=gid))
    return dict(scope='observed_checkpoint_conditional_stability_only',max_actions=limit,
                assume_no_hp_change=True,assume_no_stability_recovery=True,initial_targets=deepcopy(states),
                candidate_count=len(alternatives),unique_preview_count=len(groups),
                duplicate_preview_count=len(alternatives)-len(groups),candidate_links=links,groups=groups,
                action_prefix_nodes=nodes,requested_action_steps=requested,visited_action_steps=visited,
                unique_action_prefix_count=len(nodes),reused_action_steps=visited-len(nodes),
                candidates_removed=0,recovery_simulated=False,death_chain_combined=False,
                actual_break_timing_confirmed=False,stability_formula_confirmed=False,
                all_battle_effects_included=False,damage_scoring=False,recommendation_changed=False)
