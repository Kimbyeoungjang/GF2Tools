"""Bounded alternative confirmed-receipt plans, without inferred combat events."""
from copy import deepcopy
from decimal import localcontext

from .sentinel_lainie import persona_research_event
from .receipts import _events, _int, _shape
from .team_sequence import replay_team_sequence
from .team_keys import derived_key_hit_receipts
from .team_readiness import review_from_replayed_state
from .team_survival import survival_observation_snapshot

MAX_NODES = 32
MAX_DEPTH = 6


def compare_team_branches(*, revision, members, model, tololo_initial, events, branches):
    """Replay each branch from the shared prefix; never mutate sibling state.

    Only the cast receipt is generated, using the live readiness query. All
    continuation events are explicit scenario assumptions with absolute IDs.
    Ranking is a partial model comparison, grouped by depth and final turn.
    """
    return _compare_team_branches(revision=revision, members=members, model=model,
                                  tololo_initial=tololo_initial, events=events, branches=branches, max_nodes=MAX_NODES)


def bind_cast_spend_all(events, unit, readiness):
    """Resolve only explicit null spend placeholders on this cast's direct hits.

    The already validated readiness receipt is the sole source of the amount.
    Explicit integers remain untouched and are checked by the replay engine.
    """
    result = deepcopy(events)
    receipt = readiness['receipt_preview']
    for event in result:
        if event.get('event') != 'confirmed_hit':
            continue
        hit = event.get('hit')
        selection = hit.get('selection') if isinstance(hit, dict) else None
        if not isinstance(selection, dict) or 'spent_points' not in selection or selection['spent_points'] is not None:
            continue
        if (not readiness['spend_all'] or 'replacement' in receipt or
                hit.get('attacker_id') != unit or selection.get('skill_id') != receipt['skill_id'] or
                set(selection) != {'rank', 'skill_id', 'spent_points'}):
            raise ValueError('현재 기본 시전의 전량 소비 타격만 지수 자동 연결 가능')
        selection['spent_points'] = receipt['spent_points']
    return result


def _compare_team_branches(*, revision, members, model, tololo_initial, events, branches, max_nodes, bind_spend=False):
    prefix = deepcopy(events)
    list(_events(prefix))
    if any(persona_research_event(row) for row in prefix):
        raise ValueError('미모델 레이니 직접 타격의 순위 탐색 미지원 (분신 및 앨바 반격 관측 포함)')
    tree = deepcopy(branches)
    seen = set()

    def validate(nodes, depth, prior, size):
        if not isinstance(nodes, list):
            raise ValueError('분기 목록 필요')
        if nodes and depth > MAX_DEPTH:
            raise ValueError('분기 최대 깊이 6')
        for node in nodes:
            _shape(node, ('id', 'unit_id', 'candidate', 'events', 'children'))
            name = node['id']
            if not isinstance(name, str) or not 1 <= len(name) <= 64 or name in seen:
                raise ValueError('고유 분기 ID 필요')
            seen.add(name)
            if len(seen) > max_nodes:
                raise ValueError(f'분기 최대 {max_nodes}개')
            _int(node['unit_id'], 1, 1000000, '분기 인형')
            _shape(node['candidate'], ('skill_id', 'spent_points', 'cooldown_on_use', 'other_requirements_confirmed') + (('replacement',) if 'replacement' in node['candidate'] else ()))
            _int(node['candidate']['skill_id'], 1, 1000000000, '분기 스킬')
            tail = list(_events(node['events']))
            if any(persona_research_event(row) for row in tail):
                raise ValueError('미모델 레이니 직접 타격의 순위 탐색 미지원 (분신 및 앨바 반격 관측 포함)')
            if size + 2 + len(tail) > 64 or prior + 2 > 1000000:
                raise ValueError('분기별 전체 이벤트 64개 및 발생 번호 상한 필요')
            if tail and tail[0]['occurrence'] <= prior + 2:
                raise ValueError('후속 이벤트는 자동 조회/시전 번호 이후 필요')
            for event in tail:
                receipt = event.get('receipt')
                if event.get('event') == 'team_action_review' or (event.get('event') == 'team_resource_event' and
                        isinstance(receipt, dict) and receipt.get('event') == 'confirmed_skill_cast'):
                    raise ValueError('분기 시전은 후보 경로로만 입력 필요')
            validate(node['children'], depth+1, tail[-1]['occurrence'] if tail else prior+2, size+2+len(tail))

    if not tree:
        raise ValueError('하나 이상의 분기 필요')
    validate(tree, 1, prefix[-1]['occurrence'] if prefix else 0, len(prefix))
    base = dict(revision=revision, members=deepcopy(members), model=model, tololo_initial=deepcopy(tololo_initial))

    replay_calls, readiness_queries = 0, 0
    def replay(stream):
        nonlocal replay_calls
        replay_calls += 1
        return replay_team_sequence(**deepcopy(base), events=deepcopy(stream))

    def snapshot(result):
        pending = bool(result['open_action_ids'] or result['makiatto_pending_first_hits'] or
                       any(s['extra_action_pending'] for s in result['tololo_states'].values()) or
                       any((s['targets'] or s['recast_available']) and not s['closed'] for s in result['klukai_recast_states'].values()))
        turn = max((row['turn'] for row in result['trace'] if row['event']=='confirmed_turn_start'), default=0)
        return dict(**survival_observation_snapshot(result), turn=turn, expected_total=result['expected_total'], hit_count=len(result['hits']),
                    pending_followup=pending, nominal_vector_fixed_total=result['vector_nominal_fixed_total'],
                    observed_attack_damage_summary=result['observed_attack_damage_summary'],
                    status_callback_forecasts=result['status_callback_forecasts'],
                    predicted_status_damage_summary=result['predicted_status_damage_summary'],
                    daiyan_states={u:dict(ordinary=s['ordinary'],permanent=s['permanent']) for u,s in result['daiyan_states'].items()},
                    recast_skips=[dict(occurrence=r['occurrence'],unit_id=r['unit_id']) for r in result['trace'] if r.get('skipped')=='recast_unavailable'],
                    support_states={u: dict(used=s['used'], limit=s['limit'], nominal_point_gain=s['nominal_point_gain'])
                                    for u,s in result['qiongjiu_states'].items()},
                    tololo_states={u: dict(points=s['points'], stacks=s['stacks'], extra_action_pending=s['extra_action_pending'])
                                   for u,s in result['tololo_states'].items()},
                    support_skips=[dict(occurrence=r['occurrence'], unit_id=r['unit_id'], trigger_hit=r['trigger_hit'], reason=r['skipped'])
                                   for r in result['trace'] if r.get('skipped') == 'support_limit'],
                    survival_states=result['ally_survival_states'], stability_states=result['stability_states'],
                    enemy_survival_states=result['enemy_survival_states'], enemy_state_freshness=result['enemy_state_freshness'],
                    active_buffs=result['team_active_buffs'],
                    extra_slot_effect_receipts=result['extra_slot_effect_receipts'],
                    key_predicate_receipts=derived_key_hit_receipts(result['hits']),
                    derived_resource_links={i:r for i,r in result['team_resource_hit_links'].items() if 'derived_evidence' in r},
                    derived_resource_gain_links=result['team_resource_gain_links'],
                    dispatch_links=result['team_resource_dispatch_links'],
                    opcode13_links=result['team_resource_opcode13_links'],
                    chain_gauge_changes=result['team_observed_chain_gauge_changes'],
                    chain_transition_observations=result['chain_transition_observations'],
                    chain_action_observations=result['chain_action_observations'],
                    chain_extra_action_grants=result['chain_extra_action_grants'],
                    chain_extra_action_uses=result['chain_extra_action_uses'],
                    chain_dispatch_observations=[r['chain_effect_reference'] for r in result['trace'] if r.get('chain_effect_reference',{}).get('opcode')==24],
                    observed_summon_states=result['observed_summon_states'],
                    summon_basis_component_receipts=result['summon_basis_component_receipts'],
                    enemy_hit_receipts=result['enemy_hit_receipts'],
                    resource_states={u: dict(remaining_points=s['remaining_points'], cooldowns=s['cooldowns'])
                                     for u,s in result['team_resource_states'].items()})

    baseline_state = replay(prefix)
    baseline = snapshot(baseline_state)
    rows, groups = [], {}

    def walk(nodes, stream, path, parent_state):
        nonlocal readiness_queries
        for node in nodes:
            lineage = path + [node['id']]
            unit, candidate = node['unit_id'], node['candidate']
            n = stream[-1]['occurrence']+1 if stream else 1
            review = dict(event='team_action_review', occurrence=n, unit_id=unit, candidate_inputs=[candidate])
            row = dict(id=node['id'], path=lineage, unit_id=unit, skill_id=candidate['skill_id'],
                       review_occurrence=n, cast_occurrence=None, leaf=not node['children'])
            rows.append(row)
            try:
                readiness_queries += 1
                queried = review_from_replayed_state(review,members,parent_state)
                status = next(r for r in queried['candidates'] if r['skill_id']==candidate['skill_id'])
                row['readiness'] = status
                if status['status'] != 'receipt_ready':
                    row['status'] = status['status']
                    continue
                cast = dict(event='team_resource_event', occurrence=n+1, unit_id=unit, receipt=status['receipt_preview'])
                tail = bind_cast_spend_all(node['events'], unit, status) if bind_spend else node['events']
                new_stream = stream+[review,cast]+tail
                result = replay(new_stream)
                actual = next(r for r in result['team_action_reviews'][-1]['candidates'] if r['skill_id']==candidate['skill_id'])
                if actual != status:
                    raise RuntimeError('시전 후보 스냅샷과 재생 결과 불일치')
            except ValueError as exc:
                row.update(status='invalid_branch', error=str(exc))
                continue
            state = snapshot(result)
            with localcontext() as ctx:
                ctx.prec = 256
                delta = {side: state['expected_total'][side]-baseline['expected_total'][side] for side in ('before','after')}
                fixed_delta = state['nominal_vector_fixed_total']-baseline['nominal_vector_fixed_total']
            row.update(status='replayed', cast_occurrence=n+1, snapshot=state, modeled_delta=delta,
                       nominal_vector_fixed_delta=fixed_delta)
            if node['children']:
                walk(node['children'], new_stream, lineage,result)
            elif not state['pending_followup']:
                groups.setdefault((len(lineage),state['turn']), []).append(row)

    walk(tree, prefix, [],baseline_state)
    rankings = []
    for (depth,turn), candidates in sorted(groups.items()):
        ordered = sorted(candidates, key=lambda r: r['modeled_delta']['after'], reverse=True)
        rankings.append(dict(action_count=depth, final_turn=turn,
                             ordered_ids=[r['id'] for r in ordered],
                             best_ids=[r['id'] for r in ordered if r['modeled_delta']['after']==ordered[0]['modeled_delta']['after']]))
    return dict(baseline=baseline, branches=rows, comparison_groups=rankings,
                declared_nodes=len(seen), visited_nodes=len(rows),
                replay_calls=replay_calls, readiness_queries=readiness_queries,
                scope='Explicit partial scenario branches only. Cast receipt readiness is not game legality. Continuations, targets, action opportunities and effects are caller assumptions; no inferred events. Rankings compare modeled damage only, grouped by generated cast count and final turn, not proof of equal exposure or optimal play. Invalid or unready branches prune descendants; unfinished followups are not ranked.')
