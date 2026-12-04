"""Observed checkpoints and bounded, explicitly conditional death-chain previews.

No damage prediction is promoted to an observation or used for recommendation.
"""
from collections import defaultdict
from copy import deepcopy

from .acid_matrix_death_chain import _chain
from .acid_matrix_stability import compile_stability_preview
from .acid_matrix_dynamic import compile_dynamic_preview
from .receipts import _int, _shape


def _boundary(row):
    return row['turn'], row['action_index']


def _checkpoint(vitals, boundary):
    # External changes are anchored before the next timeline entry. Do not
    # silently treat an external change at a later boundary as an earlier one.
    timeline = vitals['timeline']
    expected = [r for r in timeline if _boundary(r) <= boundary]
    if len(expected) != len(timeline)-len(vitals['missing']):
        raise ValueError('후속 탐색은 지정 경계까지 정확한 관측 접두사 필요')
    for row in vitals['receipts']:
        if row['kind']=='external' and _boundary(timeline[row['before_index']-1])>boundary:
            raise ValueError('후속 탐색 경계 이후 외부 상태 변화 포함 금지')
    return expected



def _history(pair, model, boundary, timeline):
    replay = pair['state_replay']
    # Case IDs are pair-local. Compare the actual semantic hit references only.
    hits = [{k:v for k,v in row.items() if k!='case_id'} for row in timeline if _boundary(row)<=boundary]
    return dict(rounds=[actions[:boundary[1]] if t==boundary[0] else actions
                        for t,actions in enumerate(pair['rounds'],1) if t<=boundary[0]],
                actions=[a for a in replay['actions'] if _boundary(a)<=boundary],
                turn_boundaries=[a for a in replay['round_boundaries'] if a['turn']<=boundary[0]],
                facts=[f for f in model.get('nominal',{}).get('facts',[]) if _boundary(f)<=boundary],
                hits=hits)


def _next(pair, timeline, boundary, hp):
    action = next((a for a in pair['state_replay']['actions'] if _boundary(a)>boundary),None)
    if action is None:
        return dict(status='no_remaining_action',next_action=None,dead_target_ids=[])
    key = _boundary(action)
    refs = [r for r in timeline if _boundary(r)==key and r['kind']=='direct']
    targets = sorted({r['target_id'] for r in refs})
    dead = [i for i in targets if not hp[i]]
    return dict(status='blocked_dead_target' if dead else 'targets_alive_under_checkpoint',
                next_action=dict(turn=key[0],action_index=key[1],doll_id=action['doll_id'],
                                 skill_id=action.get('resolved_skill_id',action['skill_id']),target_ids=targets),
                dead_target_ids=dead)


def compile_matrix_followup(plan, pairs, contexts, vitals, *, extended, use_buffs, compare_intermediate=False):
    """Filter declared next actions from a verified observed prefix, never reuse receipts."""
    _shape(plan, ('pairs',))
    cfgs = plan['pairs']
    if type(cfgs) is not list or not 1<=len(cfgs)<=len(contexts):
        raise ValueError('후속 탐색 조합 목록 필요')
    if sum(isinstance(c,dict) and 'dynamic_preview' in c for c in cfgs)>8:
        raise ValueError('동적 가설 경계 8개 상한 초과')
    observed = {r['pair_id']:r for r in vitals['pairs']}
    indexed = {p['pair_id']:p for p in pairs}
    by_variant = defaultdict(list)
    for pid in contexts:
        by_variant[contexts[pid][0]].append(pid)
    seen, result = set(), []
    for cfg in cfgs:
        _shape(cfg, ('pair_id','turn','after_action','death_chain') + tuple(k for k in ('stability_preview','dynamic_preview') if isinstance(cfg,dict) and k in cfg))
        pid = _int(cfg['pair_id'],1,256,'후속 탐색 조합')
        if pid in seen or pid not in observed:
            raise ValueError('후속 탐색 조합 중복 또는 미등록')
        seen.add(pid)
        pair = indexed[pid]
        vid,_,roster,model = contexts[pid]
        turn = _int(cfg['turn'],1,len(pair['rounds']),'후속 탐색 턴')
        boundary = (turn,_int(cfg['after_action'],0,len(pair['rounds'][turn-1]),'후속 탐색 행동 경계'))
        obs = observed[pid]
        _checkpoint(obs,boundary)
        hp = {i:s['hp'] for i,s in obs['final_targets'].items()}
        chain = None
        if cfg['death_chain'] is not None:
            if 1052 not in roster:
                raise ValueError('독성 침투 사망 연쇄 클루카이 필요')
            chain = _chain(cfg['death_chain'],obs,boundary,roster[1052]['rank'])
        history = _history(pair,model,boundary,obs['timeline'])
        alternatives = []
        # Extended/special/buff plans contain pair-specific effects outside the
        # base replay. Never pretend their prefixes are interchangeable.
        pool = [pid] if extended or use_buffs else by_variant[vid]
        for other in pool:
            candidate = indexed[other]
            timeline = observed[other]['timeline']
            if _history(candidate,contexts[other][3],boundary,timeline)!=history:
                continue
            next_ = _next(candidate,timeline,boundary,hp)
            if chain is not None and chain['complete']:
                next_['after_conditional_chain'] = _next(candidate,timeline,boundary,chain['projected_hp'])
            alternatives.append(dict(pair_id=other,**next_))
        result.append(dict(pair_id=pid,variant_id=vid,turn=turn,after_action=boundary[1],
                           observed_targets=deepcopy(obs['final_targets']),alternatives=alternatives,
                           death_chain=chain,alternative_scope='same_pair_only' if extended or use_buffs else 'same_loadout_matching_declared_prefix',
                           actual_action_legality_confirmed=False,observations_reused=False))
        if 'stability_preview' in cfg or 'dynamic_preview' in cfg:
            timelines = {a['pair_id']:observed[a['pair_id']]['timeline'] for a in alternatives}
            future = {a['pair_id']:[dict(turn=x['turn'],action_index=x['action_index'],doll_id=x['doll_id'],
                skill_id=x.get('resolved_skill_id',x['skill_id']))
                for x in indexed[a['pair_id']]['state_replay']['actions'] if _boundary(x)>boundary]
                for a in alternatives}
            if 'stability_preview' in cfg:
                result[-1]['stability_preview'] = compile_stability_preview(
                    cfg['stability_preview'],obs['final_targets'],alternatives,timelines,
                    checkpoint=boundary,future_actions=future)
            if 'dynamic_preview' in cfg:
                dynamic_alternatives = alternatives
                if isinstance(cfg['dynamic_preview'],dict) and 'skill_policy' in cfg['dynamic_preview']:
                    dynamic_alternatives = [a for a in alternatives if a['pair_id']==pid]
                    for a in dynamic_alternatives:
                        for action,original in zip(future[a['pair_id']], (x for x in indexed[a['pair_id']]['state_replay']['actions'] if _boundary(x)>boundary)):
                            action['kind'] = original['kind']
                result[-1]['dynamic_preview'] = compile_dynamic_preview(
                    cfg['dynamic_preview'],obs['final_targets'],dynamic_alternatives,timelines,
                    checkpoint=boundary,future_actions=future,compare_intermediate=compare_intermediate,
                    chain_rank=roster[1052]['rank'] if 1052 in roster else None,skill_roster=roster)
    return dict(scope='observed_checkpoint_followup_research',pairs=result,
                full_action_search=False,damage_scoring=False,recommendation_changed=False)
