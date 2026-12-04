"""RC15: explicit application, cross-store rollback and stale preview protection."""
from copy import deepcopy
import json

import pytest

from gfl2tool.models import Doll, Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services import integrated_loadouts as integration
from gfl2tool.services.formations import FormationService
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
from gfl2tool.services.integrated_formation_revision import formation_file_token
from test_formation_composite_optimizer_v2 import example


def token(repo):
    return repo.state_token(), formation_file_token(repo.path)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    engine, draft, _ = example(monkeypatch)
    with Repository(tmp_path / 'db') as repo:
        repo.replace_dolls([Doll(1, 'A', 60, 1), Doll(2, 'B', 60, 1)])
        repo.replace_remoldings([Remolding(uid, 985401, '', [RemoldingSlot('x', 'A')]) for uid in ('r1', 'r2')])
        svc = FormationService(repo)
        pid = svc.create('team')
        svc.set_member(pid, 1, 1, remolding_uids=['r1'])
        svc.set_member(pid, 2, 2, remolding_uids=['r2'])
        other = svc.create('other')
        svc.set_member(other, 1, 1, remolding_uids=['r1'])
        engine.plan = svc.get(pid)
        monkeypatch.setattr(integration.FormationLoadouts, 'from_repo', lambda *_: engine)
        store = FormationMemberPreferenceStore(tmp_path)
        store.set_skill_actions(pid, 1, 1, ['A'])
        store.save_captured_formation(pid, engine.plan['created_at'], {'slots': []})
        result = {'plan_id': pid, 'binding': engine._binding(), 'baseline': draft,
                  'loadouts': deepcopy(draft), 'protect_external': False,
                  'remolding': {'members': {1: {'doll_id': 1, 'remolding_uids': ['r2']},
                                            2: {'doll_id': 2, 'remolding_uids': ['r1']}}}}
        result['loadouts']['1']['parts']['1'] = '1c'
        yield repo, svc, pid, other, store, engine, result


def test_apply_both_and_preserve_other_plans(prepared):
    repo, svc, pid, other, store, engine, result = prepared
    old = store.load()
    other_before = svc.get(other)
    owned = repo.rows('remoldings')
    start = token(repo)
    saved = integration.apply_integrated_loadouts(repo, pid, result, expected_token=start)
    assert saved == svc.get(pid)
    assert [r['remolding_uids'] for r in saved['members']] == [['r2'], ['r1']]
    assert engine.read(store) == result['loadouts']
    assert store.load()['plans'] == old['plans']
    assert store.load()['captured_formations'] == old['captured_formations']
    assert svc.get(other) == other_before and repo.rows('remoldings') == owned
    with pytest.raises(ValueError, match='변경'):
        integration.apply_integrated_loadouts(repo, pid, result, expected_token=start)


@pytest.mark.parametrize('after_replace', [False, True])
@pytest.mark.parametrize('existing', [False, True])
def test_sidecar_failure_rollback(prepared, monkeypatch, after_replace, existing):
    repo, svc, pid, _, store, _, result = prepared
    if not existing:
        store.path.unlink()
    old = store.path.read_bytes() if existing else None
    plan = svc.get(pid)
    original = FormationMemberPreferenceStore.save

    def fail(self, payload):
        if after_replace:
            original(self, payload)
        raise OSError('injected failure')

    monkeypatch.setattr(FormationMemberPreferenceStore, 'save', fail)
    with pytest.raises(OSError, match='injected'):
        integration.apply_integrated_loadouts(repo, pid, result, expected_token=token(repo))
    assert not repo.con.in_transaction and svc.get(pid) == plan
    assert (store.path.read_bytes() if store.path.exists() else None) == old


def test_commit_failure_rollback(prepared):
    repo, svc, pid, _, store, _, result = prepared
    before = svc.get(pid)
    raw = store.path.read_bytes()
    # SQLite deferred FK violation appears only on outer commit, after JSON save.
    repo.con.execute('PRAGMA foreign_keys=ON')
    repo.con.execute('CREATE TABLE test_parent(id INTEGER PRIMARY KEY)')
    repo.con.execute('CREATE TABLE test_child(pid INTEGER REFERENCES test_parent(id) DEFERRABLE INITIALLY DEFERRED)')
    repo.con.execute('CREATE TRIGGER test_fail AFTER UPDATE ON formation_members BEGIN INSERT INTO test_child VALUES(999); END')
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        integration.apply_integrated_loadouts(repo, pid, result, expected_token=token(repo))
    assert svc.get(pid) == before and store.path.read_bytes() == raw
    assert repo.con.execute('SELECT count(*) FROM test_child').fetchone()[0] == 0


@pytest.mark.parametrize('kind', ['stale_db', 'stale_file', 'wrong_plan', 'wrong_member', 'duplicate', 'not_owned', 'wrong_weapon', 'nested', 'corrupt'])
def test_reject_invalid_without_writes(prepared, kind):
    repo, svc, pid, other, store, _, result = prepared
    start = token(repo)
    if kind == 'stale_db':
        svc.rename(pid, 'new')
    elif kind == 'stale_file':
        store.set_skill_actions(pid, 1, 1, ['B'])
    elif kind == 'wrong_plan':
        result['plan_id'] = other
    elif kind == 'wrong_member':
        result['remolding']['members'][1]['doll_id'] = 2
    elif kind == 'duplicate':
        result['remolding']['members'][1]['remolding_uids'] = ['r1']
    elif kind == 'not_owned':
        result['remolding']['members'][1]['remolding_uids'] = ['missing']
    elif kind == 'wrong_weapon':
        result['loadouts']['1']['weapon'] = 'w2'
    elif kind == 'nested':
        repo.con.execute('BEGIN')
    elif kind == 'corrupt':
        store.path.write_text(json.dumps({'bad': True}), encoding='utf-8')
        start = token(repo)
    before = svc.get(pid)
    raw = store.path.read_bytes()
    with pytest.raises(ValueError):
        integration.apply_integrated_loadouts(repo, pid, result, expected_token=start)
    assert svc.get(pid) == before and store.path.read_bytes() == raw
    if kind == 'nested':
        assert repo.con.in_transaction
        repo.con.rollback()
    else:
        assert not repo.con.in_transaction
