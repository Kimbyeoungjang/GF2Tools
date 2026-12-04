"""Migration must preserve user rows and reject unknown schemas before writes."""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from gfl2tool.repository import Repository, SchemaMismatchError, V2_SCHEMA_DDL, ACCOUNT_CAPTURE_DDL


def _seed(path, version, *, capture=False):
    with closing(sqlite3.connect(path)) as con, con:
        con.executescript(V2_SCHEMA_DDL)
        con.executemany('INSERT INTO meta VALUES(?,?)', [('schema_id', 'gfl2-tools'), ('schema_version', str(version)), ('custom_setting', 'keep')])
        con.execute("INSERT INTO dolls VALUES(1008,'사용자 이름',60,6,'portrait.png',1,'time')")
        con.execute("INSERT INTO remoldings VALUES('r1',1,'ab','[]','time')")
        con.execute("INSERT INTO game_formations VALUES(1,'게임 제대','[]','time')")
        con.execute("INSERT INTO formation_plans VALUES(7,'내 제대','notes','created','updated')")
        con.execute("INSERT INTO formation_members VALUES(7,1,1008,'사용자 이름','[]','{}')")
        con.execute("INSERT INTO remolding_patterns VALUES(3,'내 패턴',1008,'사용자 이름','1008','note','created','updated')")
        con.execute("INSERT INTO remolding_pattern_slots VALUES(3,1,'c','name','r1','key')")
        con.execute("INSERT INTO remolding_score_settings VALUES(1,'{}','time')")
        con.execute("INSERT INTO remolding_option_overrides VALUES('1008','key',5,'inherit','note','time')")
        con.execute("INSERT INTO remolding_target_profiles VALUES('1008','{}',1,'time')")
        con.execute("INSERT INTO remolding_character_profiles VALUES('1008','name',0,'','', '{}','[]',60,'time')")
        if version == 1:
            con.execute('CREATE TABLE diagnostic_extra(id INTEGER PRIMARY KEY, note TEXT)')
            con.execute("INSERT INTO diagnostic_extra VALUES(1,'old')")
            con.execute('CREATE INDEX diagnostic_index ON diagnostic_extra(note)')
        if capture:
            con.executescript(ACCOUNT_CAPTURE_DDL)
            con.execute("INSERT INTO account_captures VALUES(1,'hash','schema','time','fingerprint','{}')")


def _rows(path):
    with closing(sqlite3.connect(path)) as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {name: con.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall() for name in tables}


@pytest.mark.parametrize('version,capture', [(1, False), (1, True), (2, False)])
def test_migration_preserves_every_core_table_and_complete_backup(tmp_path, version, capture):
    path = tmp_path / 'gfl2.db'
    _seed(path, version, capture=capture)
    old = _rows(path)
    suffix = '.pre-v1.sqlite' if version == 1 else '.pre-v3.sqlite'
    backup = path.with_name(path.name + suffix)
    backup.write_bytes(b'previous backup')
    with Repository(path) as repo:
        assert repo.get_meta('schema_version') == '3'
    assert backup.read_bytes() == b'previous backup'
    assert _rows(backup.with_name(backup.name + '.1')) == old
    expected = {k: v for k, v in old.items() if k != 'diagnostic_extra'}
    expected['meta'] = [(k, '3' if k == 'schema_version' else v) for k, v in expected['meta']]
    expected.setdefault('account_captures', [])
    assert _rows(path) == expected
    with Repository(path):
        pass
    assert not backup.with_name(backup.name + '.2').exists()


@pytest.mark.parametrize('ddl', [
    'ALTER TABLE dolls ADD COLUMN unexpected TEXT',
    'DROP TABLE remolding_patterns',
    'CREATE VIEW unknown_view AS SELECT * FROM dolls',
    'CREATE TRIGGER unexpected AFTER UPDATE ON meta BEGIN SELECT 1; END',
    'CREATE TABLE account_captures(unknown TEXT)',
])
def test_invalid_v1_rejected_before_deleting_extra_or_creating_backup(tmp_path, ddl):
    path = tmp_path / 'gfl2.db'
    _seed(path, 1)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute(ddl)
    before = path.read_bytes()
    with pytest.raises(SchemaMismatchError, match='v1'):
        Repository(path)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob('*.pre-*.sqlite*'))


@pytest.mark.parametrize('version', [1, 2])
def test_backup_failure_blocks_migration(tmp_path, monkeypatch, version):
    path = tmp_path / 'gfl2.db'
    _seed(path, version)
    before = path.read_bytes()

    def fail(*args):
        raise OSError('simulated backup failure')

    monkeypatch.setattr(Repository, '_save_migration_backup', fail)
    with pytest.raises(OSError, match='backup failure'):
        Repository(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize('version', [1, 2])
def test_final_schema_validation_failure_rolls_back_all_changes(tmp_path, monkeypatch, version):
    path = tmp_path / 'gfl2.db'
    _seed(path, version)
    before = _rows(path)

    def fail(self):
        assert self._migration_version() == '3'
        raise SchemaMismatchError('simulated final validation failure')

    monkeypatch.setattr(Repository, '_require_current_schema', fail)
    with pytest.raises(SchemaMismatchError, match='final validation'):
        Repository(path)
    assert _rows(path) == before
    assert _rows(next(tmp_path.glob('*.pre-*.sqlite'))) == before


@pytest.mark.parametrize('version', [1, 2])
def test_real_process_exit_before_commit_keeps_old_schema_and_retry_succeeds(tmp_path, version):
    path = tmp_path / 'gfl2.db'
    _seed(path, version)
    before = _rows(path)
    code = '''import os, sys
from gfl2tool.repository import Repository
class Interrupted(Repository):
    def _require_current_schema(self):
        assert self._migration_version() == '3'
        os._exit(73)
Interrupted(sys.argv[1])
'''
    result = subprocess.run([sys.executable, '-c', code, str(path)], check=False, timeout=20)
    assert result.returncode == 73
    assert _rows(path) == before
    assert _rows(next(tmp_path.glob('*.pre-*.sqlite'))) == before
    with Repository(path) as repo:
        assert repo.get_meta('schema_version') == '3'
    assert len(list(tmp_path.glob('*.pre-*.sqlite*'))) == 2


def test_v2_backup_contains_committed_wal_pages(tmp_path):
    path = tmp_path / 'gfl2.db'
    _seed(path, 2)
    with closing(sqlite3.connect(path)) as writer:
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.execute('UPDATE dolls SET favorite=0, level=59')
        writer.commit()
        assert Path(str(path) + '-wal').stat().st_size > 0
        with Repository(path):
            pass
        backup = path.with_name(path.name + '.pre-v3.sqlite')
        assert _rows(backup)['dolls'][0][2:6] == (59, 6, 'portrait.png', 0)


def test_concurrent_commit_after_backup_aborts_migration(tmp_path, monkeypatch):
    path = tmp_path / 'gfl2.db'
    _seed(path, 1)
    original = Repository._save_migration_backup

    def change_after_backup(self, suffix):
        result = original(self, suffix)
        with closing(sqlite3.connect(path)) as other, other:
            other.execute('UPDATE dolls SET level=59')
        return result

    monkeypatch.setattr(Repository, '_save_migration_backup', change_after_backup)
    with pytest.raises(SchemaMismatchError, match='DB가 변경'):
        Repository(path)
    old = _rows(path)
    assert old['dolls'][0][2] == 59
    assert ('schema_version', '1') in old['meta']
    assert 'diagnostic_extra' in old
