"""Portable archive and restore interruption regressions."""
import json
import zipfile

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services import data_backup as backup


def _archive(path, entries, *, program=False):
    name = backup.PROGRAM_MANIFEST_NAME if program else backup.MANIFEST_NAME
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr(name, json.dumps({'schema': 1, 'application': 'GFL2 Tools'}))
        for key, value in entries:
            archive.writestr(key, value)


@pytest.mark.parametrize('name', ['data/a?.txt', 'data/a*.txt', 'data/a|b', 'data/a<b', 'data/a>b', 'data/a"b', 'data/COM¹.txt', 'data/LPT²'])
def test_windows_aliases_rejected(tmp_path, name):
    source = tmp_path / 'backup.zip'
    _archive(source, [(name, 'x')])
    with zipfile.ZipFile(source) as archive, pytest.raises(backup.BackupFormatError):
        backup._validated_archive_members(archive)


def test_implicit_directory_case_collision_rejected(tmp_path):
    source = tmp_path / 'backup.zip'
    _archive(source, [('data/Foo/a', '1'), ('data/foo/b', '2')])
    with zipfile.ZipFile(source) as archive, pytest.raises(backup.BackupFormatError):
        backup._validated_archive_members(archive)


def test_invalid_backup_preserves_published_archive(tmp_path, monkeypatch):
    db = tmp_path / 'data' / 'gfl2.db'
    with Repository(db):
        pass
    dest = tmp_path / 'backup.zip'
    dest.write_bytes(b'previous')
    monkeypatch.setattr(backup, '_MAX_BACKUP_MEMBER_BYTES', 1)
    with pytest.raises(backup.BackupFormatError):
        backup.create_data_backup(db, dest)
    assert dest.read_bytes() == b'previous'
    assert not list(tmp_path.glob('*.tmp'))


def test_corrupt_database_keeps_previous_restore_reservation(tmp_path):
    db = tmp_path / 'data' / 'gfl2.db'
    with Repository(db) as repo:
        repo.set_meta('sample', 'original')
    valid = tmp_path / 'good.zip'
    backup.create_data_backup(db, valid)
    original = backup.prepare_data_restore(db, valid)
    invalid = tmp_path / 'bad.zip'
    _archive(invalid, [('data/gfl2.db', b'not sqlite')])
    with pytest.raises(backup.BackupFormatError):
        backup.prepare_data_restore(db, invalid)
    assert backup.pending_restore_info(db.parent)['staging_root'] == original['staging_root']
    assert len(list(tmp_path.glob(backup.STAGING_PREFIX + '*'))) == 1
    with Repository(db) as repo:
        assert repo.get_meta('sample') == 'original'


def test_cancel_during_large_program_member_keeps_current_data(tmp_path):
    data = tmp_path / 'data'
    current = data / 'reference_data' / 'old.json'
    current.parent.mkdir(parents=True)
    current.write_text('old')
    source = tmp_path / 'program.zip'
    _archive(source, [('data/reference_data/new.bin', b'x' * (3 * 1024 * 1024))], program=True)
    def cancel():
        return any(0 < path.stat().st_size < 3 * 1024 * 1024
                   for path in tmp_path.glob('.gfl2_program_restore_*/data/reference_data/new.bin'))
    with pytest.raises(backup.BackupCancelled):
        backup.restore_program_data_backup(data, source, should_cancel=cancel)
    assert current.read_text() == 'old'
    assert not list(tmp_path.glob('.gfl2_program_restore_*'))


def test_settings_metadata_bounded_before_restore(tmp_path, monkeypatch):
    source = tmp_path / 'backup.zip'
    _archive(source, [(backup.SETTINGS_NAME, b'x' * 256)])
    monkeypatch.setattr(backup, '_MAX_BACKUP_MANIFEST_BYTES', 128)
    with zipfile.ZipFile(source) as archive, pytest.raises(backup.BackupFormatError):
        backup._validated_archive_members(archive)


def test_failed_program_backup_keeps_previous_archive(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    (data / 'reference_data').mkdir(parents=True)
    (data / 'reference_data' / 'catalog.json').write_text('x' * 2048)
    destination = tmp_path / 'program.zip'
    destination.write_bytes(b'previous')
    monkeypatch.setattr(backup, '_MAX_BACKUP_MEMBER_BYTES', 1024)
    with pytest.raises(backup.BackupFormatError):
        backup.create_program_data_backup(data, destination)
    assert destination.read_bytes() == b'previous'
    assert not list(tmp_path.glob('*.tmp'))


def test_atomic_account_output_replace_failure_preserves_previous(tmp_path, monkeypatch):
    from gf2_account_import import atomic_output as output
    destination = tmp_path / 'state.csv'
    destination.write_bytes(b'previous')
    def fail(*args):
        raise OSError('simulated replace failure')
    monkeypatch.setattr(output.os, 'replace', fail)
    with pytest.raises(OSError, match='simulated'):
        with output.atomic_output(destination) as temporary:
            temporary.write_bytes(b'new')
    assert destination.read_bytes() == b'previous'
    assert list(tmp_path.iterdir()) == [destination]


@pytest.mark.parametrize('expected_size,expected_digest', [(3, '0'*64), (99, '0'*64)])
def test_account_zip_verification_failure_keeps_previous(tmp_path, expected_size, expected_digest):
    from gf2_account_import.atomic_output import write_verified_zip
    root = tmp_path / 'source'
    root.mkdir()
    (root / 'state.csv').write_bytes(b'new')
    destination = tmp_path / 'account.zip'
    destination.write_bytes(b'previous')
    with pytest.raises(ValueError, match='ZIP member'):
        write_verified_zip(destination, root, {'state.csv': (expected_size, expected_digest)})
    assert destination.read_bytes() == b'previous'
    assert not list(tmp_path.glob('*.tmp'))


def test_account_zip_verified_publication(tmp_path):
    import hashlib
    from gf2_account_import.atomic_output import write_verified_zip
    root = tmp_path / 'source'
    root.mkdir()
    payload = b'complete state'
    (root / 'state.csv').write_bytes(payload)
    destination = tmp_path / 'account.zip'
    write_verified_zip(destination, root, {'state.csv': (len(payload), hashlib.sha256(payload).hexdigest())})
    with zipfile.ZipFile(destination) as archive:
        assert archive.namelist() == ['state.csv']
        assert archive.read('state.csv') == payload
        assert archive.testzip() is None
