"""RC72 data lifecycle and settings regressions."""
import gzip
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from gfl2tool import reference
from gfl2tool.repository import Repository
from gfl2tool.services import data_backup as backup
from gfl2tool.services.app_update import ApplicationUpdater
from gfl2tool.services.automatic_backup import auto_backup_due, create_automatic_backup
from gfl2tool.services.data_operation_guard import DataOperationBusy, exclusive_data_root
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap, DEFAULT_STATIC_API_URL
from gfl2tool.settings import normalize_overlay_min_font_pt, windows_hotkey_keys


@pytest.mark.parametrize('raw', [b'\xff\xfe', b'broken', b'[]'])
def test_catalog_config_is_repaired(tmp_path, raw):
    catalog = RemoteCatalogBootstrap(tmp_path)
    catalog.config_path.write_bytes(raw)
    assert catalog.ensure_placeholder().configured
    assert json.loads(catalog.config_path.read_text())['base_url'] == DEFAULT_STATIC_API_URL
    assert catalog.load_config()['schema'] == 5


def test_catalog_repairs_missing_normalized_data_even_at_same_manifest(tmp_path, monkeypatch):
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    version = 'table.987654'
    datasets = {name: {'count': 0, 'items': []} for name in ('common_keys', 'unique_keys', 'expansion_keys', 'remolding')}
    datasets['dolls'] = {'count': 1, 'items': [{'id': 1, 'name_ko': '인형'}]}
    datasets['weapons'] = {'count': 1, 'items': [{'id': 1, 'name_ko': '무기'}]}
    core = gzip.compress(json.dumps({'data_version': version, 'datasets': datasets}).encode())
    manifest = {'data_version': version, 'game_version': '9.9.9', 'bundles': {'core_gzip': {'path': 'core.json.gz', 'sha256': hashlib.sha256(core).hexdigest()}}}
    latest = {'data_version': version, 'game_version': '9.9.9'}
    files = {'latest.json': json.dumps(latest).encode(), 'manifest.json': json.dumps(manifest).encode(), 'core.json.gz': core}
    calls = []
    def download(url):
        name = url.rsplit('/', 1)[-1]
        calls.append(name)
        return files[name]
    monkeypatch.setattr(catalog, '_download', download)
    try:
        first = catalog.sync_now()
        assert first.changed, first.message
        calls.clear()
        assert not catalog.sync_now().changed
        assert 'core.json.gz' not in calls
        missing = catalog.data_root / 'reference_data' / 'tactic_equipment_catalog.json'
        missing.unlink()
        assert catalog.check_for_update().update_available
        assert catalog.sync_now().changed
        assert missing.is_file()
        assert not catalog.check_for_update().update_available
    finally:
        reference.configure_override_root(None)


def _prepared(tmp_path):
    db = tmp_path / 'data' / 'gfl2.db'
    with Repository(db):
        pass
    archive = tmp_path / 'full.zip'
    backup.create_data_backup(db, archive)
    info = backup.prepare_data_restore(db, archive)
    return db, archive, info


def test_restore_cancel_failure_preserves_staging(tmp_path, monkeypatch):
    db, _, info = _prepared(tmp_path)
    marker = Path(info['marker'])
    real_unlink = Path.unlink
    def fail(path, *args, **kwargs):
        if path == marker:
            raise PermissionError('injected')
        return real_unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'unlink', fail)
    with pytest.raises(PermissionError):
        backup.cancel_pending_restore(db.parent)
    assert marker.is_file()
    assert (Path(info['staging_root']) / 'data' / db.name).is_file()


def test_restore_cancel_and_apply_share_data_operation_guard(tmp_path):
    db, _, info = _prepared(tmp_path)
    with exclusive_data_root(db.parent):
        for operation in (backup.cancel_pending_restore, backup.apply_pending_restore):
            with pytest.raises(DataOperationBusy):
                operation(db.parent)
    assert Path(info['marker']).is_file()
    assert backup.cancel_pending_restore(db.parent)


def test_late_prepare_cancellation_preserves_existing_reservation(tmp_path, monkeypatch):
    db, archive, info = _prepared(tmp_path)
    real_repo = backup.Repository
    cancelled = False
    def repository(path):
        nonlocal cancelled
        cancelled = True
        return real_repo(path)
    monkeypatch.setattr(backup, 'Repository', repository)
    with pytest.raises(backup.BackupCancelled):
        backup.prepare_data_restore(db, archive, should_cancel=lambda: cancelled)
    assert backup.pending_restore_info(db.parent)['staging_root'] == info['staging_root']
    assert len(list(tmp_path.glob(backup.STAGING_PREFIX + '*'))) == 1


def test_auto_backup_due_if_archive_disappears_or_clock_goes_back(tmp_path):
    db = tmp_path / 'data' / 'gfl2.db'
    with Repository(db):
        pass
    result = create_automatic_backup(db)
    last = datetime.fromisoformat(result['created_at'])
    assert not auto_backup_due(db.parent, 14, now=last + timedelta(days=1))
    assert auto_backup_due(db.parent, 14, now=last - timedelta(days=1))
    Path(result['path']).unlink()
    assert auto_backup_due(db.parent, 14, now=last + timedelta(days=1))


def test_invalid_update_version_does_not_report_latest(tmp_path, monkeypatch):
    updater = ApplicationUpdater(tmp_path)
    monkeypatch.setattr(updater, '_latest_release', lambda _: {'version': ''})
    result = updater.check_for_update('https://github.com/test/test/releases')
    assert not result.reachable and not result.update_available


def test_invalid_numeric_and_hotkey_settings():
    assert normalize_overlay_min_font_pt(float('inf')) == 10
    for key in ('Ctrl+ß', 'Ctrl+한'):
        with pytest.raises(ValueError):
            windows_hotkey_keys(key)


def test_snapshot_ignores_invalid_boolean_and_numeric_settings(tmp_path):
    qtcore = pytest.importorskip('PySide6.QtCore')
    from gfl2tool.qtui.app_settings import AppSettings
    settings = AppSettings(qtcore.QSettings(str(tmp_path / 'test.ini'), qtcore.QSettings.Format.IniFormat))
    settings.set_program_update_auto_check(False)
    settings.set_automatic_backup_enabled(False)
    settings.apply_snapshot({'program_update_auto_check': 'false', 'automatic_backup_enabled': 'false', 'automatic_backup_interval_days': float('inf'), 'overlay_appearance': {'width': float('inf')}})
    assert not settings.program_update_auto_check()
    assert not settings.automatic_backup_enabled()
    assert settings.automatic_backup_interval_days() == 14
    assert settings.overlay_appearance() == settings.DEFAULT_OVERLAY_APPEARANCE
