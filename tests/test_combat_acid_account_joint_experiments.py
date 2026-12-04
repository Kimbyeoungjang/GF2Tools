"""Joint equipment plans exercise actual post-import validators, using synthetic rows."""
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat import acid_account_joint_experiments as joint
from test_combat_acid_account_experiments import condition
from test_owned_weapons import inventory, REV
from test_account_parts import add_part
from test_account_traits import key, piece


def templates(b, ids=None, **kwargs):
    return joint.account_acid_joint_templates(b, revision=REV, doll_ids=ids or [1051], **kwargs)


def choice(kind, slot, values, did=1051):
    return dict(doll_id=did, kind=kind, slot=slot, choice_ids=values)


def search(b, choices, ids=None, **kwargs):
    return templates(b, ids, choices=choices, pool_token=templates(b, ids)['pool_token'], **kwargs)


def test_four_equipment_classes_combined():
    b, _ = inventory()
    add_part(b, 1, 2, calibrated=True)
    key(b, 1, model=901027)
    piece(b, 1, 2400301, 1051)
    piece(b, 2, 2400302)
    old = deepcopy(b.rows)
    r = search(b, [choice('weapon',1,[1,2]), choice('attachment',2,[0,1]),
                   choice('key',1,[0,1]), choice('remolding',1,[1,2])])
    assert len(r['joint_variants']) == 16
    v = next(v for v in r['joint_variants'] if v['parts'][0]['weapon_choice_id'] == 2 and
             v['traits'][0]['keys'][0] == 1 and v['traits'][0]['remoldings'][0] == 2 and
             any(p['choice_id'] for p in v['parts'][0]['parts']))
    row = v['members'][0]
    assert row['loadout']['common_key_ids'] == [901027]
    assert row['loadout']['effective_remolding_ids'] == [2400302]
    assert row['panel_component_delta']['attachment_vector'] == ['54','8','34/5','12']
    assert not row['template']['confirmed_loadout'] and row['template']['operands']['final_attack'] is None
    assert not r['global_damage_optimality_confirmed']
    assert b.rows == old and '98765' not in json.dumps(r) and '98764' not in json.dumps(r)


def test_global_duplicate_pruning_and_fixed_slots():
    b, _ = inventory()
    key(b, 1, model=901027)
    r = search(b, [choice('key',1,[0,1]), choice('key',2,[0,1])])
    assert len(r['joint_variants']) == 3 and r['search']['collision_branches'] == 1
    key(b, 2, model=901027, d=1051, slot=3)
    r = search(b, [choice('key',1,[0,1,2])])
    assert len(r['joint_variants']) == 1
    assert r['search']['collision_branches'] == 1 and r['search']['invalid_assignments'] == 1


def test_three_piece_set_rebuilt_on_joint_swap():
    b, _ = inventory()
    add_part(b, 1, 1, effect=1)
    add_part(b, 2, 3, effect=1)
    add_part(b, 3, 12, effect=1)
    r = search(b, [choice('attachment',1,[1]), choice('attachment',3,[2]), choice('attachment',12,[3])])
    assert len(r['joint_variants']) == 2
    assert r['joint_variants'][1]['members'][0]['loadout']['set_skill_id'] > 0


def test_deterministic_choices_and_baseline():
    b, _ = inventory()
    key(b, 1)
    a = [choice('weapon',1,[1,2]), choice('key',1,[0,1])]
    first = search(b,a)
    second = search(b,list(reversed(a)))
    assert first == second
    assert first['joint_variants'][0]['variant_id'] == 'current'
    assert first == search(b,a)


@pytest.mark.parametrize('bad',[choice('weapon',1,[0]),choice('key',1,[1,1]),choice('key',4,[0]),
                                choice('invalid',1,[0]),choice('remolding',1,[1]),choice('weapon',1,[True])])
def test_invalid_slot_domains_rejected(bad):
    b, _ = inventory()
    key(b, 1)
    piece(b, 1, 2400301)
    with pytest.raises(ValueError):
        search(b,[bad])


def test_stale_pool_rejected_even_with_no_choices():
    b, _ = inventory()
    token = templates(b)['pool_token']
    b.archive_sha256 = 'b'*64
    with pytest.raises(ValueError,match='토큰'):
        templates(b,pool_token=token)
    with pytest.raises(ValueError,match='토큰'):
        templates(b,choices=[choice('weapon',1,[1,2])])


@pytest.mark.parametrize('limit', ['MAX_NODES','MAX_PLANS'])
def test_budget_rejects_partial_results(monkeypatch,limit):
    b, _ = inventory()
    token = templates(b)['pool_token']
    monkeypatch.setattr(joint,limit,1)
    with pytest.raises(ValueError,match='상한'):
        templates(b,choices=[choice('weapon',1,[1,2])],pool_token=token)


def test_joint_research_reuses_tokens_and_loadout_terms():
    b, _ = inventory()
    piece(b, 1, 2400301, 1051)
    piece(b, 2, 2400302)
    token = templates(b)['pool_token']
    args = dict(revision=REV,doll_ids=[1051],compare_intermediate=True,pool_token=token,
                choices=[choice('weapon',1,[2]),choice('remolding',1,[2])])
    c = condition(b,variant_id='joint-1')
    def plan(observations=None):
        return joint.plan_account_acid_joint_experiments(b,cases=[c],observations=observations,**args)
    result = plan()
    assert result['planned_count'] == 1
    h = result['research']['cases'][0]
    assert any(t['origin']=='remolding' and t['option_id']==2400302 for t in h['account_provenance']['loadout_effects']['terms'])
    obs = dict(h['observation_template'],actual_operands_confirmed=True,observed_critical=True,
               damage_offered=h['models']['additive_floor']['exact_critical_hit'])
    assert 'additive_floor' in plan([obs])['followup']['surviving_models']
    c['variant_id'] = 'current'
    with pytest.raises(ValueError,match='토큰'):
        plan([obs])


def test_cli_joint_mode(monkeypatch,tmp_path):
    import sys
    from tools import plan_account_acid_experiments as cli
    b, _ = inventory()
    source, output = tmp_path/'input.json', tmp_path/'result.json'
    source.write_text(json.dumps(dict(revision=REV,doll_ids=[1051],compare_intermediate=True,cases=[])))
    monkeypatch.setattr(cli,'read_application_session',lambda *args,**kwargs: ({},b))
    monkeypatch.setattr(sys,'argv',['planner',str(tmp_path/'account.zip'),str(source),str(output),'--joint-variants'])
    cli.main()
    assert len(json.loads(output.read_text())['templates']['joint_variants']) == 1


def test_combined_static_projection_equipment_and_remolding_gate():
    from test_owned_weapons import calculated_fixture
    from fractions import Fraction
    b, ids, args, p = calculated_fixture()
    add_part(b,1,2,calibrated=True)
    session = args['panel_session']
    session['bundle_sha256'] = session['panel']['bundle_sha256'] = b.archive_sha256
    r = search(b,[choice('attachment',2,[1])],ids,panel_session=session)
    row = r['joint_variants'][1]['members'][0]
    assert row['static_panel_projection']['status']=='calculated_not_game_verified'
    w = list(map(Fraction,p['choices'][0]['weapon_panel_vector']))
    assert Fraction(row['static_panel_projection']['values']['attack']) == (1000+w[0]+54)*(1+(10+w[1]+8)/100)+3
    piece(b,1,2400301,1051)
    piece(b,2,2400302)
    r = search(b,[choice('attachment',2,[1]),choice('remolding',1,[2])],ids,panel_session=session)
    assert r['joint_variants'][1]['members'][0]['static_panel_projection']['values'] is None


def test_two_doll_global_inventory_no_duplicate_weapon_part_or_key():
    from gf2_account_import.doll_growth_catalog import core_models
    from test_team_account import synthetic
    b, _ = inventory(extras=2)
    other = synthetic(1052,0,None)
    other.rows['dolls.csv'][0]['weapon_uid'] = '987654322'
    b.rows['weapons.csv'][1].update(equipped_doll_id='1052',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1052]),core_level='60')
    other.rows['doll_core_slots.csv'] = [dict(doll_id='1052',slot=str(i),uid='0') for i in range(1,7)]
    for name, rows in other.rows.items():
        b.rows[name].extend(rows)
    add_part(b,1,2)
    key(b,1,model=901027)
    ids = [1052,1051]
    choices = [choice('weapon',1,[1,2,3],d) for d in ids]
    choices += [choice('attachment',2,[0,1],d) for d in ids]
    choices += [choice('key',1,[0,1],d) for d in ids]
    r = search(b,choices,ids)
    assert len(r['joint_variants']) == 54  # 3P2 weapons × 3 part allocations × 3 key allocations
    assert r['search']['collision_branches'] > 0
    for v in r['joint_variants']:
        assert len({p['weapon_choice_id'] for p in v['parts']}) == 2
        parts = [p['choice_id'] for row in v['parts'] for p in row['parts'] if p['choice_id']]
        keys = [k for row in v['traits'] for k in row['keys'] if k]
        assert len(parts) == len(set(parts)) and len(keys) == len(set(keys))
        assert [m['doll_id'] for m in v['members']] == ids
        assert all(m['variant_id'] == v['variant_id'] for m in v['members'])


def test_unchanged_slot_can_block_donor_weapon_transfer():
    b, _ = inventory()
    add_part(b,1,2,owner='987654322',position=1)
    r = search(b,[choice('weapon',1,[2])])
    # Changing the weapon alone does not implicitly transfer its original parts.
    assert all(p['choice_id']==0 for p in r['joint_variants'][1]['parts'][0]['parts'])
    r = search(b,[choice('weapon',1,[2]),choice('attachment',2,[1])])
    assert any(p['choice_id']==1 for p in r['joint_variants'][1]['parts'][0]['parts'])


def test_combined_weapon_attachment_key_deltas_before_attack_multiplier():
    from fractions import Fraction as F
    from test_account_traits import key_panel_fixture
    b, ids, args = key_panel_fixture()
    add_part(b,1,2,calibrated=True)
    session = args['panel_session']
    session['bundle_sha256'] = session['panel']['bundle_sha256'] = b.archive_sha256
    r = search(b,[choice('weapon',1,[2]),choice('attachment',2,[1]),choice('key',1,[2])],ids,panel_session=session)
    row = r['joint_variants'][1]['members'][0]
    projection = row['static_panel_projection']
    assert projection['status']=='calculated_not_game_verified'
    w = list(map(F,r['part_pool']['weapon_choices'][1]['weapon_panel_vector']))
    before, after = [v['panel_properties'] for v in r['trait_pool']['key_choices']]
    rate = F(after['29'])-F(before['29'])
    assert F(projection['values']['attack']) == (1000+w[0]+54)*(1+(10+w[1]+8+6+rate)/100)+3
    assert F(projection['values']['crit_rate']) == 21+w[2]+F('6.8')+F(after['9'])-F(before['9'])
    assert F(projection['values']['crit_damage']) == 151+w[3]+12+F(after['10'])-F(before['10'])
    assert not r['search']['baseline_in_selected_domains'] and r['search']['valid_selected_assignments']==1
