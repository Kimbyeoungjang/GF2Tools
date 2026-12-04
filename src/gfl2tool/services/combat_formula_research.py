"""Read-only community-formula comparison; NOT verified GF2 combat damage.

This module accepts explicit, already-decoded hypothetical battle inputs. It
never reads account data or alters optimizer objectives. Published references
are documented in the internal research archive. Buff stacking, actual
rounding order, special-character scaling, and extra critical conversions are
NOT inferable from an account snapshot and must be supplied/verified separately.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, localcontext
from fractions import Fraction
from math import ceil


def _number(value, field: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f'{field}: 숫자 필요')
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'{field}: 숫자 필요') from None
    if (not number.is_finite() or number.copy_abs() > Decimal('1e12')
            or not -100 <= number.as_tuple().exponent <= 100 or len(number.as_tuple().digits) > 120):
        raise ValueError(f'{field}: 허용 범위 외')
    return number


def research_panel_attack(fixed, bonus_percent, *, flat_after_percent=0,
                          ceil_prebattle=False, battle_buff_percent=0) -> dict:
    """Compare provisional attack scenarios; does not settle emblem order.

    fixed includes the unit, weapon, attachments, helix and any fixed keys the
    caller explicitly verified; flat_after_percent represents a disputed fixed
    contribution (e.g. an emblem). `ceil_prebattle` is an *optional* community
    rounding hypothesis and NOT enabled in the production optimizer.
    """
    if type(ceil_prebattle) is not bool:
        raise ValueError('올림 시나리오 옵션은 참/거짓만 허용')
    fixed = _number(fixed, '고정 공격력')
    bonus = _number(bonus_percent, '공격 보너스')
    flat = _number(flat_after_percent, '추가 고정 공격력')
    battle = _number(battle_buff_percent, '전투 버프')
    if fixed < 0 or flat < 0 or bonus < -100 or battle < -100:
        raise ValueError('음수 공격력 또는 음수 배율')
    panel = fixed * (1 + bonus / 100) + flat
    alternative = (fixed + flat) * (1 + bonus / 100)
    if ceil_prebattle:
        panel = panel.to_integral_value(rounding=ROUND_CEILING)
        alternative = alternative.to_integral_value(rounding=ROUND_CEILING)
    final = panel * (1 + battle / 100)
    alternative_final = alternative * (1 + battle / 100)
    if ceil_prebattle:
        final = final.to_integral_value(rounding=ROUND_CEILING)
        alternative_final = alternative_final.to_integral_value(rounding=ROUND_CEILING)
    return {
        'provisional_panel_attack': panel,
        'alternative_panel_attack': alternative,
        'provisional_battle_attack': final,
        'alternative_battle_attack': alternative_final,
        'emblem_order_gap': alternative_final - final,
        'prebattle_rounding_assumed': bool(ceil_prebattle),
    }


def research_damage_scenario(*, final_attack, target_defense, skill_multiplier,
                             scaling_value=None, penetration_value=None,
                             damage_bonus_percent=0, weakness_count=0,
                             crit_rate_percent=0, crit_damage_percent=100,
                             cover_multiplier=1, fixed_damage=0) -> dict:
    """Compare public *community* hit/expected-damage formulas.

    final_attack: also used for the standard defense-attenuation numerator.
    scaling_value: ATK / HP / DEF-derived skill scaling base, as an explicit
       final numeric input; defaults to final_attack.
    penetration_value: numerator used for damage reduction, by default ATK;
       specialized HP-scaling Dolls may use a distinct explicitly given value.
    damage_bonus_percent: already-resolved SUM of applicable additive damage
       bonuses, not separate multiplicative terms or buff replacement rules.
    cover_multiplier: manually supplied after stability/cover checks.
    Rounding assumes ceiling on each hit and separately on fixed damage.
    The expected value is a weighted average of two rounded hit values and
    can be fractional; it is not an actual single-attack damage prediction.
    """
    attack = _number(final_attack, '전투 공격력')
    defense = _number(target_defense, '대상 유효 방어력')
    scale = attack if scaling_value is None else _number(scaling_value, '스킬 계수 능력치')
    numerator = attack if penetration_value is None else _number(penetration_value, '방어 감소 분자')
    skill = _number(skill_multiplier, '스킬 배율')
    bonus = _number(damage_bonus_percent, '피해 증감 합')
    crit = _number(crit_rate_percent, '치명률')
    crit_damage = _number(crit_damage_percent, '치명 피해 총 배율')
    cover = _number(cover_multiplier, '엄폐 계수')
    fixed = _number(fixed_damage, '고정 피해')
    if (attack <= 0 or defense < 0 or scale < 0 or numerator <= 0
            or skill < 0 or bonus < -100 or crit < 0 or crit_damage < 100
            or not 0 <= cover <= 1 or fixed < 0):
        raise ValueError('음수 또는 잘못된 전투 계수')
    if type(weakness_count) is not int or weakness_count not in (0, 1, 2):
        raise ValueError('약점 개수는 0, 1, 2만 허용')
    defense_factor_exact = Fraction(numerator) / (Fraction(numerator) + Fraction(defense))
    defense_factor = numerator / (numerator + defense)
    weakness_factor = Decimal(1) + Decimal(weakness_count) / 10
    before_critical = (scale * skill * defense_factor * (1 + bonus / 100)
                       * weakness_factor * cover)
    # Integer-boundary decisions must not depend on Decimal division precision.
    exact = (Fraction(scale) * Fraction(skill) * defense_factor_exact
             * (1 + Fraction(bonus) / 100) * Fraction(weakness_factor) * Fraction(cover))
    fixed_hit = ceil(Fraction(fixed))
    normal = Decimal(ceil(exact) + fixed_hit)
    critical = Decimal(ceil(exact * Fraction(crit_damage) / 100) + fixed_hit)
    with localcontext() as context:
        context.prec = 256
        probability = min(Decimal(100), crit) / 100
        expected = normal * (1 - probability) + critical * probability
    return {
        'defense_factor': defense_factor,
        'weakness_factor': weakness_factor,
        'damage_bonus_factor': 1 + bonus / 100,
        'normal_hit': normal,
        'critical_hit': critical,
        'expected_damage': expected,
        'critical_probability_used': probability,
        'damage_before_rounding': before_critical,
        'damage_before_rounding_exact': exact,
        'model_status': 'community_research_only',
    }
