"""Automatic domains are complete only inside the selected search boundary."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat import acid_account_joint_experiments as joint
from test_combat_acid_account_joint_experiments import templates, choice, search
from test_combat_acid_account_experiments import condition
from test_owned_weapons import inventory, REV
from test_account_parts import add_part
from test_account_traits import key, piece


def options(kinds=None, cap=64, width=4):
    return dict(kinds=kinds or ['weapon','attachment','key','remolding'], max_combinations=cap,
                max_candidates_per_slot=width)


def test_auto_matches_explicit_enumeration_and_does_not_mutate():
    b, _ = inventory()
    add_part(b, 1, 2, calibrated=True)
    key(b, 1, model=901027)
    piece(b, 1, 2400301, 1051)
    piece(b, 2, 2400302)
    before = deepcopy(b.rows)
    r = templates(b, auto_search=options())
    explicit = search(b, r['selected_domains'])
    assert r['joint_variants'] == explicit['joint_variants']
    assert r['capture_token'] == explicit['capture_token']
    assert r['exhaustive_within_selected_domains']
    assert not r['global_damage_optimality_confirmed']
    assert r['search']['nodes'] <= r['automatic_selection']['node_upper_bound']
    assert b.rows == before
    assert r == templates(b, auto_search=options(['remolding','key','attachment','weapon']))


def test_budget_and_coverage_are_explicit():
    b, _ = inventory(extras=5)
    for i in range(1,5):
        key(b,i,model=901027)
    r = templates(b, auto_search=options(cap=6,width=3))
    report = r['automatic_selection']
    assert report['cartesian_upper_bound'] <= 6
    assert len(r['joint_variants']) <= 6
    assert not report['all_compatible_in_requested_kinds_selected']
    for row in report['coverage']:
        assert row['compatible_count'] == row['selected_count'] + row['omitted_count']
        assert row['selected_count'] <= 3
        assert row['realized_count'] + len(row['selected_but_unrealized_ids']) == row['selected_count']
    assert templates(b, auto_search=options(cap=1))['search']['valid_selected_assignments'] == 1


def test_focus_and_same_model_remolding_constraints():
    b, _ = inventory()
    key(b,1)
    piece(b,1,2400301,1051)
    piece(b,2,2400302)
    r = templates(b,auto_search=options(['remolding']))
    varying = [x for x in r['selected_domains'] if len(x['choice_ids'])>1]
    assert varying == [choice('remolding',1,[1,2])]
    assert len(r['joint_variants'])==2


def test_transfer_domains_include_reciprocal_weapon_swap():
    from gf2_account_import.doll_growth_catalog import core_models
    from test_team_account import synthetic
    b,_ = inventory()
    other = synthetic(1052,0,None)
    other.rows['dolls.csv'][0]['weapon_uid'] = '987654322'
    b.rows['weapons.csv'][1].update(equipped_doll_id='1052',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1052]),core_level='60')
    other.rows['doll_core_slots.csv'] = [dict(doll_id='1052',slot=str(i),uid='0') for i in range(1,7)]
    for name, rows in other.rows.items():
        b.rows[name].extend(rows)
    r = templates(b,[1051,1052],auto_search=options(['weapon'],cap=4))
    assert r['search']['valid_selected_assignments'] == 2
    assert [v['parts'][0]['weapon_choice_id'] for v in r['joint_variants']] == [1,2]
    assert r['automatic_selection']['cartesian_upper_bound'] == 4
    limited = templates(b,[1051,1052],auto_search=options(['weapon'],cap=3))
    assert limited['search']['valid_selected_assignments']==1


@pytest.mark.parametrize('config',[{},options(['bogus']),options(['key','key']),options(cap=0),
                                  options(cap=257),options(width=13),options(width=True)])
def test_invalid_auto_request(config):
    b,_=inventory()
    with pytest.raises(ValueError):
        templates(b,auto_search=config)


def test_exclusive_and_stale_tokens():
    b,_=inventory()
    with pytest.raises(ValueError,match='배타적'):
        templates(b,choices=[choice('weapon',1,[1,2])],auto_search=options())
    with pytest.raises(ValueError,match='토큰'):
        templates(b,pool_token='0'*64,auto_search=options())


def test_model_planning_auto_variant():
    b,_=inventory()
    args=dict(revision=REV,doll_ids=[1051],compare_intermediate=True,auto_search=options(['weapon']))
    r=joint.plan_account_acid_joint_experiments(b,cases=[condition(b,variant_id='joint-1')],**args)
    assert r['planned_count']==1
    assert len(r['research']['cases'][0]['models'])==27


def test_node_budget_conservative(monkeypatch):
    b,_=inventory()
    monkeypatch.setattr(joint,'MAX_NODES',30)
    r=templates(b,auto_search=options())
    assert r['automatic_selection']['effective_max_combinations']==2
    assert r['search']['nodes']<=30
