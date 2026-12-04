"""Explicit account gear terms in fixed-hit dummy inputs, not game observations."""
from copy import deepcopy
import json
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_dummy_editor import (
    build_condition, loadout_template, preview_loadout, sequence_editor_bytes,
)
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from gfl2tool.services.doll_combat.acid_dummy_workbench import parse_statistical_input
from gfl2tool.services.combat_key_effects import key_confirmation_template
from gfl2tool.services.combat_effect_rules import required_effect_state_fields
from gfl2tool.services.combat_remolding_effects import required_plan_remolding_fields
from test_combat_acid_dummy_editor import filled, report
from test_combat_acid_dummy_sequence import fixture


def linked(r, row, **state):
    p = loadout_template(r, row)
    p['state'].update(hp_permille=1000, out_of_turn=False, shielded=False, melee=False, damage_kind='single', **state)
    p.update(confirmed_loadout=True, confirmed_no_overlap=True)
    return dict(row, loadout_profile=p)


def gear_fixture(**gear):
    r = report()
    m = next(m for m in r['members'] if m['doll_id'] == 1051)
    m['loadout'].update(gear)
    g = m['loadout']
    state = dict.fromkeys(('hp_permille', 'out_of_turn', 'shielded', 'melee', 'damage_kind', 'target_stability_broken'))
    state.update(dict.fromkeys(required_effect_state_fields(g['weapon_skill_id'], g['set_skill_id'])))
    state.update(dict.fromkeys(required_plan_remolding_fields(g['effective_remolding_ids'])))
    state.pop('element', None)
    state.pop('hit_weakness_count', None)
    m['template'].update(state=state, key_confirmations=key_confirmation_template(g['common_key_ids']))
    return r


def operands(e):
    return e['scenario']['config']['conditions'][0]['operands']


def test_account_weapon_parity_and_provenance():
    r = report()
    row = linked(r, filled(r), nearby_allies_5=2)
    before = deepcopy((r, row))
    e = build_condition(r, row, 1)
    manual = build_condition(r, dict(filled(r), terms='hit_damage:100'), 1)
    assert e['scenario'] == manual['scenario']
    assert e['protocol']['setup_label'] != manual['protocol']['setup_label']
    e = parse_statistical_input(json.dumps(dict(experiments=[e], variants=[dict(label='base', research_modes={})],
        statistics=dict(error_probability='1/20', max_runs=200, assume_independent_runs=True))).encode())['experiments'][0]
    p = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=e['scenario'])
    assert p['pairs'][0]['models'][0]['outcomes'] == [dict(damage=800, probability='3/4'), dict(damage=1200, probability='1/4')]
    assert before == (r, row)


def test_state_inactive_and_trace():
    r = report()
    row = linked(r, filled(r), nearby_allies_5=0)
    trace = preview_loadout(r, row, row['loadout_profile'])
    assert not trace['terms'] and trace['excluded']
    assert not trace['automatic_trigger']
    assert not operands(build_condition(r, row, 1))['terms']


@pytest.mark.parametrize('mutation', ['missing', 'extra', 'none', 'unconfirmed', 'overlap', 'manual', 'wrong_break', 'wrong_weakness', 'wrong_doll', 'wrong_skill', 'wrong_capture', 'out_of_turn', 'revision'])
def test_reject_invalid_profile(mutation):
    r = report()
    row = linked(r, filled(r), nearby_allies_5=2)
    p = row['loadout_profile']
    if mutation == 'missing':
        p['state'].pop('nearby_allies_5')
    elif mutation == 'extra':
        p['state']['unknown'] = False
    elif mutation == 'none':
        p['state']['hp_permille'] = None
    elif mutation == 'unconfirmed':
        p['confirmed_loadout'] = False
    elif mutation == 'overlap':
        p['confirmed_no_overlap'] = False
    elif mutation == 'manual':
        row['terms'] = 'hit_damage:100'
    elif mutation == 'wrong_break':
        row['broken'] = True
    elif mutation == 'wrong_weakness':
        row['weakness_count'] = '1'
    elif mutation == 'wrong_doll':
        p['doll_id'] = 1052
    elif mutation == 'wrong_skill':
        row['skill_id'] = 10510501
    elif mutation == 'wrong_capture':
        p['capture_token'] = 'b'*64
    elif mutation == 'out_of_turn':
        p['state']['out_of_turn'] = True
    else:
        r['revision'] = 'unknown'
    with pytest.raises(ValueError):
        build_condition(r, row, 1)


def test_combined_set_key_remolding_and_filter():
    r = gear_fixture(weapon_skill_id=5100011, set_skill_id=1013, common_key_ids=[901035], effective_remolding_ids=[2400301])
    row = linked(r, dict(filled(r, 10510501), broken=True))
    row['loadout_profile']['key_confirmations']['901035:100509071'] = True
    trace = preview_loadout(r, row, row['loadout_profile'])
    assert {t['origin'] for t in trace['terms']} == {'weapon', 'set', 'common_key', 'remolding'}
    assert operands(build_condition(r, row, 1))['terms'] == [{k:t[k] for k in ('scalar', 'raw_permille')} for t in trace['terms']]
    assert any(t['origin'] == 'weapon' for t in trace['excluded'])


def test_boss_remolding_only_state():
    r = gear_fixture(weapon_skill_id=0, effective_remolding_ids=[1400201])
    row = linked(r, filled(r), target_boss=True)
    assert operands(build_condition(r, row, 1))['terms'] == [dict(scalar='hit_damage', raw_permille=20)]
    row['loadout_profile']['state']['target_boss'] = False
    assert not operands(build_condition(r, row, 1))['terms']
    row['loadout_profile']['state']['target_boss'] = 1
    with pytest.raises(ValueError):
        build_condition(r, row, 1)


def test_partial_key_blocked():
    r = gear_fixture(common_key_ids=[901001])
    row = linked(r, filled(r), nearby_allies_5=2)
    row['loadout_profile']['key_confirmations']['901001:100109071'] = True
    with pytest.raises(ValueError, match='미해석'):
        build_condition(r, row, 1)


def test_same_terms_different_state_token():
    r = report()
    row = linked(r, filled(r), nearby_allies_5=2)
    other = deepcopy(row)
    other['loadout_profile']['state']['shielded'] = True
    a, b = (build_condition(r, x, 1) for x in (row, other))
    assert a['scenario'] == b['scenario']
    assert a['protocol']['setup_label'] != b['protocol']['setup_label']


def test_sequence_requires_both_profiles_and_preserves_probabilities():
    r, rows = fixture()
    rows[0] = linked(r, rows[0], nearby_allies_5=2)
    opts = dict(confirm_fixed_sequence=True, assume_independent_runs=True)
    with pytest.raises(ValueError, match='반대'):
        sequence_editor_bytes(r, rows, [1, 1, 2], **opts)
    alt = dict(rows[0], broken=True)
    alt.pop('loadout_profile')
    rows[0]['alternate'] = alt
    with pytest.raises(ValueError, match='양쪽'):
        sequence_editor_bytes(r, rows, [1, 1, 2], **opts)
    rows[0]['alternate'] = linked(r, alt, nearby_allies_5=0)
    data = parse_statistical_input(sequence_editor_bytes(r, rows, [1, 1, 2], **opts))
    e = data['experiments'][0]
    assert e['protocol']['setup_label'].startswith('account-loadout-')
    conditions = e['scenario']['config']['conditions']
    assert conditions[0]['operands']['terms'] and not conditions[1]['operands']['terms']
    p = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=e['scenario'])
    assert all(m['complete'] and sum(Fraction(x['probability']) for x in m['outcomes']) == 1 for m in p['pairs'][0]['models'])
