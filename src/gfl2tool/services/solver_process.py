"""Local process boundary for cancellable native optimization jobs.

Only trusted application callables and in-memory arguments cross the private
multiprocessing pipe. No account files are exported or sent over a network.
"""
from __future__ import annotations

import multiprocessing as mp
import time
import traceback


class SolverProcessError(RuntimeError):
    pass


def _entry(send, cancelled, fn, args, kwargs, progress_enabled, cancel_keyword):
    try:
        kwargs[cancel_keyword] = cancelled.is_set
        if progress_enabled:
            kwargs['on_progress'] = lambda event: send.send(('progress', event))
        result = fn(*args, **kwargs)
        send.send(('result', result))
    except Exception:
        send.send(('error', traceback.format_exc()))
    finally:
        send.close()


def _pipe_ended(exc):
    # Windows PeekNamedPipe/ReadFile can raise before Connection returns EOF.
    return (isinstance(exc, (EOFError, BrokenPipeError))
            or getattr(exc, 'winerror', None) in (109, 232, 233))


def run_isolated(fn, *args, should_cancel=None, on_progress=None,
                 cancel_keyword='should_cancel', **kwargs):
    """Wait for child exit before delivering a result; kill only our own child.

    A cooperative cancellation gets a short grace period. If native search or
    cleanup does not respond, terminate and reap it before returning to Qt.
    """
    if should_cancel and should_cancel():
        raise InterruptedError('작업이 취소되었습니다.')
    ctx = mp.get_context('spawn')
    receive, send = ctx.Pipe(duplex=False)
    cancelled = ctx.Event()
    child = ctx.Process(target=_entry, args=(send, cancelled, fn, args, kwargs,
                        on_progress is not None, cancel_keyword), daemon=True)
    started = False
    terminal = None
    cancel_at = None
    eof = False
    def poll(timeout=0.0):
        nonlocal eof
        if eof:
            return False
        try:
            return receive.poll(timeout)
        except (EOFError, OSError) as exc:
            if not _pipe_ended(exc):
                raise SolverProcessError(f'최적화 프로세스 통신 오류: {exc}') from exc
            eof = True
            return False

    try:
        child.start()
        started = True
        send.close()
        while True:
            if should_cancel and should_cancel() and cancel_at is None:
                cancelled.set()
                cancel_at = time.monotonic()
            if cancel_at is not None and time.monotonic() - cancel_at >= 1.0:
                raise InterruptedError('작업이 취소되었습니다.')
            if poll(0.05):
                try:
                    kind, value = receive.recv()
                except (EOFError, OSError) as exc:
                    if not _pipe_ended(exc):
                        raise SolverProcessError(f'최적화 결과 수신 오류: {exc}') from exc
                    eof = True
                else:
                    if kind == 'progress':
                        if cancel_at is None and on_progress:
                            on_progress(value)
                    else:
                        terminal = kind, value
                    continue
            if not child.is_alive():
                # Drain final messages before deciding whether the result exists.
                if poll():
                    continue
                break
            if eof:
                child.join(0.05)
        child.join()
        if cancel_at is not None or (should_cancel and should_cancel()):
            raise InterruptedError('작업이 취소되었습니다.')
        if child.exitcode != 0:
            code = child.exitcode
            detail = f'0x{code & 0xffffffff:08X}' if code is not None else 'unknown'
            raise SolverProcessError(f'별도 최적화 프로세스 비정상 종료 ({detail}). 프로그램은 계속 사용할 수 있습니다.')
        if terminal is None:
            raise SolverProcessError('별도 최적화 프로세스가 계산 결과를 보내지 않고 종료되었습니다 (0x00000000). 다시 계산해 주세요.')
        kind, value = terminal
        if kind != 'result':
            raise SolverProcessError(value)
        return value
    finally:
        send.close()
        receive.close()
        if started:
            if child.is_alive():
                child.terminate()
                child.join(2.0)
                if child.is_alive():
                    child.kill()
            child.join()
        child.close()
