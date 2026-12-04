"""Real process termination at rename/commit boundaries of program data restore."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services import data_backup as backup
from gfl2tool.services.remote_catalog import CatalogRecoveryError, RemoteCatalogBootstrap


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = r'''
import os, sys
from pathlib import Path
from gfl2tool.services import data_backup as b
root, archive, boundary = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
rename = Path.rename
write = b.atomic_write_json
count = 0
def crash_rename(self, target):
    global count
    result = rename(self, target)
    count += 1
    if boundary == str(count):
        os._exit(81)
    return result
def crash_write(path, payload, **kwargs):
    result = write(path, payload, **kwargs)
    if path.name in (b.PROGRAM_RESTORE_MARKER, b.PENDING_RESTORE_NAME) and boundary == payload.get('phase'):
        os._exit(81)
    return result
Path.rename = crash_rename
b.atomic_write_json = crash_write
if sys.argv[4] in ('recover', 'full'):
    b.apply_pending_restore(root)
else:
    b.restore_program_data_backup(root, archive)
'''


def _fixture(tmp_path):
    source = tmp_path / 'source' / 'data'
    current = tmp_path / 'current' / 'data'
    for root, text in ((source, 'new'), (current, 'old')):
        (root / 'reference_data').mkdir(parents=True)
        (root / 'reference_data/catalog.json').write_text(text)
        (root / 'remote-api.json').write_text(text)
    # Also exercise an old-only directory and a new-only nested directory.
    (current / 'remote-api-cache').mkdir()
    (current / 'remote-api-cache/keep').write_text('old cache')
    (source / 'master_data/illustrations').mkdir(parents=True)
    (source / 'master_data/illustrations/new.png').write_bytes(b'new image')
    (current / 'master_data/user.json').parent.mkdir()
    (current / 'master_data/user.json').write_bytes(b'user sidecar')
    with Repository(current / 'gfl2.db') as repo:
        repo.set_meta('sample', 'account')
    archive = tmp_path / 'program.zip'
    backup.create_program_data_backup(source, archive)
    return current, archive


def _crash(root, archive, boundary, mode='install'):
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src')}
    result = subprocess.run([sys.executable, '-c', SCRIPT, str(root), str(archive),
                             str(boundary), mode], env=env, capture_output=True, timeout=20)
    assert result.returncode == 81, result.stderr.decode(errors='replace')


def _assert_state(root, committed=False):
    text = 'new' if committed else 'old'
    assert (root / 'reference_data/catalog.json').read_text() == text
    assert (root / 'remote-api.json').read_text() == text
    assert (root / 'remote-api-cache/keep').exists() is not committed
    assert (root / 'master_data/illustrations/new.png').exists() is committed
    assert (root / 'master_data/user.json').read_bytes() == b'user sidecar'
    with Repository(root / 'gfl2.db') as repo:
        assert repo.get_meta('sample') == 'account'
    assert not (root / backup.PROGRAM_RESTORE_MARKER).exists()
    assert not list(root.parent.glob(backup.PROGRAM_RESTORE_PREFIX + '*'))


@pytest.mark.parametrize('boundary', ['applying', 1, 2, 3, 4, 5, 6, 'committed'])
def test_hard_exit_at_each_restore_boundary(tmp_path, boundary):
    current, archive = _fixture(tmp_path)
    _crash(current, archive, boundary)
    assert (current / backup.PROGRAM_RESTORE_MARKER).is_file()
    backup.apply_pending_restore(current)
    _assert_state(current, boundary == 'committed')
    assert backup.apply_pending_restore(current) is None


@pytest.mark.parametrize('boundary', range(1, 7))
def test_hard_exit_during_rollback_can_retry(tmp_path, boundary):
    current, archive = _fixture(tmp_path)
    _crash(current, archive, 6)
    _crash(current, archive, boundary, 'recover')
    backup.apply_pending_restore(current)
    _assert_state(current)


def test_pending_recovery_blocks_backup_and_catalog_writes(tmp_path):
    current, archive = _fixture(tmp_path)
    _crash(current, archive, 5)
    with pytest.raises(backup.BackupFormatError, match='복구'):
        backup.create_data_backup(current / 'gfl2.db', tmp_path / 'full.zip')
    with pytest.raises(backup.BackupFormatError, match='복구'):
        backup.create_program_data_backup(current, tmp_path / 'program2.zip')
    with pytest.raises(backup.BackupFormatError, match='복구'):
        backup.restore_program_data_backup(current, archive)
    with pytest.raises(CatalogRecoveryError, match='복구'):
        RemoteCatalogBootstrap(current).startup_sync()
    assert not (current / 'remote-api-cache').exists()
    backup.apply_pending_restore(current)
    _assert_state(current)


def test_invalid_root_state_is_detected_before_any_rollback(tmp_path):
    current, archive = _fixture(tmp_path)
    _crash(current, archive, 6)
    marker = current / backup.PROGRAM_RESTORE_MARKER
    staging = current.parent / json.loads(marker.read_text())['staging']
    # Remove an original copy from the first root. No other root may be touched.
    (staging / 'previous/reference_data/catalog.json').unlink()
    (staging / 'previous/reference_data').rmdir()
    with pytest.raises(backup.BackupFormatError, match='복구 실패'):
        backup.apply_pending_restore(current)
    assert marker.exists()
    assert (current / 'remote-api.json').read_text() == 'new'
    assert (staging / 'previous/remote-api.json').read_text() == 'old'


def test_unsafe_marker_never_removes_external_path(tmp_path):
    current, archive = _fixture(tmp_path)
    _crash(current, archive, 1)
    marker = current / backup.PROGRAM_RESTORE_MARKER
    record = json.loads(marker.read_text())
    record['staging'] = '../outside'
    backup.atomic_write_json(marker, record)
    with pytest.raises(backup.BackupFormatError, match='복구 실패'):
        backup.apply_pending_restore(current)
    assert marker.exists()


@pytest.mark.parametrize('boundary', ['applying', 1, 2, 'committed'])
def test_full_restore_resumes_after_process_exit(tmp_path, boundary):
    current = tmp_path / 'data'
    db = current / 'gfl2.db'
    with Repository(db) as repo:
        repo.set_meta('sample', 'backup')
    (current / 'user.json').write_text('backup')
    archive = tmp_path / 'full.zip'
    backup.create_data_backup(db, archive, settings_payload={'theme': 'forest'})
    with Repository(db) as repo:
        repo.set_meta('sample', 'current')
    (current / 'user.json').write_text('current')
    backup.prepare_data_restore(db, archive)
    _crash(current, archive, boundary, 'full')
    assert backup.pending_restore_info(current) is not None
    received = []
    backup.apply_pending_restore(current, apply_settings=received.append)
    assert received == [{'theme': 'forest'}]
    with Repository(db) as repo:
        assert repo.get_meta('sample') == 'backup'
    assert (current / 'user.json').read_text() == 'backup'
    assert not list(tmp_path.glob(backup.ROLLBACK_PREFIX + '*'))
    assert not list(tmp_path.glob(backup.STAGING_PREFIX + '*'))
    assert backup.pending_restore_info(current) is None
