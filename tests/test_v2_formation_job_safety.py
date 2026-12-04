from types import SimpleNamespace
from unittest.mock import patch

import pytest

from gfl2tool.qtui.jobs import formation


def test_remolding_job_snapshots_db_and_reference_revisions(tmp_path, monkeypatch):
    path = tmp_path / 'account.db'
    token = iter([(1, 2), (1, 3)])
    repo = SimpleNamespace(state_token=lambda: next(token))
    class Context:
        def __enter__(self):
            return repo
        def __exit__(self, *_):
            pass
    monkeypatch.setattr(formation, 'Repository', lambda _: Context())
    sidecar = tmp_path / 'remolding_allocation_priorities.json'
    sidecar.write_text('{}')
    before = formation.formation_file_token(path)
    def calculate(*args, **kwargs):
        assert kwargs['character_level_override'] == 45
        assert kwargs['remolding_character_priority_order'] == ['a']
        sidecar.write_text('{"changed": true}')
        return {'members': {}}
    monkeypatch.setattr(formation, 'EquipmentOptimizer', lambda _: SimpleNamespace(optimize_formation=calculate))
    result = formation.optimize_formation(str(path), 1, {'remolding'}, (4, 5),
                                         character_level_override=45, character_priority_order=['a'])
    assert result[:3] == ((4, 5), (1, 2), (1, 3))
    assert result[3] == before
    assert result[4] != before
    assert result[5] == {'members': {}}


def test_legacy_start_failure_restores_controls(tmp_path, monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs import integrated_formation as m
    app = qt.QApplication.instance() or qt.QApplication([])
    dialog = m.IntegratedFormationDialog(SimpleNamespace(path=tmp_path/'account.db', state_token=lambda: (1, 0)), 1, [])
    errors = []
    def reject(*args, **kwargs):
        raise RuntimeError('pool rejected')
    monkeypatch.setattr(m, 'run_cancellable_progress_worker', reject)
    monkeypatch.setattr(m, 'show_error', lambda *args: errors.append(args))
    dialog.calculate()
    assert dialog._job_handle is None
    assert dialog.run_button.isEnabled() and dialog.part_objective.isEnabled()
    assert not dialog.cancel_button.isEnabled() and not dialog.export_button.isEnabled()
    assert errors
    dialog.close()
    app.processEvents()


def test_legacy_dispatch_passes_calculation_level():
    from gfl2tool.services import integrated_formation as m
    # The synthetic RC31 service scenario avoids using a real account.
    from test_integrated_formation_joint_resources import _scenario
    p, i, plan, repo, optimizer = _scenario()
    original = optimizer.optimize_formation
    calls = []
    def recorded(self, *args, **kwargs):
        calls.append(kwargs)
        return original(self, *args, **kwargs)
    optimizer.optimize_formation = recorded
    with patch.object(m, 'FormationService') as forms, patch.object(m, 'EquipmentOptimizer', optimizer), \
         patch.object(m, 'expand_linked_owned_doll_rows', side_effect=lambda rows: rows):
        forms.return_value.get.return_value = plan
        m.preview_formation(repo, p, i, 5, priority_keys=['char1','char2'], character_level_override=47)
    assert calls[0]['character_level_override'] == 47


def test_cancelled_remolding_result_never_renders(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs.formation_optimize import FormationOptimizeDialog
    seen = []
    fake = SimpleNamespace(_cancel_requested=True, summary=SimpleNamespace(setText=seen.append))
    FormationOptimizeDialog._optimization_ready(fake, None)
    assert seen == ['계산 취소']


def test_v35_reentrant_calculation_ignored(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs.integrated_loadouts import IntegratedLoadoutDialog
    calls = []
    fake = SimpleNamespace(_calculating=True, _calculate_once=lambda: calls.append(1))
    IntegratedLoadoutDialog.calculate(fake)
    assert calls == []
