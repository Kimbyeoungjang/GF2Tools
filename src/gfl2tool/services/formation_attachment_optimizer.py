"""Exact formation-local assignment for weighted observed attachment stats.

The objective is additive candidate stat points, not damage or set bonuses.
Optional observed set thresholds constrain multiple members.
Each slot has a disjoint compatibility pool (weapon type and slot type).
Unknown baseline slots/target values are protected; they are never counted as zero.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import lcm, prod
from itertools import combinations, product
from heapq import nsmallest
from copy import deepcopy

from .formation_loadouts import FIELDS


@dataclass(frozen=True)
class AttachmentAssignment:
    loadouts: dict
    field: int
    before: Fraction
    after: Fraction
    optimized_slots: int
    protected_slots: int
    changed_slots: int
    excluded_candidates: int


def _maximum_assignment(scores: list[list[int]], *, check_cancel=None) -> list[int]:
    """Rectangular Hungarian assignment, rows <= columns, exact integer costs."""
    n = len(scores)
    if not n:
        return []
    m = len(scores[0])
    if n > m or any(len(row) != m for row in scores):
        raise ValueError('Invalid assignment dimensions')
    u, v = [0] * (n + 1), [0] * (m + 1)
    p, way = [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        if check_cancel:
            check_cancel()
        p[0] = i
        j0 = 0
        minimum: list[int | None] = [None] * (m + 1)
        used = [False] * (m + 1)
        while True:
            if check_cancel:
                check_cancel()
            used[j0] = True
            i0 = p[j0]
            delta, j1 = None, 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cost = -scores[i0 - 1][j - 1] - u[i0] - v[j]
                if minimum[j] is None or cost < minimum[j]:
                    minimum[j], way[j] = cost, j0
                if delta is None or minimum[j] < delta:
                    delta, j1 = minimum[j], j
            if delta is None:
                raise ValueError('No assignment')
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                elif minimum[j] is not None:
                    minimum[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    result = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            result[p[j] - 1] = j - 1
    return result


def objective_weights(field, coefficients):
    if field not in FIELDS:
        raise ValueError('지원하지 않는 능력치입니다.')
    if coefficients is None:
        return {field: 1}
    if (not coefficients or set(coefficients) - set(FIELDS)
            or any(type(w) is not int or not 1 <= w <= 100 for w in coefficients.values())):
        raise ValueError('능력치 가중치는 1~100의 정수여야 합니다.')
    return dict(coefficients)


def weighted_value(values, coefficients):
    if any(values[f] is None for f in coefficients):
        return None
    return sum((values[f] * w for f, w in coefficients.items()), Fraction(0))


def member_objectives(members, field, coefficients, overrides=None):
    """Validated per-position additive objectives; omitted positions inherit."""
    default = objective_weights(field, coefficients)
    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict) or set(overrides) - set(members):
        raise ValueError('인형별 능력치 목표 오류')
    if any(not isinstance(v, dict) or not v for v in overrides.values()):
        raise ValueError('인형별 능력치 목표 오류')
    return {pos: objective_weights(field, overrides[pos]) if pos in overrides else default
            for pos in members}


def candidate_values(members, field, coefficients, overrides, contributions):
    """Conservatively protect items unknown for any requested objective.

    Every movable item can be evaluated at every destination. Unknown values
    are never imputed; a protected incumbent cannot be taken by another row.
    """
    objectives = member_objectives(members, field, coefficients, overrides)
    cache = {'': dict.fromkeys(members, Fraction(0)), None: None}
    def value(uid, pos=None):
        if uid not in cache:
            props = contributions(uid)
            scores = {p: weighted_value(props, c) for p, c in objectives.items()}
            cache[uid] = None if None in scores.values() else scores
        scores = cache[uid]
        return None if scores is None else scores[pos if pos is not None else next(iter(scores))]
    return value


class SetUnavailable(ValueError):
    pass


class AssignmentCancelled(RuntimeError):
    pass


def optimize_attachments(engine, loadouts, field: int, *, hypotheses=False,
                         priorities: dict[str, int] | None = None,
                         coefficients=None, member_coefficients=None, required_set=None, required_sets=None,
                         preserve_sets=False, should_cancel=None, progress=None) -> AttachmentAssignment:
    """Exact additive assignment subject to observed member set thresholds.

    Explicit sets override preservation for that member. No result is returned
    after cancellation. The original one-member API remains supported.
    """
    def check_cancel():
        if should_cancel is not None and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check_cancel()
    value = candidate_values(engine.members, field, coefficients, member_coefficients,
                             lambda uid: engine.part_contributions(uid, hypotheses=hypotheses))
    draft = engine.validate(loadouts)
    sets = {'': None, None: None}

    def set_id(uid):
        if uid not in sets:
            sets[uid] = engine.part_set(uid)[0]
        return sets[uid]

    required = dict(required_sets or {})
    if required_set is not None:
        pos, effect = required_set
        if pos in required and required[pos] != effect:
            raise SetUnavailable('동일 인형의 세트 조건이 충돌합니다.')
        required[pos] = effect
    effects = engine.set_effects() if required or preserve_sets else {}
    if preserve_sets:
        for pos, row in draft.items():
            if pos in required:
                continue
            met = [eid for eid, n, count, _ in engine.set_summary(row)[0] if n >= count]
            if len(met) > 1:
                raise SetUnavailable('동시에 유지할 수 있는 세트 규칙을 확인할 수 없습니다.')
            if met:
                required[pos] = met[0]
    choices = []
    for pos, effect in required.items():
        if pos not in engine.members or not draft[pos]['weapon']:
            raise SetUnavailable('세트 대상 인형의 무기가 없습니다.')
        if type(effect) is not int or effect not in effects:
            raise SetUnavailable('확인되지 않은 세트입니다.')
        parts = draft[pos]['parts']
        fixed = sum(value(uid) is None and set_id(uid) == effect for uid in parts.values())
        movable = [slot for slot, uid in parts.items() if value(uid) is not None]
        need = max(0, effects[effect][0] - fixed)
        if need > len(movable):
            raise SetUnavailable('미확인 슬롯을 보호하면 지정 세트를 충족할 수 없습니다.')
        choices.append([tuple((pos, slot, effect) for slot in combo)
                        for combo in combinations(movable, need)])
    groups, before, protected, excluded = _prepare(engine, draft, priorities, value, check_cancel, set_id=set_id if required else None)
    total = prod(len(c) for c in choices)
    if progress:
        progress(f'세트 조합 0/{total}')
    best = None
    # Independent compatibility pools: reuse their optimal assignment for each
    # local restriction pattern instead of repeating the same Hungarian solve.
    caches = [{} for _ in groups]
    for index, combo in enumerate(product(*choices), 1):
        check_cancel()
        forced = {(p, s): e for selection in combo for p, s, e in selection}
        score, changed, allocations = Fraction(0), 0, []
        for group, cache in zip(groups, caches):
            check_cancel()
            slots = group[0]
            key = tuple(forced.get((pos, slot)) for pos, slot, _ in slots)
            if key not in cache:
                cache[key] = _solve_group(group, key, value, set_id,
                                          check_cancel if should_cancel is not None else None)
            result = cache[key]
            if result is None:
                break
            points, changes, assigned = result
            score += points
            changed += changes
            allocations.extend(assigned)
        else:
            if best is None or (score, -changed) > (best[0], -best[1]):
                best = score, changed, allocations
        if progress and (index == total or index % 32 == 0):
            progress(f'세트 조합 {index}/{total}')
    check_cancel()
    if best is None:
        raise SetUnavailable('보유 부착물로 모든 지정 세트를 충족할 수 없습니다.')
    after, changed, allocations = best
    result = deepcopy(draft)
    for pos, slot, uid in allocations:
        result[pos]['parts'][slot] = uid
    for pos, effect in required.items():
        if sum(set_id(uid) == effect for uid in result[pos]['parts'].values()) < effects[effect][0]:
            raise RuntimeError('Set constraint not satisfied')
    if not required and after < before:
        raise RuntimeError('Attachment optimization decreased its objective')
    result = engine.validate(result)
    check_cancel()
    return AttachmentAssignment(result, field, before, after,
                                len(allocations), protected, changed, excluded)


def _prune_candidates(candidates, slots, value, set_id=None):
    """Keep every incumbent and the best N alternatives per constraint class.

    At most N physical items can be used by N rows. Any omitted item can
    be replaced by an unused retained item in its class, without losing
    weighted score or incumbent-retention bonus. Empty slots are separate.
    """
    originals = {uid for _, _, uid in slots}
    buckets = defaultdict(list)
    for uid in candidates:
        if uid not in originals:
            buckets[set_id(uid) if set_id is not None else None].append(uid)
    retained = set(originals)
    for bucket in buckets.values():
        retained.update(nsmallest(len(slots), bucket, key=lambda uid: (-value(uid), uid)))
    return [uid for uid in candidates if uid in retained]


def _prune_position_candidates(candidates, slots, value, set_id=None):
    # Union of the best N per destination and constraint class. An omitted
    # item has N no-worse alternatives for its destination, at least one unused.
    retained = set()
    for pos in dict.fromkeys(p for p, _, _ in slots):
        retained.update(_prune_candidates(candidates, slots, lambda uid: value(uid, pos), set_id))
    return [uid for uid in candidates if uid in retained]


def _prepare(engine, draft, priorities, value, check_cancel, *, set_id=None):
    weights = {pos: 1 for pos in engine.members}
    if priorities is not None:
        if set(priorities) - set(weights) or any(type(w) is not int or not 1 <= w <= 100 for w in priorities.values()):
            raise ValueError('인형 우선순위는 1~100의 정수여야 합니다.')
        weights.update(priorities)
    pools = defaultdict(list)
    reserved, excluded = set(), set()
    protected = 0
    before = Fraction(0)
    for pos, did in engine.members.items():
        check_cancel()
        row = draft[pos]
        for slot, uid in row['parts'].items():
            if not row['weapon'] or value(uid) is None:
                protected += 1
                if uid:
                    reserved.add(uid)
                continue
            pool = tuple(sorted(engine.choices(did, 'parts', slot)))
            pools[pool].append((pos, slot, uid))
            before += value(uid, pos) * weights[pos]
    seen = set()
    groups = []
    for pool, slots in pools.items():
        check_cancel()
        if seen.intersection(pool):
            raise ValueError('부착물 호환 슬롯 규칙이 중복됩니다.')
        seen.update(pool)
        candidates = []
        for uid in pool:
            check_cancel()
            if uid in reserved:
                continue
            if value(uid) is None:
                excluded.add(uid)
            else:
                candidates.append(uid)
        candidates = _prune_position_candidates(candidates, slots, value, set_id)
        check_cancel()
        candidates.extend([''] * len(slots))
        factor = len(slots) + 1
        scale = lcm(*(value(uid, pos).denominator for pos, _, _ in slots for uid in candidates))
        matrix = [[int(value(uid, pos) * scale) * factor * weights[pos] + int(uid == original)
                   for uid in candidates] for pos, slot, original in slots]
        groups.append((slots, candidates, matrix, weights))
    return groups, before, protected, len(excluded)


def _solve_group(group, key, value, set_id, check_cancel=None):
    slots, candidates, matrix, weights = group
    allowed = None
    costs = matrix
    if any(effect is not None for effect in key):
        allowed = [[effect is None or set_id(uid) == effect for uid in candidates] for effect in key]
        if any(not any(mask) for mask in allowed):
            return None
        bound = max(abs(v) for row in matrix for v in row)
        penalty = -(2 * len(slots) + 1) * (bound + 1)
        costs = [[v if ok else penalty for v, ok in zip(row, mask)] for row, mask in zip(matrix, allowed)]
    columns = (_maximum_assignment(costs, check_cancel=check_cancel) if check_cancel
               else _maximum_assignment(costs))
    if allowed is not None and any(not allowed[i][j] for i, j in enumerate(columns)):
        return None
    score, changed, assigned = Fraction(0), 0, []
    for (pos, slot, original), column in zip(slots, columns):
        uid = candidates[column]
        score += value(uid, pos) * weights[pos]
        changed += int(uid != original)
        assigned.append((pos, slot, uid))
    return score, changed, assigned
