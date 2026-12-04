"""Exact fixed-loadout pair exchange after the sequential recommendation."""
from decimal import Decimal
from itertools import combinations

from .equipment_planner import _int, objective_value
from .part_allocation import CRIT_EXPECTATION, expected_crit_index
from .panel_calculation import VALIDATED_PANEL_REFERENCE

MAX_ROUNDS = 4
MAX_CYCLE_TRIALS = 4096
MAX_CYCLE_ROUNDS = 2
FIELDS = (1, 29, 9, 10)


def part_vector(row):
    if not isinstance(row, dict):
        return None
    values = tuple(objective_value(row, code) for code in FIELDS)
    if any(v is None or not v.is_finite() or v < 0 for v in values):
        return None
    return values


def _replay(row, inventory, context, slots, *, vectors=None):
    """Recompute all objective metadata against original occupied parts."""
    t = context.get('calculated_panel', {})
    required = ('fixed', 'bonus_percent', 'emblem', 'attack', 'crit_rate', 'crit_damage')
    if any(not isinstance(t.get(k), Decimal) or not t[k].is_finite() for k in required):
        return None
    # Call-local cache from the same immutable inventory; never reused across captures.
    vector = (lambda uid: part_vector(inventory.get(uid))) if vectors is None else vectors.get
    old = [vector(s['old_uid']) for s in slots]
    new = [vector(s['new_uid']) for s in slots]
    if not old or None in old or None in new:
        return None
    a, b = (tuple(map(sum, zip(*v))) for v in (old, new))
    fixed, ratio, rate, damage = (t[k] - v for k, v in zip(('fixed', 'bonus_percent', 'crit_rate', 'crit_damage'), a))
    if min(fixed, ratio, rate, t['emblem']) < 0 or damage < 100:
        return None
    def score(v):
        return expected_crit_index((fixed+v[0])*(1+(ratio+v[1])/100)+t['emblem'], rate+v[2], damage+v[3])
    before, after = score(a), score(b)
    if before != row['before'] or t['attack'] != t['fixed']*(1+t['bonus_percent']/100)+t['emblem']:
        return None
    return dict(row, rows=slots, before=before, after=after, gain=after-before,
                before_fixed=a[0], before_percent=a[1], before_crit=rate+a[2], before_crit_damage=damage+a[3],
                after_fixed=b[0], after_percent=b[1], after_crit=rate+b[2], after_crit_damage=damage+b[3],
                tradeoff=any(x<y for x,y in zip(b,a)))


def validated_part_rows(payload, imported, contexts, result, *, min_members=2):
    """Return the exact incumbent rows, or None for unsupported observations."""
    if (payload.get('panel_reference_sha256') != VALIDATED_PANEL_REFERENCE
            or payload.get('capture_complete_part_owners') is not True
            or result.get('objective') != CRIT_EXPECTATION or result.get('reason')
            or result.get('assume_calibration')):
        return None
    inventory = imported.get('attachments_by_uid', {})
    rows = list(result.get('rows', []))
    if len(rows) < min_members or len({r['doll_id'] for r in rows}) != len(rows):
        return None
    for r in rows:
        if not r.get('calculated_basis') or not r.get('crit_estimate'):
            return None
        replay = _replay(r, inventory, contexts.get(r['doll_id'], {}), r['rows'])
        if replay is None or any(replay[k] != r.get(k) for k in ('after','before_fixed','before_percent','before_crit','before_crit_damage','after_fixed','after_percent','after_crit','after_crit_damage')):
            return None
    return rows


def _identity(inventory, uid):
    item = inventory.get(uid, {})
    if _int(item.get('state_raw')) not in (0, 1):
        return None
    model, effect = (_int(item.get(k)) for k in ('part_id', 'effect_id'))
    return (model, effect) if model is not None and effect is not None else None


def compatible_part_swaps(inventory, left, right, should_cancel=None):
    """Yield identical-model/set occupied-slot swaps with different known vectors."""
    for a, sa in enumerate(left['rows']):
        for b, sb in enumerate(right['rows']):
            if should_cancel and should_cancel():
                raise RuntimeError('계산 취소')
            u, v = sa['new_uid'], sb['new_uid']
            ident = _identity(inventory, u)
            if u == v or ident is None or ident != _identity(inventory, v):
                continue
            if _identity(inventory, sa['old_uid']) != ident or _identity(inventory, sb['old_uid']) != ident:
                continue
            x, y = part_vector(inventory[u]), part_vector(inventory[v])
            if x is None or y is None or x == y:
                continue
            yield a, b, u, v


def refine_part_exchanges(payload, imported, contexts, result, audit, *, should_cancel=None, on_progress=None):
    """Scan compatible cross-member slot pairs; keep only Pareto improvements.

    All swaps use the current recommendation, not original ownership. Audit
    every accepted plan atomically against the unchanged account graph.
    """
    info = {'pairs_evaluated': 0, 'accepted': 0, 'round_limit': MAX_ROUNDS}
    rows = validated_part_rows(payload, imported, contexts, result)
    if rows is None:
        return result, info
    inventory = imported.get('attachments_by_uid', {})
    for round_index in range(MAX_ROUNDS):
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        best = None
        best_scores = tuple(r['after'] for r in rows)
        pairs = [(i,j) for i,j in combinations(range(len(rows)), 2)]
        for pair_index, (i,j) in enumerate(pairs, 1):
            left, right = rows[i], rows[j]
            for a, b, u, v in compatible_part_swaps(inventory, left, right, should_cancel):
                info['pairs_evaluated'] += 1
                replacements = []
                for row, slot, uid in ((left,a,v),(right,b,u)):
                    slots = list(row['rows'])
                    slots[slot] = dict(slots[slot], new_uid=uid, same_model_effect=True)
                    updated = _replay(row, inventory, contexts[row['doll_id']], slots)
                    if updated is None or updated['after'] < row['after']:
                        break
                    replacements.append(dict(updated, joint_pair_exchange=True))
                if len(replacements) != 2 or all(r['after'] == old['after'] for r,old in zip(replacements,(left,right))):
                    continue
                trial = list(rows)
                trial[i],trial[j] = replacements
                scores = tuple(r['after'] for r in trial)
                if scores > best_scores:
                    best, best_scores = trial, scores
            if on_progress:
                on_progress({'detail': f'파츠 교환 {round_index+1}/{MAX_ROUNDS}', 'work_done': pair_index,
                             'work_total': len(pairs), 'work_unit': '인형 쌍'})
        if best is None:
            break
        candidate = dict(result, rows=best, joint_exchange=True,
                         changed=sum(s['old_uid'] != s['new_uid'] for r in best for s in r['rows']))
        audit(candidate)
        rows, result = best, candidate
        info['accepted'] += 1
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    return result, info


def _cycle_candidates(inventory, rows, should_cancel):
    """Group occupied slots by verified model/set; enumerate both 3-cycles.

    A neutral leg can be necessary, so do not prune by equal vectors or
    individual improvement. Only the complete rotation is a legal trial.
    """
    groups = {}
    for i, row in enumerate(rows):
        for slot, entry in enumerate(row['rows']):
            uid = entry['new_uid']
            ident = _identity(inventory, uid)
            if (ident is not None and _identity(inventory, entry['old_uid']) == ident
                    and part_vector(inventory.get(uid)) is not None):
                groups.setdefault(ident, []).append((i, slot, uid))
    for group in groups.values():
        for trio in combinations(group, 3):
            if should_cancel and should_cancel():
                raise RuntimeError('계산 취소')
            if len({x[0] for x in trio}) != 3 or len({x[2] for x in trio}) != 3:
                continue
            for shift in (1, 2):
                yield tuple((i, slot, trio[(j+shift)%3][2]) for j, (i, slot, _) in enumerate(trio))


def refine_part_cycles(payload, imported, contexts, result, audit, *, should_cancel=None, on_progress=None):
    """Bounded atomic three-member rotations using the exact fixed-loadout score.

    No sequential intermediate ownership, set change, free-inventory addition,
    or score loss is permitted. Rebuild candidates after accepting a rotation.
    """
    info = {'trials': 0, 'accepted': 0, 'budget': MAX_CYCLE_TRIALS,
            'round_limit': MAX_CYCLE_ROUNDS, 'budget_exhausted': False}
    rows = validated_part_rows(payload, imported, contexts, result)
    if rows is None or len(rows) < 3:
        return result, info
    inventory = imported.get('attachments_by_uid', {})
    for round_index in range(MAX_CYCLE_ROUNDS):
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        best = None
        best_scores = tuple(r['after'] for r in rows)
        for rotation in _cycle_candidates(inventory, rows, should_cancel):
            if info['trials'] >= MAX_CYCLE_TRIALS:
                info['budget_exhausted'] = True
                break
            info['trials'] += 1
            if on_progress and (info['trials'] == 1 or info['trials'] % 64 == 0):
                on_progress({'detail': f'파츠 순환 교환 {round_index+1}/{MAX_CYCLE_ROUNDS}',
                             'work_done': info['trials'], 'work_total': MAX_CYCLE_TRIALS, 'work_unit': '후보'})
            trial = list(rows)
            for i, slot, uid in rotation:
                row = rows[i]
                slots = list(row['rows'])
                slots[slot] = dict(slots[slot], new_uid=uid, same_model_effect=True)
                replay = _replay(row, inventory, contexts[row['doll_id']], slots)
                if replay is None or replay['after'] < row['after']:
                    break
                trial[i] = dict(replay, joint_cycle_exchange=True)
            else:
                values = tuple(r['after'] for r in trial)
                if values > best_scores:
                    best, best_scores = trial, values
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        if best is None:
            break
        candidate = dict(result, rows=best, joint_exchange=True,
                         changed=sum(s['old_uid'] != s['new_uid'] for r in best for s in r['rows']))
        audit(candidate)
        rows, result = best, candidate
        info['accepted'] += 1
        if info['budget_exhausted']:
            break
    if on_progress and info['trials']:
        on_progress({'detail': '파츠 순환 교환 완료', 'work_done': info['trials'],
                     'work_total': info['trials'], 'work_unit': '후보'})
    return result, info


MAX_MULTI_TRIALS = 4096
MAX_MULTI_ROUNDS = 2


def refine_multi_part_exchanges(payload, imported, contexts, result, audit, *, should_cancel=None, on_progress=None):
    """Atomically exchange two or more occupied compatible slots per pair.

    A losing intermediate single swap is not a reason to prune a bundle.
    Evaluate the final loadouts with the same exact score and owner audit.
    """
    info = {'trials': 0, 'accepted': 0, 'budget': MAX_MULTI_TRIALS,
            'round_limit': MAX_MULTI_ROUNDS, 'budget_exhausted': False}
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    rows = validated_part_rows(payload, imported, contexts, result)
    if rows is None:
        return result, info
    inventory = imported.get('attachments_by_uid', {})
    for round_index in range(MAX_MULTI_ROUNDS):
        best = None
        best_scores = tuple(r['after'] for r in rows)
        for i, j in combinations(range(len(rows)), 2):
            left, right = rows[i], rows[j]
            swaps = list(compatible_part_swaps(inventory, left, right, should_cancel))
            for size in range(2, min(len(left['rows']), len(right['rows']), 4)+1):
                for bundle in combinations(swaps, size):
                    if should_cancel and should_cancel():
                        raise RuntimeError('계산 취소')
                    if (len({a for a,b,u,v in bundle}) != size or len({b for a,b,u,v in bundle}) != size
                            or len({uid for a,b,u,v in bundle for uid in (u,v)}) != 2*size):
                        continue
                    if info['trials'] >= MAX_MULTI_TRIALS:
                        info['budget_exhausted'] = True
                        break
                    info['trials'] += 1
                    if on_progress and (info['trials'] == 1 or info['trials'] % 64 == 0):
                        on_progress({'detail': f'파츠 복수 슬롯 교환 {round_index+1}/{MAX_MULTI_ROUNDS}',
                                     'work_done': info['trials'], 'work_total': MAX_MULTI_TRIALS, 'work_unit': '후보'})
                    ls, rs = list(left['rows']), list(right['rows'])
                    for a,b,u,v in bundle:
                        ls[a] = dict(ls[a], new_uid=v, same_model_effect=True)
                        rs[b] = dict(rs[b], new_uid=u, same_model_effect=True)
                    l = _replay(left, inventory, contexts[left['doll_id']], ls)
                    r = _replay(right, inventory, contexts[right['doll_id']], rs)
                    if l is None or r is None or l['after'] < left['after'] or r['after'] < right['after']:
                        continue
                    trial = list(rows)
                    trial[i], trial[j] = dict(l, joint_multi_exchange=True), dict(r, joint_multi_exchange=True)
                    scores = tuple(row['after'] for row in trial)
                    if scores > best_scores:
                        best, best_scores = trial, scores
                if info['budget_exhausted']:
                    break
            if info['budget_exhausted']:
                break
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        if best is None:
            break
        candidate = dict(result, rows=best, joint_exchange=True,
                         changed=sum(s['old_uid'] != s['new_uid'] for row in best for s in row['rows']))
        audit(candidate)
        rows, result = best, candidate
        info['accepted'] += 1
        if info['budget_exhausted']:
            break
    if on_progress and info['trials']:
        on_progress({'detail': '파츠 복수 슬롯 교환 완료', 'work_done': info['trials'],
                     'work_total': info['trials'], 'work_unit': '후보'})
    return result, info
