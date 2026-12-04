"""Synthetic owned weapon swap experiments."""
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat.acid_account_weapon_experiments import (
    account_acid_weapon_templates, plan_account_acid_weapon_experiments)
from test_combat_acid_account_experiments import bundle, condition
from test_team_account import REV


def add_weapon(b, *, owner='0', slots=4, uid='987654333'):
    w = dict(b.rows['weapons.csv'][0], uid=uid, equipped_doll_id=owner)
    b.rows['weapons.csv'].append(w)
    b.rows['weapon_slot_observations.csv'].extend(
        dict(weapon_uid=uid, wire_position=str(i), attachment_uid='0')
        for i in range(1, slots+1))
    return w


def templates(b):
    return account_acid_weapon_templates(b, revision=REV, doll_ids=[1051])


def plan(b, cases=(), observations=()):
    return plan_account_acid_weapon_experiments(
        b, revision=REV, doll_ids=[1051], compare_intermediate=True,
        cases=list(cases), observations=list(observations))


def test_current_and_swap_and_privacy():
    b = bundle()
    add_weapon(b)
    old = deepcopy(b.rows)
    out = templates(b)
    variants = out['weapon_variants'][0]['variants']
    assert [v['variant_id'] for v in variants] == ['current', 'weapon-1']
    assert variants[1]['template']['operands']['final_attack'] is None
    assert variants[1]['template']['confirmed_loadout'] is False
    assert variants[0]['loadout'] == variants[1]['loadout']
    assert out['post_swap_panel_required']
    assert '987654333' not in json.dumps(out)
    assert b.rows == old
    assert out == templates(b)


@pytest.mark.parametrize('owner', ['', None])
def test_unknown_owner_not_free(owner):
    b = bundle()
    add_weapon(b, owner=owner)
    group = templates(b)['weapon_variants'][0]
    assert len(group['variants']) == 1
    assert group['excluded']['not_explicitly_unassigned'] == 1


def test_alt_form_claim_not_free():
    b = bundle()
    add_weapon(b)
    b.rows['additional_doll_observations.csv'] = [dict(doll_id='1051', weapon_uid='987654333')]
    group = templates(b)['weapon_variants'][0]
    assert len(group['variants']) == 1
    assert group['excluded']['not_explicitly_unassigned'] == 1


def test_unobserved_slots_not_empty():
    b = bundle()
    add_weapon(b, slots=3)
    group = templates(b)['weapon_variants'][0]
    assert len(group['variants']) == 1
    assert group['excluded']['attachment_positions_unobserved'] == 1


def test_missing_rank_not_zero():
    b = bundle()
    add_weapon(b).update(rank='', rank_reference_status='field_absent')
    group = templates(b)['weapon_variants'][0]
    assert len(group['variants']) == 1
    assert group['excluded']['weapon_rank_unresolved'] == 1


def test_multiple_instance_models_stay_separate():
    b = bundle()
    add_weapon(b)
    add_weapon(b, uid='987654334')
    group = templates(b)['weapon_variants'][0]
    assert [v['variant_id'] for v in group['variants']] == ['current', 'weapon-1', 'weapon-2']


def test_plans_require_explicit_operands_and_loadout():
    b = bundle()
    add_weapon(b)
    c = condition(b, variant_id='weapon-1', confirmed_loadout=False)
    assert plan(b, [c])['planned_count'] == 0
    c['confirmed_loadout'] = True
    c['operands']['final_attack'] = None
    assert plan(b, [c])['planned_count'] == 0
    c['operands']['final_attack'] = 1200
    out = plan(b, [c])
    assert out['planned_count'] == 1
    assert out['research']['cases'][0]['account_provenance']['variant_id'] == 'weapon-1'
    assert not out['account_mutated'] and not out['game_realizability_confirmed']


def test_current_and_swap_joint_models_and_token():
    b = bundle()
    add_weapon(b)
    a = condition(b, variant_id='current')
    c = condition(b, variant_id='weapon-1', case_id=2)
    c['operands']['final_attack'] = 1200
    r = plan(b, [a, c])
    assert r['planned_count'] == 2
    first, second = r['research']['cases']
    assert first['models'] != second['models']
    obs = dict(second['observation_template'], actual_operands_confirmed=True,
               observed_critical=True, damage_offered=second['models']['additive_floor']['exact_critical_hit'])
    assert 'additive_floor' in plan(b, [a, c], [obs])['followup']['surviving_models']
    c['variant_id'] = 'current'
    with pytest.raises(ValueError, match='토큰'):
        plan(b, [a, c], [obs])


def test_unknown_variant_rejected():
    b = bundle()
    with pytest.raises(ValueError, match='장비 후보'):
        plan(b, [condition(b, variant_id='weapon-99')])


def test_unmatched_positive_owner_blocks():
    b = bundle()
    add_weapon(b, owner='1059')
    # The current projection fails closed on an unmatched normal owner.
    group = templates(b)['weapon_variants'][0]
    assert group['variants'] == []
    assert group['excluded']['baseline_unresolved'] == 1


def test_cli_weapon_mode(tmp_path, monkeypatch):
    import sys
    from tools import plan_account_acid_experiments as cli
    b = bundle()
    add_weapon(b)
    source = tmp_path / 'input.json'
    output = tmp_path / 'result.json'
    source.write_text(json.dumps(dict(revision=REV, doll_ids=[1051],
                                      compare_intermediate=True, cases=[])))
    monkeypatch.setattr(cli, 'read_application_session', lambda *args, **kwargs: ({}, b))
    monkeypatch.setattr(sys, 'argv', ['planner', str(tmp_path / 'account.zip'),
                                     str(source), str(output), '--weapon-variants'])
    cli.main()
    assert len(json.loads(output.read_text())['templates']['weapon_variants'][0]['variants']) == 2


def test_new_state_fields_follow_new_weapon():
    from gfl2tool.services.doll_combat import team_account as ta
    from gf2_account_import.reference_data import load_index, use_snapshot
    from gf2_account_import.weapon_property_catalog import break_reference
    from gfl2tool.services.combat_effect_rules import required_effect_state_fields
    from pathlib import Path
    b = bundle()
    weapon = add_weapon(b)
    compat = ta.bundled_compatibility()
    wt = compat['dolls']['1051']
    snap = load_index(Path(ta.__file__).resolve().parents[2] / 'reference_data' /
                      'approved_reference' / 'reference_data.json')
    initial = templates(b)['weapon_variants'][0]['variants'][0]
    initial_fields = set(initial['template']['state'])
    with use_snapshot(snap):
        for item, info in compat['weapons'].items():
            if info[0] != wt:
                continue
            ref = break_reference(int(item), 1)
            if not ref:
                continue
            try:
                fields = set(required_effect_state_fields(ref.skill_id, 0))
            except ValueError:
                continue
            if fields - initial_fields - {'element', 'hit_weakness_count'}:
                weapon['item_id'] = item
                break
        else:
            pytest.fail('synthetic different-condition compatible weapon not found')
    row = templates(b)['weapon_variants'][0]['variants'][1]
    assert row['loadout']['weapon_skill_id'] != initial['loadout']['weapon_skill_id']
    assert fields - {'element', 'hit_weakness_count'} <= set(row['template']['state'])
    assert all(v is None for v in row['template']['state'].values())
