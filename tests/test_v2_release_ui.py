"""RC22 UI wiring contracts and optional native Qt smoke checks."""
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'


def test_direct_integrated_route_reuses_dispatch_and_priority():
    page = (ROOT / 'pages/formation.py').read_text(encoding='utf-8')
    dialog = (ROOT / 'dialogs/formation_optimize.py').read_text(encoding='utf-8')
    assert 'self.integrated.clicked.connect(self._integrated_recommendation)' in page
    assert 'self.integrated.setEnabled(count > 0)' in page
    assert 'self.integrated.setEnabled(False)' in page
    assert 'self.allocation_priorities.formation_order(' in page
    assert 'formation_priority_entries(self.repo, plan)' in page
    assert 'return formation_priority_entries(self.repo, self._plan())' in dialog
    assert 'if open_integrated_recommendation(' in dialog
    assert 'character_level_override=global_level_override' in dialog


def test_backup_confirmation_contract():
    source = (ROOT / 'pages/data_sync.py').read_text(encoding='utf-8')
    backup = (ROOT / 'pages/backup.py').read_text(encoding='utf-8')
    main = (ROOT / 'mainwindow.py').read_text(encoding='utf-8')
    assert 'self.navigateRequested.emit("backup")' in source
    assert 'def _restore_gf2tools_backup' not in source
    assert 'self._prepare_full_restore(path=path)' in backup
    assert 'self._restore_program_data(path=path)' in backup
    assert 'self.csvRestoreRequested.emit(path)' in backup
    assert 'import_user_bundle_path(path)' in main
    assert backup.count('visible_subtitle=True') == 5
    assert backup.count('QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,') == 6
    assert 'QMessageBox.StandardButton.No,' in source.split('def import_user_bundle_path', 1)[1].split('def _compare_user_bundles', 1)[0]


def test_shared_weight_grid_and_scroll_contract():
    widgets = (ROOT / 'widgets.py').read_text(encoding='utf-8')
    assert 'row, column = divmod(index, 2)' in widgets
    assert 'label.setBuddy(spin)' in widgets
    editor = (ROOT / 'dialogs/formation_loadouts.py').read_text(encoding='utf-8')
    integrated = (ROOT / 'dialogs/integrated_loadouts.py').read_text(encoding='utf-8')
    assert 'ability_weight_grid(FIELD_LABELS, self.attachment_target.currentData())' in editor
    assert 'ability_weight_grid(FIELD_LABELS, 2)' in integrated
    assert 'config_scroll.setWidget(config)' in integrated
    assert 'root.addWidget(config_scroll, 2)' in integrated


def test_update_preflight_precedes_helper_launch():
    main = (ROOT / 'mainwindow.py').read_text(encoding='utf-8')
    staged = main.split('def staged(staged_update)', 1)[1].split('def stage_failed', 1)[0]
    assert staged.index('blocker = self._close_blocker()') < staged.index('self._pending_app_update =')
    assert 'launch_staged_update' not in staged
    closing = main.split('def closeEvent(self, event)', 1)[1]
    assert closing.index('self.repo.close()') < closing.index('self.application_updater.launch_staged_update')
    assert 'finish_startup()\n                        return' in staged


def test_native_weight_controls(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.widgets import ability_weight_grid
    app = qt.QApplication.instance() or qt.QApplication([])
    container = qt.QWidget()
    grid, spins = ability_weight_grid(dict(enumerate(['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'])), 2)
    container.setLayout(grid)
    assert grid.rowCount() == 4
    assert grid.columnCount() == 4
    assert [spin.value() for spin in spins.values()] == [0, 0, 1, 0, 0, 0, 0, 0]
    assert all(spin.maximum() == 100 for spin in spins.values())
    assert grid.itemAtPosition(0, 0).widget().buddy() is spins[0]
    container.close()
    app.processEvents()


@pytest.mark.parametrize('kind', ['full', 'program', 'selected'])
def test_native_backup_decline_never_writes(monkeypatch, kind):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.pages import backup as module
    calls = []
    def forbidden(*args, **kwargs):
        pytest.fail('복원 취소 후 쓰기 호출')
    fake = SimpleNamespace(_job_active=False, _set_job_active=forbidden)
    fake._prepare_full_restore = lambda **kw: module.BackupPage._prepare_full_restore(fake, **kw)
    fake._restore_program_data = lambda **kw: module.BackupPage._restore_program_data(fake, **kw)
    monkeypatch.setattr(module, 'backup_restore_route', lambda path: (kind, ('tactics',)))
    monkeypatch.setattr(module.QFileDialog, 'getOpenFileName', lambda *args: ('test.zip', ''))
    def decline(*args):
        calls.append(args)
        assert args[-1] == module.QMessageBox.StandardButton.No
        return module.QMessageBox.StandardButton.No
    monkeypatch.setattr(module.QMessageBox, 'question', decline)
    for name in ('prepare_data_restore', 'restore_program_data_backup', 'import_user_data_bundle', 'show_error'):
        monkeypatch.setattr(module, name, forbidden)
    module.BackupPage._restore_detected_backup(fake)
    assert len(calls) == 1


def test_native_csv_route_uses_shared_import(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.pages import backup as module
    calls = []
    fake = SimpleNamespace(_job_active=False, csvRestoreRequested=SimpleNamespace(emit=calls.append))
    monkeypatch.setattr(module, 'backup_restore_route', lambda path: ('csv', ()))
    monkeypatch.setattr(module.QFileDialog, 'getOpenFileName', lambda *args: ('test.zip', ''))
    module.BackupPage._restore_detected_backup(fake)
    assert calls == ['test.zip']
