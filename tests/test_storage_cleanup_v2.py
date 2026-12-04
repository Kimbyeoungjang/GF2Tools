"""Interrupted writes and program-data restore regression tests."""
from __future__ import annotations

import errno
import json
from pathlib import Path
import zipfile

import pytest

from gfl2tool import atomic_io
from gfl2tool.repository import Repository
from gfl2tool.services import data_backup, data_exchange


@pytest.mark.parametrize('binary', [False, True])
def test_interrupted_atomic_write(tmp_path, monkeypatch, binary):
    target = tmp_path / 'state.json'
    target.write_bytes(b'old')
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(atomic_io.os, 'replace', interrupted)
    with pytest.raises(KeyboardInterrupt):
        if binary:
            atomic_io.atomic_write_bytes(target, b'new')
        else:
            atomic_io.atomic_write_json(target, {'new': 1})
    assert target.read_bytes() == b'old'
    assert list(tmp_path.iterdir()) == [target]


def test_interrupted_nested_transaction(tmp_path):
    with Repository(tmp_path / 'db.sqlite') as repo:
        with repo.transaction():
            repo.con.execute("INSERT INTO meta VALUES('outer','1')")
            with pytest.raises(KeyboardInterrupt):
                with repo.transaction():
                    repo.con.execute("INSERT INTO meta VALUES('inner','1')")
                    raise KeyboardInterrupt
            assert repo.get_meta('inner') is None
        assert repo.get_meta('outer') == '1'
        with pytest.raises(KeyboardInterrupt):
            with repo.transaction():
                repo.con.execute("INSERT INTO meta VALUES('interrupted','1')")
                raise KeyboardInterrupt
        assert repo.get_meta('interrupted') is None
        assert not repo.con.in_transaction


def test_rollback_sidecars_across_drives(tmp_path, monkeypatch):
    old = tmp_path / 'one.json'
    new = tmp_path / 'two.json'
    old.write_bytes(b'old')
    original = atomic_io.os.replace
    def same_drive_only(source, target):
        if Path(source).parent != Path(target).parent:
            raise OSError(errno.EXDEV, 'cross-device link')
        return original(source, target)
    monkeypatch.setattr(atomic_io.os, 'replace', same_drive_only)
    with pytest.raises(KeyboardInterrupt):
        with data_exchange._rollback_sidecars([old, new]):
            old.write_bytes(b'changed')
            new.write_bytes(b'created')
            raise KeyboardInterrupt
    assert old.read_bytes() == b'old'
    assert not new.exists()


def test_backup_target_connection_failure_closes_source(tmp_path, monkeypatch):
    source = tmp_path / 'source.sqlite'
    source.touch()
    class Connection:
        closed = False
        def close(self):
            self.closed = True
    conn = Connection()
    def connect(path, **kwargs):
        if path == source.resolve().as_uri() + "?mode=rw":
            assert kwargs.get("uri") is True
            return conn
        raise OSError('cannot open target')
    monkeypatch.setattr(data_backup.sqlite3, 'connect', connect)
    with pytest.raises(OSError, match='cannot open target'):
        data_backup._backup_sqlite(source, tmp_path / 'target.sqlite', None)
    assert conn.closed


def _program_fixture(tmp_path):
    src = tmp_path / 'source' / 'data'
    dst = tmp_path / 'dest' / 'data'
    for root, value in [(src, 'new'), (dst, 'old')]:
        (root / 'reference_data').mkdir(parents=True)
        (root / 'reference_data/a.json').write_text(value)
        (root / 'remote-api.json').write_text(value)
        (root / 'user.json').write_text('keep')
    archive = tmp_path / 'program.zip'
    data_backup.create_program_data_backup(src, archive)
    return dst, archive


def test_program_backup_round_trip(tmp_path):
    dst, archive = _program_fixture(tmp_path)
    data_backup.restore_program_data_backup(dst, archive)
    assert (dst / 'reference_data/a.json').read_text() == 'new'
    assert (dst / 'remote-api.json').read_text() == 'new'
    assert (dst / 'user.json').read_text() == 'keep'


def test_program_restore_cancel_after_first_replacement(tmp_path):
    dst, archive = _program_fixture(tmp_path)
    def cancelled():
        return (dst / 'reference_data/a.json').read_text() == 'new'
    with pytest.raises(data_backup.BackupCancelled):
        data_backup.restore_program_data_backup(dst, archive, should_cancel=cancelled)
    assert (dst / 'reference_data/a.json').read_text() == 'old'
    assert (dst / 'remote-api.json').read_text() == 'old'
    assert not list(dst.parent.glob('.gfl2_program_restore_*'))


def test_program_restore_failed_second_replacement(tmp_path, monkeypatch):
    dst, archive = _program_fixture(tmp_path)
    original = Path.rename
    def fail_install(self, target):
        if Path(target) == dst / 'remote-api.json' and self.parent.name == 'data':
            raise OSError('simulated install failure')
        return original(self, target)
    monkeypatch.setattr(Path, 'rename', fail_install)
    with pytest.raises(data_backup.BackupFormatError, match='simulated'):
        data_backup.restore_program_data_backup(dst, archive)
    assert (dst / 'reference_data/a.json').read_text() == 'old'
    assert (dst / 'remote-api.json').read_text() == 'old'
    assert not list(dst.parent.glob('.gfl2_program_restore_*'))


@pytest.mark.parametrize('entry', ['data/reference_data/../x', 'data/reference_data/CON',
                                  'data/reference_data/C:/x', 'data/user.json',
                                  'data/reference_data/FILE.'])
def test_program_restore_rejects_bad_entry(tmp_path, entry):
    dst, archive = _program_fixture(tmp_path)
    with zipfile.ZipFile(archive, 'a') as z:
        z.writestr(entry, 'bad')
    with pytest.raises(data_backup.BackupFormatError):
        data_backup.restore_program_data_backup(dst, archive)
    assert (dst / 'reference_data/a.json').read_text() == 'old'


def test_program_backup_skips_external_symlink(tmp_path):
    root = tmp_path / 'data'
    (root / 'reference_data').mkdir(parents=True)
    external = tmp_path / 'private.json'
    external.write_text('external')
    try:
        (root / 'reference_data/private.json').symlink_to(external)
    except OSError:
        pytest.skip('symlink creation not permitted')
    archive = tmp_path / 'backup.zip'
    data_backup.create_program_data_backup(root, archive)
    with zipfile.ZipFile(archive) as z:
        assert z.namelist() == [data_backup.PROGRAM_MANIFEST_NAME]


def test_restore_progress_failure_keeps_published_staging(tmp_path):
    path = tmp_path / 'data' / 'gfl2.db'
    with Repository(path):
        pass
    archive = tmp_path / 'full.zip'
    data_backup.create_data_backup(path, archive)
    def progress(text):
        if text.startswith('복원 준비가 완료'):
            raise RuntimeError('progress failure')
    with pytest.raises(RuntimeError, match='progress failure'):
        data_backup.prepare_data_restore(path, archive, progress=progress)
    pending = data_backup.pending_restore_info(path.parent)
    assert (Path(pending['staging_root']) / 'data' / path.name).is_file()
    assert data_backup.cancel_pending_restore(path.parent)


def test_invalid_pending_marker_controlled_error(tmp_path):
    marker = tmp_path / data_backup.PENDING_RESTORE_NAME
    marker.write_text(json.dumps({'schema': {'bad': 1}}))
    with pytest.raises(data_backup.BackupFormatError):
        data_backup.apply_pending_restore(tmp_path / 'data')


def test_program_restore_rollback_failure_retains_recovery_data(tmp_path, monkeypatch):
    dst, archive = _program_fixture(tmp_path)
    original = Path.rename
    def fail_install_and_rollback(self, target):
        if Path(target) == dst / 'remote-api.json':
            raise OSError('simulated failure')
        return original(self, target)
    monkeypatch.setattr(Path, 'rename', fail_install_and_rollback)
    with pytest.raises(RuntimeError, match='복구 폴더'):
        data_backup.restore_program_data_backup(dst, archive)
    staged, = dst.parent.glob('.gfl2_program_restore_*')
    assert (staged / 'previous/remote-api.json').read_text() == 'old'


def test_sidecar_rollback_failure_retains_snapshot(tmp_path, monkeypatch):
    target = tmp_path / 'state.json'
    target.write_bytes(b'old')
    recovery = tmp_path / 'recovery'
    recovery.mkdir()
    monkeypatch.setattr(data_exchange.tempfile, 'mkdtemp', lambda **kwargs: str(recovery))
    def fail_restore(*args, **kwargs):
        raise OSError('cannot restore')
    monkeypatch.setattr(data_exchange, 'atomic_write_bytes', fail_restore)
    with pytest.raises(RuntimeError, match='복구 폴더'):
        with data_exchange._rollback_sidecars([target]):
            target.write_bytes(b'changed')
            raise OSError('original failure')
    assert (recovery / '0.json').read_bytes() == b'old'
