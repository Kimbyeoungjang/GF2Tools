"""Independent single-slot experiments using synthetic account inventory."""
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat.acid_account_slot_experiments import (
    account_acid_slot_templates, plan_account_acid_slot_experiments)
from test_combat_acid_account_experiments import condition
from test_owned_weapons import inventory, REV
from test_account_parts import add_part
from test_account_traits import key, piece


def templates(b):
    return account_acid_slot_templates(b, revision=REV, doll_ids=[1051])


def group(b):
    return templates(b)['slot_variants'][0]


def plan(b, cases=(), observations=()):
    return plan_account_acid_slot_experiments(b, revision=REV, doll_ids=[1051],
        compare_intermediate=True, cases=list(cases), observations=list(observations))


def test_parts_detached_only_and_exact_vector():
    b, _ = inventory()
    add_part(b, 1, 2, calibrated=True)
    add_part(b, 2, 2, owner='')
    add_part(b, 3, 2, owner='987654322', position=1)
    old = deepcopy(b.rows)
    r = group(b)
    assert [v['variant_id'] for v in r['variants']] == ['current', 'part-1']
    v = r['variants'][1]
    assert v['panel_component_delta']['attachment_vector'] == ['54', '8', '34/5', '12']
    assert v['template']['operands']['final_attack'] is None
    assert not v['template']['confirmed_loadout']
    assert '98765' not in json.dumps(r) and b.rows == old
    assert r == group(b)


def test_rebuild_set_from_three_slots():
    b, _ = inventory()
    add_part(b, 1, 1, owner='987654321', position=1, effect=1)
    add_part(b, 2, 3, owner='987654321', position=2, effect=1)
    add_part(b, 3, 12, effect=1)
    v = group(b)['variants'][1]
    assert v['change']['old_set_skill_id'] == 0
    assert v['loadout']['set_skill_id'] > 0
    assert all(value is None for value in v['template']['state'].values())


def test_key_and_remolding_independent_slots():
    b, _ = inventory()
    key(b, 1, model=901027)
    piece(b, 1, 2400301, 1051)
    piece(b, 2, 2400302)
    old = deepcopy(b.rows)
    rows = group(b)['variants']
    keys = [v for v in rows if v.get('change', {}).get('kind') == 'key']
    cores = [v for v in rows if v.get('change', {}).get('kind') == 'remolding']
    assert len(keys) == 3 and len(cores) == 1
    assert keys[0]['loadout']['common_key_ids'] == [901027]
    assert keys[0]['template']['key_confirmations']
    assert cores[0]['loadout']['effective_remolding_ids'] == [2400302]
    assert cores[0]['change']['slot'] == 1
    assert cores[0]['template']['other_damage_terms'] is None
    assert b.rows == old and '98765' not in json.dumps(rows)


def test_duplicate_active_key_not_a_candidate():
    b, _ = inventory()
    key(b, 1, model=901027, d=1051)
    key(b, 2, model=901027)
    g = group(b)
    keys = [v for v in g['variants'] if v.get('change', {}).get('kind') == 'key']
    assert len(keys) == 1 and keys[0]['change']['slot'] == 1
    assert g['excluded']['key_projection_unresolved'] == 2


def test_remolding_wrong_model_or_empty_excluded():
    b, _ = inventory()
    piece(b, 1, 2400301, 1051)
    piece(b, 2, 2400302, model=983102)
    assert not any(v.get('change', {}).get('kind') == 'remolding' for v in group(b)['variants'])


def test_plan_requires_new_operands_and_token():
    b, _ = inventory()
    add_part(b, 1, 2)
    c = condition(b, variant_id='part-1', confirmed_loadout=False)
    assert plan(b, [c])['planned_count'] == 0
    c['confirmed_loadout'] = True
    c['operands']['final_attack'] = None
    assert plan(b, [c])['planned_count'] == 0
    c['operands']['final_attack'] = 1200
    h = plan(b, [c])['research']['cases'][0]
    assert h['account_provenance']['variant_id'] == 'part-1'
    obs = dict(h['observation_template'], actual_operands_confirmed=True, observed_critical=True,
               damage_offered=h['models']['additive_floor']['exact_critical_hit'])
    assert 'additive_floor' in plan(b, [c], [obs])['followup']['surviving_models']
    c['variant_id'] = 'current'
    with pytest.raises(ValueError, match='토큰'):
        plan(b, [c], [obs])


def test_cli_slot_mode(tmp_path, monkeypatch):
    import sys
    from tools import plan_account_acid_experiments as cli
    b, _ = inventory()
    add_part(b, 1, 2)
    source, output = tmp_path/'input.json', tmp_path/'result.json'
    source.write_text(json.dumps(dict(revision=REV, doll_ids=[1051], compare_intermediate=True, cases=[])))
    monkeypatch.setattr(cli, 'read_application_session', lambda *args, **kwargs: ({}, b))
    monkeypatch.setattr(sys, 'argv', ['planner', str(tmp_path/'account.zip'), str(source), str(output), '--slot-variants'])
    cli.main()
    assert len(json.loads(output.read_text())['templates']['slot_variants'][0]['variants']) == 2


def test_verified_component_static_panel_projection():
    from fractions import Fraction
    from test_owned_weapons import calculated_fixture
    b, ids, args, p = calculated_fixture()
    add_part(b, 1, 2, calibrated=True)
    session = args['panel_session']
    session['bundle_sha256'] = session['panel']['bundle_sha256'] = b.archive_sha256
    out = account_acid_slot_templates(b, revision=REV, doll_ids=ids, panel_session=session)
    candidate = out['slot_variants'][0]['variants'][1]
    projection = candidate['static_panel_projection']
    w = list(map(Fraction, p['choices'][0]['weapon_panel_vector']))
    assert projection['status'] == 'calculated_not_game_verified' and not projection['confirmed']
    assert Fraction(projection['values']['attack']) == (1000+w[0]+54)*(1+(10+w[1]+8)/100)+3
    assert Fraction(projection['values']['crit_rate']) == 20+w[2]+Fraction('6.8')
    assert candidate['template']['operands']['final_attack'] is None
    session['bundle_sha256'] = session['panel']['bundle_sha256'] = 'b'*64
    with pytest.raises(ValueError, match='CSV 원본 불일치'):
        account_acid_slot_templates(b, revision=REV, doll_ids=ids, panel_session=session)


def test_unknown_part_affix_delta_is_not_zero():
    b, _ = inventory()
    add_part(b, 1, 2)
    b.rows['attachments.csv'][0].update(affix_reference_status='field_absent', affix_count='')
    row = group(b)['variants'][1]
    assert row['panel_component_delta']['attachment_vector'] is None
    assert row['static_panel_projection']['values'] is None


def test_key_change_plan_includes_new_confirmation():
    b, _ = inventory()
    key(b, 1, model=901027)
    row = next(v for v in group(b)['variants'] if v['variant_id'] == 'key-1-1')
    c = condition(b, variant_id=row['variant_id'])
    c['key_confirmations'] = dict(row['template']['key_confirmations'])
    assert plan(b, [c])['planned_count'] == 0
    c['key_confirmations'] = dict.fromkeys(c['key_confirmations'], False)
    assert plan(b, [c])['planned_count'] == 1


def test_remolding_plan_rebuilds_damage_term():
    b, _ = inventory()
    piece(b, 1, 2400301, 1051)
    piece(b, 2, 2400302)
    c = condition(b, variant_id='remolding-1-2')
    out = plan(b, [c])
    assert out['planned_count'] == 1
    terms = out['research']['cases'][0]['account_provenance']['loadout_effects']['terms']
    assert any(t['origin']=='remolding' and t['option_id']==2400302 and t['raw_permille']==5 for t in terms)


def test_missing_baseline_does_not_propose_swaps():
    b, _ = inventory()
    add_part(b, 1, 2)
    b.rows['weapon_slot_observations.csv'].pop(0)
    assert group(b)['variants'] == []
    assert group(b)['excluded'] == {'baseline_unresolved': 1}


def test_candidate_budget_fails_closed(monkeypatch):
    from gfl2tool.services.doll_combat import acid_account_slot_experiments as module
    b, _ = inventory()
    key(b, 1, model=901027)
    monkeypatch.setattr(module, 'MAX_VARIANTS', 2)
    with pytest.raises(ValueError, match='상한'):
        templates(b)
