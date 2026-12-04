"""Priority allocation of existing weapon slots; no writes or game mutations."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from math import prod
import re
from typing import Callable

from .account_reference import index, core_stats, doll_level_stats, promotion_stats, helix_contribution, common_key_contribution
from .equipment_planner import (
    TABLE_VERSION, OBJECTIVES, _int, _mapping, equipped_weapon, weapon_parts,
    weapon_stats, objective_value, contribution_summary, known_part_values,
)

ATTACK_ESTIMATE = 0
CRIT_EXPECTATION = -1
ALLOCATION_OBJECTIVES = {ATTACK_ESTIMATE: '종합 공격력', CRIT_EXPECTATION: '치명 기대 지표', **OBJECTIVES}
ZERO = Decimal(0)
# Use exact search for bounded critical scenarios, keeping the existing beam
# limit for larger inventories. This is a computation budget, not a game rule.
CRIT_EXACT_COMBINATION_LIMIT = 20000
CRIT_BEAM_WIDTH = 64


def _decimal(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('추가 공격력 수치 오류') from None
    if not result.is_finite() or abs(result) > 100000:
        raise ValueError('추가 공격력 수치 범위 오류')
    return result


def _vector(row, objective, assume_calibration=False):
    if objective == ATTACK_ESTIMATE:
        return objective_value(row, 1, assume_calibration=assume_calibration), objective_value(row, 29, assume_calibration=assume_calibration)
    return objective_value(row, objective, assume_calibration=assume_calibration), ZERO


def _known_vector(row, objective, assume_calibration=False):
    a, b = _vector(row, objective, assume_calibration)
    known, _ = known_part_values(row, assume_calibration=assume_calibration)
    first = 1 if objective == ATTACK_ESTIMATE else objective
    return (a if a is not None else known[first], b if b is not None else known[29])


def _frontier(states, should_cancel=None):
    """Pareto-prune (flat, ratio, changes, ordered choices).

    Dominated sums cannot improve a monotonic attack objective. Preserve fewer
    changes and deterministic UIDs for identical sums. Each slot's candidate
    IDs are disjoint, so this pruning is safe for the remaining slots.
    """
    best_by_sum = {}
    for evaluated, state in enumerate(states):
        if should_cancel and evaluated % 128 == 0 and should_cancel():
            raise RuntimeError('계산 취소')
        key = state[:2]
        existing = best_by_sum.get(key)
        if existing is None or state[2:] < existing[2:]:
            best_by_sum[key] = state
    high = None
    result = []
    for state in sorted(best_by_sum.values(), key=lambda s: (-s[0], -s[1], s[2], s[3])):
        if high is None or state[1] > high:
            result.append(state)
            high = state[1]
    return result


def _context_bonuses(payload, imported, did, context):
    result={k:ZERO for k in ('2','3','5','9','10','29','30','32')}
    if context.get('helix_nodes',0):
        h=helix_contribution(payload,did,context['helix_nodes'])
        if h is None:
            return None
        for k,v in h.items():
            result[k]+=v
    if context.get('assume_common_keys',False):
        h=common_key_contribution(payload,imported,did)
        if h is None:
            return None
        for k,v in h.items():
            result[k]+=v
    return result


def _measured_attack_base(imported, did, level, weapon, context):
    """Use current measured full-panel subtotals, never a partial sum as zero.

    The caller attests that the observations describe the imported equipment.
    Equality validates the arithmetic for that observation, not every game rule.
    Only explicitly scored, currently mounted parts are subtracted; all other
    contributions remain in the measured baseline.
    """
    automatic = 'calculated_panel' in context
    measured = context['calculated_panel'] if automatic else context['measured_panel']
    required = {'fixed', 'bonus_percent', 'emblem', 'attack'}
    optional = {'crit_rate', 'crit_damage'}
    if (not isinstance(measured, dict) or not required <= measured.keys()
            or measured.keys() - required - optional
            or bool('crit_rate' in measured) != bool('crit_damage' in measured)):
        raise ValueError('실측 기준: 공격 고정값·보너스·엠블럼·최종 공격력 필요')
    if any(not re.fullmatch(r'[0-9]{1,9}(?:\.[0-9]{1,6})?', str(value)) for value in measured.values()):
        raise ValueError('실측 수치는 숫자만 입력하세요 (소수점 이하 최대 6자리).')
    vals = {key: _decimal(value) for key, value in measured.items()}
    if min(vals.values()) < 0:
        raise ValueError('실측 능력치는 음수일 수 없습니다.')
    if vals['fixed'] * (1 + vals['bonus_percent'] / 100) + vals['emblem'] != vals['attack']:
        raise ValueError('실측 공격력과 구성값 합산 불일치')
    uid, equipped = equipped_weapon(imported, did)
    if not uid or equipped != weapon:
        raise ValueError('실측 기준의 장착 무기 불일치')
    parts = weapon_parts(imported, uid)
    if not parts:
        raise ValueError('실측 기준의 장착 파츠 없음')
    def subtotal(code):
        values = [objective_value(row, code) for _, row in parts]
        return None if None in values else sum(values, ZERO)
    flat, bonus = subtotal(1), subtotal(29)
    if flat is None or bonus is None:
        raise ValueError('장착 파츠 공격력·공격 보너스 미확인: 실측 기준 분리 불가')
    fixed = vals['fixed'] - flat
    ratio = vals['bonus_percent'] - bonus
    if min(fixed, ratio) < 0:
        raise ValueError('실측 기준이 장착 파츠 합계보다 작습니다.')
    meta = {'measured_panel': not automatic, 'calculated_panel': automatic, 'crit_rate': None, 'crit_damage': None}
    if optional <= vals.keys():
        crit, damage = subtotal(9), subtotal(10)
        # A displayed capped critical rate cannot establish the uncapped total.
        if (automatic or vals['crit_rate'] < 100) and crit is not None and damage is not None:
            meta['crit_rate'] = vals['crit_rate'] - crit
            meta['crit_damage'] = vals['crit_damage'] - damage
    return fixed, ratio, vals['emblem'], meta


def _critical_base(payload, did, weapon_model, context, base):
    if base[3].get('measured_panel') or base[3].get('calculated_panel'):
        rate, damage = base[3]['crit_rate'], base[3]['crit_damage']
        if rate is None or damage is None or rate < 0 or damage < 100:
            raise ValueError('실측 치명타·치명타 피해 기준 미확인 또는 불일치')
        return rate, damage
    doll = index(payload, 'doll_base_properties').get(did, {}).get('property_raw', {})
    weapon = weapon_model.get('property_raw', {})
    if any(type(doll.get(k)) is not int or doll[k] < 0 for k in ('9','10')):
        raise ValueError('기본 치명률·치명타 피해 기준 없음')
    if any(type(weapon.get(k, 0)) is not int or weapon.get(k, 0) < 0 for k in ('9','10')):
        raise ValueError('무기 치명타 기준 없음')
    rate = Decimal(doll['9'] + weapon.get('9',0)) / 10 + _decimal(context.get('additional_crit',0)) + base[3]['9']
    damage = Decimal(doll['10'] + weapon.get('10',0)) / 10 + _decimal(context.get('additional_crit_damage',0)) + base[3]['10']
    if damage < 100:
        raise ValueError('치명타 배율은 100% 이상이어야 합니다.')
    return rate, damage


def uses_modern_part_observations(imported):
    # ImportedEquipmentStore.load strips the embedded archive metadata; its
    # per-doll projection retains the observed common-key vector marker.
    return ('v35_snapshot' in imported or any(
        isinstance(row, dict) and 'common_uids_observed' in row
        for row in _mapping(imported, 'dolls').values()))


def _attack_base(payload, imported, did, level, weapon, context):
    if 'calculated_panel' in context or 'measured_panel' in context:
        return _measured_attack_base(imported, did, level, weapon, context)
    if uses_modern_part_observations(imported):
        raise ValueError('전체 실측 공격력 기준 필요: 부분 합산으로 종합 추천하지 않습니다.')
    base = doll_level_stats(payload, did, level)
    wpn = weapon_stats(payload, _int(weapon.get('item_id')), _int(weapon.get('level')))
    if not base or not wpn:
        return None
    core_level = context.get('core_level', 0)
    if type(core_level) is not int or not 0 <= core_level <= 60:
        raise ValueError('코어 레벨 범위 오류')
    core = core_stats(payload, did, core_level) if core_level else None
    if core_level and not core:
        return None
    fixed = Decimal(base['attack']) + Decimal(wpn['fixed']['attack'])
    if core:
        fixed += Decimal(core['attack'])
    promotion_stage = context.get('promotion_stage', 0)
    if promotion_stage:
        promo = promotion_stats(payload, did, level, promotion_stage)
        if promo is None:
            return None
        fixed += Decimal(promo['fixed']['attack'])
    bonuses = _context_bonuses(payload, imported, did, context)
    if bonuses is None:
        return None
    fixed += bonuses['2']
    fixed += _decimal(context.get('additional_fixed', 0))
    ratio = wpn['ratio']['attack'] + bonuses['29'] + _decimal(context.get('additional_percent', 0))
    emblem = Decimal(contribution_summary(payload, imported, did, level)['emblem'].get('attack', 0))
    if fixed < 0 or ratio < -100:
        raise ValueError('고정 공격력 또는 비율 배율이 음수입니다.')
    return fixed, ratio, emblem, bonuses


def _recommends(payload, imported, did, level, weapon, current, pool, objective, context,
                include_locked, include_unknown_state, include_other_models, assume_calibration,
                should_cancel=None, on_progress=None):
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    models = index(payload, 'part_models')
    types = index(payload, 'part_types')
    weapon_model = index(payload, 'weapon_models').get(_int(weapon.get('item_id')))
    if not weapon_model or not current:
        return None, '현재 장착 슬롯 또는 무기 기준 없음'
    if ('measured_panel' in context or 'calculated_panel' in context) and assume_calibration and objective in (ATTACK_ESTIMATE, CRIT_EXPECTATION):
        return None, '실측 기준에는 교정량 가설을 사용할 수 없습니다.'
    base = _attack_base(payload, imported, did, level, weapon, context) if objective in (ATTACK_ESTIMATE, CRIT_EXPECTATION) else (ZERO, ZERO, ZERO, {})
    if base is None:
        return None, '공격력 계산 기준 없음'
    fixed, ratio, emblem, bonuses = base
    if bonuses.get('calculated_panel') and include_other_models:
        return None, '전체 능력치 기준에서는 동일 모델·세트만 교체 가능'
    if objective == CRIT_EXPECTATION:
        return _recommend_crit(payload, did, weapon_model, current, pool, context, base,
                               models, types, include_locked, include_unknown_state, include_other_models, assume_calibration,
                               should_cancel, on_progress)
    groups = set()
    slots = []
    before = [ZERO, ZERO]
    frozen = 0
    unknown = 0
    # Retain each current slot, even if its state is excluded or its value is
    # unknown. Other dolls' current items are never available here.
    for uid, row in sorted(current, key=lambda pair: pair[0]):
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        part_id = _int(row.get('part_id'))
        effect = _int(row.get('effect_id'))
        part = models.get(part_id, {})
        type_id = part.get('part_type_id')
        typ = types.get(type_id, {})
        slot = typ.get('slot_type_raw')
        if not slot or slot in groups or typ.get('weapon_type_id') != weapon_model.get('weapon_type_id'):
            return None, '현재 파츠 슬롯/무기 유형 미확인'
        groups.add(slot)
        old = _vector(row, objective, assume_calibration)
        if objective == ATTACK_ESTIMATE and None in old:
            return None, '장착 파츠 공격력·공격 보너스 미확인: 정확한 비교 불가'
        a, b = _known_vector(row, objective, assume_calibration)
        before[0] += a
        before[1] += b
        choices = [(a, b, 0, (uid,))]
        if None in old:
            # An undetermined current value cannot be replaced safely.
            frozen += 1
        else:
            for evaluated, (candidate_uid, candidate) in enumerate(pool.items()):
                if should_cancel and evaluated % 128 == 0 and should_cancel():
                    raise RuntimeError('계산 취소')
                if include_other_models:
                    if models.get(_int(candidate.get('part_id')), {}).get('part_type_id') != type_id:
                        continue
                elif (effect is None or _int(candidate.get('part_id')) != part_id
                      or _int(candidate.get('effect_id')) != effect):
                    continue
                state = _int(candidate.get('state_raw'))
                if state != 0 and not (state == 1 and include_locked) and not (state in (2, 3) and include_unknown_state):
                    continue
                ca, cb = _vector(candidate, objective, assume_calibration)
                if ca is None or cb is None:
                    unknown += 1
                    continue
                choices.append((ca, cb, 1, (candidate_uid,)))
        slots.append((uid, typ.get('name_ko') or str(part_id), _frontier(choices, should_cancel)))
    states = [(ZERO, ZERO, 0, ())]
    for _, _, choices in slots:
        states = _frontier(((a+ca, b+cb, changes+cc, ids+ci)
                            for a,b,changes,ids in states for ca,cb,cc,ci in choices),
                           should_cancel)
    def score(a,b):
        return (fixed+a)*(1+(ratio+b)/100)+emblem if objective == ATTACK_ESTIMATE else a
    first = score(*before)
    best_value = max(score(a,b) for a,b,_,_ in states)
    # Keep all existing items if no improvement; some may have excluded states.
    best = min((s for s in states if score(s[0],s[1]) == best_value), key=lambda s:(s[2],s[3]))
    if best_value <= first:
        best = (*before, 0, tuple(uid for uid,_,_ in slots))
        best_value = first
    rows = []
    current_map = dict(current)
    for (old, name, _), new in zip(slots,best[3]):
        candidate = current_map[old] if new == old else pool[new]
        rows.append({'slot_name':name, 'old_uid':old, 'new_uid':new,
                     'same_model_effect': all(_int(candidate.get(k)) == _int(current_map[old].get(k)) for k in ('part_id','effect_id'))})
    return {'doll_id':did, 'before':first, 'after':best_value, 'gain':best_value-first,
            'before_fixed':before[0], 'before_percent':before[1], 'after_fixed':best[0], 'after_percent':best[1],
            'frozen_slots':frozen, 'unknown_candidates':unknown, 'rows':rows,
            'estimate':objective == ATTACK_ESTIMATE, 'measured_basis':bool(bonuses.get('measured_panel')), 'calculated_basis':bool(bonuses.get('calculated_panel')), 'tradeoff':objective == ATTACK_ESTIMATE and (best[0]<before[0] or best[1]<before[1]), 'core_level':context.get('core_level',0), 'promotion_stage':context.get('promotion_stage',0),
            'additional_fixed':context.get('additional_fixed',0), 'additional_percent':context.get('additional_percent',0)}, ''



def expected_crit_index(attack, crit_rate, crit_damage):
    """Hypothetical expectation; damage is total critical multiplier in percent."""
    rate = min(Decimal(100), max(ZERO, crit_rate)) / 100
    return attack * (1 + rate * (crit_damage / 100 - 1))


def _beam_critical_states(states, choices, old_uid, remaining, score, should_cancel=None, on_progress=None):
    """Keep only the best 64 distinct vectors while streaming beam expansion.

    Equivalent to deduplicating *all* next states by their four-stat vector,
    retaining the fewest changes/lowest UID sequence per vector, then sorting
    by hypothetical score. Memory is O(beam width), not O(beam * candidates).
    This is still a heuristic for the complete multi-slot search.
    """
    best_by_vector = {}
    worst_vector = None
    worst_rank = None
    def rank(state):
        vector, changes, uids = state
        return (-score(tuple(a + b for a, b in zip(vector, remaining))), changes, uids)

    total_work = len(states) * len(choices)
    if on_progress:
        on_progress(0, total_work)
    for evaluated_state, (accum, changes, ids) in enumerate(states):
        if on_progress and evaluated_state and evaluated_state % 8 == 0:
            on_progress(evaluated_state * len(choices), total_work)
        if should_cancel and evaluated_state % 16 == 0 and should_cancel():
            raise RuntimeError('계산 취소')
        for evaluated_choice, (vector, cid) in enumerate(choices):
            if should_cancel and evaluated_choice % 128 == 0 and should_cancel():
                raise RuntimeError('계산 취소')
            total = tuple(a + b for a, b in zip(accum, vector))
            item = (total, changes + (cid != old_uid), ids + (cid,))
            previous = best_by_vector.get(total)
            if previous is not None:
                if item[1:] < previous[1:]:
                    best_by_vector[total] = item
                    if total == worst_vector:
                        worst_rank = None
                continue
            if len(best_by_vector) < CRIT_BEAM_WIDTH:
                best_by_vector[total] = item
                worst_rank = None
                continue
            if worst_rank is None:
                worst_vector = max(best_by_vector, key=lambda key: rank(best_by_vector[key]))
                worst_rank = rank(best_by_vector[worst_vector])
            if rank(item) < worst_rank:
                del best_by_vector[worst_vector]
                best_by_vector[total] = item
                worst_rank = None
    if on_progress:
        on_progress(total_work, total_work)
    return sorted(best_by_vector.values(), key=rank)


def _recommend_crit(payload, did, weapon_model, current, pool, context, base,
                    models, types, include_locked, include_unknown_state, include_other_models,
                    assume_calibration, should_cancel=None, on_progress=None):
    try:
        rate, damage = _critical_base(payload, did, weapon_model, context, base)
    except ValueError as exc:
        return None, str(exc)
    fixed, ratio, emblem, bonuses = base
    def score(v):
        a,b,c,d = v
        return expected_crit_index((fixed+a)*(1+(ratio+b)/100)+emblem, rate+c, damage+d)
    def vector(row):
        return tuple(objective_value(row, code, assume_calibration=assume_calibration) for code in (1,29,9,10))
    def add(a,b):
        return tuple(x+y for x,y in zip(a,b))
    baseline = (ZERO,)*4
    slots, seen = [], set()
    frozen, unknown = 0, 0
    for uid,row in sorted(current):
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        part_id = _int(row.get('part_id'))
        effect = _int(row.get('effect_id'))
        type_id = models.get(part_id,{}).get('part_type_id')
        typ = types.get(type_id,{})
        slot = typ.get('slot_type_raw')
        if not slot or slot in seen or typ.get('weapon_type_id') != weapon_model.get('weapon_type_id'):
            return None, '현재 파츠 슬롯/무기 유형 미확인'
        seen.add(slot)
        v = vector(row)
        if None in v:
            return None, '장착 파츠 공격력·치명 능력치 미확인: 정확한 비교 불가'
        old = v
        baseline = add(baseline,old)
        choices = [(old,uid)]
        for evaluated, (cid,candidate) in enumerate(pool.items()):
            if should_cancel and evaluated % 128 == 0 and should_cancel():
                raise RuntimeError('계산 취소')
            if include_other_models:
                if models.get(_int(candidate.get('part_id')),{}).get('part_type_id') != type_id:
                    continue
            elif effect is None or _int(candidate.get('part_id')) != part_id or _int(candidate.get('effect_id')) != effect:
                continue
            state = _int(candidate.get('state_raw'))
            if state != 0 and not (state == 1 and include_locked) and not (state in (2,3) and include_unknown_state):
                continue
            cv = vector(candidate)
            if None in cv:
                unknown += 1
                continue
            choices.append((cv,cid))
        slots.append((uid,typ.get('name_ko') or str(part_id),old,choices))
    possible_combinations = prod(len(choices) for _, _, _, choices in slots)
    exact = possible_combinations <= CRIT_EXACT_COMBINATION_LIMIT
    # For small inputs, never prune: the highest tentative score is then
    # certified against all listed physical candidates. For larger inputs use
    # the existing deterministic beam heuristic, never claim global optimality.
    states = [((ZERO,) * 4, 0, ())]
    remaining = baseline
    for slot_index, (uid, _, old, choices) in enumerate(slots, 1):
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        remaining = tuple(x-y for x, y in zip(remaining, old))
        if exact:
            candidates = {}
            work_total = len(states) * len(choices)
            if on_progress:
                on_progress({'detail': f'슬롯 {slot_index}/{len(slots)} · 전수탐색',
                             'work_done': 0, 'work_total': work_total, 'work_unit': '조합'})
            for evaluated_state, (accum, changes, ids) in enumerate(states):
                if on_progress and evaluated_state and evaluated_state % 8 == 0:
                    on_progress({'detail': f'슬롯 {slot_index}/{len(slots)} · 전수탐색',
                                 'work_done': evaluated_state * len(choices),
                                 'work_total': work_total, 'work_unit': '조합'})
                if should_cancel and evaluated_state % 16 == 0 and should_cancel():
                    raise RuntimeError('계산 취소')
                for evaluated_choice, (vector, cid) in enumerate(choices):
                    if should_cancel and evaluated_choice % 128 == 0 and should_cancel():
                        raise RuntimeError('계산 취소')
                    total = add(accum, vector)
                    item = (total, changes + (cid != uid), ids + (cid,))
                    if total not in candidates or item[1:] < candidates[total][1:]:
                        candidates[total] = item
            states = list(candidates.values())
            if on_progress:
                on_progress({'detail': f'슬롯 {slot_index}/{len(slots)} · 전수탐색',
                             'work_done': work_total, 'work_total': work_total, 'work_unit': '조합'})
        else:
            detail = f'슬롯 {slot_index}/{len(slots)} · 제한 탐색'
            def beam_progress(done, total):
                if on_progress:
                    on_progress({'detail': detail, 'work_done': done,
                                 'work_total': total, 'work_unit': '조합'})
            states = _beam_critical_states(states, choices, uid, remaining, score,
                                           should_cancel, beam_progress if on_progress else None)
    best=min(states,key=lambda s:(-score(s[0]),s[1],s[2]))
    before=score(baseline)
    if score(best[0])<=before:
        best=(baseline,0,tuple(s[0] for s in slots))
    after = score(best[0])
    current_map = dict(current)
    rows=[]
    for (old,name,_,_),new in zip(slots,best[2]):
        candidate=current_map[old] if new==old else pool[new]
        rows.append({'slot_name':name,'old_uid':old,'new_uid':new,'same_model_effect':all(_int(candidate.get(k))==_int(current_map[old].get(k)) for k in ('part_id','effect_id'))})
    return {'doll_id':did,'before':before,'after':after,'gain':after-before,'rows':rows,
            'estimate':True,'crit_estimate':True,'measured_basis':bool(bonuses.get('measured_panel')), 'calculated_basis':bool(bonuses.get('calculated_panel')),'frozen_slots':frozen,'unknown_candidates':unknown,
            'search_mode':'exhaustive' if exact else 'beam',
            'possible_combinations':possible_combinations,
            'before_fixed':baseline[0],'before_percent':baseline[1],'after_fixed':best[0][0],'after_percent':best[0][1],
            'before_crit':rate+baseline[2],'after_crit':rate+best[0][2],
            'before_crit_damage':damage+baseline[3],'after_crit_damage':damage+best[0][3],
            'tradeoff':any(a<b for a,b in zip(best[0],baseline)), 'core_level':context.get('core_level',0),
            'promotion_stage':context.get('promotion_stage',0),'additional_fixed':context.get('additional_fixed',0),
            'additional_percent':context.get('additional_percent',0)}, ''


def supported_part_reference(payload, imported):
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    return (payload.get('source_table_version') == TABLE_VERSION
            or (isinstance(imported, dict) and uses_modern_part_observations(imported)
                and payload.get('panel_reference_sha256') == VALIDATED_PANEL_REFERENCE))


def allocate_parts(payload, imported, ordered_dolls, *, objective=ATTACK_ESTIMATE,
                   contexts=None, include_locked=True, include_unknown_state=False,
                   include_other_models=False, reuse_released=True, assume_calibration=False,
                   should_cancel: Callable[[], bool] | None = None,
                   on_progress: Callable[[dict], None] | None = None):
    """Ordered, non-overlapping what-if allocation.

    `ordered_dolls` is [(doll_id, level), ...] in priority order. Only initially
    unmounted items and items released by earlier successful replacements may
    be consumed. Existing equipment on later/out-of-scope dolls is reserved.
    This is exact within an individual's available pool for the specified
    scenario (not a simultaneous global optimum or damage calculation).
    """
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    if objective not in ALLOCATION_OBJECTIVES:
        raise ValueError('지원하지 않는 배치 기준')
    result = {'objective':objective, 'assume_calibration': bool(assume_calibration), 'rows':[], 'skipped':[], 'changed':0, 'reason':''}
    if not supported_part_reference(payload, imported) or not payload.get('part_types'):
        result['reason'] = '검증된 계정 계산 기준이 필요합니다.'
        return result
    contexts = contexts or {}
    all_parts = _mapping(imported, 'attachments_by_uid')
    pool = {str(uid): row for uid,row in all_parts.items() if isinstance(row,dict) and _int(row.get('weapon_uid')) == 0}
    seen_dolls, seen_weapons = set(), set()
    for member_index, (did, level) in enumerate(ordered_dolls, 1):
        def report(event):
            if on_progress:
                on_progress({'member_index': member_index, 'member_total': len(ordered_dolls), **event})
        report({'detail': '파츠 탐색 준비', 'work_done': 0, 'work_total': 1, 'work_unit': '작업'})
        if should_cancel and should_cancel():
            raise RuntimeError('계산 취소')
        if did in seen_dolls:
            continue
        seen_dolls.add(did)
        weapon_uid, weapon = equipped_weapon(imported,did)
        if not weapon or weapon_uid in seen_weapons:
            result['skipped'].append({'doll_id':did,'reason':'장착 무기 없음 또는 동일 무기 중복'})
            continue
        seen_weapons.add(weapon_uid)
        current = weapon_parts(imported,weapon_uid)
        try:
            proposal, reason = _recommends(payload,imported,did,level,weapon,current,pool,objective,contexts.get(did,{}),
                                          include_locked,include_unknown_state,include_other_models,assume_calibration,
                                          should_cancel,report if on_progress else None)
        except ValueError as exc:
            proposal, reason = None, str(exc)
        if proposal is None:
            result['skipped'].append({'doll_id':did,'reason':reason})
            continue
        changed = [row for row in proposal['rows'] if row['new_uid'] != row['old_uid']]
        for row in changed:
            del pool[row['new_uid']]
        if reuse_released:
            current_map = dict(current)
            for row in changed:
                pool[row['old_uid']] = current_map[row['old_uid']]
        result['changed'] += len(changed)
        result['rows'].append(proposal)
        report({'detail': '인형 파츠 계산 완료', 'work_done': 1, 'work_total': 1, 'work_unit': '인형'})
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    # Validate physical uniqueness of the final arrangement, including skipped
    # or out-of-scope weapons. Intermediate reuse does not duplicate ownership.
    final = {str(uid): str(row.get('weapon_uid')) for uid,row in all_parts.items()
             if isinstance(row,dict) and (_int(row.get('weapon_uid'),0) or 0)>0}
    for proposal in result['rows']:
        weapon_uid, _ = equipped_weapon(imported,proposal['doll_id'])
        for row in proposal['rows']:
            if row['new_uid'] != row['old_uid']:
                if final.pop(row['old_uid'],None) != weapon_uid or row['new_uid'] in final:
                    raise RuntimeError('파츠 배분 검증 실패')
                final[row['new_uid']] = weapon_uid
    if len(final) != sum(1 for row in all_parts.values() if isinstance(row,dict) and (_int(row.get('weapon_uid'),0) or 0)>0):
        raise RuntimeError('파츠 배분 수량 검증 실패')
    return result
