from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import stat
import sys


def install_root() -> Path:
    """Return the writable application installation root.

    Source checkouts use the repository root. PyInstaller builds use the
    directory that contains GF2Tools.exe rather than the temporary extraction
    directory used for bundled Python modules.
    """

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def interrupted_update_message() -> str:
    if not (install_root() / ".gfl2_update/active-update.json").exists():
        return ""
    command = (
        r'.\.gfl2_update\recover-update.exe --root . --recover-only'
        if getattr(sys, "frozen", False) else
        'python .gfl2_update/recover-update.py --root . --recover-only'
    )
    return f"프로그램 업데이트 복구가 필요합니다. 모든 프로그램을 종료하고 설치 폴더에서 다음 명령을 실행하세요.\n{command}"


class SessionBusy(RuntimeError):
    """A cooperating process owns this installation or data session."""


@contextmanager
def _session_file(path: Path):
    # Persistent lock inode: never unlink a lock, even after releasing it.
    # The OS closes the handle on normal exit, crash or forced termination.
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for candidate in (path.parent, path):
            try:
                info = candidate.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise OSError("linked session lock")
        if path.exists() and not path.is_file():
            raise OSError("invalid session lock")
        handle = path.open("a+b")
    except OSError as exc:
        raise SessionBusy("실행 잠금 파일을 열 수 없습니다. 설치 폴더의 권한을 확인하세요.") from exc
    with handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise SessionBusy("다른 GF2Tools 실행 또는 데이터 작업이 진행 중입니다. 먼저 종료하세요.") from exc
        yield


@contextmanager
def installation_session(root: Path):
    """Coordinate GUI, CLI, bootstrap and the independent updater."""
    with _session_file(Path(root).resolve() / ".gfl2_update" / "session.lock"):
        yield


@contextmanager
def application_session(db_path: str | Path):
    # Restore markers and directory swaps belong to the data parent, so lock
    # there rather than inside the replaceable data directory. Aliases resolve
    # to the same path. Sibling data directories sharing a parent are serialized.
    data_parent = Path(db_path).parent.resolve().parent
    with installation_session(install_root()):
        with _session_file(data_parent / ".gfl2_update" / "data-session.lock"):
            yield
