"""Read-only normal support chip allocation proposals.

The only proposed placements are substitutions for currently occupied slots.
Frame attribute, chip tier and slot capacity are explicit static-table joins.
The comparison is weighted captured attribute points, NOT battle damage.
No mutations to the SQLite inventory, captured records or in-game state.
"""
from __future__ import annotations

from collections import defaultdict
from heapq import nsmallest
from typing import Any, Iterable


def _failure(status: str, reason: str) -> dict[str, Any]:
    return {"status": status, "reason": reason, "changes": [], "total_gain": 0,
            "current_total": None, "suggested_total": None}


def suggest_support_chips(
    document: dict[str, Any] | None,
    reference: dict[str, Any],
    *,
    formation_positions: Iterable[int] | None = None,
    weights: tuple[int, int, int, int, int, int] = (1, 1, 1, 1, 1, 1),
) -> dict[str, Any]:
    """Suggest UID-unique replacements while preserving occupied slot layout.

    All non-selected formations' chips are protected. Selected formations are
    considered in specified priority order. Never fill empty slots, modify
    special chips, or guess chip amplification or battle effects.
    """
    if (not isinstance(weights, (tuple, list)) or len(weights) != 6
            or any(type(w) is not int or w < 0 or w > 100 for w in weights)
            or not any(weights)):
        return _failure('invalid_weights', '속성 가중치는 0~100의 정수 6개이며 하나 이상은 양수여야 합니다.')
    if not isinstance(document, dict):
        return _failure('missing_capture', '협동대열·소자 계정 CSV가 수집되지 않았습니다.')
    status = document.get('status') or {}
    sections = document.get('sections') or {}
    if not isinstance(status, dict) or not isinstance(sections, dict):
        return _failure('invalid_capture', '협동대열 캡처 구조가 올바르지 않습니다.')
    if status.get('support_formations') != 'observed' or status.get('support_chips') != 'observed':
        return _failure('missing_capture', '협동대열 편성과 소자 보유 정보가 모두 수집되어야 합니다.')
    forms_data = sections.get('support_formations')
    chips_data = sections.get('support_chips')
    if not isinstance(forms_data, dict) or not isinstance(chips_data, dict):
        return _failure('invalid_capture', '협동대열 캡처 구조가 올바르지 않습니다.')
    forms = forms_data.get('formations')
    owned = chips_data.get('normal')
    if not isinstance(forms, list) or not isinstance(owned, dict):
        return _failure('invalid_capture', '협동대열/소자 목록이 올바르지 않습니다.')
    if not isinstance(reference, dict):
        return _failure('invalid_reference', '협동대열 정적 기준 구조가 올바르지 않습니다.')
    slot_reference = reference.get('support_slots', [])
    model_reference = reference.get('support_normal', [])
    if not slot_reference or not model_reference:
        return _failure('missing_reference', '슬롯 규칙이 포함된 R6 이상의 정적 데이터를 설치하세요.')
    if (not isinstance(slot_reference, list) or not isinstance(model_reference, list)
            or any(not isinstance(row, dict) for row in (*slot_reference, *model_reference))):
        return _failure('invalid_reference', '협동대열 정적 기준 구조가 올바르지 않습니다.')
    # Reject duplicate / malformed rules rather than silently replacing one
    # static slot definition. A unique 42-row mapping is required to prove
    # installed position/tier/capacity consistency; malformed entries fail closed.
    slots = {}
    for r in slot_reference:
        frame, pos, tier, cost = (r.get(k) for k in
                                  ('frame_type', 'slot_position', 'chip_tier', 'capacity_cost'))
        if (type(frame) is not int or type(pos) is not int or type(tier) is not int
                or type(cost) is not int or pos not in range(1, 8)
                or frame not in range(1, 7) or tier not in (1, 2, 3)
                or cost != 6 * 2 ** (tier - 1) or (frame, pos) in slots):
            return _failure('invalid_reference', '협동대열 슬롯 정의가 중복되거나 잘못되었습니다.')
        slots[(frame, pos)] = r
    models = {}
    for r in model_reference:
        model_id, attr, tier = (r.get(k) for k in ('id', 'attribute_id', 'chip_tier'))
        if (type(model_id) is not int or type(attr) is not int or type(tier) is not int
                or model_id <= 0 or attr not in range(1, 7) or tier not in (1, 2, 3) or model_id in models):
            return _failure('invalid_reference', '협동대열 소자 정의가 중복되거나 잘못되었습니다.')
        models[model_id] = r
    frame_ids = {frame for frame, _ in slots}
    if len(slots) != 42 or len(frame_ids) != 6 or any(
            {p for f, p in slots if f == frame} != set(range(1, 8))
            for frame in frame_ids):
        return _failure('invalid_reference', '지원 소자 정적 슬롯 규칙이 불완전합니다.')

    if any(not isinstance(form, dict) or type(form.get('position')) is not int
           or form['position'] <= 0 for form in forms):
        return _failure('invalid_capture', '협동대열 위치가 올바르지 않습니다.')
    by_position = {form['position']: form for form in forms}
    if len(by_position) != len(forms):
        return _failure('invalid_capture', '협동대열 위치가 중복되어 있습니다.')
    positions = list(formation_positions) if formation_positions is not None else sorted(by_position)
    if any(type(p) is not int or p not in by_position for p in positions) or len(positions) != len(set(positions)):
        return _failure('invalid_selection', '존재하지 않거나 중복된 편성을 지정했습니다.')
    if not positions:
        return _failure('invalid_selection', '계산할 편성이 없습니다.')
    selected = set(positions)
    occupied: list[dict[str, Any]] = []
    used_uids: set[str] = set()
    protected: set[str] = set()
    for form in forms:
        form_pos = form['position']
        frame_map = form.get('frames')
        if not isinstance(frame_map, dict):
            return _failure('invalid_capture', '프레임 자료가 올바르지 않습니다.')
        capacity = 0
        seen_frames = set()
        for frame in frame_map.values():
            if not isinstance(frame, dict):
                return _failure('invalid_capture', '프레임 자료가 올바르지 않습니다.')
            fid = frame.get('frame_id')
            frame_slots = frame.get('slots')
            if (type(fid) is not int or fid in seen_frames or fid not in frame_ids
                    or not isinstance(frame_slots, list) or len(frame_slots) != 7):
                return _failure('invalid_capture', '프레임 ID나 슬롯 길이가 올바르지 않습니다.')
            seen_frames.add(fid)
            for i, uid in enumerate(frame_slots, 1):
                if uid is None:
                    continue
                if not isinstance(uid, str) or not uid or uid.strip() != uid or uid in used_uids:
                    return _failure('invalid_capture', '소자 UID가 중복되거나 올바르지 않습니다.')
                used_uids.add(uid)
                row = owned.get(uid)
                slot = slots.get((fid, i))
                model_id = row.get('model_id') if isinstance(row, dict) else None
                model = models.get(model_id) if type(model_id) is int else None
                if not slot or not model or (model.get('attribute_id'), model.get('chip_tier')) != (fid, slot.get('chip_tier')):
                    return _failure('unsupported_layout', '현재 장착 데이터와 정적 슬롯 규칙이 일치하지 않습니다.')
                attrs = row.get('attributes')
                if not isinstance(attrs, list) or len(attrs) != 6 or any(type(x) is not int or x < 0 for x in attrs):
                    return _failure('invalid_capture', '소자 능력치 값을 확인할 수 없습니다.')
                capacity += slot['capacity_cost']
                if form_pos in selected:
                    occupied.append({'position': form_pos, 'frame_type': fid, 'slot_position': i,
                                     'uid': uid, 'tier': slot['chip_tier']})
                else:
                    protected.add(uid)
        reported = form.get('used_capacity')
        if reported is not None and (type(reported) is not int or reported != capacity):
            return _failure('capacity_mismatch', '캡처 사용 용량과 정적 슬롯 용량의 합이 다릅니다.')

    # The pool excludes every chip installed in another formation. Selected
    # formations may exchange their own equipped pieces without duplication.
    groups: dict[tuple[int, int], list[tuple[str, int]]] = defaultdict(list)
    for uid, item in owned.items():
        if uid in protected:
            continue
        if not isinstance(item, dict):
            return _failure('invalid_capture', '보유 소자 항목이 올바르지 않습니다.')
        if not isinstance(uid, str) or not uid or uid.strip() != uid:
            continue
        model_id = item.get('model_id')
        model = models.get(model_id) if type(model_id) is int else None
        attrs = item.get('attributes')
        if (model is None or type(model.get('attribute_id')) is not int
                or type(model.get('chip_tier')) is not int or not isinstance(attrs, list)
                or len(attrs) != 6 or any(type(n) is not int or n < 0 for n in attrs)):
            # An unknown, unused chip must not corrupt the valid captured
            # layout; simply exclude it as an unverified candidate.
            if uid in used_uids:
                return _failure('unsupported_layout', '장착된 소자의 정적 정의를 확인할 수 없습니다.')
            continue
        groups[(model['attribute_id'], model['chip_tier'])].append(
            (uid, sum(v * w for v, w in zip(attrs, weights)))
        )
    position_order = {p: i for i, p in enumerate(positions)}
    occupied.sort(key=lambda s: (position_order[s['position']], s['frame_type'], s['slot_position']))
    by_group: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for slot in occupied:
        by_group[(slot['frame_type'], slot['tier'])].append(slot)

    proposed: list[dict[str, Any]] = []
    consumed: set[str] = set()
    for group, target_slots in by_group.items():
        candidates = groups.get(group, [])
        old = {slot['uid'] for slot in target_slots}
        if len(candidates) < len(target_slots) or not old.issubset({uid for uid, _score in candidates}):
            return _failure('unsupported_layout', '기존 슬롯을 채울 호환 소자가 부족합니다.')
        scores = dict(candidates)
        # Pick the highest-scoring UIDs for this homogeneous frame/tier group.
        # Prefer already-equipped items on a tie, avoiding unnecessary swaps.
        winners = nsmallest(len(target_slots), candidates,
                         key=lambda x: (-x[1], x[0] not in old,
                                        (0, int(x[0])) if x[0].isdecimal() else (1, x[0])))
        chosen_uids = {uid for uid, _score in winners}
        # Keep each existing UID in its current slot whenever it remains among
        # the winners. Reordering already-optimal chips cannot increase the
        # sum of six captured attributes, and only confuses users.
        kept = old & chosen_uids
        new_candidates = [r for r in winners if r[0] not in kept]
        new_iter = iter(new_candidates)
        for slot in target_slots:
            old_uid = slot['uid']
            new_uid, new_score = (old_uid, scores[old_uid]) if old_uid in kept else next(new_iter)
            consumed.add(new_uid)
            proposed.append({'formation_position': slot['position'],
                             'frame_type': slot['frame_type'], 'slot_position': slot['slot_position'],
                             'old_uid': old_uid, 'new_uid': new_uid,
                             'old_score': scores[old_uid], 'new_score': new_score})
    changes = [r for r in proposed if r['old_uid'] != r['new_uid']]
    before = [sum(owned[r['old_uid']]['attributes'][i] for r in proposed) for i in range(6)]
    after = [sum(owned[r['new_uid']]['attributes'][i] for r in proposed) for i in range(6)]
    current_total = sum(r['old_score'] for r in proposed)
    suggested_total = sum(r['new_score'] for r in proposed)
    return {'status': 'ok', 'reason': '', 'changes': changes,
            'total_gain': suggested_total - current_total,
            'current_total': current_total, 'suggested_total': suggested_total,
            'current_attributes': before, 'suggested_attributes': after,
            'checked_slots': len(proposed), 'selected_formations': positions,
            'reused_uids': len(consumed), 'protected_uids': len(protected)}


def suggest_support_layout(document, reference, position, capacity_limit, *, weights=(1, 1, 1, 1, 1, 1)):
    """Exact single-formation normal-chip candidate under static capacity.

    Only observed frames are eligible. Other formations' UIDs and all special
    chips are protected. No damage/conditional-effect model is used.
    """
    checked = suggest_support_chips(document, reference, formation_positions=[position], weights=weights)
    if checked['status'] != 'ok':
        return checked
    if type(capacity_limit) is not int or not 0 <= capacity_limit <= 10000:
        return _failure('missing_capacity', '확인된 레벨 부하량 기준이 없습니다.')
    forms = document['sections']['support_formations']['formations']
    form = next(f for f in forms if f['position'] == position)
    current_cost = form.get('used_capacity')
    if type(current_cost) is not int or current_cost > capacity_limit or not form.get('frames'):
        return _failure('missing_capacity', '현재 프레임 및 사용 부하량을 확인할 수 없습니다.')
    owned = document['sections']['support_chips']['normal']
    slots = {(r['frame_type'], r['slot_position']): r for r in reference['support_slots']}
    models = {r['id']: r for r in reference['support_normal']}
    protected = {uid for f in forms if f['position'] != position for frame in f['frames'].values()
                 for uid in frame['slots'] if uid is not None}
    groups = defaultdict(list)
    for frame in form['frames'].values():
        for i, uid in enumerate(frame['slots'], 1):
            rule = slots[(frame['frame_id'], i)]
            groups[(frame['frame_id'], rule['chip_tier'], rule['capacity_cost'])].append((i, uid))
    if len({(frame,tier) for frame,tier,_ in groups}) != len(groups):
        return _failure('invalid_reference', '동일 등급 슬롯의 부하량이 일치하지 않습니다.')
    eligible = {}
    group_pairs = {k[:2] for k in groups}
    for uid, item in owned.items():
        if uid in protected or not isinstance(uid, str) or not uid or uid.strip() != uid:
            continue
        model_id = item.get('model_id')
        model = models.get(model_id) if type(model_id) is int else None
        attrs = item.get('attributes')
        if model and isinstance(attrs, list) and len(attrs) == 6 and all(type(v) is int and v >= 0 for v in attrs):
            key = (model['attribute_id'], model['chip_tier'])
            if key in group_pairs:
                eligible[uid] = {'group': key, 'attributes': attrs}
    return _solve_weighted_layout(groups, eligible, position, capacity_limit, current_cost, len(protected), weights)


def _solve_weighted_layout(groups, owned, position, capacity_limit, current_cost, protected_count, weights):
    """Solve a previously validated, formation-local candidate pool."""
    candidates = defaultdict(list)
    for uid, item in owned.items():
        candidates[item['group'][:2]].append((uid, sum(v*w for v,w in zip(item['attributes'],weights))))
    # Dynamic programming over capacity; for each homogeneous group top k is
    # optimal. Keep existing UIDs on ties and minimize slot edits secondarily.
    keys = sorted(groups)
    states = {0: (0, 0, ())}
    winners = {}
    for key in keys:
        frame, tier, cost = key
        old = {uid for _, uid in groups[key] if uid is not None}
        ranked = nsmallest(len(groups[key]), candidates[frame,tier], key=lambda r: (-r[1], r[0] not in old, r[0]))
        winners[key] = ranked
        options = [(0, 0, -len(old), 0)]
        score = kept = 0
        for count, (uid, value) in enumerate(ranked, 1):
            score += value
            kept += uid in old
            options.append((count*cost, score, -(max(count,len(old))-kept), count))
        updated = {}
        for used, (value, edits, picks) in states.items():
            for load, gain, delta, count in options:
                total = used + load
                if total > capacity_limit:
                    continue
                proposal = (value+gain, edits+delta, picks+(count,))
                if total not in updated or proposal[:2] > updated[total][:2]:
                    updated[total] = proposal
        states = updated
    used, (score, _edits, picks) = max(states.items(), key=lambda r: (r[1][0],r[1][1],-r[0]))
    changes = []
    before = [0]*6
    after = [0]*6
    for key, count in zip(keys,picks):
        frame, _tier, _cost = key
        old_slots = groups[key]
        chosen = {uid for uid,_ in winners[key][:count]}
        kept = chosen & {uid for _,uid in old_slots}
        remaining = iter(uid for uid,_ in winners[key][:count] if uid not in kept)
        # Prefer previously occupied slots to avoid spurious moves.
        for slot, old in sorted(old_slots, key=lambda r: (r[1] is None,r[0])):
            new = old if old in kept else next(remaining,None)
            for uid, totals in ((old,before),(new,after)):
                if uid is not None:
                    for i, v in enumerate(owned[uid]['attributes']):
                        totals[i] += v
            if new != old:
                changes.append({'formation_position':position,'frame_type':frame,'slot_position':slot,
                                'old_uid':old,'new_uid':new})
    current = sum(v*w for v,w in zip(before,weights))
    return {'status':'ok','reason':'','changes':changes,'current_total':current,'suggested_total':score,
            'total_gain':score-current,'current_capacity':current_cost,'suggested_capacity':used,
            'capacity_limit':capacity_limit,'current_attributes':before,'suggested_attributes':after,
            'checked_slots':sum(len(v) for v in groups.values()),'protected_uids':protected_count}
