"""Exercise real callback bodies with small UI doubles, without a Qt runtime."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'


def methods(path, cls, *names, **globals_):
    tree = ast.parse((ROOT / path).read_text(encoding='utf-8'))
    node = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == cls)
    selected = [x for x in node.body if isinstance(x, ast.FunctionDef) and x.name in names]
    assert len(selected) == len(names)
    env = dict(globals_)
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), env)
    return SimpleNamespace(**{name: env[name] for name in names})


@pytest.mark.parametrize('job', ['_best_job', '_all_job'])
def test_hidden_calculation_cancels_without_releasing_active_slot(job):
    fn = methods('pages/remolding_optimizer.py', 'RemoldingOptimizerPage', '_cancel_optimization', '_optimization_active')
    handle = Mock()
    page = SimpleNamespace(_best_job=None, _all_job=None, optimization_cancel=Mock(), optimization_status=Mock())
    setattr(page, job, handle)
    fn._cancel_optimization(page)
    handle.cancel.assert_called_once()
    assert getattr(page, job) is handle
    assert fn._optimization_active(page)


@pytest.mark.parametrize('name,job', [('_best_ready', '_best_job'), ('_all_ready', '_all_job')])
def test_cancelled_or_hidden_result_is_ignored(name, job):
    fn = getattr(methods('pages/remolding_optimizer.py', 'RemoldingOptimizerPage', name), name)
    for active, cancelled in [(True, True), (False, False)]:
        page = SimpleNamespace(page_active=active, **{job: SimpleNamespace(cancelled=cancelled)})
        fn(page, None)  # must return before unpacking or displaying the result


def test_owned_score_obsolete_serial_not_repopulated():
    fn = methods('pages/remolding_optimizer.py', 'RemoldingOptimizerPage', '_owned_score_ready')._owned_score_ready
    cache = {}
    page = SimpleNamespace(_detail_serial=2, _selected_key='doll', repo=SimpleNamespace(state_token=lambda: (1, 1)), _owned_score_cache=cache)
    fn(page, ('doll', 1, (1, 1), [], [], False))
    assert not cache


def test_inventory_obsolete_result_and_error_cannot_clear_new_request():
    fn = methods('pages/inventory.py', 'InventoryPage', '_remoldings_ready', '_remoldings_failed')
    page = SimpleNamespace(_remolding_request_serial=4, _remolding_loading_token=(1, 1), _remolding_cache=['new'])
    fn._remoldings_ready(page, (3, (1, 1), ['old']))
    fn._remoldings_failed(page, 3, (1, 1), 'old error')
    assert page._remolding_loading_token == (1, 1)
    assert page._remolding_cache == ['new']


def test_ocr_completion_preserves_pending_result_on_hidden_page():
    fn = methods('pages/tactics.py', 'TacticsPage', '_image_import_finished')._image_import_finished
    result = object()
    page = SimpleNamespace(_image_importing=True, _pending_ocr=('source.png',result), _ocr_error=None,
                           page_active=False, image_import_progress=Mock(), image_import_button=Mock(), ocr_review_button=Mock())
    fn(page)
    assert page._pending_ocr == ('source.png',result)
    assert not page._image_importing
    page.ocr_review_button.setVisible.assert_called_once_with(True)
    page.image_import_progress.hide.assert_called_once()


def test_subset_cancelled_result_is_ignored():
    fn = methods('dialogs/remolding_subset.py', 'SubsetAllocationDialog', '_allocation_ready')._allocation_ready
    fn(SimpleNamespace(_job_handle=SimpleNamespace(cancelled=True)), None)


def test_subset_failed_start_restores_controls():
    def reject(*args, **kwargs):
        raise RuntimeError('pool closed')
    fn = methods('dialogs/remolding_subset.py', 'SubsetAllocationDialog', '_calculate', run_cancellable_progress_worker=reject)._calculate
    page = SimpleNamespace(_job_active=False, _ordered_selected_keys=lambda: ['doll'], repo_path='db', repo=SimpleNamespace(state_token=lambda: (1, 1)), character_level_override=60, search_mode=SimpleNamespace(currentData=lambda: 'auto'), _clear_result=Mock(), calc=Mock(), close_btn=Mock(), cancel_btn=Mock(), _set_selection_enabled=Mock(), status=Mock(), pool=Mock(), _allocation_ready=Mock(), _job_error=Mock(), _finish_job=Mock(), progress=Mock(), _job_progress=Mock())
    fn(page)
    page._clear_result.assert_called_once()
    page._job_error.assert_called_once_with('pool closed')
    page._finish_job.assert_called_once()


def test_owned_score_cache_keeps_only_visible_rows_and_total():
    from collections import OrderedDict
    fn = methods('pages/remolding_optimizer.py', 'RemoldingOptimizerPage', '_owned_score_ready', OrderedDict=OrderedDict)._owned_score_ready
    token = (1, 1)
    page = SimpleNamespace(_detail_serial=2, _selected_key='doll',
        repo=SimpleNamespace(state_token=lambda: token), _owned_score_cache=OrderedDict(),
        _owned_piece_token=token, OWNED_SCORE_LIMIT=300, OWNED_SCORE_CACHE_SIZE=8,
        _render_owned_scores=Mock())
    rows = [{'uid': str(i)} for i in range(10000)]
    fn(page, ('doll', 2, token, [], rows, False))
    visible, total = page._owned_score_cache[(token, 'doll')]
    assert visible == rows[:300] and total == 10000
    page._render_owned_scores.assert_called_once_with(rows[:300], total=10000)


def _shutdown_window():
    timer, error, message, global_pool, count = Mock(), Mock(), Mock(), Mock(), Mock(return_value=0)
    global_pool.globalInstance.return_value.waitForDone.return_value = True
    fn = methods('mainwindow.py', 'MainWindow', '_abort_pending_application_update', '_resume_after_close_failure', '_retry_close', 'closeEvent',
                 os=__import__('os'), QTimer=timer, show_error=error, QMessageBox=message,
                 QThreadPool=global_pool, active_worker_count=count)
    page = Mock()
    window = SimpleNamespace(_close_prepared=False, _close_retry_pending=False, _repo_closed=False,
                             _pending_app_update=None, _app_update_checking=False,
                             application_updater=Mock(), _clear_background_activity=Mock(),
                             _close_blocker=Mock(return_value=None), _prepare_pages_for_close=Mock(),
                             _auto_backup_handle=Mock(), portraits=Mock(), centralWidget=Mock(),
                             current_page='dashboard', pages={'dashboard': page}, repo=Mock(), close=Mock())
    window.portraits.pool.waitForDone.return_value = True
    window._abort_pending_application_update = lambda: fn._abort_pending_application_update(window)
    window._retry_close = lambda: fn._retry_close(window)
    window._resume_after_close_failure = lambda: fn._resume_after_close_failure(window)
    window.closeEvent = lambda event: fn.closeEvent(window, event)
    return window, timer, error, global_pool, count


def test_close_waits_for_workers_and_pools_and_coalesces_retry():
    w, timer, error, global_pool, count = _shutdown_window()
    count.return_value = 1
    event = Mock()
    w.closeEvent(event)
    w.closeEvent(event)
    assert w._close_prepared
    w._prepare_pages_for_close.assert_called_once()
    w.portraits.suspend_requests.assert_called_once()
    w.centralWidget.return_value.setEnabled.assert_called_once_with(False)
    w._auto_backup_handle.cancel.assert_called_once()
    timer.singleShot.assert_called_once()
    w.repo.close.assert_not_called()
    w.portraits.pool.clear.assert_not_called()
    count.return_value = 0
    global_pool.globalInstance.return_value.waitForDone.return_value = False
    w.closeEvent(event)
    w.repo.close.assert_not_called()
    global_pool.globalInstance.return_value.waitForDone.return_value = True
    w.portraits.pool.waitForDone.return_value = False
    w.closeEvent(event)
    w.repo.close.assert_not_called()
    w.portraits.pool.waitForDone.return_value = True
    w.closeEvent(event)
    w.repo.close.assert_called_once()
    assert w._repo_closed
    timer.singleShot.call_args.args[1]()
    w.close.assert_not_called()
    event.accept.assert_called_once()
    error.assert_not_called()


@pytest.mark.parametrize('phase', ['prepare', 'pool', 'repository'])
def test_close_failure_restores_active_page_and_controls(phase):
    w, timer, error, _, _ = _shutdown_window()
    failing = {'prepare': w._prepare_pages_for_close, 'pool': w.portraits.pool.waitForDone,
               'repository': w.repo.close}[phase]
    failing.side_effect = RuntimeError('injected failure')
    event = Mock()
    w.closeEvent(event)
    assert not w._close_prepared and not w._repo_closed
    w.portraits.resume_requests.assert_called_once()
    w.centralWidget.return_value.setEnabled.assert_called_with(True)
    w.pages['dashboard'].set_active.assert_called_once_with(True)
    error.assert_called_once()
    event.ignore.assert_called_once()
    event.accept.assert_not_called()
    failing.side_effect = None
    w.closeEvent(event)
    assert w._repo_closed


def test_tactic_close_blocks_when_dirty_save_fails():
    fn = methods('pages/tactics.py', 'TacticsPage', 'prepare_close').prepare_close
    overlay = Mock()
    page = SimpleNamespace(save_timer=Mock(), _dirty=True, _pending_ocr=None, _flush_save=Mock(), overlays=[overlay])
    with pytest.raises(RuntimeError, match='택틱'):
        fn(page)
    page._flush_save.assert_called_once()
    overlay.close.assert_not_called()
    assert page.overlays == [overlay]


def test_suspended_portraits_release_pending_without_publishing_or_requeueing():
    fn = methods('images.py', 'PortraitLoader', 'request', '_ready', '_failed_ready',
                 'suspend_requests', 'resume_requests', Path=Path)
    loader = SimpleNamespace(_requests_suspended=False, _pending={'old', 'bad'},
                             _cache={}, _remember_failure=Mock(), imageFailed=Mock(), imageReady=Mock())
    fn.suspend_requests(loader)
    fn.request(loader, 'new')
    fn._ready(loader, ('old', (1, 1), Mock()))
    fn._failed_ready(loader, 'bad', (1, 1))
    assert not loader._pending
    assert not loader._cache
    loader._remember_failure.assert_not_called()
    loader.imageReady.emit.assert_not_called()
    loader.imageFailed.emit.assert_not_called()
    fn.resume_requests(loader)
    assert not loader._requests_suspended


def test_update_check_result_during_close_does_not_prompt_or_restart_catalog():
    run = Mock()
    message = Mock()
    fn = methods('mainwindow.py', 'MainWindow', '_initialize_application_update',
                 run_worker=run, QMessageBox=message, QThreadPool=Mock())._initialize_application_update
    w = SimpleNamespace(_close_prepared=False, _app_update_checking=False, settings=Mock(),
                        application_updater=Mock())
    w.settings.program_update_release_url.return_value = 'https://example.invalid/releases'
    w.settings.program_update_auto_check.return_value = True
    done = Mock()
    fn(w, manual=False, on_done=done)
    w._close_prepared = True
    run.call_args.kwargs['on_result'](None)
    assert not w._app_update_checking
    done.assert_not_called()
    message.question.assert_not_called()


@pytest.mark.parametrize('phase', ['blocker', 'blocker_error', 'prepare', 'pool', 'repository'])
def test_update_is_never_launched_when_shutdown_fails(phase):
    w, _, _, _, _ = _shutdown_window()
    done = Mock()
    w._pending_app_update = (object(), done)
    if phase == 'blocker':
        w._close_blocker.return_value = 'busy'
    else:
        failing = {'blocker_error': w._close_blocker, 'prepare': w._prepare_pages_for_close,
                   'pool': w.portraits.pool.waitForDone, 'repository': w.repo.close}[phase]
        failing.side_effect = RuntimeError('injected failure')
    event = Mock()
    w.closeEvent(event)
    assert w._pending_app_update is None
    assert not w._repo_closed
    w.application_updater.launch_staged_update.assert_not_called()
    done.assert_called_once()
    event.ignore.assert_called_once()
    w._close_blocker.return_value = None
    if phase != 'blocker':
        failing.side_effect = None
    w.closeEvent(Mock())
    w.application_updater.launch_staged_update.assert_not_called()


def test_update_launch_only_after_shutdown_and_exactly_once():
    w, _, _, _, count = _shutdown_window()
    staged, done = object(), Mock()
    w._pending_app_update = (staged, done)
    w._app_update_checking = True
    count.return_value = 1
    w.closeEvent(Mock())
    w.application_updater.launch_staged_update.assert_not_called()
    count.return_value = 0
    def launch(value, *, parent_pid):
        assert value is staged and parent_pid > 0
        assert w._repo_closed
        w.repo.close.assert_called_once()
        w._prepare_pages_for_close.assert_called_once()
    w.application_updater.launch_staged_update.side_effect = launch
    event = Mock()
    w.closeEvent(event)
    w.closeEvent(Mock())
    w.application_updater.launch_staged_update.assert_called_once()
    assert w._pending_app_update is None and not w._app_update_checking
    done.assert_not_called()
    event.accept.assert_called_once()


def test_update_launch_failure_exits_closed_repository():
    w, _, error, _, _ = _shutdown_window()
    w._pending_app_update = (object(), Mock())
    w.application_updater.launch_staged_update.side_effect = OSError('injected failure')
    event = Mock()
    w.closeEvent(event)
    assert w._repo_closed and w._pending_app_update is None
    event.accept.assert_called_once()
    error.assert_called_once()
    w.portraits.resume_requests.assert_not_called()
