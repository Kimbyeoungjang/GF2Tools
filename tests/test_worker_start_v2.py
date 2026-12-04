from __future__ import annotations

import pytest


def test_failed_worker_submission_releases_registry():
    pytest.importorskip("PySide6.QtCore")
    from gfl2tool.qtui.workers import Worker, active_worker_count, start_worker

    class RejectingPool:
        def start(self, worker):
            raise RuntimeError("pool closed")

    before = active_worker_count()
    worker = Worker(lambda: None)
    with pytest.raises(RuntimeError, match="pool closed"):
        start_worker(RejectingPool(), worker)
    assert active_worker_count() == before


def test_finished_worker_releases_registry():
    pytest.importorskip("PySide6.QtCore")
    from gfl2tool.qtui.workers import Worker, active_worker_count, start_worker

    class ImmediatePool:
        def start(self, worker):
            worker.run()

    before = active_worker_count()
    start_worker(ImmediatePool(), Worker(lambda: 1))
    assert active_worker_count() == before


@pytest.fixture
def worker_model(monkeypatch):
    """Exercise Python wiring without claiming native Qt/thread delivery coverage."""
    import importlib.util
    import sys
    from pathlib import Path
    from types import ModuleType

    class BoundSignal:
        def __init__(self):
            self.callbacks = []

        def connect(self, fn):
            self.callbacks.append(fn)

        def emit(self, *args):
            for fn in self.callbacks:
                fn(*args)

    class Signal:
        def __init__(self, *args):
            pass

        def __set_name__(self, owner, name):
            self.name = '_signal_' + name

        def __get__(self, obj, owner):
            if obj is None:
                return self
            if self.name not in obj.__dict__:
                obj.__dict__[self.name] = BoundSignal()
            return obj.__dict__[self.name]

    qt = ModuleType('PySide6.QtCore')
    qt.QObject = qt.QRunnable = qt.QThreadPool = object
    qt.Signal = Signal
    qt.Slot = lambda: lambda fn: fn
    monkeypatch.setitem(sys.modules, 'PySide6.QtCore', qt)
    path = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/workers.py'
    spec = importlib.util.spec_from_file_location('_worker_model_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('kind', ['normal', 'progress', 'cancel', 'cancel_progress'])
@pytest.mark.parametrize('fails', [False, True])
def test_worker_wiring_result_error_finished_and_cancellation(worker_model, kind, fails):
    class Pool:
        def start(self, worker):
            self.worker = worker

    pool = Pool()
    events = []

    def work(progress=None, cancelled=None):
        if progress is not None:
            progress(17)
        if cancelled is not None:
            assert cancelled()
        if fails:
            raise ValueError('test failure')
        return 'done'

    kw = dict(on_result=lambda value: events.append(('result', value)),
              on_error=lambda error: events.append(('error', error)),
              on_finished=lambda: events.append(('finished', None)))
    if kind == 'normal':
        worker_model.run_worker(pool, work, **kw)
    elif kind == 'progress':
        worker_model.run_progress_worker(pool, work, on_progress=lambda v: events.append(('progress', v)), **kw)
    elif kind == 'cancel':
        handle = worker_model.run_cancellable_worker(pool, lambda check: work(cancelled=check), **kw)
        assert not handle.cancelled
        handle.cancel()
    else:
        handle = worker_model.run_cancellable_progress_worker(pool, work, on_progress=lambda v: events.append(('progress', v)), **kw)
        assert not handle.cancelled
        handle.cancel()
    assert worker_model.active_worker_count() == 1
    pool.worker.run()
    assert worker_model.active_worker_count() == 0
    expected = ['progress'] if 'progress' in kind else []
    assert [key for key, _ in events] == expected + ['error' if fails else 'result', 'finished']
    if expected:
        assert events[0] == ('progress', '17')
    if fails:
        assert 'ValueError: test failure' in events[-2][1]
    else:
        assert events[-2] == ('result', 'done')


def test_worker_model_submission_failure_does_not_leak(worker_model):
    class Pool:
        def start(self, worker):
            raise RuntimeError('rejected')
    with pytest.raises(RuntimeError, match='rejected'):
        worker_model.run_worker(Pool(), lambda: None)
    assert worker_model.active_worker_count() == 0
