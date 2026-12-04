"""Revision-pinned conditional remolding hit modifiers, not a full remolding engine.

Only selected conditional options are modeled. Core/stat effects may already be
in the supplied panels and must not be counted again. The caller asserts the
pre-hit conditions and the additive stacking hypothesis; no inventory inference.
"""
from collections.abc import Mapping
from decimal import Decimal

from .combat_effect_rules import ELEMENTS, REVISION
from .combat_formula_research import _number
from .combat_scenarios import MAX_GROUPS, compare_combat_scenarios

_RULES = {}


def _register(group, channel, values, key, expected):
    for level, units in enumerate(values, 1):
        _RULES[group*100+level] = (channel, units, key, expected)


for group, key, expected in ((12002, 'target_boss', True), (12003, 'damage_kind', 'single'),
                             (12004, 'damage_kind', 'area')):
    _register(group, 'crit_damage_bonus_pp', (15,20,30,35,45,50), key, expected)
for group, key, expected in ((14002, 'target_boss', True), (14003, 'damage_kind', 'single'),
                             (14004, 'damage_kind', 'area')):
    _register(group, 'damage_bonus_percent', (20,25,35,40,50,55), key, expected)
for i, element in enumerate(('fire','ice','acid','water','electric','physical'), 1):
    _register(22000+i, 'crit_damage_bonus_pp', (2,4,6,8,10), 'element', element)
    _register(24000+i, 'damage_bonus_percent', (2,5,8,11,14), 'element', element)
for i, key in ((7,'active_attack'),(8,'out_of_turn')):
    _register(22000+i, 'crit_damage_bonus_pp', (2,5,8,11,14), key, True)
    _register(24000+i, 'damage_bonus_percent', (2,6,10,14,18), key, True)
_register(22010, 'damage_bonus_percent', (4,8,12), 'target_within_3', True)
_register(24009, 'damage_bonus_percent', (5,10), 'target_stability_broken', True)
_register(24010, 'damage_bonus_percent', (4,8,12), 'target_outside_6', True)

_BOOL_FIELDS = {'target_boss','active_attack','out_of_turn','target_within_3',
                'target_stability_broken','target_outside_6'}
_FIELDS = _BOOL_FIELDS | {'damage_kind','element'}


def supported_remolding_hit_rules():
    return {i: {'channel':channel,'units_tenth_percent':units,'condition':{key:expected}}
            for i,(channel,units,key,expected) in sorted(_RULES.items())}


def resolve_remolding_hit_effects(*, revision, stacking_model, option_ids, state):
    if revision != REVISION or stacking_model != 'assume_additive':
        raise ValueError('리비전 및 합연산 가정 명시 필요')
    if not isinstance(option_ids, list) or len(option_ids)>32:
        raise ValueError('선택 특성 목록은 최대 32개')
    if any(type(i) is not int or i not in _RULES for i in option_ids):
        raise ValueError('지원하지 않는 리몰딩 특성 ID (패널 능력치/전파 효과 포함)')
    if not isinstance(state, Mapping) or set(state)-_FIELDS:
        raise ValueError('리몰딩 전투 상태 형식 오류')
    required = {_RULES[i][2] for i in option_ids}
    if required-set(state):
        raise ValueError('리몰딩 조건 누락: '+', '.join(sorted(required-set(state))))
    if any(type(state[k]) is not bool for k in _BOOL_FIELDS & set(state)):
        raise ValueError('리몰딩 조건은 명시적인 참/거짓 필요')
    if ('element' in state and state['element'] not in ELEMENTS
            or 'damage_kind' in state and state['damage_kind'] not in ('single','area')):
        raise ValueError('리몰딩 피해 속성/형식 오류')
    if state.get('target_within_3') and state.get('target_outside_6'):
        raise ValueError('대상 거리 조건이 모순됩니다.')
    totals = {'damage_bonus_percent':Decimal(0),'crit_damage_bonus_pp':Decimal(0)}
    rows = []
    for i in option_ids:
        channel, units, key, expected = _RULES[i]
        active = state[key] == expected
        amount = Decimal(units)/10
        if active:
            totals[channel] += amount
        rows.append({'option_id':i,'channel':channel,'percent':amount,'active':active,'condition':{key:expected}})
    return {'scope':'explicit selected conditional options only; duplicate occurrences additive assumption',
            'effects':rows,'assumed_additive_totals':totals}


def compare_remolding_hit_scenarios(*, revision, stacking_model, before, after, before_option_ids, after_option_ids, hits):
    """Read-only conditional option comparison using existing manual hit inputs.

    The panel and manual effects must exclude the conditional options modeled here.
    Other remolding options, weapon/set effects and combat states are not inferred.
    """
    if not isinstance(hits,list) or not 1<=len(hits)<=MAX_GROUPS:
        raise ValueError('타격 그룹은 1~64개')
    prepared, traces = [], []
    for hit in hits:
        if not isinstance(hit,dict) or not {'before_state','after_state','before','after'}<=set(hit):
            raise ValueError('타격별 리몰딩 조건 및 수동 효과 필요')
        row = {k:v for k,v in hit.items() if k not in ('before_state','after_state')}
        trace = {}
        for side, ids in (('before',before_option_ids),('after',after_option_ids)):
            resolved = resolve_remolding_hit_effects(revision=revision,stacking_model=stacking_model,
                option_ids=ids,state=hit[side+'_state'])
            if not isinstance(row[side],Mapping):
                raise ValueError('수동 효과 형식 오류')
            effects = dict(row[side])
            for channel, amount in resolved['assumed_additive_totals'].items():
                if channel not in effects:
                    raise ValueError('수동 효과 입력 누락: '+channel)
                effects[channel] = _number(effects[channel],channel)+amount
            row[side] = effects
            trace[side] = resolved
        prepared.append(row)
        traces.append(trace)
    result = compare_combat_scenarios(before,after,prepared)
    result['remolding_effects'] = traces
    result['scope'] = 'selected conditional remolding options and explicit manual effects; additive research hypothesis only'
    return result


def aggregate_remolding_option_ids(option_ids):
    """Aggregate rolled levels by feature group, not by effect magnitude.

    Six pieces with up to three rolls each. Only the final capped level's
    effect is used. This does not infer which pieces are equipped.
    """
    from collections import Counter
    from gf2_account_import.remolding_catalog import options
    catalog = options()
    if not catalog or not isinstance(option_ids, list) or len(option_ids) > 18:
        raise ValueError('리몰딩 특성 참조 또는 장착 옵션 수 오류')
    caps = {}
    for group, level in catalog.values():
        caps[group] = max(caps.get(group, 0), level)
    totals = Counter()
    for oid in option_ids:
        if type(oid) is not int or oid not in catalog:
            raise ValueError('미확인 리몰딩 특성 ID')
        group, level = catalog[oid]
        totals[group] += level
    rows = []
    for group, raw in sorted(totals.items()):
        level = min(raw, caps[group])
        oid = group*100+level
        if oid not in catalog:
            raise ValueError('리몰딩 합산 레벨 참조 누락')
        rows.append({'option_id':oid, 'raw_level':raw, 'level':level,
                     'overcap':raw-level, 'hit_supported':oid in _RULES})
    return rows


# Use the same pre-hit state as weapon/set comparison. Distance is in tiles;
# a direct active hit cannot be an active heal. No new inferred combat state.
_PLAN_KEYS = {'target_boss':'target_boss', 'damage_kind':'damage_kind', 'element':'element',
              'active_attack':'active_skill', 'out_of_turn':'out_of_turn',
              'target_within_3':'target_distance', 'target_outside_6':'target_distance',
              'target_stability_broken':'target_stability_broken'}


def plan_remolding_ids(ids):
    """Validate *effective* levels, including explicitly unmodeled groups."""
    from gf2_account_import.remolding_catalog import options
    catalog = options()
    if (not isinstance(ids, list) or len(ids)>18 or not catalog
            or any(type(i) is not int or i not in catalog for i in ids)
            or len({i//100 for i in ids}) != len(ids)):
        raise ValueError('리몰딩 합산 특성 목록 오류: 그룹당 최종 레벨 하나만 허용')
    return [i for i in ids if i in _RULES], [i for i in ids if i not in _RULES]


def required_plan_remolding_fields(ids):
    supported, _ = plan_remolding_ids(ids)
    return {_PLAN_KEYS[_RULES[i][2]] for i in supported}


def resolve_plan_remolding(*, revision, stacking_model, ids, state):
    supported, excluded = plan_remolding_ids(ids)
    required = required_plan_remolding_fields(ids)
    if not isinstance(state, dict):
        raise ValueError('리몰딩 타격 상태 형식 오류')
    if required-set(state):
        raise ValueError('리몰딩 타격 상태 누락: '+', '.join(sorted(required-set(state))))
    local = {}
    for i in supported:
        key = _RULES[i][2]
        value = state[_PLAN_KEYS[key]]
        if key in ('target_within_3','target_outside_6'):
            if type(value) is not int or not 0 <= value <= 9999:
                raise ValueError('대상 거리 범위 오류')
            value = value <= 3 if key=='target_within_3' else value > 6
        local[key] = value
    result = resolve_remolding_hit_effects(revision=revision, stacking_model=stacking_model,
                                          option_ids=supported, state=local)
    result['unmodeled_option_ids'] = excluded
    return result
