"""Detect edits to file-backed account/reference inputs of formation previews.

SQLite's PRAGMA data_version does not track JSON sidecars.  The token is a
content digest of the *specific* local files this preview may consume; missing
files are distinguished from existing empty files. It contains no private data.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

# File locations are relative to the directory containing account.db.
_PREVIEW_INPUTS = (
    'master_data/tactic_equipment_user.json',
    'remolding_allocation_priorities.json',
    'formation_member_preferences.json',
    'reference_data/account_reference.json',
    'reference_data/program_version.json',
    'reference_data/program_dolls.json',
    'reference_data/dolls.json',
    'reference_data/tactic_equipment_catalog.json',
    'reference_data/remolding_rules.json',
    'reference_data/program_remolding_catalog.json',
)


def _stable_file_digest(path: Path) -> str:
    """Hash a single stable file version (never a partially replaced file)."""
    # Windows may report different inode/device/creation-time metadata for
    # an open handle and a path. Compare like with like, plus two independent
    # content reads; do not mistake differing stat APIs for a file mutation.
    def identity(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    def sample():
        with path.open('rb') as handle:
            before = os.fstat(handle.fileno())
            digest = hashlib.sha256()
            for block in iter(lambda: handle.read(1024 * 1024), b''):
                digest.update(block)
            after = os.fstat(handle.fileno())
        if identity(before) != identity(after):
            raise RuntimeError('transient file modification')
        return digest.hexdigest()

    try:
        before = path.stat()
    except FileNotFoundError:
        if path.exists() or path.is_symlink():
            raise RuntimeError('transient file replacement')
        return 'missing'
    except OSError as exc:
        raise ValueError(f'계산 기준 파일을 읽을 수 없습니다: {path.name}') from exc
    try:
        first = sample()
        middle = path.stat()
        second = sample()
        after = path.stat()
    except FileNotFoundError as exc:
        raise RuntimeError('transient file replacement') from exc
    except OSError as exc:
        raise ValueError(f'계산 기준 파일을 읽을 수 없습니다: {path.name}') from exc
    if identity(before) != identity(middle) or identity(middle) != identity(after) or first != second:
        raise RuntimeError('transient file replacement')
    return 'sha256:' + first


def _file_digest(path: Path) -> str:
    # Background reference updates can replace files exactly while hashing.
    # Retry that race briefly, then reject if still unstable. A *real* edit
    # still changes the digest and is rejected by formation_inputs_current.
    for attempt in range(5):
        try:
            result = _stable_file_digest(path)
            # Verify that the missing-file state was stable across samples.
            if result == 'missing' and path.exists():
                raise RuntimeError('transient file creation')
            return result
        except RuntimeError:
            if attempt == 4:
                break
            time.sleep(0.02)
    raise ValueError(f'계산 기준 파일이 읽는 도중 변경됐습니다: {path.name}')


def formation_file_token(db_path: str | Path) -> tuple[tuple[str, str], ...]:
    """Portable, comparable snapshot; never includes physical account UIDs."""
    root = Path(db_path).parent
    return tuple((name, _file_digest(root / name)) for name in _PREVIEW_INPUTS)


def formation_inputs_current(
    request_files: tuple[tuple[str, str], ...],
    worker_start_files: tuple[tuple[str, str], ...],
    worker_end_files: tuple[tuple[str, str], ...],
    current_files: tuple[tuple[str, str], ...],
) -> bool:
    """Reject stale results even when only external JSON was modified."""
    return request_files == worker_start_files == worker_end_files == current_files


def changed_input_names(before: tuple[tuple[str, str], ...], after: tuple[tuple[str, str], ...]) -> tuple[str, ...]:
    """Show safe relative basenames for a changed file-backed snapshot."""
    old, new = dict(before), dict(after)
    return tuple(sorted(Path(name).name for name in old.keys() | new.keys() if old.get(name) != new.get(name)))
