"""Synthetic process lifecycle and release UI regressions."""
import os
import time
from pathlib import Path
from threading import Event
import pytest
from gfl2tool.services.solver_process import run_isolated, SolverProcessError


def _echo(value, *, should_cancel, on_progress):
    on_progress({'detail': 'phase', 'work_done': 1})
    return (value, should_cancel(), os.getpid())


def _unresponsive(*, should_cancel, on_progress):
    on_progress('ready')
    time.sleep(60)


def _crash(*, should_cancel):
    os._exit(37)


def _fail(*, should_cancel):
    raise ValueError('synthetic failure')


def test_process_progress_and_result():
    seen = []
    result = run_isolated(_echo, 12, on_progress=seen.append)
    assert result[:2] == (12, False) and result[2] != os.getpid()
    assert seen == [{'detail': 'phase', 'work_done': 1}]


def test_cancel_unresponsive_then_run_again():
    flag = Event()
    with pytest.raises(InterruptedError):
        run_isolated(_unresponsive, should_cancel=flag.is_set,
                     on_progress=lambda _: flag.set())
    assert run_isolated(_echo, 9, on_progress=lambda _: None)[0] == 9


def test_native_exit_and_python_error_do_not_kill_parent():
    with pytest.raises(SolverProcessError, match='0x00000025'):
        run_isolated(_crash)
    with pytest.raises(SolverProcessError, match='synthetic failure'):
        run_isolated(_fail)
    assert run_isolated(_echo, 7, on_progress=lambda _: None)[0] == 7


def test_support_process_failure_keeps_verified_heuristic(monkeypatch):
    from test_support_allocation import fixture
    from gfl2tool.services import solver_process
    from gfl2tool.services.support_stage_allocation import suggest_support_stage_layout
    doc, ref = fixture()
    for i in range(40):
        doc['sections']['support_chips']['normal'][f'x{i}'] = {
            'model_id': 1, 'attributes': [i, 40-i, 0, 0, 0, 0]}
    args = dict(base=[0]*6, required=[70,70,0,0,0,0])
    expected = suggest_support_stage_layout(doc, ref, 1, 24, use_solver=False, **args)
    def crash(*a, **kw):
        raise SolverProcessError('native crash')
    monkeypatch.setattr(solver_process, 'run_isolated', crash)
    actual = suggest_support_stage_layout(doc, ref, 1, 24, isolate_solver=True, **args)
    assert not actual['optimal']
    assert actual.pop('method') == 'weighted_search_solver_process_failed'
    expected.pop('method')
    assert actual == expected


def test_formation_release_toolbar_only_remolding():
    page = (Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/pages/formation.py').read_text(encoding='utf-8')
    assert 'self.edit_loadouts.hide()' in page and 'self.integrated.hide()' in page
    assert 'toolbar.addWidget(self.optimize)' in page
    assert 'self.optimize.setObjectName("AccentButton")' in page
    assert 'toolbar.addWidget(self.edit_loadouts)' not in page
    assert 'toolbar.addWidget(self.integrated)' not in page


def test_food_all_icons_loaded_before_selection(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QObject, Signal, Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication
    from gfl2tool.qtui.asset_icons import AssetComboBox
    from gfl2tool.qtui.pages.cooking import DishRows
    app = QApplication.instance() or QApplication([])
    class Loader(QObject):
        imageReady = Signal(str, object)
        def __init__(self):
            super().__init__(); self.ready = set(); self.requested = set()
        def pixmap(self, path, size):
            self.requested.add(path)
            if path in self.ready:
                pix = QPixmap(size); pix.fill(Qt.GlobalColor.red); return pix
    loader = Loader()
    combo = AssetComboBox(loader, edge=40, preload_all=True)
    combo.view().setItemDelegate(DishRows(combo.view(), 40))
    for i in range(12):
        combo.add_asset(str(i), i, f'{i}.webp')
    combo.refresh_icons()
    assert loader.requested == {f'{i}.webp' for i in range(12)}
    for path in loader.requested.copy():
        loader.ready.add(path); loader.imageReady.emit(path, None)
    assert combo.currentIndex() == 0
    assert all(not combo.itemIcon(i).isNull() for i in range(12))
    combo.close(); app.processEvents()


@pytest.mark.parametrize('error', [OSError('spawn failed'), RuntimeError('IPC failed'), EOFError('pipe closed'), TypeError('serialization failed')])
def test_support_spawn_and_transport_errors_keep_verified_candidate(monkeypatch, error):
    from test_support_allocation import fixture
    from gfl2tool.services import solver_process
    from gfl2tool.services.support_stage_allocation import suggest_support_stage_layout
    doc, ref = fixture()
    for i in range(40):
        doc['sections']['support_chips']['normal'][f'x{i}'] = {
            'model_id': 1, 'attributes': [i, 40-i, 0, 0, 0, 0]}
    args = dict(base=[0]*6, required=[70,70,0,0,0,0])
    expected = suggest_support_stage_layout(doc, ref, 1, 24, use_solver=False, **args)
    def fail(*a, **kw):
        raise error
    monkeypatch.setattr(solver_process, 'run_isolated', fail)
    actual = suggest_support_stage_layout(doc, ref, 1, 24, isolate_solver=True, **args)
    assert not actual['optimal']
    assert actual.pop('method') == 'weighted_search_solver_process_failed'
    expected.pop('method')
    assert actual == expected
    def cancel(*a, **kw):
        raise InterruptedError('cancelled')
    monkeypatch.setattr(solver_process, 'run_isolated', cancel)
    with pytest.raises(InterruptedError):
        suggest_support_stage_layout(doc, ref, 1, 24, isolate_solver=True, **args)


def test_support_worker_error_is_not_mislabeled_as_reference_failure():
    from types import SimpleNamespace
    from unittest.mock import Mock
    import ast
    src = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/dialogs/support_observation.py'
    cls = next(n for n in ast.parse(src.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'SupportObservationDialog')
    method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'stage_error')
    namespace = {}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(src), 'exec'), namespace)
    dialog = SimpleNamespace(stage_handle=None, stage_text=Mock())
    namespace['stage_error'](dialog, 'Traceback\nOSError: private-path')
    msg = dialog.stage_text.setPlainText.call_args.args[0]
    assert 'OSError' in msg and 'private-path' not in msg and '참조 자료' not in msg
    dialog.stage_handle = SimpleNamespace(cancelled=True)
    namespace['stage_error'](dialog, 'InterruptedError: cancelled')
    dialog.stage_text.setPlainText.assert_called_with('계산 취소')


def test_full_support_observation_goal_path_survives_spawn_failure(monkeypatch):
    from test_support_allocation import fixture
    from gfl2tool.services import solver_process
    from gfl2tool.services.support_observations import SupportObservations
    doc, ref = fixture()
    for i in range(40):
        doc['sections']['support_chips']['normal'][f'x{i}'] = {
            'model_id': 1, 'attributes': [i, 40-i, 0, 0, 0, 0]}
    observation = object.__new__(SupportObservations)
    observation.reference = ref
    observation.stages = {(1,1): {'status':'matches_observed', 'unit_id':1,
        'observed_stage':1, 'thresholds':{'stages':[
            {'stage':1,'requirements':[{'attribute_id':1,'required':20}]},
            {'stage':2,'requirements':[{'attribute_id':1,'required':50}, {'attribute_id':2,'required':30}]}]}}}
    observation.attributes = {1: [{'attribute_id':str(i), 'attribute_sum_status':'catalog_consistent_candidate',
        'level_base_candidate':'0', 'normal_chip_sum':str(30 if i==1 else 0),
        'value':str(30 if i==1 else 0)} for i in range(1,7)]}
    observation.texts = {('support_unit',1,'name'):{'text_ko':'검증 유닛'}}
    observation.allocation_document = lambda: doc
    observation.capacity_limit = lambda pos: 24
    def fail(*a, **kw):
        raise OSError('process start failed')
    monkeypatch.setattr(solver_process, 'run_isolated', fail)
    result = observation.suggest_stages(1,{1:2},isolate_solver=True)
    assert result['status']=='ok' and not result['optimal']
    assert result['unit_stages'][0]['name']=='검증 유닛'
    assert result['unit_stages'][0]['target_stage']==2
    assert result['suggested_capacity'] <= 24


@pytest.mark.parametrize('where', ['poll', 'drain', 'recv'])
@pytest.mark.parametrize('winerror', [109, 232, 233])
@pytest.mark.parametrize('exitcode,has_result', [(0, True), (0, False), (37, True), (37, False)])
def test_windows_pipe_end_is_not_a_lost_result(monkeypatch, where, winerror, exitcode, has_result):
    """Emulate PeekNamedPipe/ReadFile failures, including the final drain poll."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from gfl2tool.services import solver_process
    error = (BrokenPipeError('simulated Windows pipe end') if winerror == 109
             else OSError('simulated Windows pipe end'))
    error.winerror = winerror
    messages = [('progress', 'ready')] + ([('result', 42)] if has_result else [])
    class Reader:
        def poll(self, timeout=0):
            if messages or where == 'recv':
                return True
            if where == 'drain' and timeout != 0:
                return False
            raise error
        def recv(self):
            if messages:
                return messages.pop(0)
            raise error
        def close(self):
            pass
    child = Mock()
    child.is_alive.return_value = False
    child.exitcode = exitcode
    ctx = SimpleNamespace(Pipe=lambda **kw: (Reader(), Mock()), Event=Mock(), Process=lambda **kw: child)
    monkeypatch.setattr(solver_process.mp, 'get_context', lambda _: ctx)
    progress = []
    if exitcode:
        with pytest.raises(SolverProcessError, match='0x00000025'):
            run_isolated(_echo, 42, on_progress=progress.append)
    elif not has_result:
        with pytest.raises(SolverProcessError, match='결과를 보내지 않고'):
            run_isolated(_echo, 42, on_progress=progress.append)
    else:
        assert run_isolated(_echo, 42, on_progress=progress.append) == 42
    assert progress == ['ready']
    child.join.assert_called()
    child.close.assert_called_once()


def test_unexpected_pipe_error_is_not_treated_as_eof(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from gfl2tool.services import solver_process
    receive = Mock()
    receive.poll.side_effect = PermissionError('unrelated error')
    child = Mock()
    child.is_alive.return_value = False
    ctx = SimpleNamespace(Pipe=lambda **kw: (receive, Mock()), Event=Mock(), Process=lambda **kw: child)
    monkeypatch.setattr(solver_process.mp, 'get_context', lambda _: ctx)
    with pytest.raises(SolverProcessError, match='통신 오류'):
        run_isolated(_echo, 42)
    child.close.assert_called_once()


def test_support_beta_label_in_all_feature_entry_points():
    root = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'
    for path in ('mainwindow.py', 'pages/account_tools.py', 'dialogs/support_observation.py', 'dialogs/account_calculator.py'):
        assert '협동대열 BETA' in (root / path).read_text(encoding='utf-8')
    legacy = (root / 'dialogs/account_calculator.py').read_text(encoding='utf-8')
    assert "tabs.tabText(index) in ('협동대열 BETA', '소자 배분')" in legacy
