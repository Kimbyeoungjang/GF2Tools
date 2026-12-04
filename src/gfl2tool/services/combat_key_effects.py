"""Explicitly confirmed, revision-pinned key effect research subset.

Only the reviewed property coefficients are applied. The caller confirms the
particular effect on the particular hit (not merely key ownership). Unreviewed
and partial key changes are rejected in comparisons; panel properties are never
applied twice. No automatic activation, target selection or turn interpretation.
"""
from collections import Counter
from operator import eq, ne, le, is_, contains
from decimal import Decimal

from .combat_key_catalog import KEY_CATALOG
from .doll_combat.registry import (KEY_EFFECTS as _RULES, PARTIAL_KEYS as _PARTIAL,
                                   HIT_GUARDS, PROPERTY_ELEMENTS, REQUIRES_EFFECTS)

REVISION = '1216453'
# Rejection predicates are defined in owner modules; shared evaluation preserves
# the original optional-state semantics of the explicit confirmation engine.
_OPERATORS = {'eq': eq, 'ne': ne, 'le': le, 'is': is_,
              'not_in': lambda value, allowed: not contains(allowed, value)}

_DIRECT = {'hit_damage', 'target_damage_taken', 'outround_dam', 'aoe_dam',
           'crit_mult', 'crit_rate', 'attack_buff', 'defense_ignore'}


def key_effect_rules():
    """Return reviewed numeric properties and exact confirmation inputs."""
    return {kid: [dict(effect_id=f'{kid}:{bid}', rule_id=f'{kid}:{bid}:{prop}', buff_id=bid, property=prop,
                       source_units=units, channel=channel, max_stacks=cap,
                       condition=label, partial_key=kid in _PARTIAL)
                  for bid, prop, units, channel, cap, label in rules]
            for kid, rules in sorted(_RULES.items())}


def _validate_key_ids(ids):
    if type(ids) is list and not ids:
        return ids
    if (not isinstance(ids, list) or len(ids) > 16 or
            any(type(i) is not int or i not in KEY_CATALOG or KEY_CATALOG[i][0] == 0 for i in ids)):
        raise ValueError('확인된 장착형 키 ID 0~16개 필요')
    counts = Counter(ids)
    if any(n>1 and KEY_CATALOG[i][:2] != (2, 0) for i,n in counts.items()):
        raise ValueError('전투 스킬 또는 인형 전용 키 모델 중복은 계산할 수 없습니다.')
    types = Counter(KEY_CATALOG[i][0] for i in ids)
    if any(types[t]>limit for t,limit in ((1,3),(2,3),(3,1),(4,1),(5,1))):
        raise ValueError('키 종류별 장착 개수 초과')
    owners = {KEY_CATALOG[i][3] for i in ids if KEY_CATALOG[i][0] != 2 and KEY_CATALOG[i][3]}
    if len(owners)>1:
        raise ValueError('다른 인형 전용 키를 함께 계산할 수 없습니다.')
    return ids


def key_confirmation_template(ids):
    return {f'{kid}:{row[0]}': None for kid in _validate_key_ids(ids) for row in _RULES.get(kid, ())}


def unmodeled_key_ids(ids):
    return sorted(i for i in _validate_key_ids(ids) if i not in _RULES or i in _PARTIAL)


def validate_key_comparison(before_ids, after_ids):
    if unmodeled_key_ids(before_ids) != unmodeled_key_ids(after_ids):
        raise ValueError('미계산 또는 부분 해석 키 변경은 비교할 수 없습니다.')
    owners = {KEY_CATALOG[i][3] for i in before_ids+after_ids if KEY_CATALOG[i][0] != 2 and KEY_CATALOG[i][3]}
    if len(owners)>1:
        raise ValueError('추천 전후 인형 전용 키 소유 인형 불일치')


def resolve_key_effects(*, revision, key_ids, confirmations, hit_state=None):
    if revision != REVISION:
        raise ValueError('키 효과 참조 리비전 불일치')
    ids = _validate_key_ids(key_ids)
    template = key_confirmation_template(ids)
    if not isinstance(confirmations, dict) or set(confirmations) != set(template):
        raise ValueError('키별 효과 발동 상태를 빠짐없이 명시해야 합니다.')
    if hit_state is not None and not isinstance(hit_state, dict):
        raise ValueError('타격 상태 입력 오류')
    result, seen = [], {}
    for kid in ids:
        for bid, prop, units, channel, cap, label in _RULES.get(kid, ()):
            value = confirmations[f'{kid}:{bid}']
            if cap == 1 and type(value) is bool:
                count = int(value)
            elif cap > 1 and type(value) is int and 0 <= value <= cap:
                count = value
            else:
                raise ValueError('키 효과는 명시적 참/거짓 또는 허용 범위 스택 필요')
            if count:
                if bid in seen and seen[bid] != kid:
                    raise ValueError('동일 버프 중복 적용은 지원하지 않습니다.')
                seen[bid] = kid
                if hit_state is not None:
                    if any(_OPERATORS[op](hit_state.get(field, default), value)
                           for field, op, value, default in HIT_GUARDS.get(kid, ())):
                        raise ValueError('키 효과와 타격 상태 불일치')
            element_rule = PROPERTY_ELEMENTS.get(kid)
            if element_rule and prop == element_rule[0] and count:
                if hit_state is None or hit_state.get('element') is None:
                    raise ValueError('연소 피해 효과의 타격 속성 명시 필요')
                if hit_state['element'] != element_rule[1]:
                    count = 0
            result.append(dict(kind='key', key_id=kid, skill_id=KEY_CATALOG[kid][1], buff_id=bid,
                               source_property=prop, channel=channel, active=bool(count),
                               percent=Decimal(abs(units)*count)/10, count=count, condition=label,
                               included_in_hit=channel in _DIRECT))
    # Additional branch only exists alongside the base area property, and the
    # additional movement-debuff penetration presupposes the basic effect.
    for kid, (base, extra) in REQUIRES_EFFECTS.items():
        if kid in ids and confirmations[f'{kid}:{extra}'] and not confirmations[f'{kid}:{base}']:
            raise ValueError('추가 효과는 기본 효과와 함께 확인해야 합니다.')
    return {'revision': revision, 'effects': result, 'unmodeled_key_ids': unmodeled_key_ids(ids),
            'scope': 'confirmed per-hit key properties only; no automatic trigger, panel property, ally propagation or skill replacement'}
