"""Read-only, observation-driven comparison of *hypothetical* GF2 hit rounding.

This is deliberately independent of the real optimizer and uses only manually
entered, fully resolved battle inputs. Community mechanics are not verified
against the running game; an exact match is consistency, not proof.
"""
from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil
from typing import Mapping, Sequence

from .combat_formula_research import _number, research_damage_scenario

MAX_HITS = 200
DAMAGE_FIELDS = frozenset({
    'snapshot', 'final_attack', 'target_defense', 'skill_multiplier',
    'scaling_value', 'penetration_value', 'damage_bonus_percent',
    'weakness_count', 'crit_damage_percent', 'cover_multiplier',
    'fixed_damage', 'is_critical', 'observed_damage',
})
_REQUIRED = frozenset({
    'final_attack', 'target_defense', 'skill_multiplier', 'weakness_count',
    'crit_damage_percent', 'cover_multiplier', 'fixed_damage',
    'is_critical', 'observed_damage',
})


def _as_decimal(value, label):
    number = _number(value, label)
    if number < 0:
        raise ValueError(f'{label}: 음수 관측값')
    return number


def _as_crit(value):
    if type(value) is bool:
        return value
    if isinstance(value, str) and value.strip() in ('0', '1'):
        return value.strip() == '1'
    if type(value) is int and value in (0, 1):
        return value == 1
    raise ValueError('is_critical은 0/1만 허용합니다')


def _ceil(number):
    return Fraction(ceil(number))


def _display_fraction(number):
    with localcontext() as context:
        context.prec = 40
        return Decimal(number.numerator) / Decimal(number.denominator)


def compare_damage_observations(observations: Sequence[Mapping], *,
                                tolerance: str | Decimal = '0') -> dict:
    """Rank three post-multiplier rounding candidates against supplied hits.

    'separate_ceil' is the RC45 community-formula hypothesis; others exist
    solely to falsify rounding assumptions, NOT as asserted game mechanics.
    All multipliers/defense are already resolved by the caller; no automatic
    deduction of buffs, cover, penetration or critical event is attempted.
    """
    if isinstance(observations, (str, bytes, Mapping)) or not isinstance(observations, (list, tuple)):
        raise ValueError('타격 관측값 목록이 필요합니다')
    if not 1 <= len(observations) <= MAX_HITS:
        raise ValueError(f'타격 관측값은 1~{MAX_HITS}개여야 합니다')
    tolerance_value = _as_decimal(tolerance, '허용 오차')
    if tolerance_value > 100:
        raise ValueError('허용 오차는 최대 100입니다')
    rows = []
    for n, original in enumerate(observations, 1):
        if not isinstance(original, Mapping) or set(original) - DAMAGE_FIELDS:
            raise ValueError(f'{n}행: 지원하지 않는 필드')
        if any(original.get(k) in (None, '') for k in _REQUIRED):
            raise ValueError(f'{n}행: 필수 입력 누락')
        name = original.get('snapshot') or f'hit-{n}'
        if not isinstance(name, str) or len(name) > 80:
            raise ValueError(f'{n}행: 관측 이름 오류')
        is_critical = _as_crit(original['is_critical'])
        observed = _as_decimal(original['observed_damage'], '관측 피해량')
        try:
            result = research_damage_scenario(
                final_attack=original['final_attack'],
                target_defense=original['target_defense'],
                skill_multiplier=original['skill_multiplier'],
                scaling_value=None if original.get('scaling_value') in (None, '') else original['scaling_value'],
                penetration_value=None if original.get('penetration_value') in (None, '') else original['penetration_value'],
                damage_bonus_percent=original.get('damage_bonus_percent') or 0,
                weakness_count=int(original['weakness_count']),
                crit_rate_percent=100 if is_critical else 0,
                crit_damage_percent=original['crit_damage_percent'],
                cover_multiplier=original['cover_multiplier'],
                fixed_damage=original['fixed_damage'],
            )
        except (ValueError, TypeError) as exc:
            raise ValueError(f'{n}행: {exc}') from exc
        # Reject non-integral weakness values: int('1.5') rejects naturally,
        # but a float input must not silently truncate to 1.
        if type(original['weakness_count']) is bool or str(original['weakness_count']).strip() not in ('0', '1', '2'):
            raise ValueError(f'{n}행: 약점 개수 0/1/2만 허용')
        unrounded = result['damage_before_rounding_exact'] * (
            Fraction(_number(original['crit_damage_percent'], '치명 피해')) / 100 if is_critical else 1)
        fixed = Fraction(_number(original['fixed_damage'], '고정 피해'))
        rows.append({'snapshot': name, 'observed_damage': observed,
                     'main_unrounded': unrounded, 'fixed_unrounded': fixed,
                     'is_critical': is_critical})
    alternatives = []
    exact_metrics = {}
    exact_predictions = {}
    for key in ('separate_ceil', 'combined_ceil', 'unrounded'):
        measurements = []
        predictions, errors = [], []
        for row in rows:
            main, fixed = row['main_unrounded'], row['fixed_unrounded']
            predicted = (_ceil(main) + _ceil(fixed) if key == 'separate_ceil' else
                         _ceil(main + fixed) if key == 'combined_ceil' else main + fixed)
            error = predicted - Fraction(row['observed_damage'])
            predictions.append(predicted)
            errors.append(abs(error))
            measurements.append({'snapshot': row['snapshot'], 'is_critical': row['is_critical'],
                                 'predicted_damage': _display_fraction(predicted),
                                 'predicted_exact': str(predicted),
                                 'observed_damage': row['observed_damage'],
                                 'error': _display_fraction(error)})
        exact_metrics[key] = (max(errors), sum(errors, Fraction(0)))
        exact_predictions[key] = tuple(predictions)
        alternatives.append({'rounding': key, 'consistent': all(e <= Fraction(tolerance_value) for e in errors),
                             'max_absolute_error': _display_fraction(exact_metrics[key][0]),
                             'total_absolute_error': _display_fraction(exact_metrics[key][1]),
                             'measurements': measurements})
    alternatives.sort(key=lambda h: (*exact_metrics[h['rounding']], h['rounding']))
    consistent = [m for m in alternatives if m['consistent']]
    status = ('no_matching_hypothesis' if not consistent else
              'one_consistent_hypothesis_not_verified' if len(consistent) == 1 else
              'ambiguous_multiple_hypotheses')
    signatures = {}
    for candidate in alternatives:
        predictions = exact_predictions[candidate['rounding']]
        signatures.setdefault(predictions, []).append(candidate['rounding'])
    ambiguous = [group for group in signatures.values() if len(group) > 1]
    notes = ['방어력·버프·엄폐·스킬 계수·치명 여부는 사용자가 확정해 입력한 값으로만 취급합니다.']
    if ambiguous:
        notes.append('일부 올림 가설은 입력한 타격에서는 동일 피해량을 예측하므로 구별할 수 없습니다.')
    if not consistent:
        notes.append('일치 실패는 누락된 효과, 입력 오류 또는 후보 밖 계산식을 뜻할 수 있습니다.')
    return {
        'status': status,
        'source_and_certainty': 'manual battle observations / unverified community hypotheses',
        'hits': len(rows), 'critical_hits': sum(row['is_critical'] for row in rows),
        'tolerance': tolerance_value, 'consistent_hypotheses': len(consistent),
        'indistinguishable_prediction_groups': ambiguous,
        'hypotheses': alternatives, 'notes': notes,
    }
