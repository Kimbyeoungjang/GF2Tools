"""Independent Fraction arithmetic for rank-specific observed callbacks."""
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.typed_callbacks import (
    observed_typed_callback_component, typed_callback_reference,
)
from ._contract import REVISION

CONTEXT = dict(target_defense=500, weakness_count=1, cover_multiplier='0.7',
               crit_rate_percent=25, crit_damage_percent=160, damage_bonus_percent=20)


def expected(attack, raw, context):
    a = Fraction(attack)
    base = a * Fraction(raw, 1000) * a / (a + Fraction(context['target_defense']))
    base *= (1 + Fraction(context['weakness_count'], 10)) * Fraction(context['cover_multiplier'])
    base *= 1 + Fraction(context['damage_bonus_percent'], 100)
    normal = ceil(base)
    crit = ceil(base * Fraction(context['crit_damage_percent'], 100))
    prob = min(1, Fraction(context['crit_rate_percent'], 100))
    return normal, crit, normal * (1-prob) + crit * prob


def assert_callback(did, rank, root, buff, skill, raw, conditions, root_type=None):
    ref = typed_callback_reference(revision=REVISION, doll_id=did, rank=rank)
    assert (ref['grade_reference_id'], ref['buff_id'], ref['skill_id'], ref['raw_pow'], ref['condition_opcodes']) == (root, buff, skill, raw, list(conditions))
    if root_type is not None:
        assert ref['root_type'] == root_type
    assert not ref['runtime_activation_confirmed'] and not ref['ranking_included']
    args = dict(revision=REVISION, doll_id=did, rank=rank, buff_id=buff, skill_id=skill,
                effective_attack='1000.125', activation_observed=True)
    result = observed_typed_callback_component(**args, damage_context=CONTEXT)
    assert Fraction(result['nominal_attack_component']) == Fraction('1000.125') * raw / 1000
    assert tuple(Fraction(result['modeled_damage'][k]) for k in ('normal_hit','critical_hit','expected_damage')) == expected('1000.125', raw, CONTEXT)
    assert not result['ranking_included']
    for change in (dict(buff_id=0), dict(skill_id=0), dict(activation_observed=False), dict(activation_observed=1), dict(effective_attack=-1)):
        with pytest.raises(ValueError):
            observed_typed_callback_component(**(args | change))
    with pytest.raises(ValueError):
        observed_typed_callback_component(**args, damage_context=CONTEXT | {'skill_multiplier': 1})
