"""RC19: strictly optional key assignment and static progression references."""
import os
from pathlib import Path

from gfl2tool import reference
from gfl2tool.repository import Repository
from gfl2tool.services.account_reference import (
    common_key_contribution, empty_reference, progression_reference,
)
from gfl2tool.services.key_allocation import (
    ATTACK_RATIO, CRIT_INDEX, allocate_keys, key_properties, score_uids,
)
from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore


def _static():
    p = empty_reference()
    p.update(source_table_version='1212770', common_key_properties=[
        {'id': 91001, 'property_raw': {'29': 30, '9': 30}},
        {'id': 91002, 'property_raw': {'29': 40}},
        {'id': 91003, 'property_raw': {'29': 50}},
    ], combined_key_properties=[{'id': 911001, 'property_raw': {'29': 30}}],
        control_room_levels=[{'id': 1, 'requirement_raw': None}],
        control_room_sync_levels=[{'id': 2, 'requirement_raw': 10}],
        love_key_levels=[{'id': 5, 'value_raw': 10}])
    return p


def test_static_combined_key_requires_explicit_opt_in():
    p = _static()
    assert key_properties(p, 911001) is None
    assert key_properties(p, 911001, allow_combined=True)['29'] == 3
    assert common_key_contribution(p, {'dolls': {'1001': {'common_key_uids': [1]}},
         'common_keys_by_uid': {'1': {'key_id': 911001}}}, 1001)['29'] == 3
    assert progression_reference(p, 'control_room_levels', 1)['requirement_raw'] is None
    assert progression_reference(p, 'control_room_sync_levels', 2)['requirement_raw'] == 10
    assert progression_reference(p, 'love_key_levels', 5)['value_raw'] == 10
    assert progression_reference(p, 'unknown', 1) is None


def test_key_allocator_does_not_steal_equipped_or_duplicate_uid():
    p = _static()
    user = {'dolls': {'1001': {'common_key_uids': [10]},
                      '1002': {'common_key_uids': [20]}},
            'common_keys_by_uid': {'10': {'key_id': 91001},
                                   '20': {'key_id': 91003},
                                   '30': {'key_id': 91002}}}
    result = allocate_keys(p, user, [(1001, 60), (1002, 60)])
    assert result['reason'] == ''
    assert result['rows'][0]['new_uids'] == ['30']
    assert result['rows'][1]['new_uids'] == ['20']
    ids = [u for r in result['rows'] for u in r['new_uids']]
    assert len(ids) == len(set(ids))
    assert result['changed'] == 1
    # The original import payload must remain unchanged.
    assert user['dolls']['1001']['common_key_uids'] == [10]
    assert user['dolls']['1002']['common_key_uids'] == [20]


def test_external_doll_keys_are_protected_and_missing_rows_not_fabricated():
    p = _static()
    user = {'dolls': {'1001': {'common_key_uids': [10]}, '1002': {'common_key_uids': [20]}},
            'common_keys_by_uid': {'10': {'key_id': 91001},
                                   '20': {'key_id': 91003}}}
    result = allocate_keys(p, user, [(1001, 60)])
    assert result['rows'][0]['new_uids'] == ['10']
    result = allocate_keys(p, user, [(1075, 60)])
    assert not result['rows'] and result['skipped']
    user['dolls']['1002']['common_key_uids'] = [10]
    assert '동시 장착' in allocate_keys(p, user, [(1001,60)])['reason']


def test_combined_key_never_selected_for_wrong_source_doll():
    p = _static()
    user = {'dolls': {'1002': {'common_key_uids': [10]}},
            'common_keys_by_uid': {'10': {'key_id': 91001},
                                   '30': {'key_id': 911001}}}
    result = allocate_keys(p, user, [(1002, 60)], include_combined=True)
    assert result['rows'][0]['new_uids'] == ['10']


def test_raw_score_is_a_scenario_not_final_stats():
    p = _static()
    keys = {'10': {'key_id': 91001}}
    assert score_uids(p, keys, ['10'], base={'attack': 1, 'ratio': 0, 'crit': 0, 'damage': 100}, objective=ATTACK_RATIO) == 3
    assert score_uids(p, keys, ['lost'], base={}, objective=ATTACK_RATIO) is None


def test_actual_exporter_zip_and_new_static_data_roundtrip(tmp_path):
    package = os.getenv('GF2_RC19_TEST_STATIC_ZIP')
    bundle = os.getenv('GF2_RC19_TEST_USER_ZIP')
    if not package or not bundle:
        import pytest
        pytest.skip('Optional private test inputs')
    root = tmp_path / 'data'
    root.mkdir()
    try:
        status = RemoteCatalogBootstrap(root).install_offline_package(package)
        assert status.data_version == 'table.1212770.5'
        reference.configure_override_root(root)
        p = reference.account_reference()
        assert len(p['combined_key_properties']) == 65
        assert len(p['control_room_levels']) == 36
        assert len(p['control_room_sync_levels']) == 9
        assert len(p['love_key_levels']) == 5
        with Repository(root / 'gfl2.db') as repo:
            imported = import_user_csv_bundle(repo, Path(bundle))
            assert imported['common_keys_by_uid'] == 233
            user = ImportedEquipmentStore(repo).load()
            owned = [(r['doll_id'],r['level']) for r in repo.rows('dolls')]
            r = allocate_keys(p, user, owned, objective=ATTACK_RATIO)
            assert not r['reason']
            ids = [uid for row in r['rows'] for uid in row['new_uids']]
            assert len(set(ids)) == len(ids)
            assert all(row['gain'] >= 0 for row in r['rows'])
            exported = tmp_path / 'roundtrip.zip'
            export_user_csv_bundle(repo, exported)
            again = import_user_csv_bundle(repo, exported)
            assert all(again[k] == imported[k] for k in ('dolls','weapons','remoldings','attachments_by_uid','common_keys_by_uid','items_by_id'))
    finally:
        reference.configure_override_root(None)
