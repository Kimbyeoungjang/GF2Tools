"""Bounded, read-only oracle for priority-based physical part allocation.

This intentionally enumerates *small* scenarios independently of the
production per-Doll search. It follows the same conservative slot/effect,
no-downgrade, ownership and earlier-release rules. Its scores are provisional
estimates, NOT verified in-game damage or a replacement allocation policy.
"""
from __future__ import annotations

from decimal import Decimal
from itertools import product
from math import prod
from typing import Callable

from .account_reference import index
from .equipment_planner import (
    _int, _mapping, equipped_weapon, known_part_values,
    objective_value, weapon_parts,
)
from .part_allocation import (
    ALLOCATION_OBJECTIVES, ATTACK_ESTIMATE, CRIT_EXPECTATION,
    _attack_base, _critical_base, allocate_parts, expected_crit_index, supported_part_reference,
)

ZERO = Decimal(0)


def compare_joint_parts(
    payload: dict, imported: dict, ordered_dolls: list[tuple[int, int]], *,
    objective: int = ATTACK_ESTIMATE, contexts: dict | None = None,
    include_locked: bool = True, include_other_models: bool = False,
    assume_calibration: bool = False, max_dolls: int = 3,
    max_uids: int = 12, max_slots: int = 8, max_assignments: int = 100_000,
    should_cancel: Callable[[], bool] | None = None,
    compact_equivalent_free: bool = True,
    try_bounded_search: bool = False, max_search_steps: int = 200_000,
) -> dict:
    """Compare sequential greedy, strict-priority, and team-sum optima.

    An exact result certifies only the listed small, bounded candidate pool
    under the same constraints as ``allocate_parts``: no empty-slot filling,
    changes must preserve per-Doll provisional score, current unknown values
    cannot be removed, only previously released equipment can be reused.
    A skipped report is NOT evidence that the regular recommendation is optimal.
    Optional compaction discards only redundant initially-free physical UIDs
    whose model, effect, lock state AND complete scored stat vector are equal.
    At most the existing slot count can be used; keeping that many smallest
    UIDs per class preserves score optima and deterministic UID tie breaks.
    This does NOT apply Pareto/dominance pruning to non-identical part stats.
    Optional bounded search can attempt a loose theoretical upper bound, but
    returns skipped rather than falsely claiming exactness if it exhausts its
    total exploration-step budget. It does not override the physical UID cap.
    """
    def skipped(reason):
        return {'status': 'skipped', 'reason': reason}

    def poll():
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')

    poll()
    if not isinstance(payload, dict) or not supported_part_reference(payload, imported):
        return skipped('지원하는 정적 기준이 아닙니다.')
    if type(compact_equivalent_free) is not bool:
        raise ValueError('동등 UID 압축 옵션 오류')
    if type(try_bounded_search) is not bool:
        raise ValueError('제한 탐색 옵션 오류')
    if objective not in ALLOCATION_OBJECTIVES:
        return skipped('지원하지 않는 파츠 평가 기준입니다.')
    if any(type(value) is not int or value < 1 for value in (max_dolls, max_uids, max_slots, max_assignments, max_search_steps)):
        raise ValueError('전수탐색 제한 수치 오류')
    if not isinstance(ordered_dolls, list) or not 2 <= len(ordered_dolls) <= max_dolls or any(
        type(row) is not tuple or len(row) != 2 or type(row[0]) is not int or type(row[1]) is not int
        for row in ordered_dolls
    ):
        return skipped('범위 내 서로 다른 인형 2명 이상이 필요합니다.')
    members = [did for did, _ in ordered_dolls]
    if len(members) != len(set(members)):
        return skipped('동일 인형이 중복되었습니다.')
    all_parts = _mapping(imported, 'attachments_by_uid') if isinstance(imported, dict) else {}
    if not all_parts or any(not isinstance(row, dict) for row in all_parts.values()):
        return skipped('파츠 UID 데이터가 없거나 손상됐습니다.')
    # Treat invalid ownership as unknown, not as a free object that can move.
    owners = {}
    for uid, row in all_parts.items():
        owner = _int(row.get('weapon_uid'))
        if owner is None or owner < 0:
            return skipped('파츠 UID의 장착 무기 정보가 손상됐습니다.')
        if owner:
            owners[str(uid)] = str(owner)
    pool = {str(uid) for uid in all_parts if str(uid) not in owners}
    models = index(payload, 'part_models')
    types = index(payload, 'part_types')
    weapon_models = index(payload, 'weapon_models')
    contexts = contexts or {}
    if not isinstance(contexts, dict):
        return skipped('인형별 계산 조건 오류')

    doll_slots = {}
    bases = {}
    active = set()
    selected_weapons = set()
    total_slots = 0
    for did, level in ordered_dolls:
        poll()
        weapon_uid, weapon = equipped_weapon(imported, did)
        if not weapon or weapon_uid in selected_weapons:
            return skipped('장착 무기 누락 또는 동일 무기 중복')
        selected_weapons.add(weapon_uid)
        weapon_model = weapon_models.get(_int(weapon.get('item_id')))
        if not weapon_model:
            return skipped('장착 무기 유형 기준 없음')
        current = sorted(weapon_parts(imported, weapon_uid))
        if not current:
            return skipped('현재 장착된 파츠 슬롯 없음')
        if len(current) != len({uid for uid, _ in current}):
            return skipped('현재 파츠 장착 UID 중복')
        if any(owners.get(uid) != weapon_uid for uid, _ in current):
            return skipped('현재 파츠 장착 소유자 오류')
        total_slots += len(current)
        seen_slots = set()
        slots = []
        for uid, row in current:
            part_id = _int(row.get('part_id'))
            part = models.get(part_id, {})
            typ = types.get(part.get('part_type_id'), {})
            slot = typ.get('slot_type_raw')
            if (not slot or slot in seen_slots
                    or typ.get('weapon_type_id') != weapon_model.get('weapon_type_id')):
                return skipped('현재 파츠 슬롯 또는 무기 유형 미확인')
            seen_slots.add(slot)
            slots.append((uid, row, part.get('part_type_id')))
            active.add(uid)
        doll_slots[did] = slots
        context = contexts.get(did, {})
        if not isinstance(context, dict):
            return skipped('인형별 계산 조건 오류')
        if objective in (ATTACK_ESTIMATE, CRIT_EXPECTATION):
            if ('measured_panel' in context or 'calculated_panel' in context) and assume_calibration:
                return skipped('실측 기준에는 교정량 가설을 사용할 수 없습니다.')
            try:
                base = _attack_base(payload, imported, did, level, weapon, context)
                if base is None:
                    return skipped('공격력 계산 기준 없음')
                if base[3].get('calculated_panel') and include_other_models:
                    return skipped('전체 능력치 기준에서는 동일 모델·세트만 교체 가능')
                bases[did] = base
                if objective == CRIT_EXPECTATION:
                    crit, damage = _critical_base(payload, did, weapon_model, context, base)
                    bases[did] = (base, crit, damage)
            except ValueError as exc:
                return skipped(str(exc))

    # Exclude unused free models *before* applying the small-input budget.
    # Large accounts often have hundreds of other weapon types/effects; they
    # cannot change any of the selected slots and must not force a skip.
    def potentially_compatible(uid):
        row = all_parts[uid]
        state = _int(row.get('state_raw'))
        if state != 0 and not (include_locked and state == 1):
            return False
        model_id = _int(row.get('part_id'))
        effect = _int(row.get('effect_id'))
        for did in members:
            for _, old, type_id in doll_slots[did]:
                if include_other_models:
                    if models.get(model_id, {}).get('part_type_id') == type_id:
                        return True
                elif (model_id == _int(old.get('part_id')) and effect is not None
                      and effect == _int(old.get('effect_id'))):
                    return True
        return False

    pool = {uid for uid in pool if potentially_compatible(uid)}
    original_free_candidates = len(pool)
    if total_slots > max_slots:
        return skipped(f'대상 슬롯 {total_slots}개가 제한 {max_slots}개를 초과합니다.')

    def stat_vector(uid):
        row = all_parts[uid]
        codes = ((1, 29, 9, 10) if objective == CRIT_EXPECTATION else
                 (1, 29) if objective == ATTACK_ESTIMATE else (objective,))
        return tuple(objective_value(row, code, assume_calibration=assume_calibration) for code in codes)

    # An unused physical UID cannot be assigned to more than one slot in the
    # final recommendation.  Identical free items differ only by their UID;
    # retaining the lexicographically smallest `total_slots` is enough to
    # realize every score vector (including non-linear CRIT_EXPECTATION).
    # Installed UIDs are NEVER compacted: they have distinct ownership/release
    # semantics and must remain available to the next Doll after release.
    free_vectors = {}
    classes = {}
    for evaluated, uid in enumerate(sorted(pool)):
        if evaluated % 64 == 0:
            poll()
        vector = stat_vector(uid)
        free_vectors[uid] = vector
        row = all_parts[uid]
        signature = (_int(row.get('part_id')), _int(row.get('effect_id')),
                     _int(row.get('state_raw')), vector)
        classes.setdefault(signature, []).append(uid)
    if compact_equivalent_free:
        pool = {uid for group in classes.values() for uid in group[:total_slots]}
    pruned_count = original_free_candidates - len(pool)
    active.update(pool)
    if len(active) > max_uids:
        return skipped(f'대상 슬롯 {total_slots}개 또는 UID {len(active)}개가 제한을 초과합니다. '
                       f'(동등 UID {pruned_count}개 압축)')
    cached_vectors = {uid: free_vectors[uid] if uid in free_vectors else stat_vector(uid)
                      for uid in active}
    known_vectors = {}
    for did in members:
        for uid, _, _ in doll_slots[did]:
            if None in cached_vectors[uid]:
                if objective in (ATTACK_ESTIMATE, CRIT_EXPECTATION):
                    return skipped('장착 파츠의 평가 능력치 미확인: 정확한 비교 불가')
                known, _ = known_part_values(all_parts[uid], assume_calibration=assume_calibration)
                codes = ((1, 29, 9, 10) if objective == CRIT_EXPECTATION else
                         (1, 29) if objective == ATTACK_ESTIMATE else (objective,))
                known_vectors[uid] = tuple(cached_vectors[uid][i] if value is not None else known[code]
                                           for i, (code, value) in enumerate(zip(codes, cached_vectors[uid])))

    def score(did, chosen):
        vectors = [known_vectors.get(uid, cached_vectors[uid]) for uid in chosen]
        sums = tuple(sum((v[i] for v in vectors), ZERO) for i in range(len(vectors[0])))
        if objective == ATTACK_ESTIMATE:
            fixed, ratio, emblem, _ = bases[did]
            return (fixed + sums[0]) * (1 + (ratio + sums[1]) / 100) + emblem
        if objective == CRIT_EXPECTATION:
            base, crit, damage = bases[did]
            fixed, ratio, emblem, _ = base
            attack = (fixed + sums[0]) * (1 + (ratio + sums[1]) / 100) + emblem
            return expected_crit_index(attack, crit + sums[2], damage + sums[3])
        return sums[0]

    initial = {did: tuple(uid for uid, _, _ in doll_slots[did]) for did in members}
    baseline = {did: score(did, initial[did]) for did in members}

    def allowed(old_uid, type_id, candidate_uid):
        if candidate_uid == old_uid:
            return True
        new = all_parts[candidate_uid]
        old = all_parts[old_uid]
        if None in cached_vectors[candidate_uid] or None in cached_vectors[old_uid]:
            return False  # Unknown installed stat freezes that slot.
        candidate_part = models.get(_int(new.get('part_id')), {})
        if include_other_models:
            if candidate_part.get('part_type_id') != type_id:
                return False
        elif (_int(new.get('part_id')) != _int(old.get('part_id'))
              or _int(new.get('effect_id')) != _int(old.get('effect_id'))
              or _int(old.get('effect_id')) is None):
            return False
        state = _int(new.get('state_raw'))
        return state == 0 or (include_locked and state == 1)

    # Conservative upper bound: each slot can receive only its own UID or an
    # originally free / earlier Doll-released compatible UID. Never count a
    # later Doll's currently mounted item as transferable at an earlier step.
    possible = []
    earlier = set()
    for did in members:
        for uid, _, type_id in doll_slots[did]:
            eligible = pool | earlier
            count = 1 + sum(allowed(uid, type_id, other) for other in eligible if other != uid)
            possible.append(count)
        earlier.update(initial[did])
    upper_bound = prod(possible)
    if upper_bound > max_assignments and not try_bounded_search:
        return skipped(f'최대 {upper_bound:,}개 배분이 제한 {max_assignments:,}개를 초과합니다.')

    best_priority = None
    best_team = None
    evaluated = 0
    polls = 0
    search_steps = 0

    class ExhaustedSearchBudget(Exception):
        pass

    def visit(position, available, chosen, scores, changes):
        nonlocal best_priority, best_team, evaluated, polls, search_steps
        polls += 1
        if polls % 32 == 0:
            poll()
        if position == len(members):
            evaluated += 1
            if evaluated > max_assignments:
                raise ExhaustedSearchBudget
            values = tuple(scores)
            selection = tuple(chosen)
            priority_rank = (values, -changes)
            total = sum(values, ZERO)
            team_rank = (total, values, -changes)
            if (best_priority is None or priority_rank > best_priority[0]
                    or (priority_rank == best_priority[0] and selection < best_priority[1])):
                best_priority = (priority_rank, selection, values)
            if (best_team is None or team_rank > best_team[0]
                    or (team_rank == best_team[0] and selection < best_team[1])):
                best_team = (team_rank, selection, values)
            return

        did = members[position]
        slots = doll_slots[did]
        choices = [sorted({uid} | {candidate for candidate in available
                                   if allowed(uid, type_id, candidate)})
                   for uid, _, type_id in slots]
        for explored, subset in enumerate(product(*choices)):
            search_steps += 1
            if search_steps > max_search_steps:
                raise ExhaustedSearchBudget
            # A product may yield many rejected/no-upgrade candidates without
            # descending into another node; cancellation must still be polled.
            if explored % 64 == 0:
                poll()
            if len(set(subset)) != len(subset):
                continue
            value = score(did, subset)
            if value < baseline[did]:
                continue
            old_set = set(initial[did])
            chosen_set = set(subset)
            new_available = ((available - (chosen_set - old_set))
                             | (old_set - chosen_set))
            # Only released equipment is added; other Dolls' gear remains held.
            visit(position + 1, new_available, chosen + [tuple(subset)],
                  scores + [value], changes + len(chosen_set - old_set))

    poll()
    try:
        visit(0, pool, [], [], 0)
    except ExhaustedSearchBudget:
        poll()
        return skipped(f'탐색 예산 초과 (검토 {search_steps:,}회, 완성 {evaluated:,}개); 최적해 미검증')
    poll()
    if best_priority is None:
        return skipped('제약을 만족하는 배분 없음')
    greedy = allocate_parts(
        payload, imported, ordered_dolls, objective=objective, contexts=contexts,
        include_locked=include_locked, include_other_models=include_other_models,
        include_unknown_state=False, reuse_released=True,
        assume_calibration=assume_calibration, should_cancel=should_cancel,
    )
    if greedy.get('reason') or greedy.get('skipped') or len(greedy['rows']) != len(members):
        return skipped('기존 파츠 배분에서 일부 인형이 계산되지 않았습니다.')
    greedy_scores = tuple(row['after'] for row in greedy['rows'])
    greedy_uids = [[str(slot['new_uid']) for slot in row['rows']] for row in greedy['rows']]
    priority_scores, team_scores = best_priority[2], best_team[2]
    return {
        'status': 'exact', 'objective': objective,
        'assumption': ('우선순위 순차 접근·'
                       + ('같은 슬롯 유형' if include_other_models else '같은 파츠 모델/효과')
                       + '·외부 장착품 보호·인형별 점수 하락 불가'),
        'order': members, 'evaluated_assignments': evaluated,
        'search_steps': search_steps, 'bounded_search_used': try_bounded_search,
        'assignment_upper_bound': upper_bound,
        'original_free_candidates': original_free_candidates,
        'considered_free_candidates': len(pool),
        'equivalent_free_uids_pruned': pruned_count,
        'greedy_total': sum(greedy_scores, ZERO),
        'priority_total': sum(priority_scores, ZERO),
        'team_total': sum(team_scores, ZERO),
        'greedy_scores': list(greedy_scores),
        'priority_scores': list(priority_scores),
        'team_scores': list(team_scores),
        'priority_uids': [list(uids) for uids in best_priority[1]],
        'team_uids': [list(uids) for uids in best_team[1]],
        'greedy_uids': greedy_uids,
        'team_gain_over_greedy': sum(team_scores, ZERO) - sum(greedy_scores, ZERO),
        'greedy_matches_priority_scores': greedy_scores == priority_scores,
    }
