"""RC36 optional real Qt contract; runs offscreen when PySide6 is installed."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

# Native Qt tests are optional for Linux source-only CI. A Windows release
# environment must install PySide6 and run these checks without skipping.
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
QtWidgets = pytest.importorskip('PySide6.QtWidgets', reason='PySide6 not installed')

from gfl2tool.qtui.dialogs import integrated_formation as dialog_module


@pytest.fixture(scope='module')
def app():
    instance = QtWidgets.QApplication.instance()
    if instance is None:
        instance = QtWidgets.QApplication([])
    yield instance


def test_stale_display_is_cleared_without_export(tmp_path, app, monkeypatch):
    repo = SimpleNamespace(path=tmp_path / 'account.db', state_token=lambda: (1, 1))
    dialog = dialog_module.IntegratedFormationDialog(repo, 1, [])
    monkeypatch.setattr(dialog_module, 'formation_file_token', lambda path: (('mock', 'first'),))
    monkeypatch.setattr(dialog_module, 'report_text', lambda result, **kwargs: '기존 추천 결과')
    result = {'schema': 1}
    dialog._active_settings = dialog._settings()
    token = repo.state_token()
    files = dialog_module.formation_file_token(repo.path)
    dialog._ready((token, token, token, files, files, result))
    assert dialog.export_button.isEnabled()
    assert dialog._revision_timer.isActive()
    assert dialog.output.toPlainText() == '기존 추천 결과'

    monkeypatch.setattr(dialog_module, 'formation_file_token', lambda path: (('mock', 'changed'),))
    dialog._check_visible_result()
    assert dialog._result is None
    assert not dialog.export_button.isEnabled()
    assert not dialog._revision_timer.isActive()
    assert '다시 계산' in dialog.output.toPlainText()
    dialog.close()


def test_settings_change_immediately_invalidates_old_preview(tmp_path, app, monkeypatch):
    repo = SimpleNamespace(path=tmp_path / 'account.db', state_token=lambda: (1, 1))
    dialog = dialog_module.IntegratedFormationDialog(repo, 1, [])
    monkeypatch.setattr(dialog_module, 'formation_file_token', lambda path: (('mock', 'first'),))
    monkeypatch.setattr(dialog_module, 'report_text', lambda result, **kwargs: '추천')
    dialog._active_settings = dialog._settings()
    token = repo.state_token()
    files = dialog_module.formation_file_token(repo.path)
    dialog._ready((token, token, token, files, files, {'schema': 1}))
    assert dialog.export_button.isEnabled()
    assert dialog.hide_uid_export.isChecked()
    dialog.key_assumption.setChecked(True)
    assert not dialog.export_button.isEnabled()
    assert '다시 계산' in dialog.output.toPlainText()
    dialog.close()


def test_db_replaced_during_timer_rejects_stale_result(tmp_path, app, monkeypatch):
    repo = SimpleNamespace(path=tmp_path / 'account.db', state_token=lambda: (1, 1))
    dialog = dialog_module.IntegratedFormationDialog(repo, 1, [])
    monkeypatch.setattr(dialog_module, 'formation_file_token', lambda path: (('mock', 'first'),))
    monkeypatch.setattr(dialog_module, 'report_text', lambda result, **kwargs: '추천')
    dialog._active_settings = dialog._settings()
    token = repo.state_token()
    files = dialog_module.formation_file_token(repo.path)
    dialog._ready((token, token, token, files, files, {'schema': 1}))
    def unavailable():
        raise RuntimeError('database locked during restore')
    repo.state_token = unavailable
    dialog._check_visible_result()
    assert dialog._result is None
    assert not dialog.export_button.isEnabled()
    dialog.close()


def test_ready_uses_same_validated_db_revision_without_second_read(tmp_path, app, monkeypatch):
    # The UI should not accept a token read *after* validation as its source
    # revision. That creates a gap where a later profile revision can be marked
    # valid even though the preview was computed for the previous revision.
    counter = {'n': 0}
    def state_token():
        counter['n'] += 1
        assert counter['n'] == 1
        return (1, 1)
    repo = SimpleNamespace(path=tmp_path / 'account.db', state_token=state_token)
    dialog = dialog_module.IntegratedFormationDialog(repo, 1, [])
    monkeypatch.setattr(dialog_module, 'formation_file_token', lambda path: (('mock', 'first'),))
    monkeypatch.setattr(dialog_module, 'report_text', lambda result, **kwargs: '추천')
    dialog._active_settings = dialog._settings()
    files = dialog_module.formation_file_token(repo.path)
    dialog._ready(((1, 1), (1, 1), (1, 1), files, files, {'schema': 1}))
    assert counter['n'] == 1
    assert dialog._result_token == (1, 1)
    assert dialog.export_button.isEnabled()
    dialog.close()


def test_cancelled_worker_has_no_spurious_error_popup(tmp_path, app, monkeypatch):
    repo = SimpleNamespace(path=tmp_path / 'account.db', state_token=lambda: (1, 1))
    dialog = dialog_module.IntegratedFormationDialog(repo, 1, [])
    class DummyHandle:
        cancelled = True
    dialog._job_handle = DummyHandle()
    shown = []
    monkeypatch.setattr(dialog_module, 'show_error', lambda *args: shown.append(args))
    dialog._failed('Traceback: RuntimeError: 계산 취소')
    assert not shown
    assert not dialog.export_button.isEnabled()
    assert '취소' in dialog.output.toPlainText()
    dialog._job_handle = None
    dialog.close()


def test_cancel_button_discards_queued_success_and_restores_ui(tmp_path, app, monkeypatch):
    repo = SimpleNamespace(path=tmp_path / 'account.db', state_token=lambda: (1, 1))
    dialog = dialog_module.IntegratedFormationDialog(repo, 1, [])
    class Handle:
        cancelled = False
        def cancel(self):
            self.cancelled = True
    handle = Handle()
    dialog._job_handle = handle
    dialog.cancel_button.setEnabled(True)
    dialog.cancel_calculation()
    assert handle.cancelled
    assert not dialog.cancel_button.isEnabled()
    files = (('mock', 'fixed'),)
    monkeypatch.setattr(dialog_module, 'formation_file_token', lambda path: files)
    dialog._active_files = files
    dialog._active_settings = dialog._settings()
    dialog._ready(((1, 1), (1, 1), (1, 1), files, files, {'schema': 1}))
    assert dialog._result is None
    assert not dialog.export_button.isEnabled()
    assert '취소' in dialog.output.toPlainText()
    dialog._finished()
    assert dialog._job_handle is None
    assert dialog._cancel_requested
    assert not dialog.cancel_button.isEnabled()
    dialog.close()
