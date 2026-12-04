"""Opt-in whole-component attenuation hypothesis, never an optimizer receipt."""
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil

from ..combat_formula_research import _number, research_damage_scenario
from .receipts import _shape

FIELDS = ('target_defense', 'weakness_count', 'cover_multiplier', 'crit_rate_percent',
          'crit_damage_percent', 'damage_bonus_percent')


def compare_compound_damage(attack, nominal, context, *, hp_component=None):
    """Apply existing community model to a validated raw component, not to a skill guess.

    In particular, the HP term is attenuated together with the ATK term. This
    placement, final-state inputs and rounding are hypotheses, not game facts.
    """
    _shape(context, FIELDS + ('confirmed_final_inputs', 'hypothesis'))
    hypothesis = context['hypothesis']
    if (context['confirmed_final_inputs'] is not True or hypothesis not in ('whole_component_atk_defense', 'compare_hp_attenuation')
            or (hypothesis == 'compare_hp_attenuation' and hp_component is None)):
        raise ValueError('명시적인 전체 성분 감쇠 가설 및 최종 능력치 확인 필요')
    exact = Fraction(nominal)
    attack = _number(attack, '공격 주체의 현재 공격력')
    with localcontext() as ctx:
        ctx.prec = 256
        scaling = Decimal(exact.numerator) / Decimal(exact.denominator)
        if Fraction(scaling) != exact:
            raise ValueError('정확히 표현할 수 없는 공격 성분')
        result = research_damage_scenario(final_attack=attack, scaling_value=scaling, skill_multiplier=1,
                                           **{k: context[k] for k in FIELDS})
    output = dict(model_status=result['model_status'], hypothesis=context['hypothesis'],
                exact_nominal_component=str(exact), exact_before_rounding=str(result['damage_before_rounding_exact']),
                penetration_attack=attack, normal_hit=result['normal_hit'], critical_hit=result['critical_hit'],
                expected_damage=result['expected_damage'], critical_probability_used=result['critical_probability_used'],
                damage_scoring=False, final_damage_confirmed=False)
    if hypothesis == 'compare_hp_attenuation':
        hp = Fraction(hp_component)
        if not 0 <= hp <= exact:
            raise ValueError('체력 비례 성분 범위 오류')
        defense = Fraction(_number(context['target_defense'],'방어력'))
        multiplier = ((1+Fraction(_number(context['damage_bonus_percent'],'피해 보정'))/100)
                      * (1+Fraction(context['weakness_count'],10))
                      * Fraction(_number(context['cover_multiplier'],'엄폐')))
        alternative = ((exact-hp)*Fraction(attack)/(Fraction(attack)+defense)+hp)*multiplier
        critical = ceil(alternative*Fraction(_number(context['crit_damage_percent'],'치명피해'))/100)
        normal = ceil(alternative)
        probability = Fraction(result['critical_probability_used'])
        output.update(exact_hp_component=str(hp), exact_attack_component=str(exact-hp),
            alternatives=[dict(hypothesis='hp_component_bypasses_defense', exact_before_rounding=str(alternative),
                               normal_hit=normal, critical_hit=critical,
                               exact_expected_damage=str(normal*(1-probability)+critical*probability))],
            hypothesis_confirmed=False)
    return output


def compare_observation(model, receipt):
    offered = Fraction(receipt['observed_damage_offered'])
    output = dict(hit_occurrence=receipt['trigger_hit'], unit_id=receipt['unit_id'],
                target_id=receipt['target_id'], observed_damage_offered=receipt['observed_damage_offered'],
                exact_observed_minus_normal=str(offered-Fraction(model['normal_hit'])),
                exact_observed_minus_critical=str(offered-Fraction(model['critical_hit'])),
                model=model, damage_scoring=False)
    if 'alternatives' in model:
        output['alternative_comparisons'] = [dict(hypothesis=r['hypothesis'],
            exact_observed_minus_normal=str(offered-Fraction(r['normal_hit'])),
            exact_observed_minus_critical=str(offered-Fraction(r['critical_hit']))) for r in model['alternatives']]
        output['arithmetic_matches'] = [dict(hypothesis=name, critical=flag)
            for name, candidate in [('whole_component_atk_defense',model), *((r['hypothesis'],r) for r in model['alternatives'])]
            for flag,field in [(False,'normal_hit'),(True,'critical_hit')]
            if offered == Fraction(candidate[field])]
        output['hypothesis_confirmed'] = False
    return output
