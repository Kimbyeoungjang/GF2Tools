"""Bounded joint assignment of verified occupied equipment, not combat simulation.

Every candidate is a complete final loadout. Local scores are exact replays
against the capture; global assignments enforce physical UID uniqueness.
The incumbent is always feasible and no member's score may decrease.
"""
from itertools import combinations, islice, product
from math import comb, prod

from .account_reference import index
from .equipment_planner import _int
from .joint_key_part_refinement import _score
from .key_allocation import (CRIT_INDEX, instance_score_properties, key_owner_compatible,
                             _panel_critical_base, _crit_score_subset)
from .panel_calculation import VALIDATED_PANEL_REFERENCE
from .panel_part_baseline import rebase_common_keys
from .part_exchange import _identity, _replay, part_vector, validated_part_rows

MAX_LOCAL_TRIALS = 4096
MAX_TOTAL_LOCAL_TRIALS = 16384
MAX_ASSIGNMENT_TRIALS = 65536

# All modes remain bounded; only exhaustive completion certifies optimality.
SEARCH_DEPTHS = {'fast': '빠르게', 'balanced': '표준', 'deep': '정밀'}


def search_budgets(depth):
    if depth not in SEARCH_DEPTHS:
        raise ValueError('탐색 깊이 오류')
    budgets = (MAX_LOCAL_TRIALS, MAX_TOTAL_LOCAL_TRIALS, MAX_ASSIGNMENT_TRIALS)
    if depth == 'fast':
        return tuple(max(1, n//4) if n > 0 else n for n in budgets)
    if depth == 'deep':
        return tuple(n*4 for n in budgets)
    return budgets


def _check(cancel):
    if cancel and cancel():
        raise RuntimeError('계산 취소')


def _bounded_options(iterator, limit, incumbent):
    """Incumbent first, deduplicated; one extra item detects a real cutoff."""
    options = [incumbent]
    for item in iterator:
        if item == incumbent:
            continue
        if len(options) >= limit:
            return options, False
        options.append(item)
    return options, True


def _diagonal_pairs(a, b):
    """Interleave both dimensions instead of spending the budget on one key set."""
    for d in range(a + b - 1):
        for i in range(max(0, d-b+1), min(a-1, d)+1):
            yield i, d-i


def _assign(choices, incumbent, budget, cancel, progress):
    """Lexicographic branch and bound; exact iff all relevant nodes visited.

    Choices are (score, key UID tuple, part UID tuple, ...). Key and part
    namespaces remain distinct. The suffix maxima are admissible even when
    those local maxima cannot be used together.
    """
    best = tuple(incumbent)
    best_scores = tuple(c[0] for c in best)
    maxima = tuple(rows[0][0] for rows in choices)
    visited = 0
    complete = True

    def walk(depth, used_keys, used_parts, prefix, scores):
        nonlocal best, best_scores, visited, complete
        _check(cancel)
        if scores + maxima[depth:] <= best_scores:
            return
        if depth == len(choices):
            best, best_scores = tuple(prefix), scores
            return
        for candidate in choices[depth]:
            _check(cancel)
            value, keys, parts = candidate[:3]
            if scores + (value,) + maxima[depth+1:] <= best_scores:
                # Sorted local scores: every remaining candidate is bounded.
                break
            if visited >= budget:
                complete = False
                return
            visited += 1
            if progress and (visited == 1 or visited % 256 == 0):
                progress({'detail': '공동 장비 배분', 'work_done': visited,
                          'work_total': budget, 'work_unit': '후보'})
            if used_keys.intersection(keys) or used_parts.intersection(parts):
                continue
            walk(depth+1, used_keys.union(keys), used_parts.union(parts),
                 prefix+[candidate], scores+(value,))
            if not complete:
                return

    walk(0, set(), set(), [], ())
    return best, visited, complete


def _key_scope(payload, imported, original, contexts, keys_result, parts):
    """Only scored, reproducible ordinary-key rows participate in transfers."""
    if (payload.get('panel_reference_sha256') != VALIDATED_PANEL_REFERENCE
            or payload.get('capture_complete_key_owners') is not True
            or keys_result.get('reason')):
        return {}, {}, {}
    inventory = imported.get('common_keys_by_uid') or {}
    static = index(payload, 'common_key_properties')
    owners = {str(uid): int(did) for did, row in (imported.get('dolls') or {}).items()
              if isinstance(row, dict) for uid in (row.get('common_key_uids') or [])}
    eligible = {}
    part_ids = {r['doll_id'] for r in parts}
    for r in keys_result.get('rows', []):
        did = r['doll_id']
        if (did not in part_ids or did not in original or did not in contexts
                or r.get('criterion') != CRIT_INDEX or not r.get('calculated_basis')
                or not r.get('new_uids') or _score(contexts[did]) != r.get('after')):
            continue
        replay = rebase_common_keys(original[did], r['old_uids'], r['new_uids'], inventory, payload)
        if replay is not None and replay['calculated_panel'] == contexts[did]['calculated_panel']:
            eligible[did] = r
    reserved = {uid for r in keys_result.get('rows', []) if r['doll_id'] not in eligible
                for uid in r['new_uids']}
    available = {}
    for uid, row in inventory.items():
        owner = owners.get(uid)
        if uid in reserved or (owner is not None and owner not in eligible):
            continue
        if not key_owner_compatible(row, owner, allow_absent_detached=True):
            continue
        model = row.get('key_id')
        props = instance_score_properties(static.get(model), row, CRIT_INDEX)
        if (type(model) is int and str(row.get('key_type')) == '2'
                and props is not None and props['2'] == 0):
            available[uid] = model
    # A single scored member can still use its own or detached gear.
    # Keep keys fixed if an incumbent cannot be independently validated.
    if not eligible or any(uid not in available for r in eligible.values() for uid in r['new_uids']):
        return {}, {}, {}
    return eligible, available, inventory


def _part_pools(imported, parts):
    inventory = imported.get('attachments_by_uid') or {}
    old = {s['old_uid'] for r in parts for s in r['rows']}
    pools, vectors = {}, {}
    for uid, row in inventory.items():
        if uid not in old and _int(row.get('weapon_uid')) != 0:
            continue
        ident = _identity(inventory, uid)
        # Fixed original slots can have a known vector but an unknown
        # exchange identity; retain their vector without making them candidates.
        if ident is not None or uid in old:
            v = part_vector(row)
            if v is not None:
                vectors[uid] = v
                if ident is not None:
                    pools.setdefault(ident, []).append(uid)
    return inventory, pools, vectors


def _key_subsets(pool, incumbent):
    """Enumerate distinct key sets in increasing number of changed slots."""
    others = [uid for uid in pool if uid not in incumbent]
    for size in range(1, min(len(incumbent), len(others))+1):
        for keep in combinations(incumbent, len(incumbent)-size):
            for added in combinations(others, size):
                yield tuple(sorted(keep+added))


def _part_subsets(pools, incumbent):
    """Visit all slot positions rather than exhausting the last slot first."""
    alternatives = [[uid for uid in pool if uid != old] for pool,old in zip(pools,incumbent)]
    positions = [i for i,pool in enumerate(alternatives) if pool]
    for size in range(1, len(positions)+1):
        for slots in combinations(positions, size):
            for incoming in product(*(alternatives[i] for i in slots)):
                result = list(incumbent)
                for i,uid in zip(slots,incoming):
                    result[i] = uid
                yield tuple(result)


def _option_pairs(key_pool, part_pools, old_keys, old_parts, limit):
    key_options, _ = _bounded_options(_key_subsets(key_pool, old_keys), limit, old_keys)
    part_options, _ = _bounded_options(_part_subsets(part_pools, old_parts), limit, old_parts)
    pairs = ((key_options[k], part_options[p]) for k,p in _diagonal_pairs(len(key_options),len(part_options)))
    return pairs


def _member_choices(row, current_key, available_keys, key_inventory, key_payload,
                    original, context, inventory, part_pools, vectors, recommended_keys,
                    recommended_parts, limit, cancel, progress=None):
    did = row['doll_id']
    old_part_ids = tuple(s['new_uid'] for s in row['rows'])
    old_key_ids = tuple(sorted(current_key['new_uids'])) if current_key else ()
    incumbent = (row['after'], old_key_ids, old_part_ids, current_key, row, context)
    key_pool = sorted((uid for uid, model in available_keys.items()
                       if not (911000 <= model <= 911999 and model != 910000 + did)),
                      key=lambda uid: (uid not in old_key_ids, uid not in recommended_keys, uid)) if current_key else []
    slot_pools = []
    for slot in row['rows']:
        uid = slot['new_uid']
        ident = _identity(inventory, slot['old_uid'])
        pool = part_pools.get(ident, []) if ident is not None else []
        # Unknown state/identity remains fixed; never fill empty slots.
        if uid not in pool:
            pool = [uid]
        slot_pools.append(sorted(pool, key=lambda u: (u != uid, u not in recommended_parts, u)))
    total = comb(len(key_pool), len(old_key_ids))*prod(map(len,slot_pools))
    # When exhaustive enumeration is impossible, prioritize exact one-slot
    # scores over arbitrary UID ordering. Do not discard any legal option.
    if total > limit:
        def part_rank(slot_index, uid):
            _check(cancel)
            slots = [dict(s, new_uid=uid) if j == slot_index else s for j,s in enumerate(row['rows'])]
            replay = _replay(row, inventory, context, slots, vectors=vectors)
            return (uid != old_part_ids[slot_index], uid not in recommended_parts,
                    -replay['after'] if replay is not None else 0, uid)
        for j,pool in enumerate(slot_pools):
            pool.sort(key=lambda uid: part_rank(j,uid))
        def key_rank(uid):
            _check(cancel)
            if uid in old_key_ids:
                return (False, False, 0, uid)
            values = []
            for removed in old_key_ids:
                new = tuple(sorted((set(old_key_ids)-{removed})|{uid}))
                ctx = rebase_common_keys(original, current_key['old_uids'], new, key_inventory, key_payload)
                if ctx is not None and {'crit_rate','crit_damage'} <= ctx['calculated_panel'].keys():
                    replay = _replay(dict(row, before=_score(ctx)), inventory, ctx, row['rows'], vectors=vectors)
                    if replay is not None:
                        values.append(replay['after'])
            return (True, uid not in recommended_keys, -max(values, default=0), uid)
        key_pool.sort(key=key_rank)
    fixed_keys = [uid for uid in key_pool if uid in recommended_keys]
    fixed_parts = [[uid for uid in pool if uid in recommended_parts] for pool in slot_pools]
    # Reserve half the local budget for arbitrary reallocation of already
    # recommended items when the spare-inventory Cartesian product is large.
    # The second phase uses all remaining budget on the larger pool.
    fixed_limit = limit//2 if total > limit and (key_pool != fixed_keys or slot_pools != fixed_parts) else 0
    choices = [incumbent]
    rebased = {old_key_ids: (current_key, context)}
    seen = set()
    tried = 0

    def evaluate(new_keys, new_parts):
        nonlocal tried
        _check(cancel)
        pair = (new_keys,new_parts)
        if pair in seen:
            return
        seen.add(pair)
        tried += 1
        if progress and (tried == 1 or tried % 128 == 0):
            progress(tried)
        if pair == (old_key_ids,old_part_ids) or len(set(new_parts)) != len(new_parts):
            return
        if new_keys not in rebased:
            ctx = rebase_common_keys(original, current_key['old_uids'], list(new_keys), key_inventory, key_payload)
            if ctx is None or not {'crit_rate', 'crit_damage'} <= ctx['calculated_panel'].keys():
                rebased[new_keys] = None
            else:
                value = _score(ctx)
                rebased[new_keys] = (dict(current_key, new_uids=list(new_keys), after=value,
                                   gain=value-current_key['before'], changes=len(set(new_keys)-set(current_key['old_uids'])),
                                   search_mode='joint_general_assignment'), ctx)
        if rebased[new_keys] is None:
            return
        key_row, ctx = rebased[new_keys]
        slots = [dict(s, new_uid=uid, same_model_effect=True) if s['new_uid'] != uid else s
                 for s, uid in zip(row['rows'], new_parts)]
        replay = _replay(dict(row, before=_score(ctx)), inventory, ctx, slots, vectors=vectors)
        if replay is not None and replay['after'] >= incumbent[0]:
            choices.append((replay['after'], new_keys, new_parts, key_row, replay, ctx))

    if fixed_limit:
        pairs = _option_pairs(fixed_keys,fixed_parts,old_key_ids,old_part_ids,fixed_limit)
        for new_keys,new_parts in islice(pairs,fixed_limit):
            evaluate(new_keys,new_parts)
    pairs = _option_pairs(key_pool,slot_pools,old_key_ids,old_part_ids,limit)
    # At most limit already-seen candidates plus limit distinct trials are
    # traversed; the generation and scoring budgets remain deterministic.
    for new_keys,new_parts in islice(pairs,2*limit):
        if tried >= limit:
            break
        evaluate(new_keys,new_parts)
    choices.sort(key=lambda c: -c[0])  # stable ties retain incumbent first
    return choices, incumbent, tried, tried == total


def refine_general_loadouts(key_payload, part_payload, imported, original_contexts, contexts,
                            key_result, part_result, audit, *, should_cancel=None, on_progress=None,
                            search_depth='balanced'):
    """Search arbitrary cycles, slot bundles, and mixed transfers in one model.

    Scope: verified existing occupied slots, same part model/set, ordinary
    keys of scored members and legally available spare inventory. No weapon,
    empty-slot, set, remolding, or combat-effect changes. An exact certificate
    is local to this scope and the entering member-score floors.
    """
    local_budget, total_budget, assignment_budget = search_budgets(search_depth)
    info = {'local_trials': 0, 'assignment_trials': 0, 'accepted': 0,
            'search_depth': search_depth, 'complete': False, 'local_complete': False, 'assignment_complete': False,
            'scope': 'verified_occupied_slots', 'key_members': 0, 'part_members': 0,
            'local_budget': total_budget, 'assignment_budget': assignment_budget,
            'member_budget': local_budget}
    _check(should_cancel)
    if min(local_budget, total_budget, assignment_budget) <= 0:
        return key_result, part_result, contexts, info
    parts = validated_part_rows(part_payload, imported, contexts, part_result, min_members=1)
    if parts is None:
        return key_result, part_result, contexts, info
    # Validate the incumbent itself before deriving ownership pools.
    audit(key_result, part_result)
    eligible, available_keys, key_inventory = _key_scope(key_payload, imported, original_contexts, contexts, key_result, parts)
    inventory, part_pools, vectors = _part_pools(imported, parts)
    recommended_keys = {uid for r in eligible.values() for uid in r['new_uids']}
    recommended_parts = {s['new_uid'] for r in parts for s in r['rows']}
    info.update(key_members=len(eligible), part_members=len(parts))
    choices, incumbent = [], []
    limit = min(local_budget, total_budget // len(parts))
    if limit <= 0:
        return key_result, part_result, contexts, info
    local_complete = True
    for row in parts:
        _check(should_cancel)
        did = row['doll_id']
        local, base, count, complete = _member_choices(row, eligible.get(did), available_keys, key_inventory,
            key_payload, original_contexts.get(did), contexts[did], inventory, part_pools, vectors,
            recommended_keys, recommended_parts, limit, should_cancel,
            (lambda n: on_progress({'detail': f'공동 장비 조합 생성 {len(choices)+1}/{len(parts)}',
                                    'work_done': n, 'work_total': limit, 'work_unit': '후보'})) if on_progress else None)
        choices.append(local)
        incumbent.append(base)
        info['local_trials'] += count
        local_complete &= complete
        if on_progress:
            on_progress({'detail': '공동 장비 조합 생성', 'work_done': len(choices),
                         'work_total': len(parts), 'work_unit': '인형'})
    best, nodes, assignment_complete = _assign(choices, incumbent, assignment_budget, should_cancel, on_progress)
    info.update(local_complete=local_complete, assignment_complete=assignment_complete,
                complete=local_complete and assignment_complete, assignment_trials=nodes)
    if tuple(c[0] for c in best) > tuple(c[0] for c in incumbent):
        key_changed = any(c[1] != b[1] for c,b in zip(best, incumbent))
        part_changed = any(c[2] != b[2] for c,b in zip(best, incumbent))
        new_keys = {c[4]['doll_id']: c[3] for c in best if c[3] is not None}
        key_rows = [new_keys.get(r['doll_id'], r) for r in key_result.get('rows', [])]
        part_rows = [c[4] for c in best]
        trial_keys = dict(key_result, rows=key_rows, changed=sum(r['changes'] for r in key_rows)) if key_changed else key_result
        if key_changed and len(eligible) >= 2:
            trial_keys['joint_exchange'] = True
        trial_parts = dict(part_result, rows=part_rows,
                           changed=sum(s['old_uid'] != s['new_uid'] for r in part_rows for s in r['rows']))
        if part_changed and len(parts) >= 2:
            trial_parts['joint_exchange'] = True
        _check(should_cancel)
        audit(trial_keys, trial_parts)
        key_result, part_result = trial_keys, trial_parts
        contexts = {**contexts, **{c[4]['doll_id']: c[5] for c in best}}
        info['accepted'] = 1
    _check(should_cancel)
    if on_progress:
        on_progress({'detail': '공동 장비 탐색 완료', 'work_done': info['assignment_trials'],
                     'work_total': info['assignment_trials'], 'work_unit': '후보'})
    return key_result, part_result, contexts, info


def refine_general_keys(payload, imported, original_contexts, result, audit, *,
                        should_cancel=None, on_progress=None, search_depth='balanced'):
    """Joint ordinary-key assignment, with all other gear fixed.

    Only independently replayable scored members lend keys; skipped members
    and external owners are protected. Bounds are relative to the entering
    sequential scores, not arbitrary combat or equipment configurations.
    """
    local_budget, total_budget, assignment_budget = search_budgets(search_depth)
    info = {'scope': 'verified_occupied_keys', 'search_depth': search_depth,
            'complete': False, 'local_complete': False, 'assignment_complete': False,
            'local_trials': 0, 'assignment_trials': 0, 'accepted': 0, 'key_members': 0,
            'member_budget': local_budget, 'local_budget': total_budget,
            'assignment_budget': assignment_budget}
    _check(should_cancel)
    if min(local_budget, total_budget, assignment_budget) <= 0:
        return result, info
    audit(result)
    inventory = imported.get('common_keys_by_uid') or {}
    contexts = {}
    for row in result.get('rows', []):
        _check(should_cancel)
        did = row['doll_id']
        ctx = original_contexts.get(did)
        if (ctx is None or not {'attack','crit_rate','crit_damage'} <= ctx.get('calculated_panel', {}).keys()
                or not row.get('calculated_basis') or row.get('criterion') != CRIT_INDEX
                or _score(ctx) != row.get('before')):
            continue
        updated = rebase_common_keys(ctx, row['old_uids'], row['new_uids'], inventory, payload)
        if updated is not None and _score(updated) == row.get('after'):
            contexts[did] = updated
    eligible, available, inventory = _key_scope(payload, imported, original_contexts, contexts,
                                                result, [{'doll_id': did} for did in contexts])
    info['key_members'] = len(eligible)
    if not eligible:
        return result, info
    limit = min(local_budget, total_budget//len(eligible))
    if limit <= 0:
        return result, info
    static = index(payload, 'common_key_properties')
    cached = {uid: instance_score_properties(static[model], inventory[uid], CRIT_INDEX)
              for uid, model in available.items()}
    # Original keys not present in the legal pool must never be scored as zero.
    if any(uid not in cached for row in eligible.values() for uid in row['old_uids']):
        return result, info
    recommended = {uid for row in eligible.values() for uid in row['new_uids']}
    choices, incumbent = [], []
    local_complete = True
    for did, row in eligible.items():
        _check(should_cancel)
        old = tuple(sorted(row['new_uids']))
        base = _panel_critical_base(original_contexts[did], row['old_uids'], cached)
        if base is None or _crit_score_subset(old, cached, base) != row['after']:
            return result, info
        pool = [uid for uid, model in available.items()
                if not (911000 <= model <= 911999 and model != 910000+did)]
        total = comb(len(pool), len(old))
        def rank(uid):
            _check(should_cancel)
            if uid in old:
                return (False, False, 0, uid)
            best = max(_crit_score_subset(tuple(u for u in old if u != removed)+(uid,), cached, base)
                       for removed in old)
            return (True, uid not in recommended, -best, uid)
        pool.sort(key=rank if total > limit else None)
        fixed = [uid for uid in pool if uid in recommended]
        base_choice = (row['after'], old, (), row)
        local = [base_choice]
        seen = {old}
        def evaluate(new):
            _check(should_cancel)
            if new in seen:
                return
            seen.add(new)
            value = _crit_score_subset(new, cached, base)
            if value >= row['after']:
                local.append((value, new, (), dict(row, new_uids=list(new), after=value,
                    gain=value-row['before'], changes=len(set(new)-set(row['old_uids'])),
                    search_mode='joint_general_keys')))
            if on_progress and len(seen)%256 == 0:
                on_progress({'detail': '공용키 공동 조합', 'work_done': len(seen),
                             'work_total': limit, 'work_unit': '후보'})
        # Explore reallocation of recommended keys separately from spare keys.
        fixed_limit = limit//2 if total > limit and fixed != pool else 0
        if fixed_limit:
            for new in islice(_key_subsets(fixed, old), max(0, fixed_limit-1)):
                evaluate(new)
        for new in islice(_key_subsets(pool, old), 2*limit):
            if len(seen) >= limit:
                break
            evaluate(new)
        local.sort(key=lambda c: -c[0])
        choices.append(local)
        incumbent.append(base_choice)
        info['local_trials'] += len(seen)
        local_complete &= len(seen) == total
        if on_progress:
            on_progress({'detail': '공용키 공동 조합', 'work_done': len(choices),
                         'work_total': len(eligible), 'work_unit': '인형'})
    best, visited, assignment_complete = _assign(choices, incumbent, assignment_budget, should_cancel, on_progress)
    info.update(local_complete=local_complete, assignment_complete=assignment_complete,
                complete=(local_complete and assignment_complete and len(eligible)==len(result['rows'])),
                assignment_trials=visited)
    if tuple(c[0] for c in best) > tuple(c[0] for c in incumbent):
        selected = {c[3]['doll_id']: c[3] for c in best}
        rows = [selected.get(r['doll_id'],r) for r in result['rows']]
        trial = dict(result, rows=rows, changed=sum(r['changes'] for r in rows))
        if len(eligible) >= 2:
            trial['joint_exchange'] = True
        audit(trial)
        result = trial
        info['accepted'] = 1
    _check(should_cancel)
    return result, info
