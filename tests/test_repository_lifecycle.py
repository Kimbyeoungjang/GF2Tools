import sqlite3

import pytest

from gfl2tool.models import Doll, Remolding
from gfl2tool.repository import Repository
from gfl2tool.services.formations import FormationService


def test_existing_schema_not_reinitialized(tmp_path, monkeypatch):
    path = tmp_path / 'account.db'
    with Repository(path) as repo:
        repo.replace_dolls([Doll(1, 'A', 1, 0)])
    def unexpected(_self):
        pytest.fail('validated schema must not be initialized again')
    monkeypatch.setattr(Repository, 'init_schema', unexpected)
    with Repository(path) as repo:
        assert repo.rows('dolls')[0]['name'] == 'A'


def test_existing_database_open_while_writer_active(tmp_path):
    path = tmp_path / 'account.db'
    with Repository(path) as repo:
        with repo.transaction(immediate=True):
            repo.con.execute("INSERT INTO meta(key,value) VALUES('pending','1')")
            with Repository(path) as other:
                assert other.get_meta('pending') is None
        assert repo.get_meta('pending') == '1'


@pytest.mark.parametrize('operation', ['replace_dolls', 'merge_dolls'])
def test_roster_preferences_read_under_write_lock(tmp_path, operation):
    path = tmp_path / 'account.db'
    with Repository(path) as repo:
        repo.replace_dolls([Doll(1, 'A', 1, 0, 'old.png')])
        repo.set_doll_favorite(1, True)
        other = sqlite3.connect(path, timeout=0)
        attempts = []
        def trace(sql):
            if sql.startswith('SELECT doll_id,illustration_path'):
                try:
                    other.execute("UPDATE dolls SET illustration_path='changed.png' WHERE doll_id=1")
                    other.commit()
                    attempts.append(False)
                except sqlite3.OperationalError as exc:
                    attempts.append('locked' in str(exc))
                    other.rollback()
        repo.con.set_trace_callback(trace)
        try:
            getattr(repo, operation)([Doll(1, 'A', 2, 0)])
        finally:
            repo.con.set_trace_callback(None)
            other.close()
        assert attempts == [True]
        assert repo.rows('dolls')[0]['illustration_path'] == 'old.png'
        assert repo.is_doll_favorite(1)


def test_nested_full_rollback_preserves_original_exception(tmp_path):
    with Repository(tmp_path / 'account.db') as repo:
        repo.con.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON dolls BEGIN SELECT RAISE(ROLLBACK,'forced full rollback'); END")
        with pytest.raises(sqlite3.IntegrityError, match='forced full rollback'):
            with repo.transaction():
                repo.merge_dolls([Doll(1, 'A', 1, 0)])
        assert not repo.con.in_transaction
        assert repo.rows('dolls') == []


def test_streaming_upsert_rolls_back_partial_rows(tmp_path):
    with Repository(tmp_path / 'account.db') as repo:
        repo.merge_remoldings([Remolding('old', 1, 'abc')])
        with pytest.raises(AttributeError):
            repo.merge_remoldings([Remolding('new', 1, 'abc'), None])
        assert [r['uid'] for r in repo.rows('remoldings')] == ['old']
        assert not repo.con.in_transaction


def test_chunked_remolding_lookup_consistent_snapshot(tmp_path):
    path = tmp_path / 'account.db'
    with Repository(path) as repo:
        repo.merge_remoldings([Remolding(str(i), 1, 'abc') for i in range(901)])
        other = sqlite3.connect(path, timeout=0)
        calls = []
        def trace(sql):
            if 'SELECT uid,remolding_id,slots_json' in sql:
                calls.append(sql)
                if len(calls) == 2:
                    other.execute("UPDATE remoldings SET remolding_id=2 WHERE uid='900'")
                    other.commit()
        repo.con.set_trace_callback(trace)
        try:
            rows = repo.remoldings_by_uids([str(i) for i in range(901)] + ['0'])
        finally:
            repo.con.set_trace_callback(None)
            other.close()
        assert len(calls) == 2
        assert [r['uid'] for r in rows] == [str(i) for i in range(901)] + ['0']
        assert rows[900]['remolding_id'] == 1
        assert repo.remoldings_by_uids(['900'])[0]['remolding_id'] == 2
        assert rows[0] is not rows[-1]


def test_formation_reads_one_snapshot(tmp_path):
    path = tmp_path / 'account.db'
    with Repository(path) as repo:
        repo.replace_dolls([Doll(1001, 'A', 60, 1)])
        service = FormationService(repo)
        plan = service.create('Team')
        service.set_member(plan, 1, 1001)
        other = sqlite3.connect(path, timeout=0)
        other.execute('PRAGMA foreign_keys=ON')
        calls = []
        def trace(sql):
            if sql.startswith('SELECT * FROM formation_members'):
                other.execute('DELETE FROM formation_plans WHERE id=?', (plan,))
                other.commit()
                calls.append(True)
        repo.con.set_trace_callback(trace)
        try:
            result = service.get(plan)
        finally:
            repo.con.set_trace_callback(None)
            other.close()
        assert calls == [True]
        assert result['members'][0]['doll_id'] == 1001
        with pytest.raises(ValueError):
            service.get(plan)
