from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import os
import sqlite3

import pytest

from gfl2tool.services import integrated_loadouts as integration
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled, SetUnavailable
from gfl2tool.services.integrated_formation_revision import formation_file_token
from test_formation_composite_optimizer_v2 import example


@pytest.fixture
def scenario(monkeypatch):
    engine, draft, values = example(monkeypatch)
    for uid, row in engine.parts.items():
        row['weapon_uid'] = next((draft[pos]['weapon'] for pos in draft if uid in draft[pos]['parts'].values()), '0')
    engine.parts['1c']['weapon_uid'] = 'external'
    values['1c'][2] = Fraction(999)
    engine.keys.update({u: {'key_type': '2', 'key_id': u} for u in ('a', 'b', 'c')})
    engine.key_slots['99'] = [{'kind': 'common_uids', 'value': 'c'}]
    engine.key_owners.update({'a': {'reference_status':'verified','owner_field_present':'1','owner_doll_id':'1'},
                              'b': {'reference_status':'detached','owner_field_present':'1','owner_doll_id':'0'},
                              'c': {'reference_status':'verified','owner_field_present':'1','owner_doll_id':'99'}})
    monkeypatch.setattr(engine, 'key_contributions', lambda u, **kw: {2: Fraction({'a': 1, 'b': 2, 'c': 999}[u])})
    draft['1']['keys'] = ['a', '', None]
    draft['2']['keys'] = ['', '', None]
    monkeypatch.setattr(engine, 'current', lambda: deepcopy(draft))
    monkeypatch.setattr(engine, 'captured', lambda: deepcopy(draft))
    monkeypatch.setattr(engine, 'label', lambda kind, uid: f'Model · #{uid}' if uid else 'Empty')
    monkeypatch.setattr(integration.FormationLoadouts, 'from_repo', lambda *a: engine)
    calls = []

    class Optimizer:
        def __init__(self, repo):
            pass

        def character_key_for_doll(self, did):
            return f'char{did}'

        def optimize_formation(self, pid, categories, **kw):
            calls.append((pid, categories, kw))
            return {'members': {1: {'doll_id': 1, 'remolding_uids': ['r1']},
                                2: {'doll_id': 2, 'remolding_uids': ['r2']}}}

    monkeypatch.setattr(integration, 'EquipmentOptimizer', Optimizer)
    repo = SimpleNamespace(con=sqlite3.connect(':memory:'), path=Path('unused.db'), rows=lambda table: [{'uid': 'r1'}, {'uid': 'r2'}])
    try:
        yield engine, draft, repo, calls
    finally:
        repo.con.close()


def test_integrated_priority_and_external_protection(scenario):
    engine, draft, repo, calls = scenario
    original = deepcopy(draft)
    events = []
    result = integration.preview_integrated_loadouts(repo, 1, priority_keys=['char2', 'char1'],
        coefficients={2: 1}, character_level_override=60, progress=events.append)
    assert result['weights'] == {'1': 1, '2': 2}
    assert calls[0][2]['remolding_character_priority_order'] == ['char2', 'char1']
    assert calls[0][2]['character_level_override'] == 60
    assert result['parts'].after >= result['parts'].before
    assert result['keys'].after >= result['keys'].before
    assert result['loadouts']['1']['keys'][2] is None
    assert all('1c' not in row['parts'].values() and 'c' not in row['keys'] for row in result['loadouts'].values())
    for pos in draft:
        assert engine.set_summary(draft[pos])[0][0][0] in [e for e,n,r,_ in result['sets'][pos][1] if n >= r]
    assert draft == original
    assert events[0].startswith('1/4') and events[-1].startswith('4/4')
    assert '합산하지 않습니다' in integration.integrated_loadout_report(result)
    free = integration.preview_integrated_loadouts(repo, 1, priority_keys=[], protect_external=False, preserve_sets=False)
    assert any('1c' in row['parts'].values() for row in free['loadouts'].values())
    assert any('c' in row['keys'] for row in free['loadouts'].values())


def test_member_comparison_uses_positions_and_preserves_unknown(scenario):
    _, _, repo, _ = scenario
    result = integration.preview_integrated_loadouts(repo, 1, priority_keys=[], protect_external=False,
                                                       preserve_sets=False)
    result['names'] = {'1': '같은 이름', '2': '같은 이름'}
    result['remolding']['changes'] = [{'position': 2, 'category': 'remolding', 'before': []}]
    result['sets']['1'] = ([(1, 2, 3, '미충족')], [(2, 3, 3, '충족')])
    original = deepcopy(result)
    rows = integration.integrated_member_summary(result)
    assert [row['name'] for row in rows] == ['1번 · 같은 이름', '2번 · 같은 이름']
    assert rows[0]['remolding'] == '미확인 → 1'
    assert rows[1]['remolding'] == '0 → 1'
    assert rows[0]['sets_before'] == '없음' and rows[0]['sets_after'] == '충족'
    assert sum(row['parts'] for row in rows) == result['parts'].changed_slots
    assert sum(row['keys'] for row in rows) == result['keys'].changed_slots
    assert 'r1' not in str(rows) and 'r2' not in str(rows)
    assert result == original


def test_cancel_or_infeasible_does_not_run_remolding(scenario):
    _, draft, repo, calls = scenario
    original = deepcopy(draft)
    with pytest.raises(SetUnavailable):
        integration.preview_integrated_loadouts(repo, 1, priority_keys=[], required_sets={'1': 1, '2': 1})
    events = []
    with pytest.raises(AssignmentCancelled):
        integration.preview_integrated_loadouts(repo, 1, priority_keys=[], progress=events.append,
            should_cancel=lambda: any('세트 조합' in t for t in events))
    assert calls == [] and draft == original


def test_saved_source_and_duplicate_remolding_guard(monkeypatch, scenario):
    engine, draft, repo, _ = scenario
    monkeypatch.setattr(engine, 'read', lambda store: None)
    with pytest.raises(ValueError, match='저장 장비'):
        integration.preview_integrated_loadouts(repo, 1, priority_keys=[], source='saved')
    monkeypatch.setattr(engine, 'read', lambda store: deepcopy(draft))
    old = integration.EquipmentOptimizer.optimize_formation

    def duplicate(self, *args, **kwargs):
        result = old(self, *args, **kwargs)
        result['members'][2]['remolding_uids'] = ['r1']
        return result

    monkeypatch.setattr(integration.EquipmentOptimizer, 'optimize_formation', duplicate)
    with pytest.raises(ValueError, match='UID'):
        integration.preview_integrated_loadouts(repo, 1, priority_keys=[], source='saved')


def test_preference_changes_invalidate(tmp_path):
    db = tmp_path / 'db'
    before = formation_file_token(db)
    (tmp_path / 'formation_member_preferences.json').write_text('{}', encoding='utf-8')
    assert formation_file_token(db) != before


def test_export_privacy(tmp_path, scenario):
    engine, _, repo, _ = scenario
    result = integration.preview_integrated_loadouts(repo, 1, priority_keys=[], protect_external=False)
    result['changes'].append(('=FORMULA()', 'slot', 'Model · #privateuid', 'Model · #nextuid'))
    for ext in ('md', 'csv'):
        target = tmp_path / f'result.{ext}'
        integration.save_integrated_loadout_report(target, result)
        text = target.read_text(encoding='utf-8-sig')
        assert 'privateuid' not in text and 'nextuid' not in text and '#c' not in text
        assert 'UID: r1' not in text
        if ext == 'csv':
            assert "'=FORMULA()" in text
        integration.save_integrated_loadout_report(target, result, hide_uids=False)
        assert 'privateuid' in target.read_text(encoding='utf-8-sig')


@pytest.mark.parametrize('single', [True, False])
def test_real_integrated_formation(tmp_path, single):
    raw = os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.formations import FormationService
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    with Repository(tmp_path / 'db') as repo:
        import_user_csv_bundle(repo, Path(raw))
        svc = FormationService(repo)
        game = svc.list_game_formations()[0]
        pid = svc.import_game_formation(game['id'])
        assert integration.uses_v35_capture(repo)
        if single:
            for member in svc.get(pid)['members'][1:]:
                svc.remove_member(pid, member['position'])
        engine = FormationLoadouts.from_repo(repo, pid)
        original = svc.get(pid)
        token = repo.state_token(), formation_file_token(repo.path)
        result = integration.preview_integrated_loadouts(repo, pid, source='current' if single else 'captured', hypotheses=True,
            coefficients={2: 1, 29: 4}, character_level_override=60)
        comparison = integration.integrated_member_summary(result)
        assert len(comparison) == len(original['members'])
        assert sum(row['parts'] for row in comparison) == result['parts'].changed_slots
        assert sum(row['keys'] for row in comparison) == result['keys'].changed_slots
        assert all('미확인' not in row['remolding'] for row in comparison)
        assert engine.validate(result['loadouts']) == result['loadouts']
        assert result['parts'].after >= result['parts'].before
        assert result['keys'].after >= result['keys'].before
        assert svc.get(pid) == original
        assert (repo.state_token(), formation_file_token(repo.path)) == token
        assert len(result['remolding']['members']) == len(original['members'])
        assert all(row['remolding_uids'] for row in result['remolding']['members'].values())
        assert all({e for e,n,r,_ in a if n>=r} <= {e for e,n,r,_ in b if n>=r}
                   for a,b in result['sets'].values())
        from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
        captured = svc.captured_formation(pid)
        inventory = {t: repo.rows(t) for t in ('dolls', 'remoldings')}
        saved = integration.apply_integrated_loadouts(repo, pid, result, expected_token=token)
        assert FormationLoadouts.from_repo(repo, pid).read(FormationMemberPreferenceStore(tmp_path)) == result['loadouts']
        assert all(m['remolding_uids'] == result['remolding']['members'][m['position']]['remolding_uids'] for m in saved['members'])
        assert svc.captured_formation(pid) == captured
        assert all(repo.rows(t) == rows for t, rows in inventory.items())


def test_incidental_db_writes_blocked(monkeypatch, scenario):
    _, _, repo, _ = scenario
    repo.con.execute('CREATE TABLE example (v INTEGER)')
    old = integration.EquipmentOptimizer.optimize_formation

    def attempt(self, *args, **kwargs):
        repo.con.execute('INSERT INTO example VALUES (1)')
        return old(self, *args, **kwargs)

    monkeypatch.setattr(integration.EquipmentOptimizer, 'optimize_formation', attempt)
    with pytest.raises(sqlite3.OperationalError, match='readonly'):
        integration.preview_integrated_loadouts(repo, 1, priority_keys=[])
    assert repo.con.execute('SELECT count(*) FROM example').fetchone()[0] == 0
    assert repo.con.execute('PRAGMA query_only').fetchone()[0] == 0


def test_member_goals_reach_both_solvers(monkeypatch, scenario):
    engine,draft,repo,_ = scenario
    monkeypatch.setattr(engine,'key_contributions',lambda u,**kw:{2:Fraction({'a':1,'b':2,'c':999}[u]),9:Fraction({'a':10,'b':1,'c':999}[u])})
    result = integration.preview_integrated_loadouts(repo,1,priority_keys=[],coefficients={2:1},member_coefficients={'2':{9:1}})
    assert result['member_coefficients'] == {'2':{9:1}}
    assert 'a' in result['loadouts']['2']['keys'] and 'b' in result['loadouts']['1']['keys']
    assert '개별 목표: 치명타 × 1' in integration.integrated_loadout_report(result)
    assert draft == result['baseline']
    with pytest.raises(ValueError):
        integration.preview_integrated_loadouts(repo,1,objective_mode='panel_crit',member_coefficients={'2':{9:1}})
