"""Player-described direct mechanics; no claim of measured final panel values."""
from copy import deepcopy

import pytest

from gf2_account_import import doll_growth_catalog, weapon_growth_catalog
from gf2_account_import.account_panel import rank_state, _panel_from_bundle
from gf2_account_import.account_semantics import set_catalog
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.helix_effect_catalog import bonus_references
from gf2_account_import.panel_references import read_static_csv
from gfl2tool.services.formation_loadouts import FormationLoadouts, compatibility
from gfl2tool.services.panel_calculation import AccountPanel, METRICS
from test_v35_synthetic_integration import synthetic_bundle


@pytest.mark.parametrize('rank', range(7))
def test_observed_rank_direct_rule(rank):
    _, status = doll_growth_catalog.rank_projection(1008, rank)
    result = rank_state({'doll_id': '1008', 'rank': str(rank), 'rank_reference_status': status})
    assert result['value_candidate'] == rank
    assert result['rule_blockers'] == []
    assert result['direct_panel_rule'] == 'player_confirmed_skill_only'


def test_missing_rank_not_rewritten_as_zero():
    row = {'doll_id': '1008', 'rank': '', 'rank_reference_status': 'field_absent'}
    result = rank_state(row)
    assert result['value_candidate'] is None
    assert result['rule_blockers'] == []
    assert rank_state(row, direct_rule=False)['rule_blockers'] == ['rank_panel_effect_unverified', 'rank_state_unavailable']
    assert rank_state(row, scenario=True)['basis'] == 'absent_rank_zero_hypothesis'
    row.update(rank='7', rank_reference_status='catalog_consistent')
    assert rank_state(row)['value_candidate'] is None
    assert rank_state(row)['rule_blockers'] == ['rank_state_unavailable']


def test_helix_screen_thresholds_match_catalog():
    bonuses = bonus_references(1008)
    assert [(b.threshold_raw, dict(b.property.values)) for b in bonuses] == [
        (2, {29: 20, 30: 20, 32: 20}), (4, {29: 60, 30: 60, 32: 60}),
        (6, {29: 120, 30: 120, 32: 120}),
    ]
    # The screen describes total bonus tiers, not additive 2+6+12.
    assert [max((b.property.value(29) for b in bonuses if b.threshold_raw <= n), default=0)
            for n in range(7)] == [0, 0, 20, 20, 60, 60, 120]


def test_all_approved_muzzle_models_excluded_from_set():
    catalog = compatibility()
    models, effects = set_catalog()
    muzzles = [m for m, (typ, _) in catalog['parts'].items() if catalog['types'][str(typ)][1] == 2]
    assert muzzles and all(models[int(m)] == (None, ()) for m in muzzles)
    assert effects[9][0] == 3 and effects[9][2] == '빙점 증폭'
    # Even an inconsistent future set-plan record cannot count a known muzzle.
    engine = FormationLoadouts.__new__(FormationLoadouts)
    engine.catalog = catalog
    engine.parts = {'m': {'part_id': muzzles[0], 'upgrade_reference_status': 'catalog_consistent_candidate',
                          'upgrade_level_candidate': '9'}}
    assert engine.part_set('m') == (None, 'no_static_set_plan')


def test_weapon_calibration_does_not_change_direct_panel(tmp_path):
    account = read_bundle(synthetic_bundle(tmp_path/'fixture', panel_ready=True))
    static = read_static_csv()
    row = account.rows['weapons.csv'][0]
    baseline = _panel_from_bundle(account, (None, {}), static)
    expected = deepcopy(baseline['private_results'][1008]['metrics'])
    assert row['rank'] == '1'
    for rank in range(2, 7):
        projection = weapon_growth_catalog.growth_projection(int(row['item_id']), int(row['level']), rank)
        if projection[-1] != 'within_observed_positive_range':
            continue
        row.update(rank=str(rank), rank_reference_status=projection[-1])
        result = _panel_from_bundle(account, (None, {}), static)
        assert result['private_results'][1008]['metrics'] == expected
        assert result['private_results'][1008]['weapon_calibration_rule'] == 'player_confirmed_weapon_effect_only'
        panel = AccountPanel({'panel': result, 'bundle_sha256': result['bundle_sha256'],
                              'reference_data': {}, 'sidecar_status': {}})
        assert all(panel.verified_metric(1008, name)['value'] is None for name in METRICS)
    row.update(rank='7', rank_reference_status='outside_observed_positive_range')
    result = _panel_from_bundle(account, (None, {}), static)
    assert 'weapon_calibration_unverified' in result['private_results'][1008]['metrics']['attack']['unresolved_rules']
