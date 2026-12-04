"""Exact common-key UID assignment for an additive candidate stat objective."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import lcm
from itertools import combinations

from .formation_attachment_optimizer import (AssignmentCancelled, _maximum_assignment,
                                             _prune_position_candidates, candidate_values)


def is_effect_derived_key(row):
    """Known doll-origin type-2 key with an actual combat skill reference."""
    from .combat_key_catalog import KEY_CATALOG
    if not isinstance(row, dict) or str(row.get('key_type')) != '2':
        return False
    try:
        key_type, skill, _, origin, _ = KEY_CATALOG[int(row['key_id'])]
    except (ValueError, KeyError, TypeError):
        return False
    return key_type == 2 and bool(skill and origin)


def effect_key_model_token(row):
    return f"effect-model:{row['key_id']}" if is_effect_derived_key(row) else None


def is_effect_model_requirement(value):
    return isinstance(value, str) and value.startswith('effect-model:')


def key_requirement_matches(engine, uid, requirement):
    if is_effect_model_requirement(requirement):
        return bool(uid) and effect_key_model_token(engine.keys.get(uid)) == requirement
    return uid == requirement


def effect_key_requirements(engine, current, explicit, *, locked=()):
    """Keep known equipped special-effect keys unless explicitly reassigned.

    Does not claim activation, relative effect strength, or damage optimization.
    An explicit slot selection takes precedence over the preservation policy.
    """
    result = dict(explicit)
    assigned = {uid for (_, kind, _), uid in result.items() if kind == 'keys' and not is_effect_model_requirement(uid)}
    for pos, row in current.items():
        if pos in locked:
            continue
        for index, uid in enumerate(row['keys']):
            address = (pos, 'keys', index)
            if address not in result and uid and uid not in assigned and is_effect_derived_key(engine.keys.get(uid)):
                result[address] = effect_key_model_token(engine.keys[uid])
                assigned.add(uid)
    return result


@dataclass(frozen=True)
class KeyAssignment:
    loadouts: dict
    field: int
    before: Fraction
    after: Fraction
    optimized_slots: int
    protected_slots: int
    changed_slots: int
    excluded_candidates: int


def optimize_keys(engine, loadouts, field: int, *, hypotheses=False,
                  priorities: dict[str, int] | None = None, coefficients=None, member_coefficients=None,
                  should_cancel=None, progress=None, preserve_effect_keys=False) -> KeyAssignment:
    """Preserve unknown slots and maximize the weighted sum of known key values.

    Common keys share the same pool in the verified loadout contract. Distinct
    UIDs of the same model remain distinct. No combat effects or unverified
    additional equip restrictions are inferred.
    """
    def check_cancel():
        if should_cancel is not None and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check_cancel()
    value = candidate_values(engine.members, field, coefficients, member_coefficients,
                             lambda uid: engine.key_contributions(uid, hypotheses=hypotheses))
    draft = engine.validate(loadouts)
    weights = dict.fromkeys(engine.members, 1)
    if priorities is not None:
        if set(priorities) - set(weights) or any(type(w) is not int or not 1 <= w <= 100 for w in priorities.values()):
            raise ValueError('인형 우선순위는 1~100의 정수여야 합니다.')
        weights.update(priorities)
    pool = None
    for did in engine.members.values():
        check_cancel()
        choices = set(engine.choices(did, 'keys'))
        if pool is not None and choices != pool:
            raise ValueError('공용키 호환 규칙이 변경되었습니다.')
        pool = choices
    slots, reserved = [], set()
    before, protected = Fraction(0), 0
    for pos in engine.members:
        check_cancel()
        for index, uid in enumerate(draft[pos]['keys']):
            if value(uid) is None or (preserve_effect_keys and uid and is_effect_derived_key(engine.keys.get(uid))):
                protected += 1
                if uid:
                    reserved.add(uid)
                continue
            slots.append((pos, index, uid))
            before += value(uid, pos) * weights[pos]
    check_cancel()
    if not slots:
        return KeyAssignment(draft, field, before, before, 0, protected, 0, 0)
    candidates, excluded = [], 0
    eligible = sorted((pool or set()) - reserved)
    if progress:
        progress(f'후보 평가 0/{len(eligible)}')
    for index, uid in enumerate(eligible, 1):
        check_cancel()
        if value(uid) is None:
            excluded += 1
        else:
            candidates.append(uid)
        if progress and (index % 32 == 0 or index == len(eligible)):
            progress(f'후보 평가 {index}/{len(eligible)}')
    check_cancel()
    # All destinations share a pool and have positive weights. Keep every
    # incumbent and the best N non-incumbents; an omitted key can always be
    # replaced by an unused retained key without sacrificing either objective.
    candidates = _prune_position_candidates(candidates, slots, value)
    check_cancel()
    candidates.extend([''] * len(slots))
    scale = lcm(*(value(uid, pos).denominator for pos, _, _ in slots for uid in candidates))
    factor = len(slots) + 1
    matrix = [[int(value(uid, pos) * scale) * factor * weights[pos] + int(uid == original)
               for uid in candidates] for pos, _, original in slots]
    after, changed = Fraction(0), 0
    if progress:
        progress('공용키 배정 중…')
    columns = _maximum_assignment(matrix, check_cancel=check_cancel)
    for (pos, index, original), column in zip(slots, columns):
        check_cancel()
        uid = candidates[column]
        draft[pos]['keys'][index] = uid
        after += value(uid, pos) * weights[pos]
        changed += int(uid != original)
    if after < before:
        raise RuntimeError('Common-key optimization decreased its objective')
    draft = engine.validate(draft)
    check_cancel()
    return KeyAssignment(draft, field, before, after,
                         len(slots), protected, changed, excluded)


# Explicit scenario assumptions, not automatically inferred from a doll's class.
# Only predicates already implemented by the reviewed per-hit engine are eligible.
EFFECT_SCENARIOS = {
    'basic_attack': '일반 공격',
    'ultimate_attack': '결전기 공격',
    'out_of_turn': '턴 외 공격',
    'melee': '근접 공격',
    'target_broken': '대상 안정 붕괴',
    'target_hp_not_full': '대상 체력 최대 미만',
    'target_stability_lower': '대상 안정 지수 < 자신',
    'target_hp_higher': '대상 현재 체력 > 자신',
    'target_shield_elemental': '위상 공격 · 대상 보호막',
    'self_shield_fire': '연소 공격 · 자신 보호막',
}


def reviewed_scenario_key_models():
    """Single-hit additive bonus rules with completely reviewed binary conditions.

    Exclude partial keys, unsupported elemental constraints, auxiliary recipients,
    stacks and multi-effect keys. Units are tenths of a percentage point, NOT final damage.
    """
    from .combat_key_catalog import KEY_CATALOG
    from .doll_combat.registry import (KEY_EFFECTS, PARTIAL_KEYS, HIT_GUARDS,
        OBSERVED_KEY_PREDICATES, PROPERTY_ELEMENTS, REQUIRES_EFFECTS)
    allowed_guards = {
        'out_of_turn': (('out_of_turn', 'is', False, None),),
        'melee': (('melee', 'is', False, None),),
        'target_shield_elemental': (('element', 'eq', 'physical', None),),
        'self_shield_fire': (('element', 'not_in', (None, 'fire'), None),),
    }
    result = {}
    for kid, (bid, predicate) in OBSERVED_KEY_PREDICATES.items():
        kind, skill, _, origin, _ = KEY_CATALOG[kid]
        if (kind != 2 or not skill or not origin or predicate not in EFFECT_SCENARIOS
                or kid in PARTIAL_KEYS or kid in PROPERTY_ELEMENTS or kid in REQUIRES_EFFECTS
                or HIT_GUARDS.get(kid, ()) != allowed_guards.get(predicate, ())):
            continue
        rules = KEY_EFFECTS.get(kid, ())
        if len(rules) != 1:
            continue
        buff, prop, units, channel, cap, _ = rules[0]
        direct = (prop, channel) in {('hit_damage', 'hit_damage'),
            ('behit_damage', 'target_damage_taken'), ('outround_dam', 'outround_dam')}
        elemental = (predicate, prop, channel) in {
            ('target_shield_elemental', 'element_add_ice', 'hit_damage'),
            ('self_shield_fire', 'element_add_fire', 'hit_damage')}
        if buff == bid and cap == 1 and units > 0 and (direct or elemental):
            result[str(kid)] = (predicate, units, bid, origin)
    return result


# Reviewed, single-stack direct bonus properties whose activation is NOT
# automatically projected by the combat engine. The caller must explicitly
# confirm the effect for each hit, including any element / area guard.
_CONFIRMED_MODELS = frozenset((901015, 901021, 901022, 901025, 901033, 901038,
    901041, 901045, 901048, 901049, 901052, 901054, 901056, 901057, 901058,
    901059, 901060, 901066, 901067, 901068, 901075, 901076, 901077, 901078,
    901080, 901081))


_STAT_EFFECT_MODELS = frozenset((901044, 901050, 901055, 901069))
# The pinned per-hit research engine projects phase resistance reductions
# into target_damage_taken. This is a nominal bonus, NOT a resistance formula.
_PHASE_RECEIVER_MODELS = frozenset((901023, 901053, 901063, 901071))
# Mutually exclusive hit-level states: one stack / two stacks, or base /
# base plus the dependent additional area buff. Never count both flags.
_VARIABLE_MODELS = frozenset((901042, 901083))


def confirmed_scenario_key_models(*, include_stat_effects=False):
    """Explicit hit-level confirmations, distinct from observed predicates."""
    from .combat_key_catalog import KEY_CATALOG
    from .doll_combat.registry import (KEY_EFFECTS, PARTIAL_KEYS, HIT_GUARDS,
        PROPERTY_ELEMENTS, REQUIRES_EFFECTS)
    allowed = {('hit_damage', 'hit_damage'), ('behit_damage', 'target_damage_taken'),
               ('aoe_dam', 'aoe_dam'), ('element_add_ice', 'hit_damage'),
               ('element_add_physics', 'hit_damage')}
    guards = {(), (('element', 'eq', 'physical', None),),
        (('element', 'not_in', (None, 'fire'), None),),
        (('element', 'not_in', (None, 'physical'), None),),
        (('damage_kind', 'not_in', (None, 'area'), None),)}
    result = {}
    if include_stat_effects:
        allowed.update({('pow', 'attack_buff'), ('crit', 'crit_rate'), ('crit_mult', 'crit_mult')})
    models = _CONFIRMED_MODELS | _PHASE_RECEIVER_MODELS | _VARIABLE_MODELS
    if include_stat_effects:
        models |= _STAT_EFFECT_MODELS
    for kid in sorted(models):
        kind, skill, _, origin, _ = KEY_CATALOG[kid]
        rules = KEY_EFFECTS.get(kid, ())
        if (kind != 2 or not skill or not origin or not rules
                or kid in PARTIAL_KEYS or kid in PROPERTY_ELEMENTS
                or HIT_GUARDS.get(kid, ()) not in guards):
            continue
        buff, prop, units, channel, cap, _ = rules[0]
        if kid in _PHASE_RECEIVER_MODELS:
            if (len(rules) == 1 and cap == 1 and units == -100
                    and (prop, channel) == ('element_against_ice', 'target_damage_taken')
                    and HIT_GUARDS.get(kid) == (('element', 'eq', 'physical', None),)
                    and kid not in REQUIRES_EFFECTS):
                result[str(kid)] = (f'confirmed:{kid}', abs(units), buff, origin)
        elif kid == 901042:
            if (len(rules) == 1 and cap == 2 and units == 50
                    and (prop, channel) == ('hit_damage', 'hit_damage')
                    and not HIT_GUARDS.get(kid) and kid not in REQUIRES_EFFECTS):
                result[str(kid)] = (f'confirmed:{kid}', units, buff, origin)
        elif kid == 901083:
            if (len(rules) == 2 and cap == 1 and units == 50
                    and (prop, channel) == ('aoe_dam', 'aoe_dam')
                    and rules[1][1:5] == ('aoe_dam', 50, 'aoe_dam', 1)
                    and HIT_GUARDS.get(kid) == (('damage_kind', 'not_in', (None, 'area'), None),)
                    and REQUIRES_EFFECTS.get(kid) == (buff, rules[1][0])):
                result[str(kid)] = (f'confirmed:{kid}', units, buff, origin)
        elif (len(rules) == 1 and kid not in REQUIRES_EFFECTS
                and cap == 1 and units > 0 and (prop, channel) in allowed):
            result[str(kid)] = (f'confirmed:{kid}', units, buff, origin)
    return result


def _model_flag_units(model, rule):
    """Each flag describes one complete hit state, not an extra buff."""
    flag, units = rule[:2]
    states = {flag: units}
    if int(model) in _VARIABLE_MODELS:
        states[f'{flag}:2'] = units * 2
    return states


def _weighted_model_units(model, rule, weights):
    return sum((units * weights.get(flag, 0)
                for flag, units in _model_flag_units(model, rule).items()), Fraction(0))


def _scenario_hit_effects(models, catalog, entry):
    from .doll_combat.registry import KEY_EFFECTS
    flags = set(entry['conditions'])
    return tuple((KEY_EFFECTS[int(model)][0][3], units)
                 for model in models for flag, units in _model_flag_units(model, catalog[model]).items()
                 if flag in flags)


def confirmed_scenario_labels(*, include_stat_effects=False):
    from .doll_combat.registry import KEY_EFFECTS
    result = {}
    for model, rule in confirmed_scenario_key_models(include_stat_effects=include_stat_effects).items():
        flag = rule[0]
        label = KEY_EFFECTS[int(model)][0][-1]
        if int(model) in _PHASE_RECEIVER_MODELS:
            label += ' · 수신 피해 연구 지표 +10%p'
        if model == '901042':
            result[flag] = label + ' · 1스택 (+5%p)'
            result[f'{flag}:2'] = label + ' · 2스택 (+10%p)'
        elif model == '901083':
            result[flag] = label + '만 (+5%p)'
            result[f'{flag}:2'] = '기본 및 누적 추가 범위 피해 모두 발동 (+10%p)'
        else:
            result[flag] = label
    return result


def _validate_effect_flags(flags, *, include_stat_effects=False):
    """Check only contradictions proven by the reviewed per-hit guards."""
    from .doll_combat.registry import HIT_GUARDS
    confirmed = confirmed_scenario_key_models(include_stat_effects=include_stat_effects)
    allowed = set(EFFECT_SCENARIOS) | {f for m,r in confirmed.items() for f in _model_flag_units(m,r)}
    if (not isinstance(flags, (tuple, list, set, frozenset))
            or any(not isinstance(f, str) or f not in allowed for f in flags)
            or {'basic_attack', 'ultimate_attack'} <= set(flags)):
        raise ValueError('일반 공격과 결전기는 동일 타격 조건으로 선택할 수 없습니다. 타격 조건을 확인하세요.')
    if any(len(set(flags).intersection(_model_flag_units(m, r))) > 1 for m,r in confirmed.items()):
        raise ValueError('같은 파생키의 발동 단계는 타격당 하나만 선택하세요.')
    # Explicit confirmations imply the source guard. They cannot be combined
    # with an incompatible element on the same hit. Never infer the element
    # from the selected skill or doll class.
    elements = {'physical', 'fire', 'ice', 'acid', 'electric', 'water'}
    if 'target_shield_elemental' in flags:
        elements.discard('physical')
    if 'self_shield_fire' in flags:
        elements.intersection_update({'fire'})
    for model, rule in confirmed.items():
        if not set(flags).intersection(_model_flag_units(model, rule)):
            continue
        for field, op, value, _ in HIT_GUARDS.get(int(model), ()):
            if field != 'element':
                continue
            if op == 'eq':
                elements.discard(value)
            elif op == 'not_in':
                elements.intersection_update(value)
    if not elements:
        raise ValueError('동일 타격의 파생키 발동 조건에 서로 다른 공격 속성이 포함되어 있습니다.')


# These are the only attack categories with reviewed common-key predicates.
_SKILL_CATEGORY_SCENARIOS = {3: 'basic_attack', 5: 'ultimate_attack'}


def reviewed_direct_hit_choices(engine, position):
    """Current-rank direct skill references with a reviewed positive attack term.

    A reference proves neither that the user casts this skill nor that all
    its components are damage. Do not infer turn ownership, melee, element,
    target status, replacement activation, callback or summon behavior.
    """
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    from .doll_combat.profile import _rank_catalog
    from .doll_combat.registry import BY_DOLL
    from .doll_combat.skill_sources import direct_skill_category
    from .combat_skill_coefficient_catalog import SKILL_COEFFICIENTS
    if engine.identity != VALIDATED_PANEL_REFERENCE or position not in engine.members:
        return []
    did_text = str(engine.members[position])
    rank_text = str(engine.dolls.get(did_text, {}).get('rank', ''))
    if not did_text.isdecimal() or rank_text not in tuple(map(str, range(7))):
        return []
    did, rank = int(did_text), int(rank_text)
    module = BY_DOLL.get(did)
    if module is None:
        return []
    grades, _ = _rank_catalog()
    choices = []
    for row in sorted(grades.get((did, rank), ()), key=lambda r: r['position']):
        if not 1 <= row['position'] <= 4:
            continue
        sid = row['skill_id']
        category = direct_skill_category(did, rank, {'rank': rank, 'skill_id': sid})
        # Category 2 includes non-damaging and dispatch skills. Require a
        # positive direct damage reference for every category below.
        if category not in (2, 3, 4, 5):
            continue
        receipt = any(r[0] == 'attack_coefficient' and r[1] == 'effective_attack' and r[2] > 0
                      for r in getattr(module, 'DIRECT_RECEIPTS', {}).get(sid, ()))
        coefficient = SKILL_COEFFICIENTS.get(sid)
        if not receipt and not (coefficient and coefficient[0] > 0):
            continue
        choices.append({'skill_id': sid, 'rank': rank, 'slot': row['position'],
                        'category': category, 'predicate': _SKILL_CATEGORY_SCENARIOS.get(category),
                        'evidence': 'direct_receipt' if receipt else 'reviewed_numeric_reference'})
    return choices


def _skill_guided_scenarios(engine, scenarios, selections):
    """Validate current rank and derive attack category server-side.

    The rest of the scenario remains explicit user input. Never mix manual
    category overrides with an incompatible selected skill.
    """
    if not isinstance(selections, dict) or set(selections) - set(engine.members):
        raise ValueError('비교 스킬 인형 정보 오류')
    result = {p: set(flags) for p, flags in scenarios.items()}
    evidence = {}
    for p, sid in selections.items():
        if type(sid) is not int:
            raise ValueError('비교 스킬 ID 오류')
        choice = next((r for r in reviewed_direct_hit_choices(engine, p) if r['skill_id'] == sid), None)
        if choice is None:
            raise ValueError('현재 돌파의 검증된 직접 타격 스킬이 아닙니다.')
        flags = result.setdefault(p, set())
        category = {k for k in _SKILL_CATEGORY_SCENARIOS.values() if k in flags}
        expected = {choice['predicate']} if choice['predicate'] else set()
        if category - expected:
            raise ValueError('선택한 스킬과 수동 공격 유형이 일치하지 않습니다.')
        flags.update(expected)
        evidence[p] = choice
    return result, evidence


def _weighted_effect_profiles(engine, profiles, *, include_stat_effects=False):
    """Explicit baseline-damage weights, not cast frequency or predicted damage."""
    if not isinstance(profiles, dict) or set(profiles) - set(engine.members):
        raise ValueError('타격 비중 인형 정보 오류')
    result, evidence = {}, {}
    for pos, entries in profiles.items():
        if not isinstance(entries, (list, tuple)) or not 1 <= len(entries) <= 3:
            raise ValueError('인형별 비교 타격은 1~3개입니다.')
        totals = dict.fromkeys((*EFFECT_SCENARIOS, *confirmed_scenario_labels(include_stat_effects=include_stat_effects)), 0)
        weight_sum = 0
        evidence[pos] = []
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {'skill_id', 'conditions', 'weight'}:
                raise ValueError('비교 타격 형식 오류')
            weight, flags, sid = entry['weight'], entry['conditions'], entry['skill_id']
            if type(weight) is not int or not 1 <= weight <= 1000:
                raise ValueError('기준 피해 비중은 1~1000의 정수입니다.')
            _validate_effect_flags(flags, include_stat_effects=include_stat_effects)
            resolved, verified = _skill_guided_scenarios(engine, {pos: flags},
                {pos: sid} if sid is not None else {})
            weight_sum += weight
            for flag in resolved[pos]:
                totals[flag] += weight
            evidence[pos].append({'weight': weight, 'conditions': sorted(resolved[pos]),
                                  'skill': verified.get(pos)})
        result[pos] = {flag: Fraction(value, weight_sum) for flag, value in totals.items() if value}
    return result, evidence


# Explicit unrounded, attack-scaled research comparison. Fixed damage,
# non-ATK scaling, stat changes from gear, and special stacking are excluded.
DAMAGE_CONTEXT_FIELDS = {
    'attack': '전투 전 공격력',
    'attack_buff': '기존 전투 공격력 버프 (%)',
    'target_defense': '대상 유효 방어력',
    'crit_rate': '기존 유효 치명률 (%)',
    'crit_damage': '기존 치명 피해 총 배율 (%)',
    'damage_bonus': '기존 피해 증감 합 (%)',
}


def validate_scenario_damage_context(context):
    from .combat_formula_research import _number
    if not isinstance(context, dict) or set(context) != set(DAMAGE_CONTEXT_FIELDS):
        raise ValueError('타격별 비교 전투 수치를 모두 입력하세요.')
    values = {key: Fraction(_number(context[key], label)) for key, label in DAMAGE_CONTEXT_FIELDS.items()}
    if (values['attack'] <= 0 or values['attack_buff'] <= -100 or values['target_defense'] < 0
            or values['crit_rate'] < 0 or values['crit_damage'] < 100 or values['damage_bonus'] <= -100):
        raise ValueError('비교 전투 수치 범위 오류 (양의 기준 피해 필요)')
    return values


def validate_scenario_hit_inputs(engine, profiles, *, damage_contexts=None):
    """Preflight editable hit inputs before dismissing the input dialog.

    The recommendation worker still independently validates its full snapshot.
    No account or inventory changes are made here.
    """
    if not profiles:
        raise ValueError('기준 피해 비중이 양수인 비교 타격을 하나 이상 선택하세요.')
    _, evidence = _weighted_effect_profiles(engine, profiles,
        include_stat_effects=damage_contexts is not None)
    if damage_contexts is not None:
        if not isinstance(damage_contexts, dict) or set(damage_contexts) != set(evidence):
            raise ValueError('모든 비교 인형의 타격별 전투 수치가 필요합니다.')
        for pos, entries in evidence.items():
            rows = damage_contexts[pos]
            if not isinstance(rows, (list, tuple)) or len(rows) != len(entries):
                raise ValueError('타격 수와 전투 수치 입력 개수가 일치하지 않습니다.')
            for row in rows:
                validate_scenario_damage_context(row)
    return evidence


def account_damage_context_fields(engine, panel, pos):
    """Only complete, current, reference-bound panel projections; never battle buffs."""
    from decimal import Decimal, localcontext
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    if (panel is None or engine.identity != VALIDATED_PANEL_REFERENCE
            or panel.bundle_sha256 != engine.digest or panel.reference_data.get('sha256') != engine.identity):
        raise ValueError('현재 계정 능력치 원본 및 참조 검증 필요')
    did = int(engine.members[pos])
    if did not in panel.results:
        raise ValueError('인형 능력치 자료 없음')
    result = {}
    for field, metric in (('attack', 'attack'), ('crit_rate', 'crit_pp'), ('crit_damage', 'crit_damage_pp')):
        row = panel.calculated_combat_metric(did, metric)
        if row['status'] != 'calculated' or row['exact'] is None:
            raise ValueError('능력치 계산 미완료: ' + metric)
        exact = Fraction(row['exact'])
        with localcontext() as ctx:
            ctx.prec = 256
            value = Decimal(exact.numerator) / Decimal(exact.denominator)
        if Fraction(value) != exact:
            raise ValueError('능력치 유한 소수 변환 불가: ' + metric)
        result[field] = format(value, 'f')
    if Fraction(result['attack']) <= 0 or Fraction(result['crit_rate']) < 0 or Fraction(result['crit_damage']) < 100:
        raise ValueError('공격력/치명타 기준 수치 범위 오류')
    return result


def _scenario_damage_index(values, channel=None, units=0, *, effects=()):
    # Explicit additive-channel research assumption, not a game stacking rule.
    totals = {}
    for name, amount in (*effects, (channel, units)):
        totals[name] = totals.get(name, Fraction(0)) + Fraction(amount, 10)
    attack = values['attack'] * (1 + (values['attack_buff'] + totals.get('attack_buff', 0)) / 100)
    rate = min(Fraction(100), values['crit_rate'] + totals.get('crit_rate', 0)) / 100
    crit = (values['crit_damage'] + totals.get('crit_mult', 0)) / 100
    bonus = 1 + (values['damage_bonus'] + sum(totals.get(c, 0) for c in ('hit_damage', 'target_damage_taken', 'outround_dam', 'aoe_dam'))) / 100
    return attack * attack / (attack + values['target_defense']) * bonus * (1 + rate * (crit - 1))


def _combination_damage_assignment(rows, candidates, scores, profile_evidence, contexts, catalog,
                                   *, should_cancel=None, progress=None, budget=200_000):
    """Exact lexicographic combination search with UID matching and a hard work budget.

    All selected models must have distinct eligible physical copies. Search all
    equal-scoring prefixes because lower-priority members can compete for them.
    Fail closed on the budget rather than claiming optimality for a partial search.
    """
    work = 0

    def tick():
        nonlocal work
        work += 1
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')
        if work > budget:
            raise ValueError('파생키 조합 탐색 한도 초과 · 추가 슬롯을 줄여 다시 계산하세요.')
        if progress and work % 128 == 0:
            progress(f'파생키 조합 검사 {work:,}건 · 탐색 중')

    positions = list(rows)
    eligible = {}
    for pos, uid in scores:
        eligible.setdefault((pos, candidates[uid]), []).append(uid)
    for copies in eligible.values():
        copies.sort()
    options = {}
    for pos in positions:
        entries = profile_evidence[pos]
        values = [validate_scenario_damage_context(row) for row in contexts[pos]]
        bases = [_scenario_damage_index(row) for row in values]
        denominator = sum(entry['weight'] for entry in entries)
        models = sorted(model for p, model in eligible if p == pos)
        found = [(Fraction(0), ())]
        for n in range(1, min(len(rows[pos]), len(models)) + 1):
            for group in combinations(models, n):
                tick()
                gain = sum((entry['weight'] * (_scenario_damage_index(row, effects=_scenario_hit_effects(group, catalog, entry)) / base - 1)
                    for entry, row, base in zip(entries, values, bases)), Fraction(0)) * 1000 / denominator
                found.append((gain, group))
        options[pos] = sorted(found, key=lambda entry: (-entry[0], len(entry[1]), entry[1]))

    def matching(claims):
        owners = {}
        def place(claim, seen):
            for uid in eligible[claim]:
                if uid in seen:
                    continue
                seen.add(uid)
                if uid not in owners or place(owners[uid], seen):
                    owners[uid] = claim
                    return True
            return False
        for claim in claims:
            if not place(claim, set()):
                return None
        return {claim: uid for uid, claim in owners.items()}

    def search(index, claims):
        if index == len(positions):
            return (), matching(claims)
        pos = positions[index]
        best = None
        for gain, group in options[pos]:
            if best is not None and gain < best[0][0]:
                break
            tick()
            new_claims = claims + tuple((pos, model) for model in group)
            if matching(new_claims) is None:
                continue
            tail, assigned = search(index + 1, new_claims)
            rank = (gain,) + tail
            if best is None or rank > best[0]:
                best = rank, assigned
        return best

    rank, assigned = search(0, ())
    proposals = []
    for pos in positions:
        chosen = sorted((u for (p, _), u in assigned.items() if p == pos),
                        key=lambda u: (-scores[pos, u], candidates[u], u))
        proposals.extend((pos, slot, uid) for slot, uid in zip(rows[pos], chosen))
    return proposals, dict(zip(positions, rank))


def _scenario_damage_scores(profile_evidence, contexts, catalog):
    if not isinstance(contexts, dict) or set(contexts) != set(profile_evidence):
        raise ValueError('모든 비교 인형의 타격별 전투 수치가 필요합니다.')
    result = {}
    for p, entries in profile_evidence.items():
        rows = contexts[p]
        if not isinstance(rows, (list, tuple)) or len(rows) != len(entries):
            raise ValueError('타격 수와 전투 수치 입력 개수가 일치하지 않습니다.')
        values = [validate_scenario_damage_context(row) for row in rows]
        bases = [_scenario_damage_index(row) for row in values]
        weight_sum = sum(entry['weight'] for entry in entries)
        for model, rule in catalog.items():
            flags = _model_flag_units(model, rule)
            # Score in tenths of a percentage point of relative expected gain.
            gain = sum((entry['weight'] * (_scenario_damage_index(row, effects=_scenario_hit_effects((model,), catalog, entry)) / base - 1)
                        for entry, row, base in zip(entries, values, bases)
                        if any(flag in flags for flag in entry['conditions'])), Fraction(0))
            if gain > 0:
                result[p, model] = gain * 1000 / weight_sum
    return result


def _effect_slot_assignment(rows, candidates, scores, *, should_cancel=None, progress=None):
    """Exact optional min-cost flow: UID -> member/model -> member -> slots.

    Each UID is usable once, each member/model once. Augment only improving
    paths; residual edges permit reassignment of earlier choices. Integer
    radix encoding gives lexicographic member totals without float rounding.
    """
    if not rows or not scores:
        return []
    from collections import deque
    positions = list(rows)
    scale = lcm(*(v.denominator for v in scores.values()))
    integer = {k: int(v * scale) for k, v in scores.items()}
    radix = 1 + max(len(rows[p]) * max((v for (q, _), v in integer.items() if q == p), default=0)
                    for p in positions)
    factors = {p: radix ** (len(positions) - i - 1) for i, p in enumerate(positions)}
    graph = []

    def node():
        graph.append([])
        return len(graph) - 1

    def edge(a, b, capacity, cost):
        forward = [b, len(graph[b]), capacity, cost]
        graph[a].append(forward)
        graph[b].append([a, len(graph[a]) - 1, 0, -cost])
        return forward

    source, sink = node(), node()
    uid_nodes = {u: node() for u in sorted(candidates)}
    member_nodes = {p: node() for p in positions}
    model_nodes = {}
    selected_edges = []
    for u, n in uid_nodes.items():
        edge(source, n, 1, 0)
    for p, n in member_nodes.items():
        edge(n, sink, len(rows[p]), 0)
    for p in positions:
        for u in uid_nodes:
            if (p, u) not in integer:
                continue
            token = (p, candidates[u])
            if token not in model_nodes:
                model_nodes[token] = node()
                edge(model_nodes[token], member_nodes[p], 1, 0)
            e = edge(uid_nodes[u], model_nodes[token], 1, -integer[p, u] * factors[p])
            selected_edges.append((p, u, e))
    # Shortest augmenting path in the residual graph. Initial graph is acyclic;
    # shortest augmentation preserves absence of negative residual cycles.
    total_slots = sum(map(len, rows.values()))
    for step in range(total_slots):
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')
        if progress:
            progress(f'파생키 공동 배정 {step}/{total_slots}')
        distance = [None] * len(graph)
        parent = [None] * len(graph)
        queued = {source}
        queue = deque([source])
        distance[source] = 0
        while queue:
            if should_cancel and should_cancel():
                raise AssignmentCancelled('계산 취소')
            a = queue.popleft()
            queued.remove(a)
            for i, (b, _, capacity, cost) in enumerate(graph[a]):
                if not capacity:
                    continue
                d = distance[a] + cost
                if distance[b] is None or d < distance[b]:
                    distance[b], parent[b] = d, (a, i)
                    if b not in queued:
                        queued.add(b)
                        queue.append(b)
        if distance[sink] is None or distance[sink] >= 0:
            break
        b = sink
        while b != source:
            a, i = parent[b]
            e = graph[a][i]
            e[2] -= 1
            graph[b][e[1]][2] += 1
            b = a
    result = []
    for p in positions:
        chosen = sorted((u for q, u, e in selected_edges if q == p and not e[2]),
                        key=lambda u: (-scores[p, u], candidates[u], u))
        result.extend((p, slot, u) for slot, u in zip(rows[p], chosen))
    return result


def recommend_scenario_effect_keys(engine, baseline, scenarios, order, explicit, *,
                                   locked=(), goals=None, minimum_goals=None, skill_selections=None, fill_empty_keys=False,
                                   hit_profiles=None, max_effect_slots=1, damage_contexts=None,
                                   should_cancel=None, progress=None):
    """Propose distinct effect models for explicit weighted hits, up to the slot limit.

    Observed empty slots are eligible only after the caller explicitly enables
    the same unlock confirmation used by the static panel optimizer.

    Pure plan preparation. Existing effect models, unknown keys, explicit slots,
    and outside-member equipment are protected. Candidate copies are counted by
    UID; joint static optimizer still validates all final stat requirements.
    Compare an additive bonus indicator or an explicitly assumed research
    damage index, not actual battle activation or a stacking guarantee.
    """
    from .combat_key_catalog import KEY_CATALOG
    from .final_panel_keys import FIELDS
    from .integrated_loadouts import _ProtectedPool
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    if type(max_effect_slots) is not int or not 1 <= max_effect_slots <= 3:
        raise ValueError('추가 파생키 슬롯 수는 1~3개입니다.')
    damage_mode = damage_contexts is not None
    if damage_mode and hit_profiles is None:
        raise ValueError('전투 수치 비교 모드는 복수 타격 입력이 필요합니다.')
    def check_cancel():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')
    check_cancel()
    if type(fill_empty_keys) is not bool:
        raise ValueError('빈 공용키 슬롯 설정 오류')
    draft = engine.validate(baseline)
    if (not engine.complete_key_owners or engine.identity != VALIDATED_PANEL_REFERENCE
            or draft != engine.current()):
        raise ValueError('현재 장비와 검증된 공용키 참조 데이터가 필요합니다.')
    if (len(order) != len(draft) or set(order) != set(draft)
            or set(locked) - set(draft) or not isinstance(scenarios, dict)
            or set(scenarios) - set(draft)):
        raise ValueError('파생키 타격 조건 또는 인형 순위 오류')
    for p, selected in scenarios.items():
        _validate_effect_flags(selected)
    scenarios, skill_evidence = _skill_guided_scenarios(engine, scenarios, {} if skill_selections is None else skill_selections)
    profile_evidence = {}
    if hit_profiles is not None:
        if scenarios or skill_selections:
            raise ValueError('단일 타격과 복수 타격 조건을 동시에 지정할 수 없습니다.')
        weights, profile_evidence = _weighted_effect_profiles(engine, hit_profiles, include_stat_effects=damage_mode)
    else:
        weights = {p: {flag: Fraction(1) for flag in flags} for p, flags in scenarios.items()}
    goals = dict.fromkeys(draft, 'attack') if goals is None else goals
    minimum_goals = minimum_goals or {}
    if set(goals) != set(draft) or any(g not in FIELDS for g in goals.values()):
        raise ValueError('능력치 목표 오류')
    automatic = reviewed_scenario_key_models()
    confirmed = confirmed_scenario_key_models(include_stat_effects=damage_mode)
    catalog = {**automatic, **confirmed}
    damage_scores = _scenario_damage_scores(profile_evidence, damage_contexts, catalog) if damage_mode else {}
    occupied = {u for row in draft.values() for u in row['keys'] if u}
    # Reserve entire models already equipped or explicitly requested. This is
    # intentionally conservative; do not compete with existing effect promises.
    reserved_models = {effect_key_model_token(engine.keys.get(u)) for u in occupied}
    for (_, kind, _), value in explicit.items():
        if kind == 'keys':
            reserved_models.add(value if is_effect_model_requirement(value)
                                else effect_key_model_token(engine.keys.get(value)))
    rows = {}
    skipped = {}
    properties = {}

    def known(uid, fields):
        if uid not in properties:
            properties[uid] = engine.key_contributions(uid, hypotheses=False)
        values = properties[uid]
        return all(values.get(f) is not None for f in fields) and all(values.get(f) == 0 for f in (2, 3, 5))

    for p in order:
        check_cancel()
        if p in locked:
            continue
        if not weights.get(p):
            if p in skill_evidence or p in profile_evidence:
                skipped[p] = '선택한 직접 타격에 자동 판정 가능한 조건 없음 · 추가 조건을 선택하세요.'
            continue
        fields = {FIELDS[goals[p]], *(FIELDS[m] for m, _, _ in minimum_goals.get(p, ()))}
        empty = engine.observed_empty_key_slots(engine.members[p])
        if any((not uid and slot not in empty) or (uid and not known(uid, fields))
               for slot, uid in enumerate(draft[p]['keys'])):
            skipped[p] = '현재 공용키 슬롯 또는 목표 수치 미확인'
            continue
        eligible_slots, eligible_empty = [], []
        for slot, uid in enumerate(draft[p]['keys']):
            if (p, 'keys', slot) in explicit:
                continue
            if not uid:
                if fill_empty_keys and slot in empty:
                    eligible_empty.append(slot)
                continue
            try:
                model = KEY_CATALOG[int(engine.keys[uid]['key_id'])]
            except (KeyError, ValueError, TypeError):
                continue
            if model[0] == 2 and not model[1] and not model[3]:
                eligible_slots.append(slot)
        eligible_slots = eligible_empty + eligible_slots
        if not eligible_slots:
            skipped[p] = '교체 가능한 일반 공용키 슬롯 없음'
            continue
        rows[p] = eligible_slots[:max_effect_slots]
    pool = _ProtectedPool(engine, draft)
    candidates = {}
    scores = {}
    for p in rows:
        fields = {FIELDS[goals[p]], *(FIELDS[m] for m, _, _ in minimum_goals.get(p, ()))}
        for uid in sorted(pool.choices(engine.members[p], 'keys')):
            check_cancel()
            key = engine.keys[uid]
            token = effect_key_model_token(key)
            model = str(key.get('key_id'))
            rule = catalog.get(model)
            if (uid in occupied or not token or token in reserved_models
                    or not rule or not _weighted_model_units(model, rule, weights[p])):
                continue
            if not known(uid, fields):
                continue
            score = damage_scores.get((p, model), Fraction(0)) if damage_mode else _weighted_model_units(model, rule, weights[p])
            if score <= 0 and not (damage_mode and max_effect_slots > 1):
                continue
            candidates[uid] = model
            scores[p, uid] = score
    proposals = []
    joint_scores = {}
    if damage_mode and max_effect_slots > 1:
        assignment, joint_scores = _combination_damage_assignment(rows, candidates, scores,
            profile_evidence, damage_contexts, catalog, should_cancel=should_cancel, progress=progress)
    else:
        assignment = _effect_slot_assignment(rows, candidates, scores, should_cancel=should_cancel, progress=progress)
        if damage_mode:
            joint_scores = {p: scores[p, uid] for p, _, uid in assignment}
    check_cancel()
    for p, slot, uid in assignment:
        model = candidates[uid]
        predicate, units, buff, origin = catalog[model]
        score = scores[p, uid]
        active_flags = [flag for flag in _model_flag_units(model, catalog[model]) if flag in weights[p]]
        proposals.append(dict(position=p, slot=slot, model=model, predicate=predicate,
                              bonus_units=units, buff_id=buff, source_doll=origin, active_flags=active_flags,
                              activation_source='explicit_confirmation' if model in confirmed else 'scenario_predicate',
                              weighted_units=[score.numerator, score.denominator],
                              requirement=f'effect-model:{model}'))
    suggested = {row['position'] for row in proposals}
    for p in rows:
        if p not in suggested:
            skipped[p] = '확인한 조건에 맞는 여유 파생키 없음'
    return {'proposals': proposals, 'skipped': skipped, 'reviewed_models': len(catalog),
            'skill_evidence': skill_evidence, 'profile_evidence': profile_evidence,
            'automatic_models': len(automatic), 'confirmed_models': len(confirmed),
            'joint_damage_units': {p: [v.numerator, v.denominator] for p, v in joint_scores.items()},
            'score_kind': 'unrounded_attack_scaled_research_gain' if damage_mode else 'weighted_bonus'}


def _replacement_group_assignment(choices, tick):
    """Bounded exact lexicographic set packing, with a private keep option.

    Each option already contains its complete nonlinear score; a lower score
    at the current priority cannot win. Equal-score alternatives must survive
    until all lower priorities have been evaluated. Memoize only the resources
    still relevant to the suffix.
    """
    from functools import lru_cache

    positions = list(choices)
    options = [sorted(((v[0], group) for group,v in choices[p].items()),
                      key=lambda row: (-row[0], len(row[1]), row[1])) + [(Fraction(0), ())]
               for p in positions]
    suffix = [frozenset() for _ in range(len(positions)+1)]
    for i in range(len(positions)-1, -1, -1):
        suffix[i] = suffix[i+1] | frozenset(u for _,group in options[i] for u in group)

    @lru_cache(maxsize=20_000)
    def search(i, used):
        if i == len(positions):
            return (), ()
        best = None
        for gain, group in options[i]:
            if best is not None and gain < best[0][0]:
                break
            tick()
            if not used.isdisjoint(group):
                continue
            tail, groups = search(i+1, (used | frozenset(group)) & suffix[i+1])
            rank = (gain,) + tail
            if best is None or rank > best[0]:
                best = rank, (group,) + groups
        return best

    _, groups = search(0, frozenset())
    return dict(zip(positions, groups))


def _transfer_group_assignment(choices, tick):
    """Exact priority search over complete final UID sets, including keep.

    A keep option occupies its incumbent UIDs; unlike spare-only allocation
    there is no always-feasible private keep after another member takes one.
    """
    from functools import lru_cache

    positions = list(choices)
    options = [sorted(choices[p].items(), key=lambda row:
                      (-row[1][0], len(row[1][1]), row[0])) for p in positions]
    suffix = [frozenset() for _ in range(len(positions)+1)]
    for i in range(len(positions)-1, -1, -1):
        suffix[i] = suffix[i+1] | frozenset(u for group, _ in options[i] for u in group)

    @lru_cache(maxsize=20_000)
    def search(i, used):
        if i == len(positions):
            return (), ()
        best = None
        for group, option in options[i]:
            gain = option[0]
            if best is not None and gain < best[0][0]:
                break
            tick()
            if not used.isdisjoint(group):
                continue
            tail = search(i+1, (used | frozenset(group)) & suffix[i+1])
            if tail is None:
                continue
            rank = (gain,) + tail[0]
            if best is None or rank > best[0]:
                best = rank, (group,) + tail[1]
        return best

    result = search(0, frozenset())
    if result is None:
        raise ValueError('공용키 재분배 가능 조합 없음')
    return dict(zip(positions, result[1]))


def recommend_key_replacements(engine, panel, baseline, order, explicit, *, hit_profiles,
                               damage_contexts, locked=(), minimum_goals=None,
                               fill_empty_keys=False, max_effect_slots=1, should_cancel=None, progress=None,
                               budget=200_000, allow_member_transfers=False):
    """Exact up-to-three-slot comparison with optional verified member transfers.

    Context attack/crit must equal the account projection. Other input channels
    exclude ALL catalogued equipped key effects; those effects are recalculated
    for both sides. Noncatalogued effects remain untouched. Optional member transfers require
    nondecreasing research scores and complete final UID disjointness. No other
    gear changes or real-game stacking claim. Weights refer to current hits.
    """
    from .combat_key_catalog import KEY_CATALOG
    from .final_panel_keys import FIELDS
    from .final_panel_joint import normalize_minimum_goals
    from .integrated_loadouts import _ProtectedPool
    from .panel_calculation import VALIDATED_PANEL_REFERENCE

    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    if type(max_effect_slots) is not int or not 1 <= max_effect_slots <= 3:
        raise ValueError('교체 슬롯 수는 1~3이어야 합니다.')
    if type(budget) is not int or budget < 1:
        raise ValueError('교체 탐색 한도 오류')
    if type(allow_member_transfers) is not bool:
        raise ValueError('장착 중인 공용키 재분배 설정 오류')
    work = 0

    def tick():
        nonlocal work
        work += 1
        check()
        if work > budget:
            raise ValueError('공용키 교체 탐색 한도 초과 · 최대 교체 슬롯을 줄여 다시 계산하세요.')
        if progress and work % 128 == 0:
            progress(f'공용키 교체 조합 검사 {work:,}건 · 탐색 중')

    check()
    draft = engine.validate(baseline)
    if (not engine.complete_key_owners or engine.identity != VALIDATED_PANEL_REFERENCE
            or draft != engine.current() or panel is None or panel.bundle_sha256 != engine.digest
            or panel.reference_data.get('sha256') != engine.identity):
        raise ValueError('현재 계정 장비와 능력치 원본 검증 필요')
    if (len(order) != len(draft) or set(order) != set(draft) or set(locked) - set(draft)
            or type(fill_empty_keys) is not bool):
        raise ValueError('인형 순위 또는 슬롯 설정 오류')
    minima = normalize_minimum_goals(minimum_goals, draft)
    _, evidence = _weighted_effect_profiles(engine, hit_profiles, include_stat_effects=True)
    if not isinstance(damage_contexts, dict) or set(damage_contexts) != set(evidence):
        raise ValueError('타격별 전투 수치 입력 필요')
    automatic = reviewed_scenario_key_models()
    confirmed = confirmed_scenario_key_models(include_stat_effects=True)
    catalog = {**automatic, **confirmed}
    pool = _ProtectedPool(engine, draft)
    occupied = {u for row in draft.values() for u in row['keys'] if u}
    reserved = {u for (_, kind, _), u in explicit.items() if kind == 'keys'}
    reserved_models = {u for u in reserved if is_effect_model_requirement(u)}
    prop_cache = {}
    def props(uid):
        if not uid:
            return dict.fromkeys((2,3,5,*FIELDS.values()), Fraction(0))
        if uid not in prop_cache:
            prop_cache[uid] = engine.key_contributions(uid, hypotheses=False)
        return prop_cache[uid]
    def known(uid, fields):
        v = props(uid)
        return all(v.get(FIELDS[m]) is not None for m in fields) and all(v.get(f) == 0 for f in (2,3,5))
    def model(uid):
        return str(engine.keys[uid]['key_id']) if uid else None
    def ordinary(uid):
        row = KEY_CATALOG.get(int(model(uid)), ()) if uid else ()
        return bool(row and row[0] == 2 and not row[1] and not row[3])
    def effects(ids, entry):
        models = [model(u) for u in ids if u and model(u) in catalog]
        return _scenario_hit_effects(models, catalog, entry)
    choices, skipped, prepared = {}, {}, {}
    fields_map = {'attack':'attack', 'crit_rate':'crit_pp', 'crit_damage':'crit_damage_pp'}
    for p in order:
        check()
        if p in locked or p not in evidence:
            continue
        if any(a[0] == p for a in explicit):
            skipped[p] = '장착품 지정 인형은 현재 장비 비교에서 제외'
            continue
        did = engine.members[p]
        ids = draft[p]['keys']
        if any(u and (u in reserved or effect_key_model_token(engine.keys[u]) in reserved_models) for u in ids):
            skipped[p] = '현재 키가 다른 슬롯의 필수 장착품으로 지정됨'
            continue
        empty = engine.observed_empty_key_slots(did)
        fields = set(fields_map.values()) | {m for m,_,_ in minima.get(p, ())}
        if any((not u and i not in empty) or (u and not known(u, fields)) for i,u in enumerate(ids)):
            skipped[p] = '현재 슬롯 또는 능력치 미확인'
            continue
        old_models = [model(u) for u in ids if u and model(u) in catalog]
        if len(old_models) != len(set(old_models)):
            skipped[p] = '동일 기존 효과 중첩 규칙 미확인'
            continue
        metrics, factors = {}, {}
        try:
            for m in fields:
                calc = panel.calculated_combat_metric(int(did), m)
                if calc['status'] != 'calculated' or calc['exact'] is None:
                    raise ValueError('능력치 계산 미완료')
                detail = panel.metric(int(did), m, display_mode='detail')
                primary = m in ('attack','defense','hp')
                section = 'bonus_pp' if primary else 'direct'
                key_term = next((r['value'] for r in detail['rows'] if r['key'] == (section,'keys')), None)
                old = sum((Fraction(props(u)[FIELDS[m]]) for u in ids if u), Fraction(0))
                if key_term is None or key_term < old:
                    raise ValueError('현재 공용키와 패널 불일치')
                factor = Fraction(detail['groups']['base']['subtotal'],100) if primary else Fraction(1)
                if factor <= 0:
                    raise ValueError('기초 능력치 오류')
                metrics[m], factors[m] = Fraction(calc['exact']), factor
        except (ValueError, KeyError, TypeError):
            skipped[p] = '계정 패널 및 공용키 구성 미확인'
            continue
        entries = evidence[p]
        raw = damage_contexts[p]
        if not isinstance(raw,(list,tuple)) or len(raw) != len(entries):
            raise ValueError('타격 수와 전투 수치 개수 불일치')
        values = [validate_scenario_damage_context(v) for v in raw]
        if any(v[f] != metrics[m] for v in values for f,m in fields_map.items()):
            raise ValueError('교체 비교는 현재 계정 공격력·치명률·치명 피해와 일치해야 합니다.')
        bases = [_scenario_damage_index(v, effects=effects(ids,e)) for v,e in zip(values,entries)]
        slots = [i for i,u in enumerate(ids) if (u and (ordinary(u) or model(u) in catalog))
                 or (not u and fill_empty_keys and i in empty)]
        if not slots:
            skipped[p] = '교체 가능한 검토 슬롯 없음'
            continue
        prepared[p] = (did, ids, fields, metrics, factors, entries, values, bases, slots)

    # Only donors that passed every account/panel/context check participate.
    # Slots that cannot be replaced are never exposed as incoming resources.
    transferable = {}
    if allow_member_transfers:
        from .key_allocation import key_owner_compatible
        claims_by_uid = {}
        for owner, records in engine.key_slots.items():
            for row in records:
                if row['kind'] in ('common_uids', 'bond_uids') and row.get('value'):
                    claims_by_uid.setdefault(str(row['value']), []).append((owner, row['kind']))
        for p, (did, ids, _, _, _, _, _, _, slots) in prepared.items():
            for i in slots:
                uid = ids[i]
                if not uid:
                    continue
                if (claims_by_uid.get(uid) == [(did, 'common_uids')]
                        and key_owner_compatible({'owner_link': engine.key_owners.get(uid)}, did)):
                    transferable[uid] = p
    for p, (did, ids, fields, metrics, factors, entries, values, bases, slots) in prepared.items():
        options = {}
        eligible = []
        compatible = set(pool.choices(did,'keys'))
        available = (compatible - occupied) | {
            u for u, owner in transferable.items() if owner != p and u in compatible}
        for uid in sorted(available - reserved):
            check()
            if (model(uid) in catalog or ordinary(uid)) and (
                    effect_key_model_token(engine.keys[uid]) not in reserved_models and known(uid, fields)):
                eligible.append(uid)
        total_weight = sum(e['weight'] for e in entries)
        # Keys have no per-slot stat/effect difference. Compare sets of incoming
        # copies and sets of replaced positions, not all their permutations.
        deltas = {uid: {f: Fraction(props(uid)[FIELDS[f]])*factors[f] for f in fields}
                  for uid in set(eligible) | set(ids)}
        for n in range(1, min(max_effect_slots, len(slots), len(eligible))+1):
            for replaced in combinations(slots, n):
                removed = {f: sum((deltas[ids[i]][f] for i in replaced), Fraction(0)) for f in fields}
                for incoming in combinations(eligible, n):
                    tick()
                    new_ids = list(ids)
                    for slot, uid in zip(replaced, incoming):
                        new_ids[slot] = uid
                    models = [model(u) for u in new_ids if u and model(u) in catalog]
                    if len(models) != len(set(models)):
                        continue
                    final = {f: metrics[f] - removed[f] + sum((deltas[u][f] for u in incoming), Fraction(0)) for f in fields}
                    if any(final[f] < amount for f,amount,ignore in minima.get(p,()) if not ignore):
                        continue
                    if final['attack'] <= 0 or final['crit_pp'] < 0 or final['crit_damage_pp'] < 100:
                        continue
                    gain = sum((e['weight'] * (_scenario_damage_index(dict(v, **{f:final[k] for f,k in fields_map.items()}),
                        effects=effects(new_ids,e))/base-1) for e,v,base in zip(entries,values,bases)), Fraction(0))*1000/total_weight
                    # For identical incoming copies, only the best placement can
                    # matter to other members. On ties keep the first stable one.
                    group = tuple(sorted(u for u in new_ids if u)) if allow_member_transfers else incoming
                    if (gain > 0 or (allow_member_transfers and gain == 0)) and (
                            group not in options or gain > options[group][0]):
                        options[group] = (gain, replaced, final, metrics, incoming)
        if allow_member_transfers:
            # The private keep is a real resource consumer and wins equal-gain
            # ties unless a different assignment improves a later member.
            options[tuple(sorted(u for u in ids if u))] = (Fraction(0), (), metrics, metrics, ())
        if options:
            choices[p] = options
        else:
            skipped[p] = '현재보다 높은 비교 지표와 필수 목표를 만족하는 여유 키 없음'
    positions = list(choices)
    proposals, joint, retained = [], {}, {}
    selected_groups = {}
    if positions and allow_member_transfers:
        selected_groups = _transfer_group_assignment(choices, tick)
    elif positions and max_effect_slots == 1:
        columns = sorted({group[0] for opts in choices.values() for group in opts})
        # Exact ordinal ranks per member, strict lexicographic priority. Private
        # zero columns permit every member to retain current gear.
        integers, multipliers, span = {}, {}, 1
        for p in reversed(positions):
            ranks = {gain:i for i,gain in enumerate(sorted({v[0] for v in choices[p].values()}), 1)}
            integers[p] = {group[0]:ranks[v[0]] for group,v in choices[p].items()}
            multipliers[p] = span
            span *= max(integers[p].values()) + 1
        matrix = [[integers[p][u]*multipliers[p] if u in integers[p] else -span for u in columns]
                  + [0 if j == i else -span for j in range(len(positions))] for i,p in enumerate(positions)]
        selected = _maximum_assignment(matrix, check_cancel=check)
        selected_groups = {p: (columns[col],) for p,col in zip(positions,selected) if col < len(columns)}
    elif positions:
        selected_groups = _replacement_group_assignment(choices, tick)
    for p in positions:
        group = selected_groups.get(p)
        if group is None or (not allow_member_transfers and not group):
            skipped[p] = '다른 우선순위 인형에게 여유 키 배정'
            continue
        gain, slots, final, before, incoming = choices[p][group]
        if not slots:
            skipped[p] = '현재 장착 유지'
            if not allow_member_transfers:
                continue
        for slot, uid in zip(slots, incoming):
            proposals.append(dict(position=p, slot=slot, model=model(uid), requirement=uid,
                old_uid=draft[p]['keys'][slot], source_position=transferable.get(uid),
                weighted_units=[gain.numerator,gain.denominator],
                before_metrics={f:[v.numerator,v.denominator] for f,v in before.items()},
                final_metrics={f:[v.numerator,v.denominator] for f,v in final.items()}))
        joint[p] = [gain.numerator,gain.denominator]
        for i,u in enumerate(draft[p]['keys']):
            if u and i not in slots:
                retained[p,'keys',i] = u
    if allow_member_transfers:
        # Validate the complete simultaneous plan, not intermediate moves.
        from copy import deepcopy
        final_draft = deepcopy(draft)
        for row in proposals:
            final_draft[row['position']]['keys'][row['slot']] = row['requirement']
        engine.validate(final_draft)
    check()
    return dict(proposals=proposals, skipped=skipped, profile_evidence=evidence,
                joint_damage_units=joint, retained_requirements=retained,
                score_kind='single_key_replacement_research_gain' if max_effect_slots == 1 else 'joint_key_replacement_research_gain',
                examined=work, member_transfers=allow_member_transfers)
