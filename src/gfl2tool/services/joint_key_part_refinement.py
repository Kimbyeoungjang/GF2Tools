"""Bounded, read-only joint refinement of an already audited priority plan.

Only the validated full-panel critical objective is comparable across both
resources. Try an atomic two-member exchange or one ordinary-key replacement, rerunning the same
part allocator for the entire formation. Rank candidates using the last
verified part recommendation, then spend a shared budget across members.
Never trade away another evaluated member's final score, change a skipped member, or fabricate a baseline.
"""
from decimal import Decimal

from .account_reference import index
from .key_allocation import CRIT_INDEX, instance_score_properties, key_owner_compatible
from .panel_part_baseline import rebase_common_keys
from .part_allocation import expected_crit_index

MAX_TRIALS = 12
MAX_PER_MEMBER_PER_ROUND = 3
MAX_EXCHANGE_TRIALS = 4


def _score(context):
    t = context['calculated_panel']
    return expected_crit_index(t['attack'], t['crit_rate'], t['crit_damage'])


def _scores(result):
    if result.get('reason'):
        return None
    rows = result.get('rows', [])
    if any(not r.get('calculated_basis') or not isinstance(r.get('after'), Decimal)
           or not r['after'].is_finite() for r in rows):
        return None
    scores = {r['doll_id']: r['after'] for r in rows}
    return scores if len(scores) == len(rows) else None


def _part_projection(context, part_row):
    """Return a ranking-only fixed-loadout scorer if its baseline replays exactly.

    Deltas are from occupied parts to the recommended parts, not from zero.
    They are independent of the key swap; the actual trial reallocates parts.
    """
    fields = ('fixed', 'percent', 'crit', 'crit_damage')
    names = [f'{side}_{field}' for field in fields for side in ('before', 'after')]
    if not isinstance(part_row, dict) or any(
            not isinstance(part_row.get(k), Decimal) or not part_row[k].is_finite()
            for k in names):
        return None
    if not part_row.get('calculated_basis') or not part_row.get('crit_estimate'):
        return None
    delta = [part_row['after_'+f] - part_row['before_'+f] for f in fields]

    def project(candidate):
        t = candidate['calculated_panel']
        fixed, ratio, rate, damage = (t[k]+v for k,v in zip(
            ('fixed', 'bonus_percent', 'crit_rate', 'crit_damage'), delta))
        if min(fixed, ratio, rate) < 0 or damage < 100:
            return None
        return expected_crit_index(fixed * (1 + ratio / 100) + t['emblem'], rate, damage)

    if _score(context) != part_row.get('before') or project(context) != part_row.get('after'):
        return None
    return project


def _rank_alternatives(alternatives, quota):
    # Candidate score under the last recommended parts is an inexpensive
    # lower-bound witness for this doll if those parts remain feasible. It
    # is NOT a safe upper bound for a fresh team allocation. Keep diverse
    # key-only/stat-axis alternatives too, and never prune by proxy score.
    rankings = [lambda a: (-a[3], -a[0], a[2]),
                lambda a: (-a[0], a[2]),
                lambda a: (-a[1][2], -a[0], a[2]),
                lambda a: (-a[1][0], -a[0], a[2]),
                lambda a: (-a[1][1], -a[0], a[2])]
    selected = []
    used = set()
    ordered = [iter(sorted(alternatives, key=rank)) for rank in rankings]
    target = min(quota, len(alternatives))
    while len(selected) < target:
        for ranking in ordered:
            a = next((a for a in ranking if a[2] not in used), None)
            if a is not None:
                selected.append(a)
                used.add(a[2])
            if len(selected) >= target:
                break
    return selected



def _exchange_candidates(payload, keys, cached, key_result, part_result, contexts,
                         original_contexts, eligible, scores, should_cancel):
    """Rank physical one-for-one exchanges; projections are ordering only."""
    from itertools import combinations
    rows = key_result['rows']
    part_rows = {r['doll_id']: r for r in part_result['rows']}
    projections = {rows[idx]['doll_id']: _part_projection(
        contexts[rows[idx]['doll_id']], part_rows.get(rows[idx]['doll_id']))
        for idx in eligible if rows[idx]['doll_id'] in contexts}
    candidates = []
    eligible_ids = {rows[idx]['doll_id'] for idx in eligible}
    original_owners = {uid: row['doll_id'] for row in rows for uid in row['old_uids']}
    def compatible(uid, did):
        row = keys.get(uid, {})
        props = cached.get(uid)
        model = row.get('key_id')
        return ((uid not in original_owners or original_owners[uid] in eligible_ids)
                and props is not None and props['2'] == 0 and str(row.get('key_type')) == '2'
                and type(model) is int and not (911000 <= model <= 911999 and model != 910000 + did))
    for left, right in combinations(eligible, 2):
        a, b = rows[left], rows[right]
        da, db = a['doll_id'], b['doll_id']
        if da == db or da not in projections or db not in projections:
            continue
        for sa, ua in enumerate(a['new_uids']):
            for sb, ub in enumerate(b['new_uids']):
                if should_cancel and should_cancel():
                    raise RuntimeError('계산 취소')
                if ua == ub or not compatible(ua, db) or not compatible(ub, da) or cached[ua] == cached[ub]:
                    continue
                na, nb = list(a['new_uids']), list(b['new_uids'])
                na[sa], nb[sb] = ub, ua
                updated = {}
                gains = []
                for row, new in ((a, na), (b, nb)):
                    did = row['doll_id']
                    ctx = rebase_common_keys(original_contexts[did], row['old_uids'], new, keys, payload)
                    if ctx is None or not {'crit_rate', 'crit_damage'} <= ctx['calculated_panel'].keys():
                        break
                    updated[did] = ctx
                    project = projections[did]
                    projected = project(ctx) if project else None
                    # Fallback ranks by key-only delta, not mixed absolute scores.
                    gains.append(projected - scores[did] if projected is not None else _score(ctx) - _score(contexts[did]))
                if len(updated) != 2:
                    continue
                rank = (sum(g < 0 for g in gains), -sum(gains), -min(gains), left, right, ua, ub)
                candidates.append((rank, ((left, na), (right, nb)), updated))
    return sorted(candidates, key=lambda c: c[0])


def _refine_exchanges(payload, keys, cached, key_result, part_result, contexts,
                      original_contexts, eligible, scores, evaluate_parts, audit,
                      info, should_cancel, on_progress):
    """Try at most four atomic swaps; always keep the Pareto-safe incumbent."""
    evaluated, accepted = set(), set()
    if payload.get('capture_complete_key_owners') is not True:
        return key_result, part_result, contexts, scores, evaluated, accepted
    # Reserve at least half of the shared budget for ordinary replacements.
    limit = min(MAX_EXCHANGE_TRIALS, MAX_TRIALS // 2)
    if not limit:
        return key_result, part_result, contexts, scores, evaluated, accepted
    candidates = _exchange_candidates(payload, keys, cached, key_result, part_result,
                                      contexts, original_contexts, eligible, scores, should_cancel)
    best = None
    best_scores = scores
    for _, swaps, updated in candidates[:limit]:
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        trial_rows = list(key_result['rows'])
        for idx, new in swaps:
            row = trial_rows[idx]
            did = row['doll_id']
            value = _score(updated[did])
            trial_rows[idx] = dict(row, new_uids=new, after=value, gain=value-row['before'],
                                   changes=len(set(new)-set(row['old_uids'])), search_mode='joint_pair_exchange')
        trial_keys = dict(key_result, rows=trial_rows, changed=sum(r['changes'] for r in trial_rows), joint_exchange=True)
        trial_contexts = {**contexts, **updated}
        info['trials'] += 1
        info['exchange_trials'] += 1
        evaluated.update(updated)
        trial_parts = evaluate_parts(trial_contexts)
        trial_scores = _scores(trial_parts)
        if (trial_scores is not None and trial_scores.keys() == scores.keys()
                and all(trial_scores[d] >= scores[d] for d in scores)
                and any(trial_scores[d] > scores[d] for d in scores)):
            audit(trial_keys, trial_parts)
            if tuple(trial_scores[d] for d in scores) > tuple(best_scores[d] for d in scores):
                best = (trial_keys, trial_parts, trial_contexts, set(updated))
                best_scores = trial_scores
        if on_progress:
            on_progress({'detail': '키·파츠 공동 교환 재평가', 'work_done': info['trials'],
                         'work_total': MAX_TRIALS, 'work_unit': '후보'})
    if best is not None:
        key_result, part_result, contexts, accepted = best
        scores = best_scores
        info['exchange_accepted'] = 1
    return key_result, part_result, contexts, scores, evaluated, accepted

def refine_joint_keys_parts(payload, imported, original_contexts, contexts,
                            key_result, part_result, evaluate_parts, audit,
                            *, should_cancel=None, on_progress=None):
    """Return (keys, parts, contexts, diagnostics); input dictionaries stay intact.

    `evaluate_parts` runs the normal sequential allocator with trial contexts;
    `audit` independently replays both resource namespaces. Selection is a
    bounded local search, not a global or even full single-swap optimum.
    """
    info = {'trials': 0, 'accepted': 0, 'budget': MAX_TRIALS,
            'mode': 'bounded_pair_and_single_swap_replay_ranked',
            'exchange_trials': 0, 'exchange_accepted': 0,
            'rounds': 0, 'members_evaluated': 0, 'projection_ranked_trials': 0}
    scores = _scores(part_result)
    if key_result.get('reason') or not scores:
        return key_result, part_result, contexts, info
    keys = imported.get('common_keys_by_uid') or {}
    static = index(payload, 'common_key_properties')
    original_owned = {str(uid) for d in (imported.get('dolls') or {}).values()
                      if isinstance(d, dict) for uid in (d.get('common_key_uids') or [])}
    allow_absent = payload.get('capture_complete_key_owners') is True
    free = {uid for uid, row in keys.items() if uid not in original_owned
            and key_owner_compatible(row, None, allow_absent_detached=allow_absent)}
    cached = {uid: instance_score_properties(static.get(row.get('key_id')), row, CRIT_INDEX)
              for uid, row in keys.items() if isinstance(row, dict)}
    if on_progress:
        on_progress({'detail': '키·파츠 공동 재평가', 'work_done': 0,
                     'work_total': MAX_TRIALS, 'work_unit': '후보'})
    eligible = [idx for idx, row in enumerate(key_result['rows'])
                if row['doll_id'] in scores and row['doll_id'] in original_contexts
                and row.get('calculated_basis') and row.get('new_uids')]
    attempted = set()
    key_result, part_result, contexts, scores, evaluated_members, accepted_members = _refine_exchanges(
        payload, keys, cached, key_result, part_result, contexts, original_contexts,
        eligible, scores, evaluate_parts, audit, info, should_cancel, on_progress)
    info['accepted'] = len(accepted_members)
    # Reserve a share for later members. Revisit only untested neighborhoods
    # with any remaining budget (including candidates made relevant by a swap).
    while eligible and info['trials'] < MAX_TRIALS:
        round_start = info['trials']
        info['rounds'] += 1
        for pos, idx in enumerate(eligible):
            if info['trials'] >= MAX_TRIALS:
                break
            if should_cancel and should_cancel():
                raise RuntimeError('계산 취소')
            quota = min(MAX_PER_MEMBER_PER_ROUND, max(1, (MAX_TRIALS-info['trials']) // (len(eligible)-pos)))
            row = key_result['rows'][idx]
            did = row['doll_id']
            if did not in scores or did not in original_contexts or not row.get('calculated_basis'):
                continue
            old, current = row['old_uids'], row['new_uids']
            state = tuple((r['doll_id'], tuple(sorted(r['new_uids']))) for r in key_result['rows'])
            part_row = next((r for r in part_result['rows'] if r['doll_id'] == did), None)
            project = _part_projection(contexts[did], part_row) if did in contexts else None
            # Only originally free UIDs or this Doll's own keys. Never take a
            # key from a different original owner, even if the plan released it.
            occupied_elsewhere = {uid for j, r in enumerate(key_result['rows']) if j != idx
                                  for uid in r['new_uids']}
            candidates = (free | set(old)) - set(current) - occupied_elsewhere
            alternatives = []
            seen_vectors = set()
            for uid in sorted(candidates):
                if should_cancel and should_cancel():
                    raise RuntimeError('계산 취소')
                props = cached.get(uid)
                model = keys[uid].get('key_id')
                if (props is None or props['2'] != 0 or type(model) is not int
                        or str(keys[uid].get('key_type')) != '2'
                        or (911000 <= model <= 911999 and model != 910000 + did)):
                    continue
                for slot, removed in enumerate(current):
                    prev = cached.get(removed)
                    if prev is None:
                        continue
                    delta = tuple(props[k] - prev[k] for k in ('29', '9', '10'))
                    if not any(delta) or delta in seen_vectors:
                        continue
                    new = list(current)
                    new[slot] = uid
                    if (state, did, delta) in attempted:
                        continue
                    updated = rebase_common_keys(original_contexts[did], old, new, keys, payload)
                    if updated is None or not {'crit_rate', 'crit_damage'} <= updated['calculated_panel'].keys():
                        continue
                    seen_vectors.add(delta)
                    value = _score(updated)
                    projected = project(updated) if project else None
                    alternatives.append((value, delta, tuple(new),
                                         projected if projected is not None else value, updated,
                                         projected is not None))
            selected = _rank_alternatives(alternatives, quota)
            # All selected alternatives originate from the same starting row;
            # choose the best feasible improvement instead of composing stale swaps.
            best = None
            best_scores = scores
            for value, delta, new, _, updated, projected in selected:
                if info['trials'] >= MAX_TRIALS:
                    break
                if should_cancel and should_cancel():
                    raise RuntimeError('계산 취소')
                info['trials'] += 1
                attempted.add((state, did, delta))
                evaluated_members.add(did)
                info['projection_ranked_trials'] += int(projected)
                changes = len(set(new) - set(old))
                trial_row = dict(row, new_uids=list(new), after=value,
                                 gain=value-row['before'], changes=changes,
                                 search_mode='joint_single_swap')
                trial_rows = list(key_result['rows'])
                trial_rows[idx] = trial_row
                trial_keys = dict(key_result, rows=trial_rows,
                                  changed=sum(r['changes'] for r in trial_rows))
                trial_contexts = dict(contexts)
                trial_contexts[did] = updated
                trial_parts = evaluate_parts(trial_contexts)
                new_scores = _scores(trial_parts)
                if (new_scores is not None and new_scores.keys() == scores.keys()
                        and all(new_scores[d] >= scores[d] for d in scores)
                        and any(new_scores[d] > scores[d] for d in scores)):
                    # The trial has not changed other key rows; audit released-key
                    # dependencies and part ownership before accepting anything.
                    audit(trial_keys, trial_parts)
                    # Deterministic priority-order tie break among Pareto-safe trials.
                    if tuple(new_scores[d] for d in scores) > tuple(best_scores[d] for d in scores):
                        best = (trial_keys, trial_parts, trial_contexts)
                        best_scores = new_scores
                if on_progress:
                    on_progress({'detail': '키·파츠 공동 재평가', 'work_done': info['trials'],
                                 'work_total': MAX_TRIALS, 'work_unit': '후보'})
            if best is not None:
                key_result, part_result, contexts = best
                scores = best_scores
                accepted_members.add(did)
                info['accepted'] = len(accepted_members)
        if info['trials'] == round_start:
            info['rounds'] -= 1
            break
    info['members_evaluated'] = len(evaluated_members)
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    if on_progress:
        on_progress({'detail': '키·파츠 공동 재평가 완료', 'work_done': info['trials'],
                     'work_total': info['trials'], 'work_unit': '후보'})
    return key_result, part_result, contexts, info


MAX_MIXED_TRIALS = 2048
MAX_MIXED_ROUNDS = 2


def refine_mixed_exchanges(key_payload, part_payload, imported, original_contexts, contexts,
                           key_result, part_result, audit, *, should_cancel=None, on_progress=None):
    """Jointly swap one key and one part between the same two scored members.

    Exact fixed-loadout replay, without running the sequential allocator. The
    previous key and part passes cannot cross a temporarily losing state.
    Here only the final combined state must dominate the incumbent. Limits
    are separate from the expensive allocator rerun budget.
    """
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    from .part_exchange import validated_part_rows, compatible_part_swaps, _replay

    info = {'trials': 0, 'accepted': 0, 'budget': MAX_MIXED_TRIALS,
            'round_limit': MAX_MIXED_ROUNDS, 'budget_exhausted': False}
    if (key_payload.get('panel_reference_sha256') != VALIDATED_PANEL_REFERENCE
            or key_payload.get('capture_complete_key_owners') is not True
            or key_result.get('reason')):
        return key_result, part_result, contexts, info
    keys = imported.get('common_keys_by_uid') or {}
    inventory = imported.get('attachments_by_uid') or {}
    static = index(key_payload, 'common_key_properties')
    cached = {uid: instance_score_properties(static.get(row.get('key_id')), row, CRIT_INDEX)
              for uid, row in keys.items() if isinstance(row, dict)}
    for round_idx in range(MAX_MIXED_ROUNDS):
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        parts = validated_part_rows(part_payload, imported, contexts, part_result)
        scores = _scores(part_result)
        if parts is None or not scores:
            break
        part_indices = {r['doll_id']: idx for idx, r in enumerate(parts)}
        eligible = [idx for idx, row in enumerate(key_result['rows'])
                    if row['doll_id'] in part_indices and row['doll_id'] in original_contexts
                    and row['doll_id'] in contexts and row.get('calculated_basis')
                    and row.get('criterion') == CRIT_INDEX and row.get('new_uids')
                    and _score(contexts[row['doll_id']]) == row.get('after')]
        candidates = _exchange_candidates(key_payload, keys, cached, key_result, part_result,
                                          contexts, original_contexts, eligible, scores, should_cancel)
        best = None
        best_scores = tuple(scores.values())
        for candidate_index, (_, swaps, updated) in enumerate(candidates, 1):
            if info['trials'] >= MAX_MIXED_TRIALS:
                info['budget_exhausted'] = True
                break
            if should_cancel and should_cancel():
                raise RuntimeError('계산 취소')
            indices = [part_indices[key_result['rows'][idx]['doll_id']] for idx, _ in swaps]
            left, right = (parts[idx] for idx in indices)
            for a, b, u, v in compatible_part_swaps(inventory, left, right, should_cancel):
                if info['trials'] >= MAX_MIXED_TRIALS:
                    info['budget_exhausted'] = True
                    break
                info['trials'] += 1
                replacements = []
                for row, slot, uid in ((left, a, v), (right, b, u)):
                    slots = list(row['rows'])
                    slots[slot] = dict(slots[slot], new_uid=uid, same_model_effect=True)
                    ctx = updated[row['doll_id']]
                    # New key baseline, still using original occupied parts.
                    rebased_row = dict(row, before=_score(ctx))
                    replay = _replay(rebased_row, inventory, ctx, slots)
                    if replay is None or replay['after'] < row['after']:
                        break
                    replacements.append(dict(replay, joint_pair_exchange=True))
                if len(replacements) != 2:
                    continue
                trial_parts = list(parts)
                for idx, replacement in zip(indices, replacements):
                    trial_parts[idx] = replacement
                values = tuple(r['after'] for r in trial_parts)
                if values <= best_scores:
                    continue
                trial_keys = list(key_result['rows'])
                for idx, new in swaps:
                    row = trial_keys[idx]
                    value = _score(updated[row['doll_id']])
                    trial_keys[idx] = dict(row, new_uids=new, after=value, gain=value-row['before'],
                                           changes=len(set(new)-set(row['old_uids'])), search_mode='joint_mixed_exchange')
                best = (dict(key_result, rows=trial_keys, joint_exchange=True,
                             changed=sum(r['changes'] for r in trial_keys)),
                        dict(part_result, rows=trial_parts, joint_exchange=True,
                             changed=sum(s['old_uid'] != s['new_uid'] for r in trial_parts for s in r['rows'])),
                        {**contexts, **updated})
                best_scores = values
            if on_progress:
                on_progress({'detail': f'키·파츠 동시 교환 {round_idx+1}/{MAX_MIXED_ROUNDS}',
                             'work_done': candidate_index, 'work_total': len(candidates), 'work_unit': '키 교환 후보'})
        if best is None:
            break
        audit(best[0], best[1])
        key_result, part_result, contexts = best
        info['accepted'] += 1
        if info['budget_exhausted']:
            break
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    return key_result, part_result, contexts, info


MAX_KEY_CYCLE_TRIALS = 4096
MAX_KEY_CYCLE_ROUNDS = 2


MAX_MULTI_KEY_TRIALS = 4096
MAX_MULTI_KEY_ROUNDS = 2


def refine_key_cycles(key_payload, part_payload, imported, original_contexts, contexts,
                      key_result, part_result, audit, *, should_cancel=None, on_progress=None):
    """Rotate one occupied ordinary key per member, with fixed recommended parts."""
    return _refine_fixed_key_moves(key_payload, part_payload, imported, original_contexts, contexts,
        key_result, part_result, audit, multi=False, budget=MAX_KEY_CYCLE_TRIALS,
        rounds=MAX_KEY_CYCLE_ROUNDS, should_cancel=should_cancel, on_progress=on_progress)


def refine_multi_key_exchanges(key_payload, part_payload, imported, original_contexts, contexts,
                               key_result, part_result, audit, *, should_cancel=None, on_progress=None):
    """Exchange equal-size bundles of two or three occupied ordinary keys."""
    return _refine_fixed_key_moves(key_payload, part_payload, imported, original_contexts, contexts,
        key_result, part_result, audit, multi=True, budget=MAX_MULTI_KEY_TRIALS,
        rounds=MAX_MULTI_KEY_ROUNDS, should_cancel=should_cancel, on_progress=on_progress)


def _fixed_key_moves(rows, eligible, multi, should_cancel):
    from itertools import combinations, product
    if multi:
        for a, b in combinations(eligible, 2):
            left, right = rows[a]['new_uids'], rows[b]['new_uids']
            for size in range(2, min(3, len(left), len(right))+1):
                for sa, sb in product(combinations(range(len(left)), size), combinations(range(len(right)), size)):
                    if should_cancel and should_cancel():
                        raise RuntimeError('계산 취소')
                    u, v = [left[j] for j in sa], [right[j] for j in sb]
                    if len(set(u+v)) == 2*size:
                        yield ((a, sa, v), (b, sb, u))
    else:
        for trio in combinations(eligible, 3):
            for slots in product(*(range(len(rows[idx]['new_uids'])) for idx in trio)):
                if should_cancel and should_cancel():
                    raise RuntimeError('계산 취소')
                uids = [rows[idx]['new_uids'][slot] for idx, slot in zip(trio, slots)]
                if len(set(uids)) == 3:
                    for shift in (1, 2):
                        incoming = uids[shift:] + uids[:shift]
                        yield tuple((idx, (slot,), (uid,)) for idx, slot, uid in zip(trio, slots, incoming))


def _refine_fixed_key_moves(key_payload, part_payload, imported, original_contexts, contexts,
                            key_result, part_result, audit, *, multi, budget, rounds,
                            should_cancel=None, on_progress=None):
    """Replay exact final key and part scores, then audit accepted ownership atomically."""
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    from .part_exchange import validated_part_rows, _replay

    label = '키 복수 슬롯 교환' if multi else '키 순환 교환'
    search_mode = 'joint_multi_key_exchange' if multi else 'joint_key_cycle'
    info = {'trials': 0, 'accepted': 0, 'budget': budget,
            'round_limit': rounds, 'budget_exhausted': False}
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    if (key_payload.get('panel_reference_sha256') != VALIDATED_PANEL_REFERENCE
            or key_payload.get('capture_complete_key_owners') is not True
            or key_result.get('reason')):
        return key_result, part_result, contexts, info
    keys = imported.get('common_keys_by_uid') or {}
    inventory = imported.get('attachments_by_uid') or {}
    static = index(key_payload, 'common_key_properties')
    cached = {uid: instance_score_properties(static.get(row.get('key_id')), row, CRIT_INDEX)
              for uid, row in keys.items() if isinstance(row, dict)}
    owners = {str(uid): int(did) for did, row in (imported.get('dolls') or {}).items()
              if isinstance(row, dict) for uid in (row.get('common_key_uids') or [])}
    for round_idx in range(rounds):
        parts = validated_part_rows(part_payload, imported, contexts, part_result)
        if parts is None or len(parts) < (2 if multi else 3):
            break
        part_indices = {r['doll_id']: idx for idx, r in enumerate(parts)}
        rows = key_result['rows']
        eligible = []
        for idx, row in enumerate(rows):
            did = row['doll_id']
            if (did not in part_indices or did not in original_contexts or did not in contexts
                    or not row.get('calculated_basis') or row.get('criterion') != CRIT_INDEX
                    or not row.get('new_uids') or _score(contexts[did]) != row.get('after')):
                continue
            replay = rebase_common_keys(original_contexts[did], row['old_uids'], row['new_uids'], keys, key_payload)
            if replay is not None and replay['calculated_panel'] == contexts[did]['calculated_panel']:
                eligible.append(idx)
        eligible_ids = {rows[idx]['doll_id'] for idx in eligible}
        def compatible(uid, did):
            item = keys.get(uid, {})
            model = item.get('key_id')
            props = cached.get(uid)
            return (owners.get(uid, did) in eligible_ids and props is not None and props['2'] == 0
                    and str(item.get('key_type')) == '2' and type(model) is int
                    and not (911000 <= model <= 911999 and model != 910000 + did))
        best = None
        best_scores = tuple(r['after'] for r in parts)
        for moves in _fixed_key_moves(rows, eligible, multi, should_cancel):
            if should_cancel and should_cancel():
                raise RuntimeError('계산 취소')
            if not all(compatible(uid, rows[idx]['doll_id']) for idx, _, incoming in moves for uid in incoming):
                continue
            if info['trials'] >= budget:
                info['budget_exhausted'] = True
                break
            info['trials'] += 1
            if on_progress and (info['trials'] == 1 or info['trials'] % 64 == 0):
                on_progress({'detail': f'{label} {round_idx+1}/{rounds}',
                             'work_done': info['trials'], 'work_total': budget, 'work_unit': '후보'})
            trial_keys, trial_parts, updated = list(rows), list(parts), {}
            for idx, slots, incoming in moves:
                row = rows[idx]
                did = row['doll_id']
                new = list(row['new_uids'])
                for slot, uid in zip(slots, incoming):
                    new[slot] = uid
                if len(set(new)) != len(new):
                    break
                ctx = rebase_common_keys(original_contexts[did], row['old_uids'], new, keys, key_payload)
                if ctx is None or not {'crit_rate', 'crit_damage'} <= ctx['calculated_panel'].keys():
                    break
                value = _score(ctx)
                pi = part_indices[did]
                part = parts[pi]
                replay = _replay(dict(part, before=value), inventory, ctx, part['rows'])
                if replay is None or replay['after'] < part['after']:
                    break
                trial_parts[pi] = replay
                trial_keys[idx] = dict(row, new_uids=new, after=value, gain=value-row['before'],
                                       changes=len(set(new)-set(row['old_uids'])), search_mode=search_mode)
                updated[did] = ctx
            else:
                values = tuple(r['after'] for r in trial_parts)
                if values > best_scores:
                    best_scores = values
                    best = (dict(key_result, rows=trial_keys, joint_exchange=True,
                                 changed=sum(r['changes'] for r in trial_keys)),
                            dict(part_result, rows=trial_parts), {**contexts, **updated})
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        if best is None:
            break
        audit(best[0], best[1])
        key_result, part_result, contexts = best
        info['accepted'] += 1
        if info['budget_exhausted']:
            break
    if on_progress and info['trials']:
        on_progress({'detail': f'{label} 완료', 'work_done': info['trials'],
                     'work_total': info['trials'], 'work_unit': '후보'})
    return key_result, part_result, contexts, info
