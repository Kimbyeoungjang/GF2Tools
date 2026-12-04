from __future__ import annotations

import os
from pathlib import Path

import pytest

from gfl2tool import reference
from gfl2tool.affinity import affinity_items
from gfl2tool.repository import Repository
from gfl2tool.services.account_reference import (
    core_stats, empty_reference, equipped_key_counts, gift_links, lock_label,
    part_options, support_base, support_stage, validate_account_reference,
)
from gfl2tool.services.affinity_item_links import AffinityItemLinkStore
from gfl2tool.services.data_exchange import export_user_csv_bundle, import_user_csv_bundle
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap


def test_physical_keys_and_unknown_locks():
    counts, missing = equipped_key_counts({'1': {'common_key_uids': [101, 102, 103]}},
                                         {'101': {'key_id': 10}, '102': {'key_id': 10}})
    assert counts == {10: 2} and missing == 1
    assert lock_label(2).startswith('미확인') and lock_label(3).startswith('미확인')


def test_part_endpoints_and_unknown_calibration():
    row = {'packed_stats': (9 << 8) | 20, 'packed_calibration': 6100}
    assert part_options(row)[0]['value'] == 6
    row['packed_calibration'] = 100
    assert part_options(row)[0]['value'] is None


def test_static_missing_and_duplicate_id():
    payload = empty_reference()
    assert core_stats(payload, 1, 1) is None
    assert support_base(payload, 21) is None
    assert support_stage(payload, 1, 1) is None
    payload['items'] = [{'id': 1}, {'id': 1}]
    payload['count'] = 2
    with pytest.raises(ValueError):
        validate_account_reference(payload)


def test_real_legacy_bundle_plus_static_package(tmp_path):
    bundle = os.getenv('GF2_RC14_TEST_USER_ZIP')
    package = os.getenv('GF2_RC14_TEST_STATIC_ZIP')
    if not bundle or not package:
        pytest.skip('Optional user-owned CSV and static package replay')
    root = tmp_path / 'data'
    root.mkdir()
    try:
        result = RemoteCatalogBootstrap(root).install_offline_package(package)
        assert result.game_version == '3.0.5388'
        reference.configure_override_root(root)
        payload = reference.account_reference()
        assert payload['source_table_version'] == '1212770'
        assert len(payload['support_stages']) == 378
        assert len(payload['items']) == 8411
        assert len(gift_links(payload, affinity_items())) == 43
        assert len(AffinityItemLinkStore(root).resolved_links()) >= 43
        assert support_base(payload, 21) == {'capacity': 180, 'attributes': [210,210,210,210,130,130], 'next_required': 1385}
        with Repository(root / 'gfl2.db') as repo:
            counts = import_user_csv_bundle(repo, Path(bundle))
            expected = {'dolls':61,'remoldings':988,'formations':12,'equipment_dolls':61,'weapons':96,'attachments_by_uid':960,'common_keys_by_uid':233,'items_by_id':814}
            assert all(counts[k] == v for k,v in expected.items())
            out = tmp_path / 'roundtrip.zip'
            export_user_csv_bundle(repo, out)
            again = import_user_csv_bundle(repo, out)
            assert all(again[k] == v for k,v in expected.items())
    finally:
        reference.configure_override_root(None)
