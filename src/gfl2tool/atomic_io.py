from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, IO, Iterator, TextIO


def _flush_and_sync(handle: IO[Any], *, durable: bool) -> None:
    handle.flush()
    if durable:
        os.fsync(handle.fileno())


def _fsync_parent(path: Path) -> None:
    """Best-effort directory sync after an atomic replace.

    POSIX filesystems need the parent directory entry flushed for the rename to
    survive an abrupt power loss. Windows does not expose a portable directory
    fsync through Python, so failures here are deliberately ignored.
    """
    if os.name == "nt":
        return
    try:
        fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


@contextmanager
def _atomic_writer(target: Path, mode: str, *, durable: bool, **kwargs) -> Iterator[IO[Any]]:
    """Common text/binary staging and cleanup, including interrupted writes."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    tmp = Path(tmp_name)
    handle = None
    try:
        handle = os.fdopen(fd, mode, **kwargs)
        fd = -1
        yield handle
        _flush_and_sync(handle, durable=durable)
        handle.close()
        handle = None
        os.replace(tmp, target)
        if durable:
            _fsync_parent(target)
    except BaseException:
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


@contextmanager
def atomic_text_writer(
    path: str | Path,
    *,
    encoding: str = "utf-8",
    newline: str | None = None,
    durable: bool = True,
) -> Iterator[TextIO]:
    """Replace the destination only after the temporary file is flushed."""
    with _atomic_writer(Path(path), "w", durable=durable, encoding=encoding, newline=newline) as handle:
        yield handle


def atomic_write_bytes(path: str | Path, data: bytes, *, durable: bool = True) -> Path:
    target = Path(path)
    with _atomic_writer(target, "wb", durable=durable) as handle:
        handle.write(data)
    return target


def atomic_write_json(
    path: str | Path,
    payload: Any,
    *,
    ensure_ascii: bool = False,
    indent: int | None = 2,
    encoding: str = "utf-8",
    durable: bool = True,
) -> Path:
    target = Path(path)
    with atomic_text_writer(target, encoding=encoding, durable=durable) as handle:
        json.dump(payload, handle, ensure_ascii=ensure_ascii, indent=indent)
    return target
