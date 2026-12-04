from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage import compare_doll_skill_damage


def effects(**changes):
    return dict(attack_buff_percent=0, crit_rate_bonus_pp=0, crit_damage_bonus_pp=0,
                damage_bonus_percent=0, fixed_damage=0) | changes


def hit(defense=0, **changes):
    return dict(target_defense=defense, weakness_count=0, cover_multiplier=1, before=effects(), after=effects()) | changes


def case(did, before_sel, after_sel, hits):
    return dict(revision='1216453', doll_id=did, stacking_model='assume_additive',
                before=dict(attack=3000, crit_rate=100, crit_damage=150),
                after=dict(attack=3000, crit_rate=100, crit_damage=150),
                before_selection=before_sel, after_selection=after_sel, hits=hits)


def test_klukai_components_per_target_defense():
    sample = case(1052, dict(rank=0, skill_id=10520501, second_target_stacks=[None, None]),
                  dict(rank=6, skill_id=10520502, second_target_stacks=[1, 2]), [hit(1000), hit(500), hit(2000)])
    original = deepcopy(sample)
    result = compare_doll_skill_damage(**sample)
    for side, terms in [('before', [800, 600, 600]), ('after', [1000, 650, 700])]:
        expected = [ceil(3000*Fraction(term, 1000)*Fraction(3000, 3000+row['target_defense'])*Fraction(3, 2)) for term, row in zip(terms, sample['hits'])]
        assert [r[side]['expected_damage'] for r in result['groups']] == expected
        assert result['expected_total'][side] == sum(expected)
    assert sample == original and result['model_status'] == 'community_research_only'


def test_spent_term_and_stability_separate():
    result = compare_doll_skill_damage(**case(1065, dict(rank=0, skill_id=10650401, spent_points=3),
                  dict(rank=6, skill_id=10650402, spent_points=6), [hit()]))
    assert result['expected_total'] == {'before':4050, 'after':10800}
    assert result['skill_selections']['after']['source']['stability_damage'] == 6


def test_tololo_recast_bonus_applied_once():
    result = compare_doll_skill_damage(**case(1025, dict(rank=0, skill_id=10250401, recast_evidence=2),
                  dict(rank=6, skill_id=10250403, recast_evidence=3), [hit(after=effects(damage_bonus_percent=20))]))
    assert result['expected_total'] == {'before':8100, 'after':12150}
    assert result['skill_selections']['after']['damage_bonus_percent'] == Decimal(30)


def test_weapon_set_context_combines_with_skill_term():
    state = dict(hp_permille=1000, out_of_turn=False, damage_kind='single', element='ice', shielded=False, melee=False)
    context = dict(weapon_skill_id=5100011, set_skill_id=1012, state=state)
    sample = case(1065, dict(rank=0, skill_id=10650401, spent_points=3),
                  dict(rank=6, skill_id=10650402, spent_points=3), [hit(before_context=context, after_context=context)])
    result = compare_doll_skill_damage(**sample)
    assert result['equipment_contexts_included']
    # 15% weapon, 20% ice set, 90%/120% reviewed attack coefficient.
    assert result['expected_total'] == {'before':5468, 'after':7290}
    assert result['effect_trace'][0]['before']['assumed_additive_damage_percent'] == 35


@pytest.mark.parametrize('patch', [
    {'stacking_model':'unspecified'},
    {'before_selection':dict(rank=0, skill_id=10250401)},
    {'before_selection':dict(rank=0, skill_id=10250403, recast_evidence=3)},
    {'before_selection':dict(rank=0, skill_id=10250401, recast_evidence=True)},
    {'after_selection':dict(rank=6, skill_id=10250403, recast_evidence=3, spent_points=1)},
    {'hits':[hit(skill_multiplier=2)]},
    {'hits':[hit(after=effects(skill_multiplier=2))]},
    {'hits':[hit(after=effects(scaling_value=5000))]},
    {'hits':[hit(), hit()]},
    {'hits':[hit(before_context={})]},
])
def test_invalid_selection_or_duplicate_overrides(patch):
    sample = case(1025, dict(rank=0, skill_id=10250401, recast_evidence=2),
                  dict(rank=6, skill_id=10250403, recast_evidence=3), [hit()])
    with pytest.raises(ValueError):
        compare_doll_skill_damage(**(sample | patch))


def test_unknown_direct_coefficient_not_silently_used():
    with pytest.raises(ValueError):
        compare_doll_skill_damage(**case(1038, dict(rank=0, skill_id=10380701), dict(rank=6, skill_id=10380702), [hit()]))


def test_component_count_mismatch_rejected():
    with pytest.raises(ValueError):
        compare_doll_skill_damage(**case(1052, dict(rank=0, skill_id=10520501, second_target_stacks=[None]),
                  dict(rank=6, skill_id=10520502, second_target_stacks=[1, 2]), [hit(), hit()]))
