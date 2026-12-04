"""External fixtures are optional; never distribute private account archives."""
import json
import os
from pathlib import Path
import zipfile

import pytest

from gfl2tool import reference
from gfl2tool.services.account_reference_bridge import application_reference_cache, stage_reference_archive
from gfl2tool.services.account_snapshot_diff import compare_user_csv_bundles, format_snapshot_diff
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap


@pytest.fixture
def official_api():
    path = os.environ.get('GF2_TEST_API')
    if not path:
        pytest.skip('external approved API not provided')
    return Path(path)


@pytest.fixture
def private_backup():
    path = os.environ.get('GF2_TEST_BACKUP')
    if not path:
        pytest.skip('external private backup not provided')
    return Path(path)


def test_offline_install_preserves_reference_versions(tmp_path, official_api):
    root = tmp_path / 'data'
    try:
        result = RemoteCatalogBootstrap(root).install_offline_package(official_api)
        assert result.changed
        cached = list(application_reference_cache(root).glob('*/*/reference_data.json'))
        assert len(cached) >= 2
        assert len(list(application_reference_cache(root).glob('*/loadout-catalog/catalog.json'))) == 1
    finally:
        reference.configure_override_root(None)


def test_static_api_downloads_approved_reference(tmp_path, official_api, monkeypatch):
    root = tmp_path / 'data'
    catalog = RemoteCatalogBootstrap(root)
    with zipfile.ZipFile(official_api) as archive:
        def download(url):
            return archive.read(url.removeprefix('https://example.invalid/'))
        monkeypatch.setattr(catalog, '_download', download)
        try:
            result = catalog._sync_pages('https://example.invalid')
            assert result.changed
            assert len(list(application_reference_cache(root).glob('*/*/reference_data.json'))) == 1
            assert len(list(application_reference_cache(root).glob('*/loadout-catalog/catalog.json'))) == 1
        finally:
            reference.configure_override_root(None)


def test_approved_reference_tamper_not_activated(tmp_path, official_api):
    site = tmp_path / 'site'
    with zipfile.ZipFile(official_api) as archive:
        for name in archive.namelist():
            if name == 'api/v1/manifest.json' or name.startswith('api/v1/exporter-reference/'):
                target = site / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
    approval = site / 'api/v1/exporter-reference/approval.json'
    payload = json.loads(approval.read_text())
    payload['status'] = 'review-only'
    approval.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='approval mismatch'):
        stage_reference_archive(site, tmp_path / 'cache')
    assert not (tmp_path / 'cache').exists()


def test_v35_comparison_uses_all_validated_tables(private_backup):
    result = compare_user_csv_bundles(private_backup, private_backup)
    assert result['v35'] and not result['reference_changed']
    assert result['items_available'] and not result['item_changes']
    comparable = [r for r in result['extended']['files'] if r['comparable']]
    assert len(comparable) >= 40
    assert all(not (r['added'] or r['removed'] or r['changed']) for r in comparable)
    assert 'V35' in format_snapshot_diff(result)


def test_v35_comparison_rejects_tampered_archive(tmp_path, private_backup):
    path = tmp_path / 'modified.zip'
    with zipfile.ZipFile(private_backup) as old, zipfile.ZipFile(path, 'w') as new:
        for name in old.namelist():
            data = old.read(name)
            new.writestr(name, data + b'\n' if name == 'dolls.csv' else data)
    with pytest.raises(ValueError):
        compare_user_csv_bundles(private_backup, path)
