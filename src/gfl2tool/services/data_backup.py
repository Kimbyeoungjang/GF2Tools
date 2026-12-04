from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import uuid
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .data_operation_guard import exclusive_data_operation
from .. import __version__
from ..atomic_io import atomic_write_json
from ..repository import SCHEMA_ID, SCHEMA_VERSION, Repository, SchemaMismatchError

BACKUP_SCHEMA = 1
MANIFEST_NAME = "backup_manifest.json"
SETTINGS_NAME = "app_settings.json"
PENDING_RESTORE_NAME = ".gfl2_pending_restore.json"
STAGING_PREFIX = ".gfl2_restore_staging_"
ROLLBACK_PREFIX = ".gfl2_restore_previous_"
PROGRAM_RESTORE_MARKER = ".gfl2_program_restore.json"
PROGRAM_RESTORE_PREFIX = ".gfl2_program_restore_"
# Full backups may include a large offline image cache, but ZIP metadata must
# not be allowed to request unbounded extraction or exhaust disk space.
_MAX_BACKUP_ENTRIES = 100_000
_MAX_BACKUP_MEMBER_BYTES = 4 * 1024**3
_MAX_BACKUP_TOTAL_BYTES = 16 * 1024**3
_MAX_BACKUP_MANIFEST_BYTES = 2 * 1024**2
_WINDOWS_RESERVED = re.compile(r"(?i)^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?$")

Progress = Callable[[str], None]
CancelCheck = Callable[[], bool]


class BackupCancelled(RuntimeError):
    pass


class BackupFormatError(RuntimeError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_progress(progress: Progress | None, message: str) -> None:
    if progress is not None:
        progress(message)


def _check_cancel(should_cancel: CancelCheck | None) -> None:
    if should_cancel is not None and should_cancel():
        raise BackupCancelled("작업이 취소되었습니다.")


_ALREADY_COMPRESSED_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".dds",
    ".zip", ".7z", ".rar", ".gz", ".bz2", ".xz", ".zst",
    ".mp3", ".ogg", ".mp4", ".mkv", ".webm",
}


def _zip_compression_for(path: Path) -> int:
    return (
        zipfile.ZIP_STORED
        if path.suffix.lower() in _ALREADY_COMPRESSED_SUFFIXES
        else zipfile.ZIP_DEFLATED
    )


def _check_catalog_backup_state(data_dir: Path) -> None:
    _require_no_program_restore(data_dir)
    from .integrated_apply_recovery import JOURNAL_NAME, ACCOUNT_JOURNAL_NAME
    if (data_dir / ACCOUNT_JOURNAL_NAME).exists():
        raise RuntimeError("계정 가져오기 복구 완료 후 백업하세요.")
    if (data_dir / JOURNAL_NAME).exists():
        raise RuntimeError("통합 추천 복구 완료 후 백업하세요.")
    cache = data_dir / "remote-api-cache"
    if any((cache / name).exists() for name in ("site.rollback", "site.old")):
        raise RuntimeError("프로그램 데이터 복구 완료 후 백업하세요.")


def _is_catalog_temporary(relative: Path) -> bool:
    return (len(relative.parts) >= 2 and relative.parts[0] == "remote-api-cache"
            and relative.parts[1] in {"site.prepare", "site.new", "site.retired", "ui-thumbnails-v1"})


def _iter_data_files(data_dir: Path, db_path: Path) -> list[Path]:
    _check_catalog_backup_state(data_dir)
    if not data_dir.is_dir():
        return []
    ignored = {
        db_path.resolve(),
        Path(str(db_path) + "-wal").resolve(),
        Path(str(db_path) + "-shm").resolve(),
    }
    files: list[Path] = []
    resolved_data_dir = data_dir.resolve()
    for path in data_dir.rglob("*"):
        # A symbolic link can point outside the account directory. Do not
        # copy arbitrary external files into a portable backup.
        if path.is_symlink() or not path.is_file():
            continue
        try:
            resolved = path.resolve()
        except (OSError, RuntimeError):
            continue
        if (resolved in ignored or _is_catalog_temporary(path.relative_to(data_dir)) or path.name.endswith(".tmp")
                or resolved_data_dir not in resolved.parents):
            continue
        files.append(path)
    return sorted(files, key=lambda item: item.as_posix().lower())


def _backup_sqlite(source_path: Path, destination_path: Path, should_cancel: CancelCheck | None) -> None:
    if not source_path.is_file():
        raise BackupFormatError("백업할 데이터베이스가 없습니다.")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source_path.resolve().as_uri() + "?mode=rw", uri=True, timeout=5.0)) as source:
        with closing(sqlite3.connect(str(destination_path))) as target:
            source.execute("PRAGMA query_only = ON")

            def on_progress(_status: int, _remaining: int, _total: int) -> None:
                _check_cancel(should_cancel)

            source.backup(target, pages=256, progress=on_progress, sleep=0.01)
            target.commit()


@exclusive_data_operation("db_path", parent=True)
def create_data_backup(
    db_path: str | Path,
    destination: str | Path,
    *,
    settings_payload: dict[str, object] | None = None,
    progress: Progress | None = None,
    should_cancel: CancelCheck | None = None,
) -> dict[str, object]:
    """Create one portable backup containing the complete user data directory.

    SQLite is copied with its online backup API instead of copying a live DB/WAL
    pair. Other project data is written directly to the archive; project writes
    use atomic replacement, so readers see either the old or new complete file.
    """

    db_path = Path(db_path)
    data_dir = db_path.parent
    destination = Path(destination)
    try:
        resolved_data_dir = data_dir.resolve()
        resolved_destination = destination.resolve()
    except OSError:
        resolved_data_dir = data_dir.absolute()
        resolved_destination = destination.absolute()
    if resolved_destination == resolved_data_dir or resolved_data_dir in resolved_destination.parents:
        raise ValueError("백업 파일은 data 폴더 밖에 저장하세요.")
    if not db_path.is_file():
        raise BackupFormatError("백업할 데이터베이스가 없습니다.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_zip = destination.with_name(destination.name + f".{uuid.uuid4().hex}.tmp")
    temporary_db = destination.with_name(destination.name + f".{uuid.uuid4().hex}.sqlite.tmp")
    data_files = _iter_data_files(data_dir, db_path)
    archived_count = 0

    try:
        _check_cancel(should_cancel)
        _safe_progress(progress, "데이터베이스의 일관된 백업본을 생성하는 중…")
        _backup_sqlite(db_path, temporary_db, should_cancel)

        manifest = {
            "schema": BACKUP_SCHEMA,
            "application": "GFL2 Tools",
            "application_version": __version__,
            "created_at": _utc_now(),
            "data_directory": "data",
        }
        _safe_progress(progress, f"data 폴더의 파일 {len(data_files):,}개를 백업하는 중…")
        with zipfile.ZipFile(temporary_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))
            if settings_payload is not None:
                archive.writestr(
                    SETTINGS_NAME,
                    json.dumps(settings_payload, ensure_ascii=False, indent=2),
                )
            archive.write(temporary_db, arcname=f"data/{db_path.name}")
            archived_count += 1
            for path in data_files:
                _check_cancel(should_cancel)
                relative = path.relative_to(data_dir)
                archive.write(
                    path,
                    arcname=(Path("data") / relative).as_posix(),
                    compress_type=_zip_compression_for(path),
                )
                archived_count += 1
                if archived_count % 50 == 0:
                    _safe_progress(progress, f"백업 중… {archived_count:,}개 파일")

        _check_cancel(should_cancel)
        with zipfile.ZipFile(temporary_zip, "r") as archive:
            _validated_archive_members(archive)
        _check_cancel(should_cancel)
        os.replace(temporary_zip, destination)
        _safe_progress(progress, "전체 데이터 백업을 완료했습니다.")
        return {
            "path": str(destination),
            "files": archived_count,
            "size": destination.stat().st_size if destination.is_file() else 0,
            "created_at": manifest["created_at"],
        }
    finally:
        for path in (temporary_zip, temporary_db):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def _validated_archive_members(
    archive: zipfile.ZipFile, *, manifest_name: str = MANIFEST_NAME,
    schema_version: int = BACKUP_SCHEMA, allow_settings: bool = True,
) -> list[zipfile.ZipInfo]:
    members = archive.infolist()
    if len(members) > _MAX_BACKUP_ENTRIES:
        raise BackupFormatError("백업의 파일 개수가 허용 범위를 초과합니다.")
    names = {member.filename for member in members}
    if manifest_name not in names:
        raise BackupFormatError("GFL2 Tools 백업 파일이 아닙니다. 백업 정보가 없습니다.")
    if len(names) != len(members):
        raise BackupFormatError("백업 ZIP에 중복 파일 경로가 있습니다.")

    metadata_names = {manifest_name, SETTINGS_NAME} if allow_settings else {manifest_name}
    total = 0
    normalized_names: set[str] = set()
    directory_flags: dict[str, bool] = {}
    directory_spellings: dict[str, str] = {}
    for member in members:
        if "\\" in member.filename:
            raise BackupFormatError("백업 ZIP에 Windows 경로 구분자가 포함되어 있습니다.")
        raw = member.filename
        if member.orig_filename != raw:
            raise BackupFormatError("백업 ZIP에 변형된 파일 경로가 있습니다.")
        parts = raw.rstrip("/").split("/")
        portable_path = raw.rstrip("/").casefold()
        if portable_path in normalized_names:
            raise BackupFormatError("대소문자만 다른 중복 파일 경로가 있습니다.")
        normalized_names.add(portable_path)
        directory_flags[portable_path] = member.is_dir()
        # On Windows, drive-qualified names and backslashes can be dangerous
        # even if they appear innocuous when tested on POSIX.
        if (not raw or raw.startswith("/") or any(
            not part or part in {".", ".."} or ":" in part
            or part.endswith((" ", "."))
            or _WINDOWS_RESERVED.fullmatch(part) is not None
            or any(ord(char) < 32 or char in '<>"|?*' for char in part)
            for part in parts
        )):
            raise BackupFormatError("백업 파일에 안전하지 않은 경로가 포함되어 있습니다.")
        for depth in range(1, len(parts) + int(member.is_dir())):
            spelling = "/".join(parts[:depth])
            previous = directory_spellings.setdefault(spelling.casefold(), spelling)
            if previous != spelling:
                raise BackupFormatError("대소문자만 다른 폴더 경로가 있습니다.")
        if raw not in metadata_names and not raw.startswith("data/"):
            raise BackupFormatError("백업 파일에 알 수 없는 항목이 포함되어 있습니다.")
        # Archive entries must never synthesize symlinks inside our staging dir.
        if ((member.external_attr >> 16) & 0o170000) == 0o120000:
            raise BackupFormatError("백업 파일에 허용되지 않은 심볼릭 링크가 있습니다.")
        if raw in metadata_names and member.file_size > _MAX_BACKUP_MANIFEST_BYTES:
            raise BackupFormatError("백업 정보 파일이 비정상적으로 큽니다.")
        total += member.file_size
        if member.file_size > _MAX_BACKUP_MEMBER_BYTES or total > _MAX_BACKUP_TOTAL_BYTES:
            raise BackupFormatError("백업의 압축 해제 용량이 허용 범위를 초과합니다.")

    for name in directory_flags:
        parts = name.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            parent = "/".join(parts[:depth])
            if parent in directory_flags and not directory_flags[parent]:
                raise BackupFormatError("백업 파일과 폴더의 경로가 충돌합니다.")

    info = archive.getinfo(manifest_name)
    if info.file_size > _MAX_BACKUP_MANIFEST_BYTES:
        raise BackupFormatError("백업 정보 파일이 비정상적으로 큽니다.")
    try:
        with archive.open(info) as handle:
            raw_manifest = handle.read(_MAX_BACKUP_MANIFEST_BYTES + 1)
        if len(raw_manifest) > _MAX_BACKUP_MANIFEST_BYTES:
            raise BackupFormatError("백업 정보 파일이 비정상적으로 큽니다.")
        manifest = json.loads(raw_manifest.decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupFormatError("백업 정보를 읽을 수 없습니다.") from exc
    if not isinstance(manifest, dict):
        raise BackupFormatError("지원하지 않는 백업 형식입니다.")
    try:
        schema = int(manifest.get("schema") or 0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise BackupFormatError("백업 정보에 올바르지 않은 스키마가 있습니다.") from exc
    if schema != schema_version:
        raise BackupFormatError("지원하지 않는 백업 형식입니다.")
    if str(manifest.get("application") or "") != "GFL2 Tools":
        raise BackupFormatError("GFL2 Tools에서 만든 백업 파일이 아닙니다.")
    return members


def _extract_backup_member(archive: zipfile.ZipFile, member: zipfile.ZipInfo,
                           root: Path, should_cancel: CancelCheck | None) -> None:
    """Extract a prevalidated member into a fresh staging directory."""
    _check_cancel(should_cancel)
    target = root.joinpath(*member.filename.rstrip("/").split("/"))
    if member.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member) as source, target.open("xb") as destination:
        while True:
            _check_cancel(should_cancel)
            block = source.read(1024 * 1024)
            if not block:
                break
            destination.write(block)
    _check_cancel(should_cancel)


@exclusive_data_operation("db_path", parent=True)
def prepare_data_restore(
    db_path: str | Path,
    source: str | Path,
    *,
    progress: Progress | None = None,
    should_cancel: CancelCheck | None = None,
) -> dict[str, object]:
    """Validate/extract a backup and schedule an atomic restore for next launch."""

    db_path = Path(db_path)
    data_dir = db_path.parent
    project_root = data_dir.parent
    _require_no_program_restore(data_dir)
    from .integrated_apply_recovery import JOURNAL_NAME, ACCOUNT_JOURNAL_NAME
    if (data_dir / ACCOUNT_JOURNAL_NAME).exists():
        raise BackupFormatError("계정 가져오기 복구 완료 후 복원하세요.")
    if (data_dir / JOURNAL_NAME).exists():
        raise BackupFormatError("통합 추천 복구 완료 후 복원하세요.")
    source = Path(source)
    if not source.is_file():
        raise FileNotFoundError(source)

    previous = pending_restore_info(data_dir)
    if previous and (previous.get("invalid") or previous.get("phase", "prepared") != "prepared"):
        raise BackupFormatError("진행 중인 복원을 먼저 완료하세요.")
    staging_root = project_root / f"{STAGING_PREFIX}{uuid.uuid4().hex}"
    staged_data = staging_root / "data"
    marker_path = project_root / PENDING_RESTORE_NAME
    settings_payload: dict[str, object] | None = None

    try:
        _check_cancel(should_cancel)
        _safe_progress(progress, "백업 파일을 검사하는 중…")
        with zipfile.ZipFile(source, "r") as archive:
            members = _validated_archive_members(archive)
            staging_root.mkdir(parents=True, exist_ok=False)
            for index, member in enumerate(members, start=1):
                _check_cancel(should_cancel)
                _extract_backup_member(archive, member, staging_root, should_cancel)
                if index % 50 == 0:
                    _safe_progress(progress, f"복원 파일 확인 중… {index:,}/{len(members):,}")
            if SETTINGS_NAME in {member.filename for member in members}:
                try:
                    raw = json.loads((staging_root / SETTINGS_NAME).read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        settings_payload = raw
                except (OSError, UnicodeError, json.JSONDecodeError):
                    settings_payload = None

        if not staged_data.is_dir():
            raise BackupFormatError("백업에 data 폴더가 없습니다.")
        staged_db = staged_data / db_path.name
        if not staged_db.is_file():
            raise BackupFormatError("전체 백업에 데이터베이스가 없습니다.")
        connection = sqlite3.connect(str(staged_db), timeout=5.0)
        try:
            connection.execute("PRAGMA query_only = ON")
            row = connection.execute("PRAGMA quick_check").fetchone()
            if row is None or str(row[0]).lower() != "ok":
                raise BackupFormatError("백업 데이터베이스 무결성 검사에 실패했습니다.")
            tables = {
                str(item[0])
                for item in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            }
            if "meta" not in tables:
                raise BackupFormatError("GFL2 Tools 데이터베이스가 포함된 백업이 아닙니다.")
            schema_id_row = connection.execute(
                "SELECT value FROM meta WHERE key='schema_id'"
            ).fetchone()
            schema_version_row = connection.execute(
                "SELECT value FROM meta WHERE key='schema_version'"
            ).fetchone()
            schema_id = str(schema_id_row[0]) if schema_id_row is not None else ""
            try:
                schema_version = int(schema_version_row[0]) if schema_version_row is not None else -1
            except (TypeError, ValueError):
                schema_version = -1
            if schema_id != SCHEMA_ID or schema_version not in {2, SCHEMA_VERSION}:
                raise BackupFormatError(
                    "현재 버전에서 사용할 수 없는 데이터베이스가 포함된 백업입니다."
                )
        finally:
            connection.close()
        try:
            with Repository(staged_db):
                pass
        except (SchemaMismatchError, sqlite3.Error) as exc:
            raise BackupFormatError(
                "현재 버전에서 사용할 수 없는 데이터베이스가 포함된 백업입니다."
            ) from exc

        _check_cancel(should_cancel)
        marker = {
            "schema": 1,
            "created_at": _utc_now(),
            "source": str(source),
            "staging_root": str(staging_root),
            "settings": settings_payload,
        }
        previous = pending_restore_info(data_dir)
        atomic_write_json(marker_path, marker, ensure_ascii=False, indent=2)
        if previous is not None:
            _remove_pending_staging(data_dir, previous)
        _safe_progress(progress, "복원 준비가 완료되었습니다. 다음 실행에서 적용됩니다.")
        return {
            "source": str(source),
            "marker": str(marker_path),
            "staging_root": str(staging_root),
        }
    except BaseException as exc:
        # Once the marker is published, the staged data is owned by the pending
        # restore, even if a final progress callback raises.
        pending = pending_restore_info(data_dir)
        if not pending or pending.get("staging_root") != str(staging_root):
            shutil.rmtree(staging_root, ignore_errors=True)
        if isinstance(exc, (sqlite3.Error, zipfile.BadZipFile, NotImplementedError)):
            raise BackupFormatError("백업 파일 또는 데이터베이스를 읽을 수 없습니다.") from exc
        raise



def pending_restore_info(data_dir: str | Path) -> dict[str, object] | None:
    data_dir = Path(data_dir)
    marker_path = data_dir.parent / PENDING_RESTORE_NAME
    if not marker_path.is_file():
        return None
    try:
        payload = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"marker": str(marker_path), "invalid": True}
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        return {"marker": str(marker_path), "invalid": True}
    return {**payload, "marker": str(marker_path)}


def _remove_pending_staging(data_dir: Path, info: dict[str, object]) -> None:
    staging_root = Path(str(info.get("staging_root") or ""))
    project_root = data_dir.parent.resolve()
    try:
        resolved = staging_root.resolve()
    except OSError:
        resolved = staging_root
    if staging_root.name.startswith(STAGING_PREFIX) and resolved.parent == project_root:
        shutil.rmtree(staging_root, ignore_errors=True)


@exclusive_data_operation("data_dir")
def cancel_pending_restore(data_dir: str | Path) -> bool:
    data_dir = Path(data_dir)
    marker_path = data_dir.parent / PENDING_RESTORE_NAME
    info = pending_restore_info(data_dir)
    if info is None:
        return False
    if info.get("invalid") or info.get("phase", "prepared") != "prepared":
        raise BackupFormatError("진행 중인 복원은 취소할 수 없습니다.")
    # Retire the marker first. If unlink fails, keep the recoverable staging.
    marker_path.unlink(missing_ok=True)
    _remove_pending_staging(data_dir, info)
    return True


@exclusive_data_operation("data_dir")
def apply_pending_restore(
    data_dir: str | Path, *, apply_settings: Callable[[object], None] | None = None
) -> dict[str, object] | None:
    """Recover interrupted program data and apply a full restore before SQLite opens."""

    data_dir = Path(data_dir)
    _recover_program_restore(data_dir)
    project_root = data_dir.parent
    marker_path = project_root / PENDING_RESTORE_NAME
    if not marker_path.is_file():
        return None

    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BackupFormatError("대기 중인 복원 정보를 읽을 수 없습니다.") from exc
    if not isinstance(marker, dict) or marker.get("schema") != 1:
        raise BackupFormatError("대기 중인 복원 정보 형식이 올바르지 않습니다.")

    staging_root = Path(str(marker.get("staging_root") or ""))
    try:
        resolved_staging = staging_root.resolve()
        resolved_project = project_root.resolve()
    except OSError as exc:
        raise BackupFormatError("복원 대기 경로를 확인할 수 없습니다.") from exc
    if not staging_root.name.startswith(STAGING_PREFIX) or resolved_staging.parent != resolved_project:
        raise BackupFormatError("복원 대기 경로가 안전하지 않습니다.")
    staged_data = staging_root / "data"
    # A deterministic rollback directory and a persisted phase let a later
    # launch distinguish both sides of each atomic directory rename.
    rollback = project_root / (ROLLBACK_PREFIX + staging_root.name[len(STAGING_PREFIX):])
    phase = marker.get("phase", "prepared")
    if phase not in ("prepared", "applying", "committed"):
        raise BackupFormatError("복원 단계 정보가 올바르지 않습니다.")
    if any(path.is_symlink() for path in (data_dir, staging_root, staged_data, rollback)):
        raise BackupFormatError("복원 경로에 심볼릭 링크가 포함되어 있습니다.")
    if phase == "prepared":
        if not staged_data.is_dir() or rollback.exists():
            raise BackupFormatError("복원 대기 폴더를 확인할 수 없습니다.")
        marker["had_current"] = data_dir.is_dir()
        if data_dir.exists() and not marker["had_current"]:
            raise BackupFormatError("기존 데이터 경로가 폴더가 아닙니다.")
        marker["phase"] = "applying"
        atomic_write_json(marker_path, marker, ensure_ascii=False, indent=2)
        phase = "applying"
    if phase == "applying":
        had_current = marker.get("had_current")
        if type(had_current) is not bool:
            raise BackupFormatError("기존 데이터 복원 정보가 누락되었습니다.")
        if staged_data.is_dir():
            if (had_current and data_dir.is_dir() == rollback.is_dir()) or (
                not had_current and (data_dir.exists() or rollback.exists())
            ):
                raise BackupFormatError("복원 폴더 상태가 일치하지 않습니다.")
            if data_dir.exists():
                data_dir.rename(rollback)
            try:
                staged_data.rename(data_dir)
            except BaseException:
                if not data_dir.exists() and rollback.is_dir():
                    rollback.rename(data_dir)
                raise
        elif not data_dir.is_dir() or rollback.is_dir() != had_current:
            raise BackupFormatError("복원 데이터 폴더 상태를 확인할 수 없습니다.")
        marker["phase"] = "committed"
        atomic_write_json(marker_path, marker, ensure_ascii=False, indent=2)
    if not data_dir.is_dir() or staged_data.exists():
        raise BackupFormatError("복원된 데이터 폴더 상태를 확인할 수 없습니다.")
    settings_payload = marker.get("settings") if isinstance(marker.get("settings"), dict) else None
    if apply_settings is not None:
        apply_settings(settings_payload)
    # Cleanup is repeatable after interruption. Keep the marker until the
    # directory switch has been committed and cleanup attempted.
    shutil.rmtree(rollback, ignore_errors=True)
    shutil.rmtree(staging_root, ignore_errors=True)
    marker_path.unlink(missing_ok=True)

    return {
        "source": str(marker.get("source") or ""),
        "settings": settings_payload,
    }

PROGRAM_BACKUP_SCHEMA = 1
PROGRAM_MANIFEST_NAME = "program_data_manifest.json"
PROGRAM_DATA_PATHS = (
    "reference_data",
    "remote-api.json",
    "remote-api-cache",
    "master_data/illustrations",
)


def _program_path_safe(data_dir: Path, path: Path) -> bool:
    """Reject symlinks anywhere below the selected data root."""
    try:
        relative = path.relative_to(data_dir)
        current = data_dir
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                return False
        return data_dir.resolve() in path.resolve().parents
    except (OSError, RuntimeError, ValueError):
        return False


def _require_no_program_restore(data_dir: Path) -> None:
    marker = data_dir / PROGRAM_RESTORE_MARKER
    if marker.exists() or marker.is_symlink():
        raise BackupFormatError("프로그램 데이터 복구가 필요합니다. 프로그램을 다시 실행하세요.")


def _recover_program_restore(data_dir: Path) -> bool:
    """Undo an interrupted install, or retire a committed one. No account paths are moved."""
    marker = data_dir / PROGRAM_RESTORE_MARKER
    if not marker.exists() and not marker.is_symlink():
        return False
    try:
        if data_dir.is_symlink() or marker.is_symlink() or marker.stat().st_size > 16_384:
            raise ValueError("unsafe journal")
        record = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("schema") != 1:
            raise ValueError("invalid journal")
        name = record.get("staging")
        roots = record.get("roots")
        phase = record.get("phase")
        if (not isinstance(name, str) or not re.fullmatch(re.escape(PROGRAM_RESTORE_PREFIX) + r"[0-9a-f]{32}", name)
                or record.get("data_name") != data_dir.name or phase not in {"applying", "committed"}
                or not isinstance(roots, dict) or set(roots) != set(PROGRAM_DATA_PATHS)):
            raise ValueError("invalid journal fields")
        staging = data_dir.parent / name
        staged_data = staging / "data"
        previous = staging / "previous"
        if any(path.is_symlink() for path in (staging, staged_data, previous)):
            raise ValueError("unsafe staging")
        if not staging.is_dir():
            raise ValueError("missing staging")
        checked = []
        for rel in PROGRAM_DATA_PATHS:
            flags = roots[rel]
            if not isinstance(flags, list) or len(flags) != 2 or any(type(v) is not bool for v in flags):
                raise ValueError("invalid root flags")
            had_old, had_new = flags
            target, old, staged = data_dir / rel, previous / rel, staged_data / rel
            if not all(_program_path_safe(root, path) for root, path in (
                (data_dir, target), (staging, old), (staging, staged)
            )):
                raise ValueError("unsafe recovery path")
            state = (target.exists(), old.exists(), staged.exists())
            allowed = {(had_old, False, had_new)}
            if had_old:
                allowed.add((False, True, had_new))
            if had_new:
                allowed.add((True, had_old, False))
            if phase == "committed":
                if state != (had_new, had_old, False):
                    raise ValueError("invalid committed root state")
            elif state not in allowed:
                raise ValueError("invalid applying root state")
            checked.append((target, old, staged, had_old))
        # Preflight every root before moving anything. Each inverse rename is
        # itself a valid applying state, so another interruption is retryable.
        if phase == "applying":
            for target, old, staged, had_old in reversed(checked):
                if target.exists() and (old.exists() or not had_old):
                    staged.parent.mkdir(parents=True, exist_ok=True)
                    target.rename(staged)
                if old.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    old.rename(target)
        # Retirement is the cleanup boundary. Never remove the only rollback
        # copy while a live journal still refers to it.
        marker.unlink()
        shutil.rmtree(staging, ignore_errors=True)
        return True
    except (OSError, ValueError, TypeError, UnicodeError, RuntimeError) as exc:
        raise BackupFormatError("프로그램 데이터 복구 실패. 복구 폴더와 기록을 보존합니다.") from exc


def _iter_program_data_files(data_dir: Path) -> list[Path]:
    _check_catalog_backup_state(data_dir)
    files: list[Path] = []
    for rel in PROGRAM_DATA_PATHS:
        root = data_dir / rel
        if not _program_path_safe(data_dir, root):
            continue
        candidates = [root] if root.is_file() else root.rglob("*") if root.is_dir() else ()
        files.extend(path for path in candidates if path.is_file() and not path.name.endswith(".tmp")
                     and not _is_catalog_temporary(path.relative_to(data_dir))
                     and _program_path_safe(data_dir, path))
    return sorted(set(files), key=lambda item: item.as_posix().lower())


@exclusive_data_operation("data_dir")
def create_program_data_backup(
    data_dir: str | Path,
    destination: str | Path,
    *,
    progress: Progress | None = None,
    should_cancel: CancelCheck | None = None,
) -> dict[str, object]:
    """Back up remotely supplied/base catalog data without user-owned state."""

    data_dir = Path(data_dir)
    destination = Path(destination)
    if destination.resolve() == data_dir.resolve() or data_dir.resolve() in destination.resolve().parents:
        raise ValueError("백업 파일은 data 폴더 밖에 저장하세요.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    files = _iter_program_data_files(data_dir)
    temporary_zip = destination.with_name(destination.name + f".{uuid.uuid4().hex}.tmp")
    archived = 0
    try:
        _safe_progress(progress, f"프로그램 기본 데이터 {len(files):,}개 파일을 백업하는 중…")
        with zipfile.ZipFile(temporary_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr(
                PROGRAM_MANIFEST_NAME,
                json.dumps(
                    {
                        "schema": PROGRAM_BACKUP_SCHEMA,
                        "application": "GFL2 Tools",
                        "application_version": __version__,
                        "created_at": _utc_now(),
                        "paths": list(PROGRAM_DATA_PATHS),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            )
            for index, path in enumerate(files, start=1):
                _check_cancel(should_cancel)
                archive.write(
                    path,
                    arcname=(Path("data") / path.relative_to(data_dir)).as_posix(),
                    compress_type=_zip_compression_for(path),
                )
                archived += 1
                if index % 50 == 0:
                    _safe_progress(progress, f"프로그램 데이터 백업 중… {index:,}/{len(files):,}")
        _check_cancel(should_cancel)
        with zipfile.ZipFile(temporary_zip, "r") as archive:
            _validated_archive_members(archive, manifest_name=PROGRAM_MANIFEST_NAME,
                                       schema_version=PROGRAM_BACKUP_SCHEMA, allow_settings=False)
        _check_cancel(should_cancel)
        os.replace(temporary_zip, destination)
        _safe_progress(progress, "프로그램 기본 데이터 백업을 완료했습니다.")
        return {
            "path": str(destination),
            "files": archived,
            "size": destination.stat().st_size if destination.is_file() else 0,
        }
    finally:
        try:
            temporary_zip.unlink(missing_ok=True)
        except OSError:
            pass


@exclusive_data_operation("data_dir")
def restore_program_data_backup(
    data_dir: str | Path,
    source: str | Path,
    *,
    progress: Progress | None = None,
    should_cancel: CancelCheck | None = None,
) -> dict[str, object]:
    """Restore only program/reference/API data from a dedicated backup ZIP."""

    data_dir = Path(data_dir)
    source = Path(source)
    if not source.is_file():
        raise FileNotFoundError(source)
    if data_dir.is_symlink():
        raise BackupFormatError("프로그램 데이터 복원 경로가 안전하지 않습니다.")
    _check_catalog_backup_state(data_dir)
    if pending_restore_info(data_dir) is not None:
        raise BackupFormatError("예약된 전체 복원을 먼저 처리하세요.")
    staging = data_dir.parent / f"{PROGRAM_RESTORE_PREFIX}{uuid.uuid4().hex}"
    marker = data_dir / PROGRAM_RESTORE_MARKER
    preserve_staging = False
    try:
        _safe_progress(progress, "프로그램 데이터 백업을 검사하는 중…")
        with zipfile.ZipFile(source, "r") as archive:
            members = _validated_archive_members(
                archive, manifest_name=PROGRAM_MANIFEST_NAME,
                schema_version=PROGRAM_BACKUP_SCHEMA, allow_settings=False,
            )
            for member in members:
                if member.filename == PROGRAM_MANIFEST_NAME:
                    continue
                rel = member.filename.removeprefix("data/").rstrip("/")
                if not any(rel == allowed or rel.startswith(allowed + "/")
                           or (member.is_dir() and (not rel or allowed.startswith(rel + "/")))
                           for allowed in PROGRAM_DATA_PATHS):
                    raise BackupFormatError("프로그램 데이터 범위를 벗어난 파일이 포함되어 있습니다.")
            staging.mkdir(parents=True, exist_ok=False)
            for member in members:
                _check_cancel(should_cancel)
                _extract_backup_member(archive, member, staging, should_cancel)

        staged_data = staging / "data"
        for rel in PROGRAM_DATA_PATHS:
            target = data_dir / rel
            if not _program_path_safe(data_dir, target):
                raise BackupFormatError("프로그램 데이터 복원 경로가 안전하지 않습니다.")
        _safe_progress(progress, "프로그램 기본 데이터를 적용하는 중…")
        previous = staging / "previous"
        record = {
            "schema": 1, "phase": "applying", "staging": staging.name,
            "data_name": data_dir.name,
            "roots": {rel: [(data_dir / rel).exists(), (staged_data / rel).exists()]
                      for rel in PROGRAM_DATA_PATHS},
        }
        _check_cancel(should_cancel)
        atomic_write_json(marker, record, ensure_ascii=False, indent=2)
        preserve_staging = True
        try:
            for rel in PROGRAM_DATA_PATHS:
                _check_cancel(should_cancel)
                target = data_dir / rel
                staged = staged_data / rel
                old = previous / rel
                if target.exists():
                    old.parent.mkdir(parents=True, exist_ok=True)
                    target.rename(old)
                if staged.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    staged.rename(target)
            _check_cancel(should_cancel)
            record["phase"] = "committed"
            atomic_write_json(marker, record, ensure_ascii=False, indent=2)
        except BaseException:
            _recover_program_restore(data_dir)
            preserve_staging = False
            raise
        _recover_program_restore(data_dir)
        preserve_staging = False
        _safe_progress(progress, "프로그램 기본 데이터 복원을 완료했습니다.")
        return {"source": str(source)}
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupFormatError(f"프로그램 데이터 백업을 읽을 수 없습니다: {exc}") from exc
    finally:
        if not preserve_staging and not marker.exists() and not marker.is_symlink():
            shutil.rmtree(staging, ignore_errors=True)
