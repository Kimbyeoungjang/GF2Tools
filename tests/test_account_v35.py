"""No private account fixture in source. Set GF2_V35_TEST_ZIP for real integration."""
import hashlib
import json
import os
from pathlib import Path
import zipfile

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services.account_v35 import _legacy_option_code, read_saved_v35
from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
from gfl2tool.services.account_snapshot_diff import summarize_user_csv_bundle
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
from gfl2tool.services.exporter_version import inspect_exporter_bundle
from gfl2tool import reference


@pytest.mark.parametrize('option_id', [1400103, 1200403, 2200901, 2300401])
def test_legacy_option_ids_match_catalog(option_id):
    assert _legacy_option_code(option_id) in reference.remolding_code_index()


def test_v35_detection_without_legacy_csvs(tmp_path):
    path = tmp_path/'capture.zip'
    with zipfile.ZipFile(path,'w') as archive:
        archive.writestr('manifest.json',json.dumps({'schema_id':'gfl2-user-csv-backup','schema_version':1,'account_data_contract':35,'exporter_version':'1.6.0'}))
        archive.writestr('dolls.csv','doll_id,level,rank\n')
    assert inspect_exporter_bundle(path).reason == 'v35'
    with Repository(tmp_path/'data'/'test.db') as repo:
        before = repo.inventory_summary()
        with pytest.raises(ValueError):
            import_user_csv_bundle(repo,path)
        assert repo.inventory_summary() == before


@pytest.fixture
def real_bundle():
    path = os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('private V35 capture not supplied')
    return Path(path)


def test_v35_import_and_legacy_export_roundtrip(tmp_path,real_bundle):
    preview = summarize_user_csv_bundle(real_bundle)
    with Repository(tmp_path/'a'/'test.db') as repo:
        counts = import_user_csv_bundle(repo,real_bundle)
        assert counts['dolls'] == preview['dolls.csv']
        assert counts['remoldings'] == preview['remoldings.csv']
        assert counts['formations'] == preview['formations.csv']
        session = read_saved_v35(repo)
        assert session['bundle_sha256'] == hashlib.sha256(real_bundle.read_bytes()).hexdigest()
        assert session['panel']['confirmed_final_values'] == 0
        equipment = ImportedEquipmentStore(repo).load()
        assert all('packed_stats' not in row for row in equipment['attachments_by_uid'].values())
        backup = export_user_csv_bundle(repo,tmp_path/'own.zip')
    with Repository(tmp_path/'b'/'test.db') as repo:
        import_user_csv_bundle(repo,backup)
        restored = ImportedEquipmentStore(repo).load()
        for k in ('attachments_by_uid','common_keys_by_uid','items_by_id','dolls','weapons_by_uid'):
            assert restored[k] == equipment[k]


def test_v35_tampered_data_keeps_previous_account(tmp_path,real_bundle):
    modified = tmp_path/'modified.zip'
    with zipfile.ZipFile(real_bundle) as old, zipfile.ZipFile(modified,'w') as new:
        for name in old.namelist():
            data = old.read(name)
            new.writestr(name,data+b'\n' if name=='dolls.csv' else data)
    with Repository(tmp_path/'a'/'test.db') as repo:
        import_user_csv_bundle(repo,real_bundle)
        before = repo.inventory_summary()
        store = ImportedEquipmentStore(repo)
        original = store.path.read_bytes()
        with pytest.raises(ValueError):
            import_user_csv_bundle(repo,modified)
        assert repo.inventory_summary() == before
        assert store.path.read_bytes() == original
        with pytest.raises(ValueError):
            import_user_csv_bundle(repo,real_bundle,replace=False)
        assert store.path.read_bytes() == original
