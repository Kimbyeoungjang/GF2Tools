"""Regression coverage for missing states and attachment catalog validation."""

import pytest

from gf2_account_import import attachment_affixes as aff
from gf2_account_import import doll_growth_catalog as growth
from gf2_account_import import weapon_growth_catalog as weapon
from gfl2tool import account_csv
from gfl2tool.repository import Repository
from gfl2tool.services.account_captures import current_capture
from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
from test_v35_synthetic_integration import synthetic_bundle


def test_v35_unknown_achievement_survives_import_and_backup(tmp_path):
    states = {100: None, 101: 0, 102: 1}
    bundle = synthetic_bundle(tmp_path / 'capture', achievement_states=states)
    with Repository(tmp_path / 'db' / 'account.db') as repo:
        import_user_csv_bundle(repo, bundle)
        capture = current_capture(repo)['document']
        section = capture['sections']['achievement_states']
        assert {int(k): v['state_raw'] for k, v in section['rows'].items()} == states
        assert section['counted_state1'] == 1
        assert account_csv.deserialize(account_csv.serialize(capture)) == capture
        backup = export_user_csv_bundle(repo, tmp_path / 'backup.zip')
    with Repository(tmp_path / 'restore' / 'account.db') as repo:
        import_user_csv_bundle(repo, backup)
        assert current_capture(repo)['document']['sections']['achievement_states'] == section


@pytest.mark.parametrize('value', [False, True, 0.0, '0', -1, 2**64])
def test_invalid_packed_values_are_not_observed_zero(value):
    assert aff.project_affixes(50001, value) == ([], 'unsupported_structure')
    assert aff.calibration_status(value, 1) == 'unsupported_structure'


def test_explicit_zero_and_missing_are_distinct():
    assert aff.project_affixes(50001, None) == ([], 'field_absent')
    assert aff.project_affixes(50001, 0) == ([], 'explicit_zero')
    assert aff.calibration_status(None, 1) == 'field_absent'
    assert aff.calibration_status(0, 1) == 'explicit_zero'


def projection(**updates):
    models, rules = aff.catalogs()
    model = next(iter(models))
    group = models[model]
    (_, code), (_, low, _) = next((k, v) for k, v in rules.items() if k[0] == group)
    record = dict(uid=201, part_id=model, weapon_uid=None, packed_stats=(code << 8) | low,
                  packed_calibration=100, effect_id=1)
    record.update(updates)
    return aff.project_inventory({201: record}, available=True)


def test_invalidated_calibration_matches_public_audit():
    parents, rows, audit = projection(calibration_invalidated=True, calibration_retained=True)
    aff.validate_rows(parents, rows)
    assert parents[0]['calibration_observation_source'] == 'invalidated'
    assert audit['unresolved_field_observations']['field5_with_calibration'] == 0
    assert audit['calibration_component_count'] == 0
    assert rows[0]['amplified_stat_milli_candidate'] is None


@pytest.mark.parametrize('status', ['unrecognized_model', 'catalog_unavailable'])
def test_known_affix_model_cannot_claim_reference_failure(status):
    parents, _, _ = projection()
    parent = dict(parents[0], affix_reference_status=status, affix_count=None,
                  calibration_status='option_structure_unavailable')
    with pytest.raises(ValueError, match='affix reference status mismatch'):
        aff.validate_rows([parent], [])


@pytest.mark.parametrize('status', ['unrecognized_model', 'catalog_unavailable', 'snapshot_unavailable'])
def test_known_upgrade_model_cannot_claim_reference_failure(status):
    parents, rows, _ = projection()
    parents[0].update(upgrade_reference_status=status, upgrade_plan_id=None, upgrade_level_candidate=None)
    with pytest.raises(ValueError, match='upgrade.*mismatch'):
        aff.validate_rows(parents, rows)


@pytest.mark.parametrize('value', ['0201', 2**64, -1, True])
def test_affix_parent_numeric_identity_must_be_canonical(value):
    parents, rows, _ = projection()
    parents[0]['uid'] = value
    with pytest.raises(ValueError, match='invalid affix numeric'):
        aff.validate_rows(parents, rows)


def test_affix_projection_roundtrip_for_reference_catalog():
    models, rules = aff.catalogs()
    for model, group in models.items():
        for (g, code), (_, low, high) in rules.items():
            if g != group:
                continue
            for roll in {low, high}:
                item = dict(uid=1, part_id=model, weapon_uid=None, packed_stats=(code << 8) | roll, packed_calibration=2000)
                parents, rows, audit = aff.project_inventory({1: item}, available=True)
                assert parents[0]['affix_reference_status'] == 'catalog_consistent'
                assert audit['option_count'] == 1
                aff.validate_rows(parents, rows)


def test_growth_missing_and_rank_zero_remain_distinct():
    did = next(iter(growth.core_models()))
    assert growth.rank_projection(did, None) == (None, 'field_absent')
    assert growth.rank_projection(did, 0) == (did * 100 + 1, 'catalog_consistent')
    assert growth.rank_projection(did, 7) == (None, 'outside_rank_domain')
    model, (level, rank) = next(iter(weapon.limits().items()))
    assert weapon.growth_projection(model, None, None) == (level, rank, 'field_absent', 'field_absent')
    assert weapon.growth_projection(model, level, rank)[2:] == ('within_observed_positive_range',) * 2
    assert weapon.growth_projection(model, level+1, 0)[2:] == ('outside_observed_positive_range',) * 2
