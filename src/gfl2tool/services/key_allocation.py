"""Read-only, source-bounded physical key allocation previews.

The exporter stores physical common/combined keys in the same UID map.
Model type 2 is generally equip-able, whereas type 4 (bond/combined) is
unverified for general reassignment. Combined keys stay excluded by default.
No user data or game equipment is modified.
"""
from __future__ import annotations

from decimal import Decimal
from itertools import combinations
from math import comb
from typing import Callable

from .account_reference import index, instance_key_properties
from .equipment_planner import equipped_weapon, weapon_stats, doll_level_stats
from .part_allocation import expected_crit_index

ATTACK_RATIO = 'attack_ratio'
CRIT_INDEX = 'crit_index'
OBJECTIVES = {ATTACK_RATIO: '공격력 비율 합계 (잠정)', CRIT_INDEX: '치명 기대 지표 (잠정)'}
PROPERTY_FIELDS = ('2', '3', '5', '9', '10', '29', '30', '32')



def key_properties(payload, model_id, *, allow_combined=False):
    """PropertyData raw values; a missing or unknown field is not fabricated."""
    common = index(payload, 'common_key_properties')
    combined = index(payload, 'combined_key_properties') if allow_combined else {}
    row = common.get(model_id) or combined.get(model_id)
    return _decode_properties(row)


def _decode_properties(row):
    if not isinstance(row, dict) or not isinstance(row.get('property_raw'), dict):
        return None
    raw = row['property_raw']
    if any(k not in PROPERTY_FIELDS or type(v) is not int or v < 0 for k, v in raw.items()):
        return None
    return {k: (Decimal(raw.get(k, 0)) if k in ('2', '3', '5')
                else Decimal(raw.get(k, 0)) / 10) for k in PROPERTY_FIELDS}


def _baseline(payload, imported, doll_id, level, objective):
    if objective == ATTACK_RATIO:
        return {'attack': Decimal(1), 'ratio': Decimal(0), 'crit': Decimal(0), 'damage': Decimal(100)}
    doll = index(payload, 'doll_base_properties').get(doll_id)
    base = doll_level_stats(payload, doll_id, level)
    _uid, weapon = equipped_weapon(imported, doll_id)
    ws = weapon_stats(payload, weapon.get('item_id'), weapon.get('level')) if weapon else None
    if not doll or not base or not ws:
        return None
    props = doll.get('property_raw', {})
    if any(type(props.get(k)) is not int or props[k] < 0 for k in ('9', '10')):
        return None
    return {'attack': Decimal(base['attack'] + ws['fixed']['attack']),
            'ratio': ws['ratio']['attack'],
            'crit': Decimal(props['9']) / 10 + ws['crit'],
            'damage': Decimal(props['10']) / 10 + ws['crit_damage']}


def _panel_critical_base(context, original, cached):
    """Remove exactly the occupied ordinary keys from capture-bound raw totals.

    The emblem is a post-multiplier flat addition. Bond keys, parts and all
    other sources remain in the baseline. A missing input never becomes zero.
    """
    totals = context.get('calculated_panel') if isinstance(context, dict) else None
    fields = ('fixed', 'bonus_percent', 'emblem', 'attack', 'crit_rate', 'crit_damage')
    if not isinstance(totals, dict) or any(
            not isinstance(totals.get(k), Decimal) or not totals[k].is_finite() or totals[k] < 0
            for k in fields):
        return None
    if totals['attack'] != totals['fixed'] * (1 + totals['bonus_percent'] / 100) + totals['emblem']:
        return None
    if any(cached.get(uid) is None or cached[uid]['2'] != 0 for uid in original):
        return None
    base = {'attack': totals['fixed'], 'ratio': totals['bonus_percent'],
            'crit': totals['crit_rate'], 'damage': totals['crit_damage'], 'emblem': totals['emblem']}
    for field, code in (('ratio', '29'), ('crit', '9'), ('damage', '10')):
        base[field] -= sum((cached[uid][code] for uid in original), Decimal(0))
    if min(base.values()) < 0:
        return None
    if _crit_score_subset(original, cached, base) != expected_crit_index(
            totals['attack'], totals['crit_rate'], totals['crit_damage']):
        return None
    return base


def instance_score_properties(static_row, row, objective):
    """Only reject uncertainty that can influence the chosen objective."""
    fields = ('29',) if objective == ATTACK_RATIO else ('2', '29', '9', '10') if objective == CRIT_INDEX else ()
    # A modern type-4 key occupies its own doll-bound slot, never a common slot.
    if isinstance(row, dict) and str(row.get('key_type', '2')) != '2':
        return None
    values = instance_key_properties(static_row, row)
    if not fields or values is None or any(values[k] is None for k in fields):
        return None
    return {k: values[k] for k in fields}


def score_uids(payload, key_rows, uids, *, base, objective, allow_combined=False, cached=None):
    total = {k: Decimal(0) for k in PROPERTY_FIELDS}
    static = {**index(payload, 'common_key_properties'), **(index(payload, 'combined_key_properties') if allow_combined else {})} if cached is None else {}
    for uid in uids:
        row = key_rows.get(str(uid))
        model = row.get('key_id') if isinstance(row, dict) else None
        if cached is not None:
            props = cached.get(str(uid))
        elif isinstance(row, dict) and str(row.get('key_type', '2')) != '2':
            return None
        elif isinstance(row, dict) and 'evolution_observation_status' not in row:
            props = key_properties(payload, model, allow_combined=allow_combined)
        else:
            props = instance_score_properties(static.get(model), row, objective)
        if props is None:
            return None
        for k, v in props.items():
            total[k] += v
    if objective == ATTACK_RATIO:
        return total['29']
    if objective == CRIT_INDEX:
        attack = (base['attack'] + total['2']) * (1 + (base['ratio'] + total['29']) / 100) + base.get('emblem', Decimal(0))
        return expected_crit_index(attack, base['crit'] + total['9'], base['damage'] + total['10'])
    return None



def _shortlist_uids(valid, original, cached, objective, candidate_limit):
    """Deterministic bounded candidate search, with every equipped key retained.

    Critical expectation is non-linear: sorting exclusively by attack ratio
    can remove a high-crit/high-damage candidate before combinations are
    scored. Interleave independent attribute rankings and a singleton score
    ranking so a single axis cannot consume the entire search budget.
    This is still a heuristic when the pool is truncated.
    """
    candidates = sorted(set(valid))
    limit = max(len(original), candidate_limit)
    if len(candidates) <= limit:
        return candidates, False
    chosen = list(dict.fromkeys(str(uid) for uid in original))
    used = set(chosen)
    if objective == ATTACK_RATIO:
        rankings = [sorted(candidates, key=lambda uid: (-cached[uid]['29'], uid))]
    else:
        axes = ('2', '29', '9', '10')
        rankings = [sorted(candidates, key=lambda uid: (-cached[uid][axis], uid))
                    for axis in axes]
        # This proxy ranks individual keys only. The final combination still
        # uses the existing score_uids formula and may prefer mixed effects.
        rankings.append(sorted(candidates, key=lambda uid: (
            -(cached[uid]['2'] + cached[uid]['29'] + cached[uid]['9'] + cached[uid]['10']), uid)))
    positions = [0] * len(rankings)
    while len(chosen) < limit:
        progressed = False
        for i, ranking in enumerate(rankings):
            while positions[i] < len(ranking) and ranking[positions[i]] in used:
                positions[i] += 1
            if positions[i] < len(ranking):
                uid = ranking[positions[i]]
                chosen.append(uid)
                used.add(uid)
                progressed = True
                positions[i] += 1
                if len(chosen) >= limit:
                    break
        if not progressed:
            break
    return sorted(chosen), True


def _best_attack_ratio_subset(candidates, original, cached, slots):
    """Exact O(n log n) top-k by additive ratio, retaining equipped UIDs on ties.

    Equal-score proposals prefer the fewest replacements, then the smallest
    lexical UID tuple. A slot count can be zero only before this helper.
    """
    current = set(original)
    ranked = sorted(candidates, key=lambda uid: (-cached[uid]['29'],
                                                 uid not in current, uid))
    return tuple(sorted(ranked[:slots]))


def _crit_score_subset(candidates, cached, base):
    """Evaluate the same provisional equation as score_uids, without reindexing.

    Only these four static properties affect CRIT_INDEX; their values are
    already decoded to Decimal and kept in the same units as score_uids.
    """
    attack = base['attack'] + sum((cached[uid]['2'] for uid in candidates), Decimal(0))
    ratio = base['ratio'] + sum((cached[uid]['29'] for uid in candidates), Decimal(0))
    crit = base['crit'] + sum((cached[uid]['9'] for uid in candidates), Decimal(0))
    damage = base['damage'] + sum((cached[uid]['10'] for uid in candidates), Decimal(0))
    attack = attack * (1 + ratio / 100) + base.get('emblem', Decimal(0))
    return expected_crit_index(attack, crit, damage)


def key_owner_compatible(row, owner, *, allow_absent_detached=False):
    """Check V35 reverse ownership without changing legacy CSV semantics.

    owner=None denotes a free candidate, not an unknown owner. Slot-only
    evidence can corroborate an existing forward claim if the reverse field
    is absent, but cannot prove a free key or override an explicit zero.
    """
    if not isinstance(row, dict):
        return False
    if 'owner_link' not in row:
        return True  # older imported equipment has no independent evidence
    link = row['owner_link']
    if not isinstance(link, dict):
        return False
    status = link.get('reference_status')
    present, observed = link.get('owner_field_present'), link.get('owner_doll_id')
    if owner is None:
        return status == 'detached' and ((present == '1' and observed == '0')
                or (allow_absent_detached and present == '0' and observed == ''))
    return ((status == 'verified' and present == '1' and observed == str(owner))
            or (status == 'slot_only' and present == '0' and observed == ''))


def allocate_keys(payload, imported, ordered_dolls, *, objective=ATTACK_RATIO,
                  include_combined=False, allow_reassign=False, fill_empty=False,
                  candidate_limit=36, panel_contexts=None, should_cancel: Callable[[], bool] | None = None,
                  on_progress: Callable[[dict], None] | None = None):
    """Greedy priority assignment without duplicate UIDs or persistent writes.

    Default: other characters' equipped keys cannot be stolen. Only the
    existing number of occupied key slots is considered. Optional reassignment
    is an explicit what-if, and may reduce a lower-priority doll's score.
    """
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    result = {'rows': [], 'skipped': [], 'changed': 0, 'reason': '',
              'unbound_count': 0, 'included_combined': bool(include_combined),
              'allow_reassign': bool(allow_reassign)}
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    from gf2_account_import.reference_data import current
    modern = (payload.get('panel_reference_sha256') == VALIDATED_PANEL_REFERENCE
              and current().sha256 == VALIDATED_PANEL_REFERENCE)
    if modern and (include_combined or (objective == CRIT_INDEX and (
            not isinstance(panel_contexts, dict) or allow_reassign or fill_empty))):
        result['reason'] = '최신 공용키 치명 기대 계산은 검증된 전체 기준과 기존 장착 슬롯이 필요합니다.'
        return result
    if (not modern and payload.get('source_table_version') != '1212770') or objective not in OBJECTIVES:
        result['reason'] = '지원하는 정적 기준 또는 평가 기준이 아닙니다.'
        return result
    if not payload.get('common_key_properties'):
        result['reason'] = '공용키 정적 능력치 정의가 없습니다.'
        return result
    doll_rows = imported.get('dolls')
    keys = imported.get('common_keys_by_uid')
    if not isinstance(doll_rows, dict) or not isinstance(keys, dict):
        result['reason'] = '기존 CSV의 키 개체 UID 연결이 필요합니다.'
        return result
    if not isinstance(ordered_dolls, list) or any(
            type(x) is not tuple or len(x) != 2 or type(x[0]) is not int or type(x[1]) is not int
            for x in ordered_dolls):
        result['reason'] = '인형 ID 및 레벨 목록 오류'
        return result
    ordered = list(dict.fromkeys(did for did, _ in ordered_dolls))
    if len(ordered) != len(ordered_dolls):
        result['reason'] = '인형 중복 배정 요청'
        return result
    current = {}
    original_owners = {}
    for did_text, row in doll_rows.items():
        if not isinstance(row, dict) or row.get('common_uids_observed') is False or not isinstance(row.get('common_key_uids'), list):
            continue
        try:
            did = int(did_text)
        except (TypeError, ValueError):
            continue
        uids = tuple(str(uid) for uid in row['common_key_uids'])
        if len(uids) > 3 or len(set(uids)) != len(uids):
            result['reason'] = f'인형 {did}: 키 장착 수량 또는 중복 오류'
            return result
        for uid in uids:
            if uid in original_owners:
                result['reason'] = '한 개체 키를 여러 인형에 동시 장착한 기록'
                return result
            original_owners[uid] = did
        current[did] = uids
    if any(uid not in keys for uid in original_owners):
        result['reason'] = '장착 키 UID가 보유 키 목록에 없습니다.'
        return result
    if any(not key_owner_compatible(keys[uid], did) for uid, did in original_owners.items()):
        result['reason'] = '공용키 장착 연결이 계정 기록과 일치하지 않습니다.'
        return result
    allow_absent = modern and payload.get('capture_complete_key_owners') is True
    usable_free = {uid for uid, row in keys.items() if uid not in original_owners
                   and str(row.get('key_type', '2')) == '2'
                   and key_owner_compatible(row, None, allow_absent_detached=allow_absent)}
    # Static tables and per-UID stat vectors must be built once. Building the
    # 158+65-row index inside each combination is prohibitively slow on a real
    # 61-doll account (hundreds of thousands of combinations).
    static_models = {**index(payload, 'common_key_properties'),
                     **(index(payload, 'combined_key_properties') if include_combined else {})}
    cached = {str(uid): instance_score_properties(static_models.get(row.get('key_id')), row, objective)
              for uid, row in keys.items() if isinstance(row, dict)}
    if modern and objective == CRIT_INDEX:
        # Current validated catalog has no ordinary flat attack keys. Do not
        # introduce a candidate the panel rebase cannot represent.
        cached = {uid: props if props is not None and props['2'] == 0 else None
                  for uid, props in cached.items()}
    result['unbound_count'] = len(usable_free)
    # In transfer mode we temporarily free all selected dolls' keys. Keys on
    # nonselected dolls remain protected in both modes.
    eligible = set()
    if allow_reassign:
        for did, level in ordered_dolls:
            original = current.get(did)
            if original is None or (not original and not fill_empty):
                continue
            base = _baseline(payload, imported, did, level, objective)
            if base is not None and score_uids(payload, keys, original, base=base, objective=objective, cached=cached) is not None:
                eligible.add(did)
        # A skipped doll retains its original loadout. Never lend its keys.
        usable_free |= {uid for uid, did in original_owners.items() if did in eligible}
    for member_index, (did, level) in enumerate(ordered_dolls, 1):
        def report(done=0, total=1, detail='준비', unit='작업'):
            if on_progress:
                on_progress({'member_index': member_index, 'member_total': len(ordered_dolls),
                             'work_done': done, 'work_total': total,
                             'work_unit': unit, 'detail': detail})
        report()
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        row = doll_rows.get(str(did))
        if not isinstance(row, dict) or did not in current:
            result['skipped'].append({'doll_id': did, 'reason': 'CSV에 별도 장착 키 기록 없음'})
            continue
        original = current[did]
        slots = 3 if fill_empty else len(original)
        if slots == 0:
            result['skipped'].append({'doll_id': did, 'reason': '장착 기록이 없는 슬롯은 자동 생성하지 않음'})
            continue
        if len(original) > slots:
            result['skipped'].append({'doll_id': did, 'reason': '슬롯 수 오류'})
            continue
        full_panel = modern and objective == CRIT_INDEX
        base = (_panel_critical_base(panel_contexts.get(did), original, cached) if full_panel
                else _baseline(payload, imported, did, level, objective))
        if base is None:
            result['skipped'].append({'doll_id': did, 'reason': '전체 공격력·치명타 기준 부족' if full_panel else '인형/무기/치명타 기준 부족'})
            if allow_reassign:
                usable_free.difference_update(original)
            continue
        before = score_uids(payload, keys, original, base=base, objective=objective,
                            allow_combined=include_combined, cached=cached)
        if before is None:
            result['skipped'].append({'doll_id': did, 'reason': '현재 장착한 키 중 정적 수치 미확인'})
            if allow_reassign:
                usable_free.difference_update(original)
            continue
        available = (usable_free | set(original)) if not allow_reassign else set(usable_free)
        valid = []
        for uid in available:
            row_key = keys.get(uid)
            model = row_key.get('key_id') if isinstance(row_key, dict) else None
            if cached.get(str(uid)) is None:
                continue
            # Bond/combined keys are doll-linked in the static catalog. This
            # numeric pattern is used only as a conservative restriction.
            if type(model) is int and 911000 <= model <= 911999 and model != 910000 + did:
                continue
            valid.append(uid)
        if not allow_reassign and not set(original).issubset(valid):
            result['skipped'].append({'doll_id': did, 'reason': '현재 장착 키가 사용 가능한 후보에서 제외됨'})
            if allow_reassign:
                usable_free.difference_update(original)
            continue
        full_candidate_count = len(valid)
        # The attack-ratio objective is additive: selecting the true top-k
        # costs O(n log n), even for a large inventory. Shortlisting only
        # before that selection can silently discard a better free UID when
        # candidate_limit is as small as the occupied slot count.
        if objective == ATTACK_RATIO:
            valid, candidate_limited = sorted(set(valid)), False
        else:
            valid, candidate_limited = _shortlist_uids(valid, original, cached, objective, candidate_limit)
        if len(valid) < slots:
            result['skipped'].append({'doll_id': did, 'reason': '필요한 수의 키 후보 부족'})
            if allow_reassign:
                usable_free.difference_update(original)
            continue
        # The attack ratio objective is additive, so top-k is exact and avoids
        # thousands of redundant combinations on real 200+ UID accounts.
        # A higher-priority doll may already have taken an original key.
        # Such a baseline cannot be kept as a feasible proposed assignment.
        original_feasible = len(original) == slots and set(original).issubset(valid)
        best_keys = tuple(original) if original_feasible else ()
        best_score = before if original_feasible else None
        best_changes = 0
        potential_combinations = comb(len(valid), slots)
        if objective == ATTACK_RATIO:
            report(0, 1, '상위 후보 선택', '선택')
            proposed = _best_attack_ratio_subset(valid, original, cached, slots)
            value = sum((cached[uid]['29'] for uid in proposed), Decimal(0))
            changes = len(set(proposed) - set(original))
            if best_score is None or value > best_score or (value == best_score and changes < best_changes):
                best_keys, best_score, best_changes = proposed, value, changes
            search_mode = 'exact_topk'
            report(1, 1, '상위 후보 선택', '선택')
        else:
            # Critical expectation is not additive. Exhaustively evaluate all
            # combinations within the bounded candidate shortlist, using
            # decoded immutable per-UID stat vectors.
            report(0, potential_combinations, '치명 조합 탐색', '조합')
            for evaluated, proposed in enumerate(combinations(valid, slots)):
                if on_progress and evaluated and evaluated % 256 == 0:
                    report(evaluated, potential_combinations, '치명 조합 탐색', '조합')
                if should_cancel and evaluated % 128 == 0 and should_cancel():
                    raise RuntimeError('계산 취소')
                value = _crit_score_subset(proposed, cached, base)
                changes = len(set(proposed) - set(original))
                if best_score is None or value > best_score or (value == best_score and changes < best_changes):
                    best_keys, best_score, best_changes = proposed, value, changes
            report(potential_combinations, potential_combinations, '치명 조합 탐색', '조합')
            search_mode = 'shortlisted_exhaustive' if candidate_limited else 'exhaustive'
        # Do not create a worse proposal without explicit transfer mode.
        if best_score is None:
            raise ValueError('유효한 키 조합을 선택하지 못했습니다.')
        if best_score < before and not allow_reassign:
            best_keys, best_score, best_changes = original, before, 0
        usable_free.difference_update(best_keys)
        if not allow_reassign:
            usable_free.update(set(original) - set(best_keys))
        result['changed'] += best_changes
        result['rows'].append({'doll_id': did, 'before': before, 'after': best_score,
                               'gain': best_score-before, 'old_uids':list(original),
                               'new_uids':list(best_keys), 'changes':best_changes,
                               'criterion':objective, 'calculated_basis': full_panel,
                               'candidate_pool_size':full_candidate_count,
                               'searched_candidates':len(valid),
                               'candidate_limited':candidate_limited,
                               'search_mode':search_mode,
                               'candidate_combinations':potential_combinations})
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    # Include the unchanged loadout of every omitted/skipped doll. A partial
    # transfer that takes a key from a skipped doll is not a valid plan.
    replaced = {row['doll_id'] for row in result['rows']}
    assigned = [uid for row in result['rows'] for uid in row['new_uids']]
    assigned.extend(uid for did, uids in current.items() if did not in replaced for uid in uids)
    if len(assigned) != len(set(assigned)):
        result['reason'] = '중복 키 UID가 발견되어 추천이 중단됐습니다.'
        result['rows'] = []
        result['changed'] = 0
    return result
