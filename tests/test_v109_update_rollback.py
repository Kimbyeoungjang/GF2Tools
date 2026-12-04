"""RC10: interrupted source-update rollback must retain its write journal."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _helper():
    source = Path(__file__).resolve().parents[1] / 'tools' / 'apply_program_update.py'
    spec = importlib.util.spec_from_file_location('rc10_updater', source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_mid_update_write_failure_rolls_back_existing_and_new_files(tmp_path, monkeypatch):
    helper = _helper()
    project = tmp_path / 'project'
    staged = tmp_path / 'staged'
    rollback = tmp_path / 'rollback'
    for folder in (project, staged, rollback):
        folder.mkdir()
    (project / 'a.txt').write_text('original a', encoding='utf8')
    (project / 'b.txt').write_text('original b', encoding='utf8')
    (staged / 'a.txt').write_text('changed a', encoding='utf8')
    (staged / 'b.txt').write_text('changed b', encoding='utf8')
    (staged / 'c.txt').write_text('new c', encoding='utf8')
    original_copy = helper.shutil.copy2
    failed = False

    def fail_on_third_copy(source, dest, *args, **kwargs):
        nonlocal failed
        # Backup operations are still allowed; fail only writing the third
        # source file to the live installation, simulating disk permission.
        if Path(source) == staged / 'c.txt' and Path(dest) == project / 'c.txt' and not failed:
            failed = True
            Path(dest).write_text('partial write', encoding='utf8')
            raise OSError('simulated third-file write failure')
        return original_copy(source, dest, *args, **kwargs)

    monkeypatch.setattr(helper.shutil, 'copy2', fail_on_third_copy)
    replaced, created = [], []
    with pytest.raises(OSError, match='third-file'):
        helper._overlay_source(staged, project, rollback, replaced, created)
    assert failed
    assert len(replaced) == 2 and len(created) == 1
    helper._rollback_source(project, rollback, replaced, created)
    assert (project / 'a.txt').read_text(encoding='utf8') == 'original a'
    assert (project / 'b.txt').read_text(encoding='utf8') == 'original b'
    assert not (project / 'c.txt').exists()


def test_compatibility_return_journal_on_success(tmp_path):
    helper = _helper()
    staged = tmp_path / 'source'
    project = tmp_path / 'project'
    staged.mkdir()
    project.mkdir()
    (staged / 'new.txt').write_text('new', encoding='utf8')
    replaced, created = helper._overlay_source(staged, project, tmp_path / 'rollback')
    assert replaced == []
    assert created == [Path('new.txt')]
    assert (project / 'new.txt').read_text(encoding='utf8') == 'new'


@pytest.mark.parametrize('error,expected', [(ProcessLookupError, True), (PermissionError, False), (OSError, False)])
def test_posix_wait_does_not_treat_access_denial_as_exit(monkeypatch, error, expected):
    from types import SimpleNamespace
    from unittest.mock import Mock
    helper = _helper()
    monkeypatch.setattr(helper, 'os', SimpleNamespace(name='posix', kill=Mock(side_effect=error)))
    assert helper._wait_for_process(1234) is expected


@pytest.mark.parametrize('handle,last_error,result,expected', [
    (None, 87, 0, True), (None, 5, 0, False), (None, 0, 0, False),
    (0x123456789, 0, 0, True), (0x123456789, 0, 258, False), (0x123456789, 0, 0xFFFFFFFF, False),
])
def test_windows_wait_uses_pointer_handle_and_fails_closed(monkeypatch, handle, last_error, result, expected):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from ctypes import wintypes
    helper = _helper()
    kernel = SimpleNamespace(OpenProcess=Mock(return_value=handle),
                             WaitForSingleObject=Mock(return_value=result), CloseHandle=Mock())
    win_dll = Mock(return_value=kernel)
    monkeypatch.setattr(helper, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(helper.ctypes, 'WinDLL', win_dll, raising=False)
    monkeypatch.setattr(helper.ctypes, 'get_last_error', lambda: last_error, raising=False)
    assert helper._wait_for_process(1234) is expected
    win_dll.assert_called_once_with('kernel32', use_last_error=True)
    assert kernel.OpenProcess.restype is wintypes.HANDLE
    if handle:
        kernel.WaitForSingleObject.assert_called_once_with(handle, 60000)
        kernel.CloseHandle.assert_called_once_with(handle)
    else:
        kernel.CloseHandle.assert_not_called()
