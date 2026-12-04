"""Process-local exclusion for operations that read or replace program data.

Do not wait on the UI thread or queue an obsolete restore. Different data roots
remain independent. This is not a cross-process or general database write lock.
"""
from contextlib import contextmanager
from functools import wraps
from inspect import signature
from pathlib import Path
from threading import Lock


class DataOperationBusy(RuntimeError):
    pass


_active = set()
_guard = Lock()


@contextmanager
def exclusive_data_root(root):
    key = Path(root).resolve()
    with _guard:
        if key in _active:
            raise DataOperationBusy('다른 백업 또는 프로그램 데이터 작업이 진행 중입니다.')
        _active.add(key)
    try:
        yield
    finally:
        with _guard:
            _active.remove(key)


def exclusive_data_operation(argument, *, parent=False, attribute=None):
    """Resolve the data root from a path argument or service instance."""
    def decorate(fn):
        sig = signature(fn)

        @wraps(fn)
        def wrapped(*args, **kwargs):
            root = sig.bind(*args, **kwargs).arguments[argument]
            if attribute is not None:
                root = getattr(root, attribute)
            if parent:
                root = Path(root).parent
            with exclusive_data_root(root):
                return fn(*args, **kwargs)

        return wrapped
    return decorate
