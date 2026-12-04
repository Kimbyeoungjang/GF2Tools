import json
import zipfile

import pytest

from gfl2tool.services.backup_inspection import backup_restore_route
from gfl2tool.services.data_backup import MANIFEST_NAME, PROGRAM_MANIFEST_NAME
from gfl2tool.services.data_exchange import USER_EXCHANGE_SCHEMA


def archive(tmp_path, name, payload):
    path = tmp_path / 'backup.zip'
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr(name, json.dumps(payload))
    return path


@pytest.mark.parametrize('name,payload,expected', [
    (MANIFEST_NAME, {}, ('full', ())),
    (PROGRAM_MANIFEST_NAME, {}, ('program', ())),
    ('manifest.json', {'schema_id': 'gfl2-user-csv-backup'}, ('csv', ())),
    ('manifest.json', {'schema_id': 'gfl2-user-csv-bundle'}, ('csv', ())),
    ('manifest.json', {'schema_id': USER_EXCHANGE_SCHEMA, 'datasets': [
        {'key': 'tactics'}, {'key': 'dolls'}, {'key': 'app_settings'},
        {'key': 'tactics'}, {'key': 'unknown'}, {'key': []}, None]},
     ('selected', ('tactics', 'dolls'))),
])
def test_backup_route_classification(tmp_path, name, payload, expected):
    path = archive(tmp_path, name, payload)
    original = path.read_bytes()
    assert backup_restore_route(path) == expected
    assert path.read_bytes() == original


@pytest.mark.parametrize('payload', [[], {'schema_id': 'unknown'},
    {'schema_id': USER_EXCHANGE_SCHEMA, 'datasets': 'invalid'},
    {'schema_id': USER_EXCHANGE_SCHEMA, 'datasets': [{'key': 'app_settings'}]}])
def test_backup_route_invalid_manifest(tmp_path, payload):
    with pytest.raises(ValueError):
        backup_restore_route(archive(tmp_path, 'manifest.json', payload))


def test_backup_route_rejects_duplicate_and_oversize(tmp_path):
    path = tmp_path / 'bad.zip'
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr('manifest.json', '{}')
        with pytest.warns(UserWarning, match='Duplicate name'):
            zf.writestr('manifest.json', '{}')
    with pytest.raises(ValueError, match='중복'):
        backup_restore_route(path)
    path = archive(tmp_path, 'manifest.json', {'padding': 'x' * (2 * 1024 * 1024)})
    with pytest.raises(ValueError, match='크기'):
        backup_restore_route(path)


def test_local_manual_remolding_csv_backup_preview_roundtrip(tmp_path):
    from gfl2tool.models import Remolding
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import export_user_csv_bundle, import_user_csv_bundle
    from gfl2tool.services.account_snapshot_diff import summarize_user_csv_bundle, compare_user_csv_bundles

    source = Repository(tmp_path / 'source' / 'data.db')
    target = Repository(tmp_path / 'target' / 'data.db')
    uid = 'manual:0123456789abcdef0123456789abcdef'
    try:
        source.replace_remoldings([Remolding(uid, 900000001, 'a5 ba 55', [])])
        path = export_user_csv_bundle(source, tmp_path / 'local.zip')
        assert backup_restore_route(path) == ('csv', ())
        assert summarize_user_csv_bundle(path)['remoldings.csv'] == 1
        assert import_user_csv_bundle(target, path)['remoldings'] == 1
        assert target.rows('remoldings')[0]['uid'] == uid
        with pytest.raises(ValueError, match='uid'):
            compare_user_csv_bundles(path, path)
    finally:
        source.close()
        target.close()
