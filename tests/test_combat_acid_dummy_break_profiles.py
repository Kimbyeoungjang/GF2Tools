"""Break-state-specific operands are validated and replayed without guessing."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_dummy_editor import alternate_condition, editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from test_combat_acid_dummy_sequence import fixture, experiment, encoded


def set_alternate(row, **changes):
    row['alternate'] = dict(row, broken=not row['broken'])
    row['alternate'].update(changes)


def test_legacy_and_identical_profile_parity():
    r, rows = fixture()
    old = encoded(r, rows, [1, 1, 2])
    for row in rows:
        set_alternate(row)
    assert encoded(r, rows, [1, 1, 2]) == old


def test_state_specific_operands_and_no_mutation():
    r, rows = fixture()
    set_alternate(rows[1], final_attack='2000', target_defense='300', crit_rate_percent='50',
                  crit_damage_percent='200', base_bonus_percent='10', weakness_count='1',
                  cover_reduction_permille='100', no_resistance=False, effective_resistance_raw='-250',
                  terms='hit_damage:200')
    before = deepcopy((r, rows))
    e = experiment(r, rows, [1, 1, 2])
    a, b = e['scenario']['config']['conditions'][2:4]
    assert a['broken'] is False and b['broken'] is True
    assert a['operands']['final_attack'] == '1000'
    assert b['operands'] == dict(final_attack='2000', target_defense='300', crit_rate_percent='50',
        crit_damage_percent='200', base_bonus_percent='10', weakness_count=1, cover_reduction_permille=100,
        effective_resistance_raw=-250, terms=[dict(scalar='hit_damage', raw_permille=200)])
    b['operands']['terms'][0]['raw_permille'] = 1
    assert (r, rows) == before


def test_initially_broken_profile_orientation():
    r, rows = fixture()
    for row in rows:
        row['broken'] = True
        row['stability'] = '0'
    set_alternate(rows[1], final_attack='800')
    s = experiment(r, rows, [1, 1, 2])['scenario']
    a, b = s['config']['conditions'][2:4]
    assert a['operands']['final_attack'] == '800' and b['operands']['final_attack'] == '1000'
    assert s['states'][1]['broken'] is True


def test_engine_selects_broken_profile_and_probability():
    r, rows = fixture()
    set_alternate(rows[1], final_attack='2000', crit_rate_percent='0')
    e = experiment(r, rows, [1, 1, 2])
    s = e['scenario']
    s['checkpoint'] = tuple(s['checkpoint'])
    result = compile_dynamic_preview(**s)
    m = next(m for m in result['pairs'][0]['models'] if m['model'] == 'additive_ceil' and m['break_timing'] == 'immediate_zero')
    assert len(m['paths']) == 4
    for path in m['paths']:
        hit = path['actions'][1]['hits'][0]
        assert hit['before']['broken'] is True
        assert hit['predicted_damage'] == 1524
    models = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=s)['pairs'][0]['models']
    m = next(m for m in models if m['model'] == 'additive_ceil' and m['break_timing'] == 'immediate_zero')
    assert m['complete'] and m['path_count'] == 4
    assert sum(Fraction(x['probability']) for x in m['outcomes']) == 1


@pytest.mark.parametrize('field,value', [('doll_id', 1051), ('skill_id', 10510101), ('stage', 'another'),
    ('game_build', 'other'), ('damage_scope', 'effective_hp_loss'), ('hp', '9000'), ('stability', '3'), ('broken', False),
    ('operands_confirmed', False), ('crit_rate_percent', '101'), ('terms', 'unknown:100')])
def test_invalid_alternate(field, value):
    r, rows = fixture()
    set_alternate(rows[1], **{field: value})
    with pytest.raises(ValueError):
        encoded(r, rows, [1, 1, 2])


@pytest.mark.parametrize('bad', [None, [], {}, 'bad', True])
def test_invalid_profile_shape(bad):
    r, rows = fixture()
    rows[1]['alternate'] = bad
    with pytest.raises(ValueError):
        encoded(r, rows, [1, 1, 2])


def test_isolated_export_does_not_silently_discard_profile():
    r, rows = fixture()
    set_alternate(rows[0])
    with pytest.raises(ValueError):
        editor_bytes(r, [rows[0]], assume_independent_runs=True)


def test_profile_requires_separate_confirmation():
    r, rows = fixture()
    alternate = dict(rows[0], broken=True, operands_confirmed=False)
    with pytest.raises(ValueError, match='operands_confirmed'):
        alternate_condition(r, rows[0], alternate)


def test_unbroken_profile_selected_when_stability_remains():
    r, rows = fixture()
    for row in rows:
        row['stability'] = '100'
    set_alternate(rows[1], final_attack='2000', crit_rate_percent='0')
    e = experiment(r, rows, [1, 1, 2])
    s = e['scenario']
    s['checkpoint'] = tuple(s['checkpoint'])
    result = compile_dynamic_preview(**s)
    m = next(m for m in result['pairs'][0]['models'] if m['model'] == 'additive_ceil' and m['break_timing'] == 'immediate_zero')
    assert len(m['paths']) == 8
    assert all(not p['actions'][1]['hits'][0]['before']['broken'] for p in m['paths'])
    assert {p['actions'][1]['hits'][0]['predicted_damage'] for p in m['paths']} == {728, 1091}


def test_statistical_workbench_accepts_state_specific_profile():
    from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
    r, rows = fixture()
    set_alternate(rows[1], final_attack='2000', crit_rate_percent='0')
    w = StatisticalWorkbench(encoded(r, rows, [1, 1, 2]))
    assert w.plan['total_requested_runs'] > 0
    e = w.plan['experiments'][0]
    assert len(w.template(e['label']).decode('utf-8-sig').splitlines()) == e['fixed_runs']+1
