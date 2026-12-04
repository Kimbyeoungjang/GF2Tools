"""RC46: hypothesis ranking is data-grounded, never asserts game verification."""
from decimal import Decimal

import pytest

from gfl2tool.services.panel_formula_audit import compare_panel_observations


def case(fixed='200', bonus='20', flat='10', panel='250', *, battle=None, buff=None):
    item = dict(fixed=fixed, bonus_percent=bonus, flat_after_percent=flat,
                observed_panel_attack=panel)
    if battle is not None:
        item['observed_battle_attack'] = battle
    if buff is not None:
        item['battle_buff_percent'] = buff
    return item


def test_fixed_and_percent_order_is_distinguished_when_both_nonzero():
    result = compare_panel_observations([case()])
    assert result['status'] == 'ambiguous_multiple_hypotheses'
    assert result['consistent_hypotheses'] == 2  # panel exact/ceil undetermined
    assert {x['emblem_position'] for x in result['hypotheses'] if x['consistent']} == {'after_percent'}


def test_fractional_panel_and_battle_distinguish_rounding_steps():
    obs = [case(fixed='201', bonus='12.5', flat='4', panel='230.125',
                battle='253.1375', buff='10')]
    result = compare_panel_observations(obs)
    assert result['status'] == 'one_consistent_hypothesis_not_verified'
    matched = next(x for x in result['hypotheses'] if x['consistent'])
    assert (matched['emblem_position'], matched['display_ceiling'], matched['prebattle_ceiling'], matched['battle_ceiling']) == (
        'after_percent', False, False, False)


def test_battle_ceiling_changes_result_when_panel_rounding_is_enabled():
    # (100.5 + 2) ceil = 103, battle +10% = 113.3 -> 114.
    got = compare_panel_observations([case(fixed='100.5', bonus='0', flat='2', panel='103',
                                           battle='114', buff='10')])
    assert any(m['consistent'] and m['display_ceiling'] and m['battle_ceiling']
               for m in got['hypotheses'])


def test_zero_emblem_leaves_order_unidentifiable():
    got = compare_panel_observations([case(flat='0', panel='240')])
    assert got['consistent_hypotheses'] > 1
    assert '가산 순서를' in ' '.join(got['notes'])


def test_conflicting_observations_fail_all_hypotheses():
    got = compare_panel_observations([case(panel='9999')])
    assert got['status'] == 'no_matching_hypothesis'
    assert got['consistent_hypotheses'] == 0
    assert got['hypotheses'][0]['max_absolute_error'] > 100


def test_tolerance_accepts_measurement_precision_not_arbitrary_fitting():
    a = compare_panel_observations([case(panel='250.005')], tolerance='0.01')
    b = compare_panel_observations([case(panel='250.005')], tolerance='0.001')
    assert a['consistent_hypotheses'] > 0
    assert b['consistent_hypotheses'] == 0
    assert a['hypotheses'][0]['total_absolute_error'] == Decimal('0.005')


@pytest.mark.parametrize('bad', [
    case(fixed='NaN'), case(fixed='Infinity'), case(bonus='-101'),
    case(bonus='100001'), case(panel='-1'), case(fixed=True),
    case(battle='123'), case(buff='12'),
    dict(case(), extra='undefined'),
])
def test_malformed_samples_are_rejected(bad):
    with pytest.raises(ValueError):
        compare_panel_observations([bad])


@pytest.mark.parametrize('bad', [[], None, [{}], 'x', {}, [case()] * 201])
def test_bad_record_collections_rejected(bad):
    with pytest.raises(ValueError):
        compare_panel_observations(bad)


@pytest.mark.parametrize('tolerance', ['-1', 'NaN', '101', True])
def test_bad_tolerance_rejected(tolerance):
    with pytest.raises(ValueError):
        compare_panel_observations([case()], tolerance=tolerance)


def test_original_inputs_not_mutated():
    original = case()
    old = dict(original)
    compare_panel_observations([original])
    assert original == old


def test_all_match_outputs_contain_snapshot_error_and_no_account_data():
    sample = dict(case(), snapshot='synthetic-a')
    got = compare_panel_observations([sample])
    assert all(m['measurements'][0]['snapshot'] == 'synthetic-a' for m in got['hypotheses'])
    assert 'account' not in str(got)


def test_manual_csv_reader_excludes_unknown_columns_and_duplicates(tmp_path):
    import importlib.util
    from pathlib import Path
    tool = Path(__file__).resolve().parents[1] / 'tools/compare_panel_observations.py'
    spec = importlib.util.spec_from_file_location('panel_audit_tool', tool)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    read_observations_csv = module.read_observations_csv
    p = tmp_path / 'observations.csv'
    p.write_text('snapshot,fixed,bonus_percent,flat_after_percent,observed_panel_attack\na,200,20,10,250\n', encoding='utf-8')
    assert read_observations_csv(p)[0]['fixed'] == '200'
    p.write_text('fixed,fixed,bonus_percent,flat_after_percent,observed_panel_attack\n2,2,2,2,2\n', encoding='utf-8')
    with pytest.raises(ValueError):
        read_observations_csv(p)
    p.write_text('fixed,bonus_percent,flat_after_percent,observed_panel_attack,secret\n2,2,2,2,2\n', encoding='utf-8')
    with pytest.raises(ValueError):
        read_observations_csv(p)


def test_fractional_displayed_panel_but_hidden_battle_input_ceils():
    # Public guide: panel *displays* 100.5, hidden battle base becomes 101,
    # +10% buff becomes 111.1, then battle stat becomes 112.
    observation = [case(fixed='100.5', bonus='0', flat='0', panel='100.5',
                        battle='112', buff='10')]
    result = compare_panel_observations(observation, tolerance='0')
    assert any(h['consistent'] and not h['display_ceiling'] and
               h['prebattle_ceiling'] and h['battle_ceiling']
               for h in result['hypotheses'])
    assert not any(h['consistent'] and not h['prebattle_ceiling']
                   for h in result['hypotheses'])


def test_current_optimizer_formula_is_the_after_percent_hypothesis_only():
    # Audit of the implementation shape in part_allocation and equipment_planner.
    from gfl2tool.services.combat_formula_research import research_panel_attack
    current = research_panel_attack('103.2', '12.5', flat_after_percent='3')['provisional_panel_attack']
    audit = compare_panel_observations([case(fixed='103.2', bonus='12.5', flat='3',
                                              panel=str(current))], tolerance='0')
    assert any(m['consistent'] and m['emblem_position'] == 'after_percent' and
               not m['display_ceiling'] for m in audit['hypotheses'])
    assert not any(m['consistent'] and m['emblem_position'] == 'inside_percent'
                   for m in audit['hypotheses'])


def test_subunit_display_vs_prebattle_rounding_can_be_distinct():
    # Hidden ceiling model is distinguishable even if display is fractional.
    r = compare_panel_observations([case(fixed='100.25', bonus='0', flat='0', panel='100.25',
                                         battle='101', buff='0')], tolerance='0')
    assert any(m['consistent'] and not m['display_ceiling'] and m['prebattle_ceiling']
               for m in r['hypotheses'])
