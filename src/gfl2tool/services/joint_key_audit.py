"""Bounded, read-only multi-Doll key allocation quality audit.

Enumerates only small cases under the *same* no-reassignment constraints as
allocate_keys: a Doll can use originally unbound keys, its own installed keys,
and keys released by earlier priority members. Later/outside Dolls' equipment
is reserved. Every Doll keeps at least its original provisional score.

This is a comparison/diagnostic tool, NOT an alternate game equip action.
It intentionally does not change the UI's priority-first allocation.
"""
from __future__ import annotations

from decimal import Decimal
from itertools import combinations
from math import comb, prod
from typing import Callable

from .account_reference import index
from .key_allocation import (
    ATTACK_RATIO, CRIT_INDEX, OBJECTIVES, _baseline, _crit_score_subset,
    instance_score_properties, allocate_keys, key_owner_compatible,
)


def compare_joint_keys(payload: dict, imported: dict, ordered_dolls: list[tuple[int, int]], *,
                       objective: str = CRIT_INDEX, max_dolls: int = 3,
                       max_uids: int = 10, max_assignments: int = 100_000,
                       should_cancel: Callable[[], bool] | None = None) -> dict:
    """Compare greedy, strict-priority, and team-sum solutions for small cases.

    ``priority`` maximizes the tuple of Doll scores in the given order;
    ``team`` maximizes their sum. Both enforce no individual downgrade and
    physical UID uniqueness. Equal objective solutions use fewer changes and
    then lexical UID ordering. Scores are *provisional*, not game damage.

    A skipped audit never implies that the greedy assignment was optimal.
    """
    def skipped(reason):
        return {'status': 'skipped', 'reason': reason}

    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    if not isinstance(payload, dict) or payload.get('source_table_version') != '1212770':
        return skipped('지원하는 정적 기준이 아닙니다.')
    if objective not in OBJECTIVES:
        return skipped('지원하지 않는 공용키 평가 기준입니다.')
    if type(max_dolls) is not int or type(max_uids) is not int or type(max_assignments) is not int or min(max_dolls, max_uids, max_assignments) < 1:
        raise ValueError('전수탐색 제한 수치 오류')
    if not isinstance(ordered_dolls, list) or not 2 <= len(ordered_dolls) <= max_dolls or any(
            type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not int or type(pair[1]) is not int
            for pair in ordered_dolls):
        return skipped('범위 내에서 서로 다른 인형 2명 이상이 필요합니다.')
    members = [did for did, _ in ordered_dolls]
    if len(members) != len(set(members)):
        return skipped('중복된 인형이 있습니다.')
    keys = imported.get('common_keys_by_uid') if isinstance(imported, dict) else None
    dolls = imported.get('dolls') if isinstance(imported, dict) else None
    if not isinstance(keys, dict) or not isinstance(dolls, dict):
        return skipped('키 UID와 장착 기록이 없습니다.')
    keys = {str(uid): row for uid, row in keys.items()}

    owners = {}
    original = {}
    for did_text, row in dolls.items():
        if not isinstance(row, dict) or not isinstance(row.get('common_key_uids'), list):
            continue
        try:
            did = int(did_text)
        except (ValueError, TypeError):
            continue
        held = tuple(str(uid) for uid in row['common_key_uids'])
        if len(set(held)) != len(held) or len(held) > 3:
            return skipped('장착 UID 중복 또는 슬롯 수 오류')
        original[did] = held
        for uid in held:
            if uid in owners:
                return skipped('여러 인형에 동일 UID가 장착되어 있습니다.')
            owners[uid] = did
    if any(uid not in keys for uid in owners):
        return skipped('장착 UID가 보유 키에 없습니다.')
    if any(did not in original or not 1 <= len(original[did]) <= 3 for did in members):
        return skipped('비어 있거나 미수집된 공용키 슬롯이 있습니다.')

    static = index(payload, 'common_key_properties')
    cached = {str(uid): instance_score_properties(static.get(row.get('key_id')), row, objective)
              for uid, row in keys.items() if isinstance(row, dict)}
    if any(not key_owner_compatible(keys[uid], did) for uid, did in owners.items()):
        return skipped('공용키 장착 연결이 계정 기록과 일치하지 않습니다.')
    free = {uid for uid, row in keys.items() if uid not in owners and key_owner_compatible(row, None) and cached.get(uid) is not None}
    active_ids = set(free)
    for did in members:
        active_ids.update(original[did])
    if len(active_ids) > max_uids:
        return skipped(f'비교 대상 UID {len(active_ids)}개가 제한 {max_uids}개를 초과합니다.')

    bases, starting_scores = {}, {}
    for did, level in ordered_dolls:
        if any(cached.get(uid) is None for uid in original[did]):
            return skipped('현재 장착한 키의 정적 능력치가 미확인입니다.')
        base = _baseline(payload, imported, did, level, objective)
        if base is None:
            return skipped('인형/무기 기준 능력치가 부족합니다.')
        bases[did] = base

    def allowed(did, uid):
        row = keys.get(uid)
        model = row.get('key_id') if isinstance(row, dict) else None
        return cached.get(uid) is not None and not (
            type(model) is int and 911000 <= model <= 911999 and model != 910000 + did)

    def score(did, uids):
        if objective == ATTACK_RATIO:
            return sum((cached[uid]['29'] for uid in uids), Decimal(0))
        return _crit_score_subset(uids, cached, bases[did])

    for did in members:
        if any(not allowed(did, uid) for uid in original[did]):
            return skipped('현재 장착한 키가 인형의 사용 가능 후보가 아닙니다.')
        starting_scores[did] = score(did, original[did])

    # With fixed occupied slot counts, the number of currently free keys stays
    # constant after every accepted reassignment. This is an upper bound when
    # a Doll has incompatible/missing candidates or rejects score regressions.
    upper_bound = prod(comb(len(free) + len(original[did]), len(original[did]))
                       for did in members)
    if upper_bound > max_assignments:
        return skipped(f'최대 {upper_bound:,}개 배분이 제한 {max_assignments:,}개를 초과합니다.')

    best_priority = None
    best_team = None
    evaluated = 0

    def visit(position, free_uids, chosen, scores, changes):
        nonlocal best_priority, best_team, evaluated
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        if position == len(members):
            evaluated += 1
            values = tuple(scores)
            selection = tuple(chosen)
            count_changed = changes
            total = sum(values, Decimal(0))
            # Comparison tuples prefer higher scores, then fewer physical
            # replacements, then deterministic lexical UID choices.
            priority_rank = (values, -count_changed)
            team_rank = (total, values, -count_changed)
            if best_priority is None or priority_rank > best_priority[0] or (
                    priority_rank == best_priority[0] and selection < best_priority[1]):
                best_priority = (priority_rank, selection, values)
            if best_team is None or team_rank > best_team[0] or (
                    team_rank == best_team[0] and selection < best_team[1]):
                best_team = (team_rank, selection, values)
            return

        did = members[position]
        held = original[did]
        choices = sorted(uid for uid in free_uids | set(held) if allowed(did, uid))
        for subset in combinations(choices, len(held)):
            value = score(did, subset)
            if value < starting_scores[did]:
                continue  # No-Doll-downgrade policy, identical to priority mode.
            new_free = (free_uids - set(subset)) | (set(held) - set(subset))
            visit(position + 1, new_free, chosen + [subset], scores + [value],
                  changes + len(set(subset) - set(held)))

    visit(0, free, [], [], 0)
    if best_priority is None:
        return skipped('제약 조건을 만족하는 조합이 없습니다.')
    # Reuse production greedy for a direct, apples-to-apples comparison. No
    # input mutation; the shortlist is never needed in bounded audits.
    greedy = allocate_keys(payload, imported, ordered_dolls, objective=objective,
                           candidate_limit=max_uids, should_cancel=should_cancel)
    if greedy.get('reason') or len(greedy.get('rows', [])) != len(members):
        return skipped('기존 배분 엔진에서 일부 인형을 계산하지 못했습니다.')
    greedy_scores = tuple(row['after'] for row in greedy['rows'])
    priority_scores = best_priority[2]
    team_scores = best_team[2]
    return {
        'status': 'exact', 'objective': objective,
        'assumption': '우선순위 순차 접근·다른 인형 장착품 보호·인형별 점수 하락 불가',
        'order': members, 'evaluated_assignments': evaluated,
        'assignment_upper_bound': upper_bound,
        'greedy_total': sum(greedy_scores, Decimal(0)),
        'priority_total': sum(priority_scores, Decimal(0)),
        'team_total': sum(team_scores, Decimal(0)),
        'greedy_scores': list(greedy_scores),
        'priority_scores': list(priority_scores),
        'team_scores': list(team_scores),
        'priority_uids': [list(uids) for uids in best_priority[1]],
        'team_uids': [list(uids) for uids in best_team[1]],
        'greedy_uids': [list(row['new_uids']) for row in greedy['rows']],
        'team_gain_over_greedy': sum(team_scores, Decimal(0)) - sum(greedy_scores, Decimal(0)),
        'greedy_matches_priority_scores': greedy_scores == priority_scores,
    }
