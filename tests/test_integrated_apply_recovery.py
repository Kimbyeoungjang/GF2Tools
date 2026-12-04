"""RC38: process interruption of the SQLite / JSON local commit protocol."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services import integrated_apply_recovery as recovery
from gfl2tool.services.data_backup import create_data_backup
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore


CHILD = r'''
import os, sys
from gfl2tool.repository import Repository
from gfl2tool.services import integrated_apply_recovery as recovery
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
repo = Repository(sys.argv[1]); phase = sys.argv[2]
store = FormationMemberPreferenceStore(repo.path.parent)
old = store.path.read_bytes() if store.path.exists() else None
payload = store.load(); payload['plans'] = {'2': {'1': {'doll_id': 9, 'skill_cycle': ['새 설정']}}}
repo.con.execute('BEGIN IMMEDIATE')
repo.set_meta('test_formation_state', 'new')
recovery.prepare(repo, old, store.encode(payload))
if phase != 'prepared':
    store.save(payload)
if phase == 'committed':
    repo.con.commit()
os._exit(83)
'''


def interrupt(db, phase):
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    proc = subprocess.run([sys.executable, '-c', CHILD, str(db), phase], env=env,
                          capture_output=True, timeout=20)
    assert proc.returncode == 83, proc.stderr.decode(errors='replace')


@pytest.mark.parametrize('phase', ['prepared', 'json_written', 'committed'])
@pytest.mark.parametrize('existing', [False, True])
def test_interrupted_integrated_apply(tmp_path, phase, existing):
    db = tmp_path / 'data' / 'account.db'
    with Repository(db) as repo:
        repo.set_meta('test_formation_state', 'old')
    store = FormationMemberPreferenceStore(db.parent)
    if existing:
        store.set_skill_actions(1, 1, 9, ['이전 설정'])
    old = store.path.read_bytes() if existing else None
    interrupt(db, phase)
    journal = recovery.journal_path(db)
    assert journal.is_file()
    with Repository(db) as repo:
        assert repo.get_meta('test_formation_state') == ('new' if phase == 'committed' else 'old')
        assert not journal.exists()
    if phase == 'committed':
        assert store.skill_actions(2, 1, 9) == ['새 설정']
    else:
        assert (store.path.read_bytes() if store.path.exists() else None) == old
    with Repository(db) as repo:
        assert not recovery.recover(repo)


def test_conflicting_preference_edit_preserved(tmp_path):
    db = tmp_path / 'account.db'
    with Repository(db):
        pass
    interrupt(db, 'json_written')
    store = FormationMemberPreferenceStore(tmp_path)
    store.set_skill_actions(3, 1, 9, ['독립 변경'])
    edited = store.path.read_bytes()
    with pytest.raises(RuntimeError, match='복구 실패'):
        Repository(db)
    assert store.path.read_bytes() == edited
    assert recovery.journal_path(db).exists()


def test_corrupt_journal_and_backup_blocked(tmp_path):
    db = tmp_path / 'data' / 'account.db'
    with Repository(db):
        pass
    interrupt(db, 'committed')
    journal = recovery.journal_path(db)
    record = json.loads(journal.read_bytes())
    record['new']['sha256'] = '0' * 64
    journal.write_text(json.dumps(record), encoding='utf-8')
    with pytest.raises(RuntimeError, match='복구 완료 후 백업'):
        create_data_backup(db, tmp_path / 'backup.zip')
    assert not (tmp_path / 'backup.zip').exists()
    with pytest.raises(RuntimeError, match='복구 실패'):
        Repository(db)
    assert journal.exists()


def test_missing_database_does_not_create_empty_database(tmp_path):
    db = tmp_path / 'account.db'
    with Repository(db):
        pass
    interrupt(db, 'prepared')
    db.unlink()
    with pytest.raises(RuntimeError, match='DB가 없습니다'):
        Repository(db)
    assert not db.exists()
    assert recovery.journal_path(db).exists()


@pytest.mark.parametrize('size', [0, 1, 2, 3, 4, 8, 9, 10, 17])
def test_streamed_journal_schema_one_round_trip(tmp_path, monkeypatch, size):
    import base64
    import hashlib
    monkeypatch.setattr(recovery, '_BASE64_CHUNK', 9)
    new = bytes(range(size))
    previous = b'\x00\xff\xe3' * 5
    path = tmp_path / 'journal.json'
    metadata = {'schema': 1, 'database': '한글 "DB".db', 'previous_marker': None, 'marker': 'test'}
    recovery._write_journal(path, metadata, previous, new)
    def legacy_pack(raw):
        return {'bytes': base64.b64encode(raw).decode('ascii'), 'sha256': hashlib.sha256(raw).hexdigest()}
    record = json.loads(path.read_bytes())
    assert record == {**metadata, 'previous': legacy_pack(previous), 'new': legacy_pack(new)}
    assert recovery._unpack(record['previous']) == previous
    assert recovery._unpack(record['new']) == new


def test_streamed_journal_atomic_failure_and_absence(tmp_path, monkeypatch):
    path = tmp_path / 'journal.json'
    metadata = {'schema': 1}
    recovery._write_journal(path, metadata, None, b'')
    before = path.read_bytes()
    assert json.loads(before)['previous'] is None
    def fail(*args):
        raise OSError('injected failure')
    monkeypatch.setattr(recovery.base64, 'b64encode', fail)
    with pytest.raises(OSError, match='injected failure'):
        recovery._write_journal(path, metadata, None, b'new')
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_streamed_snapshot_comparison_boundaries(tmp_path, monkeypatch):
    monkeypatch.setattr(recovery, '_COMPARE_CHUNK', 4)
    path = tmp_path / 'sidecar'
    assert recovery._matching_snapshots(path, None, b'') == (True, False)
    path.write_bytes(b'')
    assert recovery._matching_snapshots(path, None, b'') == (False, True)
    path.write_bytes(b'abcdefghx')
    assert recovery._matching_snapshots(path, b'abcdefgh', b'abcdefghx') == (False, True)
    assert recovery._matching_snapshots(path, b'abcdefghxy', b'abcxefghx') == (False, False)
    assert recovery._matching_snapshots(path, b'abcdefghx', b'abcdefghx') == (True, True)
    assert recovery._matching_snapshots(path, None, b'abcdefghx') == (False, True)
