"""RC45: independent public-formula research; never a game oracle."""
from decimal import Decimal

import pytest

from gfl2tool.services.combat_formula_research import (
    research_damage_scenario, research_panel_attack,
)
from gfl2tool.services.joint_part_audit import compare_joint_parts
from test_joint_part_quality import _tiny_case


def test_panel_additive_percent_and_emblem_order_alternatives():
    result = research_panel_attack(200, 20, flat_after_percent=10)
    assert result['provisional_panel_attack'] == 250
    assert result['alternative_panel_attack'] == 252
    assert result['emblem_order_gap'] == 2
    assert research_panel_attack(101, 5, ceil_prebattle=True,
                                 battle_buff_percent=15)['provisional_battle_attack'] == 124


def test_defense_reduction_depends_on_attack_not_flat_subtraction():
    result = research_damage_scenario(final_attack=200, target_defense=200,
                                      skill_multiplier=1)
    assert result['defense_factor'] == Decimal('0.5')
    assert result['normal_hit'] == 100
    assert research_damage_scenario(final_attack=200, target_defense=400,
                                    skill_multiplier=1)['normal_hit'] == 67


def test_skill_buffs_weakness_cover_and_fixed_are_separate():
    result = research_damage_scenario(final_attack=400, target_defense=0,
                                      skill_multiplier='0.8', damage_bonus_percent=30,
                                      weakness_count=2, cover_multiplier='0.5', fixed_damage='1.2')
    # 400 * .8 * 1.3 * 1.2 * .5 = 249.6 -> 250; 1.2 fixed -> 2.
    assert result['normal_hit'] == 252
    assert result['damage_bonus_factor'] == Decimal('1.3')
    assert result['weakness_factor'] == Decimal('1.2')


def test_crit_cap_for_generic_dolls_but_no_special_overflow_claim():
    got = research_damage_scenario(final_attack=200, target_defense=0,
                                   skill_multiplier=1, crit_rate_percent=120,
                                   crit_damage_percent=150)
    assert got['critical_probability_used'] == 1
    assert got['normal_hit'] == 200
    assert got['critical_hit'] == 300
    assert got['expected_damage'] == 300
    assert got['model_status'] == 'community_research_only'


def test_special_hp_scaling_can_change_penetration_numerator_only_explicitly():
    normal = research_damage_scenario(final_attack=600, target_defense=1000,
                                      scaling_value=4000, skill_multiplier=1)
    special = research_damage_scenario(final_attack=600, target_defense=1000,
                                       scaling_value=4000, penetration_value=4000,
                                       skill_multiplier=1)
    assert normal['defense_factor'] == Decimal('0.375')
    assert special['defense_factor'] == Decimal('0.8')
    assert normal['normal_hit'] == 1500
    assert special['normal_hit'] == 3200


@pytest.mark.parametrize('field,value', [
    ('final_attack', 'NaN'), ('target_defense', -1), ('skill_multiplier', -1),
    ('crit_damage_percent', 90), ('cover_multiplier', 1.5),
    ('crit_rate_percent', -1), ('weakness_count', 3),
])
def test_research_rejects_invalid_inputs(field, value):
    options = dict(final_attack=200, target_defense=100, skill_multiplier=1)
    options[field] = value
    with pytest.raises(ValueError):
        research_damage_scenario(**options)


def test_research_rejects_invalid_panel_input():
    with pytest.raises(ValueError):
        research_panel_attack(200, 'Infinity')
    with pytest.raises(ValueError):
        research_panel_attack(200, 10, ceil_prebattle='False')


def test_joint_part_oracle_default_cap_handles_eight_equipped_slots_readonly():
    from copy import deepcopy
    payload, account, part = _tiny_case()
    # Four distinct compatible slot types across each of two weapons.
    payload['part_models'] = [{'id': 10 + i, 'part_type_id': i} for i in range(1, 5)]
    payload['part_types'] = [{'id': i, 'slot_type_raw': i, 'weapon_type_id': 4}
                             for i in range(1, 5)]
    for did, owner, initial in ((1, 81, 'a'), (2, 82, 'b')):
        for slot in (2, 3, 4):
            account['attachments_by_uid'][f'{initial}{slot}'] = part(2, 0, owner=owner, model=10 + slot)
    # Only slot 2 has one additional compatible unlocked UID, giving a small budget.
    account['attachments_by_uid']['c'] = part(10, 0, model=12)
    before = deepcopy(account)
    result = compare_joint_parts(payload, account, [(1, 60), (2, 60)], objective=1)
    assert result['status'] == 'exact', result
    assert sum(map(len, result['team_uids'])) == 8
    assert result['team_total'] >= result['greedy_total']
    assert account == before
    assert compare_joint_parts(payload, account, [(1, 60), (2, 60)],
                               objective=1, max_slots=6)['status'] == 'skipped'
