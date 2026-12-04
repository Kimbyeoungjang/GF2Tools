"""Explicit, read-only combat scenarios using the RC45 research hypothesis.

No conditions are inferred from item IDs, skill descriptions or account rows.
The inputs for each side are already-resolved battle effects, not a buff engine.
"""
from collections.abc import Mapping
from decimal import Decimal, localcontext
from .combat_formula_research import _number, research_damage_scenario

_PANEL = {'attack', 'crit_rate', 'crit_damage'}
_COMMON = {'target_defense', 'skill_multiplier', 'weakness_count', 'cover_multiplier'}
_EFFECTS = {'attack_buff_percent', 'crit_rate_bonus_pp', 'crit_damage_bonus_pp',
            'damage_bonus_percent', 'fixed_damage'}
_OVERRIDES = _COMMON | {'scaling_value', 'penetration_value'}
MAX_GROUPS = 64


def _panel(value):
    if not isinstance(value, Mapping) or set(value) != _PANEL:
        raise ValueError('공격력·치명률·치명 피해가 모두 필요합니다.')
    result = {k: _number(value[k], k) for k in _PANEL}
    if result['attack'] <= 0 or result['crit_rate'] < 0 or result['crit_damage'] < 100:
        raise ValueError('능력치 범위 오류')
    return result


def _hit(panel, common, effects, *, flat_attack=Decimal(0)):
    if not isinstance(effects, Mapping) or not _EFFECTS <= set(effects) or set(effects) - (_EFFECTS | _OVERRIDES):
        raise ValueError('전투 효과 입력 누락 또는 지원하지 않는 항목')
    numbers = {k: _number(effects[k], k) for k in _EFFECTS}
    attack = panel['attack'] * (1 + numbers['attack_buff_percent'] / 100) + flat_attack
    options = dict(common)
    options.update({k: effects[k] for k in _OVERRIDES if k in effects})
    return research_damage_scenario(final_attack=attack,
        crit_rate_percent=panel['crit_rate'] + numbers['crit_rate_bonus_pp'],
        crit_damage_percent=panel['crit_damage'] + numbers['crit_damage_bonus_pp'],
        damage_bonus_percent=numbers['damage_bonus_percent'], fixed_damage=numbers['fixed_damage'], **options)


def compare_combat_scenarios(before, after, hits):
    """Compare two panels in 1..64 explicit hit groups, never modify a plan.

    Each group contains count, common battle inputs, and before/after effect
    dictionaries. All five additive effect fields must be explicitly supplied.
    Scaling and attenuation numerator can be overridden per side for special
    skills. Group counts are deterministic, not proc probabilities or DPS.
    """
    before, after = _panel(before), _panel(after)
    if not isinstance(hits, (list, tuple)) or not 1 <= len(hits) <= MAX_GROUPS:
        raise ValueError('타격 그룹은 1~64개여야 합니다.')
    rows = []
    totals = {'before': Decimal(0), 'after': Decimal(0)}
    # Keep finite decimal panel/effect products and expected totals exact within
    # accepted input bounds; the actual ceil decisions use rational arithmetic.
    with localcontext() as ctx:
        ctx.prec = 256
        for i, row in enumerate(hits, 1):
            common_fields = _COMMON | {'count', 'before', 'after'}
            coefficient_fields = (common_fields - {'skill_multiplier'}) | {'skill_coefficient_id'}
            variant_fields = (common_fields - {'skill_multiplier'}) | {'before_skill_coefficient_id','after_skill_coefficient_id'}
            if not isinstance(row, Mapping) or set(row) not in (common_fields, coefficient_fields, variant_fields):
                raise ValueError(f'{i}번째 타격: 입력 항목 오류')
            count = row['count']
            if type(count) is not int or not 1 <= count <= 1000:
                raise ValueError('타격 횟수는 1~1000 정수여야 합니다.')
            common = {k: row[k] for k in _COMMON if k in row}
            result = {'count': count}
            if 'skill_coefficient_id' in row:
                from .combat_skill_coefficients import coefficient_reference
                reference = coefficient_reference(row['skill_coefficient_id'])
                if reference['multiplier'] is None:
                    raise ValueError('검토되지 않은 직접 스킬 계수')
                if any(isinstance(row[side],Mapping) and 'skill_multiplier' in row[side] for side in ('before','after')):
                    raise ValueError('참조 계수와 수동 스킬 배율 동시 사용 금지')
                common['skill_multiplier'] = reference['multiplier']
                result['skill_coefficient_reference'] = reference
            variants = None
            if 'before_skill_coefficient_id' in row:
                from .combat_skill_coefficients import coefficient_reference
                variants = {side:coefficient_reference(row[side+'_skill_coefficient_id']) for side in ('before','after')}
                if any(ref['multiplier'] is None for ref in variants.values()):
                    raise ValueError('검토되지 않은 전후 스킬 계수')
                if any(isinstance(row[side],Mapping) and 'skill_multiplier' in row[side] for side in ('before','after')):
                    raise ValueError('전후 참조 계수와 수동 스킬 배율 동시 사용 금지')
                result['skill_coefficient_references_by_side'] = variants
            for name, panel in (('before', before), ('after', after)):
                options = dict(common, skill_multiplier=variants[name]['multiplier']) if variants else common
                values = _hit(panel, options, row[name])
                result[name] = {k: values[k] for k in ('normal_hit', 'critical_hit', 'expected_damage')}
                totals[name] += count * values['expected_damage']
            rows.append(result)
        return {'model_status': 'community_research_only', 'groups': rows,
                'expected_total': totals, 'difference': totals['after'] - totals['before'],
                'hit_count': sum(row['count'] for row in rows),
                'scope': 'explicit resolved effects and optional selected numeric coefficient candidate; no automatic skills, sets, remolding, turn order or DPS'}
