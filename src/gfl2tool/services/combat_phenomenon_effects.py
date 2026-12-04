"""Reviewed own-hit subset of core phenomenon skills.

The caller supplies active skill IDs and pre-hit conditions; no stage activation,
stat rebasing, ally propagation or summons are inferred. Other skill references
are explicitly excluded. Numeric coefficients are reviewed source-derived rules.
"""
from decimal import Decimal

from .combat_effect_rules import ELEMENTS, REVISION
from .combat_formula_research import _number
from .combat_scenarios import MAX_GROUPS, compare_combat_scenarios

# All distinct skill references of the revision-pinned 402 phenomenon stages.
_KNOWN = frozenset((40000010, 40000020, 40000030, 40000040, 40000050, 40000060,
                    40000070, 40000080, 40000090, 40000100, 40000110, 40000120,
                    40000130, 40000140, 40000150, 40000160, 40000170,
                    40010010, 40010020, 40010030, 40010040, 40010050, 40010060,
                    40010070, 40010080, 40010090, 40010110, 40010120, 40010130,
                    40010140, 40010150, 40010160, 40010170, 40010180, 40010190,
                    40010200, 40010210, 40010220, 40010230, 40010270, 40010280,
                    40010300, 40010310, 40010320, 40010330, 40010340, 40010350,
                    40010360, 40010370, 40010380, 40020010, 40020020, 40020030,
                    40020040, 40020050, 40020060, 40020070, 40020080, 40020090,
                    40020100, 40020110, 40020120))
_RULES = {
    40000010: (100, 'target_stability_broken', 'eq', True),
    40000020: (120, 'hit_target_count', 'eq', 1),
    40000030: (120, 'target_distance', 'gt', 5),
    40000040: (120, 'hit_target_count', 'ge', 2),
    40000050: (100, 'target_hp_permille', 'le', 500),
    40000060: (120, 'target_distance', 'le', 3),
    40000150: (120, 'self_stability_positive', 'eq', True),
    40010020: (50, 'support_attack', 'eq', True),
    40010030: (50, 'target_defense_debuff', 'eq', True),
    40010040: (50, 'target_ice_debuff', 'eq', True),
    40010050: (50, 'target_fire_debuff', 'eq', True),
    40010060: (50, 'target_acid_debuff', 'eq', True),
    40010070: (50, 'target_electric_debuff', 'eq', True),
    40010080: (50, 'target_water_debuff', 'eq', True),
    40010090: (80, 'ambush', 'eq', True),
    40010130: (50, 'target_movement_debuff', 'eq', True),
    40010110: (50, 'consecutive_same_target', 'eq', True),
    40010120: (50, 'consecutive_same_target', 'eq', True),
    40010350: (50, 'not_moved_this_turn', 'eq', True),
    40010300: (30, 'hp_permille', 'le', 500),
    40010310: (50, 'shielded', 'eq', True),
    40010340: (80, 'melee', 'eq', True),
    40010360: (80, 'active_attack', 'eq', True),
    40010370: (80, 'target_water_tile', 'eq', True),
    40020120: (50, 'element', 'in', tuple(sorted(set(ELEMENTS) - {'physical'}))),
}
for _i, _element in enumerate(('ice', 'fire', 'acid', 'electric', 'water', 'physical'), 5):
    _RULES[40020000 + _i * 10] = (50, 'element', 'eq', _element)

_CRITICAL_IDS = {40010120}
_FIELDS = {r[1] for r in _RULES.values()}
_INT_BOUNDS = {'hit_target_count': (1, 999), 'target_distance': (0, 9999),
               'target_hp_permille': (0, 1000), 'hp_permille': (0, 1000)}
_BOOL_FIELDS = _FIELDS - set(_INT_BOUNDS) - {'element'}


def supported_phenomenon_hit_rules():
    return {sid: {'units_tenth_percent': units, 'field': field, 'operator': op, 'expected': value,
                  'channel': 'crit_damage_bonus_pp' if sid in _CRITICAL_IDS else 'damage_bonus_percent'}
            for sid, (units, field, op, value) in sorted(_RULES.items())}


def known_phenomenon_skills():
    return frozenset(_KNOWN)


def _ids(ids):
    if (not isinstance(ids, list) or len(ids) > 6 or any(type(i) is not int or i not in _KNOWN for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('활성 현상 스킬은 확인된 ID 0~6개, 중복 불가')
    return [i for i in ids if i in _RULES], [i for i in ids if i not in _RULES]


def required_phenomenon_fields(ids):
    supported, _ = _ids(ids)
    return {_RULES[i][1] for i in supported}


def _matches(value, op, expected):
    if op == 'eq':
        return value == expected
    if op == 'gt':
        return value > expected
    if op == 'ge':
        return value >= expected
    if op == 'le':
        return value <= expected
    return value in expected


def resolve_phenomenon_hit(*, revision, stacking_model, active_skill_ids, state):
    if revision != REVISION or stacking_model != 'assume_additive':
        raise ValueError('현상 리비전 및 합연산 가정 명시 필요')
    supported, excluded = _ids(active_skill_ids)
    required = required_phenomenon_fields(active_skill_ids)
    if not isinstance(state, dict) or set(state) - _FIELDS or required - set(state):
        raise ValueError('현상 타격 상태 누락 또는 미지원 입력')
    for k, v in state.items():
        if k in _BOOL_FIELDS and type(v) is not bool:
            raise ValueError('현상 조건은 명시적인 참/거짓 필요')
        if k in _INT_BOUNDS and (type(v) is not int or not _INT_BOUNDS[k][0] <= v <= _INT_BOUNDS[k][1]):
            raise ValueError('현상 조건 수치 범위 오류')
        if k == 'element' and (not isinstance(v, str) or v not in ELEMENTS):
            raise ValueError('현상 피해 속성 오류')
    effects, total, crit = [], Decimal(0), Decimal(0)
    for sid in supported:
        units, field, op, value = _RULES[sid]
        active = _matches(state[field], op, value)
        amount = Decimal(units) / 10
        if active:
            if sid in _CRITICAL_IDS:
                crit += amount
            else:
                total += amount
        effects.append({'skill_id': sid, 'active': active, 'percent': amount,
                        'channel': 'crit_damage_bonus_pp' if sid in _CRITICAL_IDS else 'damage_bonus_percent'})
    return {'revision': revision, 'effects': effects, 'damage_bonus_percent': total, 'crit_damage_bonus_pp': crit,
            'excluded_skill_ids': excluded,
            'scope': 'explicit active own-hit subset only; no stat effects, allied auras, summon damage or automatic triggers'}


def compare_phenomenon_hit_scenarios(*, revision, stacking_model, before, after, before_skill_ids, after_skill_ids, hits):
    """Research-only comparison with explicit active skills, no stage inference."""
    _, old_excluded = _ids(before_skill_ids)
    _, new_excluded = _ids(after_skill_ids)
    if set(old_excluded) != set(new_excluded):
        raise ValueError('미계산 현상 변경이 포함된 비교는 지원하지 않습니다.')
    if not isinstance(hits, list) or not 1 <= len(hits) <= MAX_GROUPS:
        raise ValueError('타격 그룹은 1~64개')
    prepared, traces = [], []
    for hit in hits:
        if not isinstance(hit, dict) or not {'before_state','after_state','before','after'} <= set(hit):
            raise ValueError('타격별 현상 조건 및 수동 효과 필요')
        row = {k:v for k,v in hit.items() if k not in ('before_state','after_state')}
        trace = {}
        for side, ids in (('before', before_skill_ids), ('after', after_skill_ids)):
            resolved = resolve_phenomenon_hit(revision=revision, stacking_model=stacking_model,
                                               active_skill_ids=ids, state=hit[side+'_state'])
            if not isinstance(row[side], dict) or 'damage_bonus_percent' not in row[side]:
                raise ValueError('수동 피해 효과 필요')
            effects = dict(row[side])
            for channel in ('damage_bonus_percent', 'crit_damage_bonus_pp'):
                effects[channel] = _number(effects.get(channel), channel) + resolved[channel]
            row[side] = effects
            trace[side] = resolved
        prepared.append(row)
        traces.append(trace)
    result = compare_combat_scenarios(before, after, prepared)
    result['phenomenon_effects'] = traces
    result['scope'] = 'explicit active conditional phenomenon subset; unchanged unmodeled effects excluded; additive research hypothesis only'
    return result
