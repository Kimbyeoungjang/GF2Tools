from __future__ import annotations

import csv
import json
import os
import re
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import reference
from ..atomic_io import atomic_text_writer, atomic_write_bytes, atomic_write_json
from ..models import FormationMember, GameFormation, Remolding
from ..repository import Repository, utc_now
from .remolding_csv import decode_remolding_contents, export_remoldings_csv
from .user_inventory import read_optional_account_inventory, export_optional_account_inventory
from .account_captures import prepare_extension, save_import, write_extension
from .integrated_apply_recovery import account_import_transaction, recover_account
from .data_operation_guard import exclusive_data_operation
from ..account_csv import OPTIONAL_FILES, STATUS_FILE, CSV_SCHEMA

REFERENCE_EXCHANGE_SCHEMA = "gfl2-reference-exchange"
REFERENCE_EXCHANGE_VERSION = 1
USER_EXCHANGE_SCHEMA = "gfl2-user-exchange"
USER_EXCHANGE_VERSION = 1

REFERENCE_DATASET_LABELS = {
    key: meta["label"] for key, meta in reference.REFERENCE_DATASETS.items()
}

USER_DATASET_LABELS = {
    "dolls": "보유 인형",
    "remoldings": "보유 리몰딩",
    "game_formations": "게임 제대",
    "formation_plans": "제대 계획",
    "remolding_patterns": "리몰딩 장착 패턴",
    "remolding_preferences": "리몰딩 추천/점수 설정",
    "tactics": "택틱 라이브러리",
    "doll_categories": "인형 사용자 분류",
    "doll_skill_cycles": "인형 스킬 사이클",
    "formation_member_preferences": "제대 이미지·스킬 사이클·저장 장비/전술",
    "formation_cycle_overlay_state": "제대 스킬 사이클 오버레이 위치",
    "remolding_allocation_priority": "리몰딩 자동 배치 우선순위",
    "equipment_setup": "장비·키 사용자 데이터",
    "account_captures": "계정 추가 정보 기록",
    "app_settings": "프로그램 설정",
}

_DB_GROUPS: dict[str, tuple[str, ...]] = {
    "dolls": ("dolls",),
    "account_captures": ("account_captures",),
    "remoldings": ("remoldings",),
    "game_formations": ("game_formations",),
    "formation_plans": ("formation_plans", "formation_members"),
    "remolding_patterns": ("remolding_patterns", "remolding_pattern_slots"),
    "remolding_preferences": (
        "remolding_score_settings",
        "remolding_option_overrides",
        "remolding_target_profiles",
        "remolding_character_profiles",
    ),
}

_JSON_COLUMNS = {
    "remoldings": {"slots_json": "slots"},
    "game_formations": {"members_json": "members"},
    "formation_members": {
        "remolding_uids_json": "remolding_uids",
        "remolding_targets_json": "remolding_targets",
    },
    "remolding_score_settings": {"config_json": "config"},
    "remolding_target_profiles": {"targets_json": "targets"},
    "remolding_character_profiles": {
        "slot_counts_json": "slot_counts",
        "tags_json": "tags",
    },
}

_FILE_GROUPS: dict[str, tuple[str, ...]] = {
    "tactics": ("tactics/library.json", "tactics/overlay_state.json"),
    "doll_categories": ("doll_categories.json",),
    "doll_skill_cycles": ("doll_skill_cycles.json",),
    "formation_member_preferences": ("formation_member_preferences.json",),
    "formation_cycle_overlay_state": ("formation_cycle_overlay_states.json",),
    "remolding_allocation_priority": ("remolding_allocation_priorities.json",),
    "equipment_setup": ("master_data/tactic_equipment_user.json",),
}

# User-facing backup presets. Tactics have their own dedicated backup button and
# app settings are intentionally excluded from "사용자 데이터" so restoring
# owned/planner data does not unexpectedly change theme/hotkeys.
USER_BACKUP_DATASETS = tuple(
    key for key in USER_DATASET_LABELS if key not in {"tactics", "app_settings"}
)
TACTIC_BACKUP_DATASETS = ("tactics",)



# Imported archives are untrusted. Limit expansion before extracting, and
# validate manifest-selected paths separately from the ZIP member names.
_MAX_IMPORT_ENTRIES = 10_000
_MAX_IMPORT_MEMBER_BYTES = 512 * 1024 * 1024
_MAX_IMPORT_TOTAL_BYTES = 1024 * 1024 * 1024


# Windows path rules apply to user-provided archives even on Linux/macOS.
_WINDOWS_RESERVED = re.compile(r"(?i)^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$")


def _safe_import_path(root: Path, relative: object) -> Path:
    raw = str(relative or "")
    parts = raw.split("/")
    if (
        not raw or raw.startswith("/") or "\\" in raw
        or any(
            not part or part in {".", ".."} or ":" in part
            or part.endswith((" ", "."))
            or _WINDOWS_RESERVED.fullmatch(part) is not None
            or any(ord(char) < 32 for char in part)
            for part in parts
        )
    ):
        raise ValueError("ZIP에 안전하지 않은 경로가 포함되어 있습니다.")
    return root.joinpath(*parts)


def _validate_import_members(archive: zipfile.ZipFile, root: Path) -> None:
    """Reject ambiguous or dangerous members before reading or writing payloads."""
    members = archive.infolist()
    if len(members) > _MAX_IMPORT_ENTRIES:
        raise ValueError("ZIP의 파일 개수가 허용 범위를 초과했습니다.")
    total_bytes = 0
    seen: dict[str, bool] = {}
    for member in members:
        name = member.filename.rstrip("/")
        _safe_import_path(root, name)
        canonical = name.casefold()
        if canonical in seen:
            raise ValueError("ZIP에 중복 파일 경로가 포함되어 있습니다.")
        seen[canonical] = member.is_dir()
        if ((member.external_attr >> 16) & 0o170000) == 0o120000:
            raise ValueError("ZIP에 심볼릭 링크가 포함되어 있습니다.")
        total_bytes += member.file_size
        if (member.file_size > _MAX_IMPORT_MEMBER_BYTES
                or total_bytes > _MAX_IMPORT_TOTAL_BYTES):
            raise ValueError("ZIP 압축 해제 용량이 허용 범위를 초과했습니다.")
    for canonical in seen:
        parents = canonical.split("/")[:-1]
        for n in range(1, len(parents) + 1):
            prefix = "/".join(parents[:n])
            if prefix in seen and not seen[prefix]:
                raise ValueError("ZIP에 파일과 폴더 경로가 충돌합니다.")


def _extract_checked_zip(source: Path, root: Path) -> None:
    """Reject ambiguous or dangerous members before writing a single file."""
    try:
        with zipfile.ZipFile(source, "r") as archive:
            _validate_import_members(archive, root)
            archive.extractall(root)
    except (OSError, RuntimeError, EOFError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise ValueError(f"ZIP을 읽을 수 없습니다: {exc}") from exc


def _inspect_user_manifest(source: Path, root: Path) -> Any:
    """Classify an immutable ZIP snapshot without extracting its CSV payloads."""
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("manifest.json에 중복 키가 포함되어 있습니다.")
            result[key] = value
        return result

    try:
        with zipfile.ZipFile(source, "r") as archive:
            _validate_import_members(archive, root)
            try:
                info = archive.getinfo("manifest.json")
            except KeyError as exc:
                raise ValueError("manifest.json이 없는 사용자 CSV 묶음입니다.") from exc
            if info.is_dir():
                raise ValueError("manifest.json이 없는 사용자 CSV 묶음입니다.")
            return json.loads(archive.read(info).decode("utf-8"), object_pairs_hook=unique_object)
    except (OSError, RuntimeError, EOFError, UnicodeError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise ValueError(f"ZIP을 읽을 수 없습니다: {exc}") from exc


@contextmanager
def _rollback_sidecars(targets):
    """Snapshot each target and restore it if the enclosing operation fails.

    Restore via adjacent atomic writes rather than renaming from the system
    temporary directory, which may be on another Windows drive.
    """
    directory = Path(tempfile.mkdtemp(prefix="gfl2-json-rollback-"))
    preserve = False
    try:
        snapshots: dict[Path, Path | None] = {}
        for index, target in enumerate(dict.fromkeys(targets)):
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise ValueError(f"교체할 데이터 파일 경로가 올바르지 않습니다: {target}")
            if target.is_file():
                snapshot = directory / f"{index}.json"
                shutil.copy2(target, snapshot)
                snapshots[target] = snapshot
            else:
                snapshots[target] = None
        atomic_write_json(directory / "recovery.json", {
            str(target.resolve()): snapshot.name if snapshot is not None else None
            for target, snapshot in snapshots.items()
        })
        try:
            yield
        except BaseException:
            preserve = True
            rollback_errors: list[str] = []
            for target, snapshot in snapshots.items():
                try:
                    if snapshot is None:
                        target.unlink(missing_ok=True)
                    else:
                        original = snapshot.read_bytes()
                        if not target.is_file() or target.read_bytes() != original:
                            atomic_write_bytes(target, original)
                except OSError as exc:
                    rollback_errors.append(f"{target.name}: {exc}")
            if rollback_errors:
                raise RuntimeError(f"데이터 파일 복구 실패. 복구 폴더: {directory}: "
                                   + "; ".join(rollback_errors)) from None
            preserve = False
            raise
    finally:
        if not preserve:
            shutil.rmtree(directory, ignore_errors=True)


def _write_json_files_atomically(changes: dict[Path, Any | None]) -> None:
    """Roll back all affected sidecars when any single replacement fails."""
    with _rollback_sidecars(changes):
        for target, content in changes.items():
            if content is None:
                target.unlink(missing_ok=True)
            else:
                atomic_write_json(target, content, ensure_ascii=False, indent=2)


def _export_zip_atomically(root: Path, target: Path, *, compresslevel: int = 6) -> None:
    """Use a unique adjacent temporary file for concurrent export safety."""
    fd, filename = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    tmp = Path(filename)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=compresslevel) as zf:
            for file in sorted(root.rglob("*")):
                if file.is_file():
                    zf.write(file, file.relative_to(root).as_posix())
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON 파일을 읽을 수 없습니다: {path}: {exc}") from exc


def export_reference_dataset(data_dir: str | Path, key: str, path: str | Path) -> Path:
    if key not in REFERENCE_DATASET_LABELS:
        raise KeyError(key)
    reference.configure_override_root(data_dir)
    payload = reference.dataset_payload(key)
    reference.validate_dataset_payload(key, payload)
    output = {
        "schema_id": REFERENCE_EXCHANGE_SCHEMA,
        "schema_version": REFERENCE_EXCHANGE_VERSION,
        "dataset": key,
        "label": REFERENCE_DATASET_LABELS[key],
        "exported_at": _now(),
        "payload": payload,
    }
    target = Path(path)
    atomic_write_json(target, output, ensure_ascii=False, indent=2)
    return target


def import_reference_dataset(data_dir: str | Path, key: str, path: str | Path) -> Path:
    if key not in REFERENCE_DATASET_LABELS:
        raise KeyError(key)
    raw = _read_json(Path(path))
    if isinstance(raw, dict) and raw.get("schema_id") == REFERENCE_EXCHANGE_SCHEMA:
        if raw.get("dataset") != key:
            raise ValueError(f"선택한 데이터셋({key})과 파일 데이터셋({raw.get('dataset')})이 다릅니다.")
        if int(raw.get("schema_version") or 0) != REFERENCE_EXCHANGE_VERSION:
            raise ValueError("지원하지 않는 레퍼런스 교환 파일 버전입니다.")
        payload = raw.get("payload")
    else:
        # Maintainer convenience: allow a raw canonical JSON dataset as input.
        payload = raw
    reference.validate_dataset_payload(key, payload)
    meta = reference.REFERENCE_DATASETS[key]
    target = Path(data_dir) / "reference_data" / meta["filename"]
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(target, payload, ensure_ascii=False, indent=2)
    reference.configure_override_root(data_dir)
    return target


def export_all_reference_data(data_dir: str | Path, path: str | Path) -> Path:
    reference.configure_override_root(data_dir)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gfl2-reference-export-") as td:
        root = Path(td)
        datasets: list[dict[str, str]] = []
        for key, meta in reference.REFERENCE_DATASETS.items():
            payload = reference.dataset_payload(key)
            reference.validate_dataset_payload(key, payload)
            name = f"datasets/{key}.json"
            out = root / name
            out.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(out, payload, ensure_ascii=False, indent=2)
            datasets.append({"key": key, "label": meta["label"], "file": name})
        manifest = {
            "schema_id": REFERENCE_EXCHANGE_SCHEMA,
            "schema_version": REFERENCE_EXCHANGE_VERSION,
            "exported_at": _now(),
            "datasets": datasets,
        }
        atomic_write_json(root / "manifest.json", manifest, ensure_ascii=False, indent=2)
        _export_zip_atomically(root, target)
    return target


def import_all_reference_data(data_dir: str | Path, path: str | Path) -> dict[str, Path]:
    source = Path(path)
    with tempfile.TemporaryDirectory(prefix="gfl2-reference-import-") as td:
        root = Path(td)
        _extract_checked_zip(source, root)
        manifest = _read_json(root / "manifest.json")
        if not isinstance(manifest, dict) or manifest.get("schema_id") != REFERENCE_EXCHANGE_SCHEMA:
            raise ValueError("GFL2 레퍼런스 묶음 파일이 아닙니다.")
        if int(manifest.get("schema_version") or 0) != REFERENCE_EXCHANGE_VERSION:
            raise ValueError("지원하지 않는 레퍼런스 묶음 버전입니다.")
        staged: dict[str, tuple[Any, Path]] = {}
        for entry in manifest.get("datasets") or []:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("key") or "")
            rel = str(entry.get("file") or "")
            if key not in REFERENCE_DATASET_LABELS or not rel:
                continue
            file = _safe_import_path(root, rel)
            if key in staged:
                raise ValueError(f"레퍼런스 묶음에 중복 데이터셋이 있습니다: {key}")
            payload = _read_json(file)
            reference.validate_dataset_payload(key, payload)
            staged[key] = (payload, file)
        missing = sorted(set(REFERENCE_DATASET_LABELS) - set(staged) - {"account_reference"})
        if missing:
            raise ValueError("레퍼런스 묶음에 데이터셋이 누락되었습니다: " + ", ".join(missing))
        results: dict[str, Path] = {}
        out_root = Path(data_dir) / "reference_data"
        out_root.mkdir(parents=True, exist_ok=True)
        changes = {
            out_root / reference.REFERENCE_DATASETS[key]["filename"]: payload
            for key, (payload, _file) in staged.items()
        }
        _write_json_files_atomically(changes)
        results = {
            key: out_root / reference.REFERENCE_DATASETS[key]["filename"]
            for key in staged
        }
    reference.configure_override_root(data_dir)
    return results


def _export_table_rows(repo: Repository, table: str) -> list[dict[str, Any]]:
    rows = repo.rows(table)
    mapping = _JSON_COLUMNS.get(table, {})
    out: list[dict[str, Any]] = []
    for source in rows:
        row = dict(source)
        for db_name, public_name in mapping.items():
            if db_name in row:
                try:
                    row[public_name] = json.loads(row.pop(db_name))
                except (TypeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"{table}.{db_name} JSON 데이터가 손상되었습니다.") from exc
        out.append(row)
    return out


def _table_columns(repo: Repository, table: str) -> set[str]:
    return {str(row[1]) for row in repo.con.execute(f'PRAGMA table_info("{table}")')}


def _validate_table_rows(repo: Repository, table: str, rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"{table} 데이터는 객체 배열이어야 합니다.")
    db_columns = _table_columns(repo, table)
    mapping = _JSON_COLUMNS.get(table, {})
    public_columns = (db_columns - set(mapping)) | set(mapping.values())
    normalized: list[dict[str, Any]] = []
    for index, source in enumerate(rows):
        if set(source) != public_columns:
            missing = sorted(public_columns - set(source))
            extra = sorted(set(source) - public_columns)
            raise ValueError(f"{table} {index + 1}행 컬럼 불일치: 누락={missing}, 추가={extra}")
        normalized.append(dict(source))
    return normalized


def _insert_table_rows(repo: Repository, table: str, rows: list[dict[str, Any]]) -> None:
    db_columns = _table_columns(repo, table)
    mapping = _JSON_COLUMNS.get(table, {})
    for source in rows:
        row = dict(source)
        for db_name, public_name in mapping.items():
            if public_name in row:
                row[db_name] = json.dumps(row.pop(public_name), ensure_ascii=False)
        columns = [name for name in row if name in db_columns]
        quoted = ",".join(f'"{name}"' for name in columns)
        placeholders = ",".join("?" for _ in columns)
        repo.con.execute(
            f'INSERT OR REPLACE INTO "{table}" ({quoted}) VALUES ({placeholders})',
            tuple(row[name] for name in columns),
        )


def _file_group_payload(repo: Repository, key: str) -> dict[str, Any]:
    data_dir = repo.path.parent
    files: dict[str, Any] = {}
    for rel in _FILE_GROUPS[key]:
        path = data_dir / rel
        files[rel] = _read_json(path) if path.is_file() else None
    return {"files": files}


def _validate_file_group_payload(key: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("files"), dict):
        raise ValueError(f"{key} 파일 데이터 형식이 올바르지 않습니다.")
    expected = set(_FILE_GROUPS[key])
    actual = set(payload["files"])
    if actual != expected:
        raise ValueError(f"{key} 파일 목록 불일치: expected={sorted(expected)}, actual={sorted(actual)}")
    return dict(payload)


def user_dataset_payload(repo: Repository, key: str, *, settings_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if key in _DB_GROUPS:
        return {"tables": {table: _export_table_rows(repo, table) for table in _DB_GROUPS[key]}}
    if key in _FILE_GROUPS:
        return _file_group_payload(repo, key)
    if key == "app_settings":
        return {"settings": dict(settings_payload or {})}
    raise KeyError(key)


def _require_user_exchange_ready(repo: Repository, *, restoring: bool = False) -> None:
    """Never copy a mixed DB/sidecar snapshot or overwrite pending recovery."""
    from .data_backup import pending_restore_info
    from .integrated_apply_recovery import ACCOUNT_JOURNAL_NAME, JOURNAL_NAME
    root = repo.path.parent
    for name in (ACCOUNT_JOURNAL_NAME, JOURNAL_NAME):
        marker = root / name
        if marker.exists() or marker.is_symlink():
            raise RuntimeError("이전 데이터 복구를 완료한 후 백업 또는 복원하세요.")
    if restoring and pending_restore_info(root) is not None:
        raise ValueError("예약된 전체 복원을 먼저 처리하세요.")


@exclusive_data_operation("repo", attribute="path", parent=True)
def export_user_dataset(
    repo: Repository,
    key: str,
    path: str | Path,
    *,
    settings_payload: dict[str, Any] | None = None,
) -> Path:
    _require_user_exchange_ready(repo)
    if key not in USER_DATASET_LABELS:
        raise KeyError(key)
    output = {
        "schema_id": USER_EXCHANGE_SCHEMA,
        "schema_version": USER_EXCHANGE_VERSION,
        "dataset": key,
        "label": USER_DATASET_LABELS[key],
        "exported_at": _now(),
        "payload": user_dataset_payload(repo, key, settings_payload=settings_payload),
    }
    target = Path(path)
    atomic_write_json(target, output, ensure_ascii=False, indent=2)
    return target


def _read_user_dataset_file(repo: Repository, expected_key: str, path: Path) -> dict[str, Any]:
    raw = _read_json(path)
    if not isinstance(raw, dict) or raw.get("schema_id") != USER_EXCHANGE_SCHEMA:
        raise ValueError("GFL2 사용자 데이터 교환 파일이 아닙니다.")
    if int(raw.get("schema_version") or 0) != USER_EXCHANGE_VERSION:
        raise ValueError("지원하지 않는 사용자 데이터 교환 파일 버전입니다.")
    if raw.get("dataset") != expected_key:
        raise ValueError(f"선택한 데이터셋({expected_key})과 파일 데이터셋({raw.get('dataset')})이 다릅니다.")
    payload = raw.get("payload")
    return _validate_user_payload(repo, expected_key, payload)


def _validate_user_payload(repo: Repository, key: str, payload: Any) -> dict[str, Any]:
    if key in _DB_GROUPS:
        if not isinstance(payload, dict) or not isinstance(payload.get("tables"), dict):
            raise ValueError(f"{key} 테이블 데이터 형식이 올바르지 않습니다.")
        tables = payload["tables"]
        if set(tables) != set(_DB_GROUPS[key]):
            raise ValueError(f"{key} 테이블 목록이 올바르지 않습니다.")
        return {"tables": {table: _validate_table_rows(repo, table, tables[table]) for table in _DB_GROUPS[key]}}
    if key in _FILE_GROUPS:
        return _validate_file_group_payload(key, payload)
    if key == "app_settings":
        if not isinstance(payload, dict) or not isinstance(payload.get("settings"), dict):
            raise ValueError("프로그램 설정 데이터 형식이 올바르지 않습니다.")
        return {"settings": dict(payload["settings"])}
    raise KeyError(key)


def _apply_user_payload(repo: Repository, key: str, payload: dict[str, Any], *, replace: bool) -> None:
    if key in _DB_GROUPS:
        tables = _DB_GROUPS[key]
        with repo.transaction():
            if replace:
                for table in reversed(tables):
                    repo.con.execute(f'DELETE FROM "{table}"')
            for table in tables:
                _insert_table_rows(repo, table, payload["tables"][table])
        return
    if key in _FILE_GROUPS:
        data_dir = repo.path.parent
        changes = {
            data_dir / rel: content
            for rel, content in payload["files"].items()
            if replace or content is not None
        }
        _write_json_files_atomically(changes)
        return
    if key == "app_settings":
        return
    raise KeyError(key)


@exclusive_data_operation("repo", attribute="path", parent=True)
def import_user_dataset(
    repo: Repository,
    key: str,
    path: str | Path,
    *,
    replace: bool = True,
) -> dict[str, Any]:
    _require_user_exchange_ready(repo, restoring=True)
    payload = _read_user_dataset_file(repo, key, Path(path))
    _apply_user_payload(repo, key, payload, replace=replace)
    return payload


def _normalized_user_bundle_keys(keys: Any) -> tuple[str, ...]:
    if keys is None:
        return tuple(USER_DATASET_LABELS)
    result: list[str] = []
    for raw in keys:
        key = str(raw)
        if key not in USER_DATASET_LABELS:
            raise KeyError(key)
        if key not in result:
            result.append(key)
    if not result:
        raise ValueError("백업할 사용자 데이터가 없습니다.")
    return tuple(result)


@exclusive_data_operation("repo", attribute="path", parent=True)
def export_user_data_bundle(
    repo: Repository,
    path: str | Path,
    *,
    keys: Any = None,
    settings_payload: dict[str, Any] | None = None,
) -> Path:
    _require_user_exchange_ready(repo)
    selected = _normalized_user_bundle_keys(keys)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gfl2-user-export-") as td:
        root = Path(td)
        datasets = []
        with repo.read_transaction():
            for key in selected:
                label = USER_DATASET_LABELS[key]
                payload = user_dataset_payload(repo, key, settings_payload=settings_payload)
                rel = f"datasets/{key}.json"
                file = root / rel
                file.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_json(file, payload, ensure_ascii=False, indent=2)
                datasets.append({"key": key, "label": label, "file": rel})
        manifest = {
            "schema_id": USER_EXCHANGE_SCHEMA,
            "schema_version": USER_EXCHANGE_VERSION,
            "exported_at": _now(),
            "datasets": datasets,
        }
        atomic_write_json(root / "manifest.json", manifest, ensure_ascii=False, indent=2)
        _export_zip_atomically(root, target)
    return target


@exclusive_data_operation("repo", attribute="path", parent=True)
def import_user_data_bundle(
    repo: Repository,
    path: str | Path,
    *,
    keys: Any = None,
    replace: bool = True,
) -> dict[str, dict[str, Any]]:
    _require_user_exchange_ready(repo, restoring=True)
    selected = _normalized_user_bundle_keys(keys)
    selected_set = set(selected)
    source = Path(path)
    with tempfile.TemporaryDirectory(prefix="gfl2-user-import-") as td:
        root = Path(td)
        _extract_checked_zip(source, root)
        manifest = _read_json(root / "manifest.json")
        if not isinstance(manifest, dict) or manifest.get("schema_id") != USER_EXCHANGE_SCHEMA:
            raise ValueError("GFL2 사용자 데이터 묶음이 아닙니다.")
        if int(manifest.get("schema_version") or 0) != USER_EXCHANGE_VERSION:
            raise ValueError("지원하지 않는 사용자 데이터 묶음 버전입니다.")
        staged: dict[str, dict[str, Any]] = {}
        for entry in manifest.get("datasets") or []:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("key") or "")
            rel = str(entry.get("file") or "")
            if key not in selected_set or not rel:
                continue
            if key in staged:
                raise ValueError(f"사용자 묶음에 중복 데이터셋이 있습니다: {key}")
            staged[key] = _validate_user_payload(repo, key, _read_json(_safe_import_path(root, rel)))
        missing = sorted(selected_set - set(staged))
        # v2 releases did not have account_captures. A legacy full/user backup
        # must stay restorable; absence is not evidence of zero-owned records.
        if missing == ["account_captures"] and len(selected_set) > 1:
            staged["account_captures"] = {"tables": {"account_captures": []}}
            missing = []
        if missing:
            raise ValueError("선택한 백업 데이터가 ZIP에 누락되었습니다: " + ", ".join(missing))

        db_keys = [key for key in selected if key in _DB_GROUPS]
        file_keys = [key for key in selected if key in _FILE_GROUPS]
        target_tables = {table for key in db_keys for table in _DB_GROUPS[key]}
        delete_order = [
            "account_captures", "formation_members", "remolding_pattern_slots",
            "remolding_option_overrides", "remolding_score_settings",
            "remolding_target_profiles", "remolding_character_profiles",
            "formation_plans", "remolding_patterns", "dolls", "remoldings", "game_formations",
        ]

        # Copy old file-group sidecars before starting any DB or filesystem
        # mutations. If a later JSON write or database commit fails, put both
        # the tables and the sidecars back instead of leaving a mixed import.
        targets: list[Path] = []
        for key in file_keys:
            for rel, content in staged[key]["files"].items():
                if replace or content is not None:
                    target = repo.path.parent / rel
                    if target not in targets:
                        targets.append(target)
        with _rollback_sidecars(targets), repo.transaction(immediate=True):
            if replace:
                for table in delete_order:
                    if table in target_tables:
                        repo.con.execute(f'DELETE FROM "{table}"')
            for key in db_keys:
                for table in _DB_GROUPS[key]:
                    _insert_table_rows(repo, table, staged[key]["tables"][table])
            for key in file_keys:
                _apply_user_payload(repo, key, staged[key], replace=replace)
        return staged


def export_all_user_data(
    repo: Repository,
    path: str | Path,
    *,
    settings_payload: dict[str, Any] | None = None,
) -> Path:
    return export_user_data_bundle(
        repo, path, keys=tuple(USER_DATASET_LABELS), settings_payload=settings_payload
    )


def import_all_user_data(
    repo: Repository,
    path: str | Path,
    *,
    replace: bool = True,
) -> dict[str, dict[str, Any]]:
    return import_user_data_bundle(repo, path, keys=tuple(USER_DATASET_LABELS), replace=replace)


# ---- External CSV interchange ----------------------------------------------------


def export_dolls_csv(repo: Repository, path: str | Path) -> int:
    rows = repo.con.execute(
        "SELECT doll_id,name,level,rank,favorite FROM dolls ORDER BY doll_id"
    ).fetchall()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with atomic_text_writer(target, encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["doll_id", "name", "level", "rank", "favorite"])
        writer.writeheader()
        writer.writerows(dict(row) for row in rows)
    return len(rows)


def import_dolls_csv(repo: Repository, path: str | Path, *, replace: bool = True) -> int:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"doll_id", "level", "rank"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError("인형 CSV에는 doll_id, level, rank 컬럼이 필요합니다.")
        rows = list(reader)
    names = reference.dolls()
    program_names = {
        did: str(row.get("name_ko") or "") for did, row in reference.program_dolls().items()
    }
    now = utc_now()
    # The external account backup has no favorite or portrait columns.
    # Preserve user-selected favorites and illustrations across account syncs.
    local_state = {
        int(r["doll_id"]): dict(r)
        for r in repo.con.execute("SELECT doll_id,name,favorite,illustration_path FROM dolls")
    }
    validated: list[tuple[Any, ...]] = []
    seen: set[int] = set()
    for index, row in enumerate(rows, 2):
        try:
            did = int(row["doll_id"])
            level = int(row["level"])
            rank = int(row["rank"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"인형 CSV {index}행의 ID/레벨/돌파 수치가 올바르지 않습니다.") from exc
        if did <= 0 or level < 0 or rank < 0 or did in seen:
            raise ValueError(f"인형 CSV {index}행의 ID/레벨/돌파 수치가 잘못되었거나 중복되었습니다.")
        seen.add(did)
        local = local_state.get(did, {})
        fav_text = row.get("favorite")
        favorite = (
            int(local.get("favorite") or 0)
            if fav_text is None or not str(fav_text).strip()
            else 1 if str(fav_text).strip().lower() in {"1", "true"} else 0
        )
        validated.append((
            did,
            str(row.get("name") or program_names.get(did) or names.get(did) or local.get("name") or did),
            level, rank, local.get("illustration_path"), favorite, now,
        ))
    with repo.transaction():
        if replace:
            repo.con.execute("DELETE FROM dolls")
        repo.con.executemany(
            """INSERT INTO dolls(doll_id,name,level,rank,illustration_path,favorite,updated_at)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(doll_id) DO UPDATE SET
               name=excluded.name, level=excluded.level, rank=excluded.rank,
               illustration_path=excluded.illustration_path, favorite=excluded.favorite,
               updated_at=excluded.updated_at""",
            validated,
        )
    return len(rows)


def import_remoldings_csv(repo: Repository, path: str | Path, *, replace: bool = True) -> int:
    from .remolding_csv import REMOLDING_CSV_FIELDS
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(REMOLDING_CSV_FIELDS).issubset(set(reader.fieldnames or [])):
            raise ValueError("리몰딩 CSV에는 uid, stat1, stat2, stat3 컬럼이 필요합니다.")
        rows = list(reader)
    records: list[Remolding] = []
    for index, row in enumerate(rows, 1):
        uid = str(row.get("uid") or "").strip()
        if uid.startswith("U"):
            uid = uid[1:]
        if not uid:
            raise ValueError(f"리몰딩 CSV {index}행의 uid가 비어 있습니다.")
        tokens = []
        for field in ("stat1", "stat2", "stat3"):
            tokens.extend(str(row.get(field) or "").split())
        try:
            raw = bytes(int(token, 16) for token in tokens)
        except ValueError as exc:
            raise ValueError(f"리몰딩 CSV {index}행의 옵션 코드가 16진수가 아닙니다.") from exc
        try:
            rid = int(uid)
        except ValueError:
            rid = 900_000_000 + index
        records.append(Remolding(uid=uid, remolding_id=rid, raw_contents_hex=raw.hex(" "), slots=decode_remolding_contents(raw)))
    if replace:
        repo.replace_remoldings(records)
    else:
        repo.merge_remoldings(records)
    return len(records)


def export_formations_csv(repo: Repository, path: str | Path) -> int:
    rows = repo.rows("game_formations")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with atomic_text_writer(target, encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["formation_name", "position", "doll_id", "doll_name"])
        writer.writeheader()
        count = 0
        for row in rows:
            members = json.loads(str(row.get("members_json") or "[]"))
            if not members:
                writer.writerow({"formation_name": row.get("name"), "position": 0, "doll_id": "", "doll_name": ""})
                count += 1
                continue
            for pos, member in enumerate(members, 1):
                writer.writerow({
                    "formation_name": row.get("name"), "position": member.get("position", pos),
                    "doll_id": member.get("doll_id"), "doll_name": member.get("doll_name") or "",
                })
                count += 1
    return count


def import_formations_csv(repo: Repository, path: str | Path, *, replace: bool = True) -> int:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"formation_name", "position", "doll_id"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError("제대 CSV에는 formation_name, position, doll_id 컬럼이 필요합니다.")
        rows = list(reader)
    grouped: dict[str, list[tuple[int, FormationMember]]] = {}
    names = reference.dolls()
    for row in rows:
        name = str(row.get("formation_name") or "").strip() or "이름 없는 제대"
        did_text = str(row.get("doll_id") or "").strip()
        if not did_text:
            grouped.setdefault(name, [])
            continue
        did = int(did_text)
        pos = int(row.get("position") or 0)
        grouped.setdefault(name, []).append((pos, FormationMember(did, str(row.get("doll_name") or names.get(did) or did))))
    records = [GameFormation(name, [m for _, m in sorted(items, key=lambda x: x[0])]) for name, items in grouped.items()]
    with repo.transaction():
        if replace:
            repo.replace_game_formations(records)
        else:
            repo.merge_game_formations(records)
        # Explicit gaps in a CSV are meaningful. Keep the legacy contiguous
        # representation, but do not collapse a valid sparse layout on export/import.
        for name, items in grouped.items():
            positions = sorted(pos for pos, member in items if member.doll_id > 0)
            if positions == list(range(1, len(positions)+1)):
                continue
            if any(not 1 <= pos <= 6 for pos in positions) or len(positions) != len(set(positions)):
                # Earlier CSV versions did not promise valid slot numbers.
                continue
            game = repo.con.execute('SELECT id,members_json FROM game_formations WHERE name=?',(name,)).fetchone()
            members = json.loads(game['members_json'])
            for member, position in zip(members, positions):
                member['position'] = position
            repo.con.execute('UPDATE game_formations SET members_json=? WHERE id=?',
                             (json.dumps(members, ensure_ascii=False), game['id']))
    return len(records)


def _parse_id_list(value: Any) -> list[int]:
    out: list[int] = []
    for token in str(value or "").replace(",", " ").split():
        try:
            number = int(token)
        except ValueError:
            continue
        if number > 0 and number not in out:
            out.append(number)
    return out


def _equipment_sidecar_from_csv_files(equipment_path: Path, weapons_path: Path) -> dict[str, Any]:
    dolls: dict[str, dict[str, Any]] = {}
    weapons: dict[str, dict[str, Any]] = {}
    if equipment_path.is_file():
        with equipment_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"doll_id", "weapon_uid", "fixed_key_ids", "common_key_ids", "expansion_key_ids"}
            if not required.issubset(set(reader.fieldnames or [])):
                raise ValueError("장비 CSV에는 doll_id/weapon_uid/fixed_key_ids/common_key_ids/expansion_key_ids 컬럼이 필요합니다.")
            for index, row in enumerate(reader, 2):
                try:
                    doll_id = int(row.get("doll_id") or 0)
                    weapon_uid = int(row.get("weapon_uid") or 0)
                except ValueError as exc:
                    raise ValueError(f"equipment_dolls.csv {index}행의 ID가 숫자가 아닙니다.") from exc
                if doll_id <= 0:
                    continue
                dolls[str(doll_id)] = {
                    "weapon_uid": max(0, weapon_uid),
                    "fixed_key_ids": _parse_id_list(row.get("fixed_key_ids")),
                    "common_key_ids": _parse_id_list(row.get("common_key_ids")),
                    "common_key_uids": _parse_id_list(row.get("common_key_uids")),
                    "expansion_key_ids": _parse_id_list(row.get("expansion_key_ids")),
                }
    if weapons_path.is_file():
        with weapons_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"uid", "item_id", "level", "rank"}
            if not required.issubset(set(reader.fieldnames or [])):
                raise ValueError("무기 CSV에는 uid/item_id/level/rank 컬럼이 필요합니다.")
            for index, row in enumerate(reader, 2):
                try:
                    uid = int(row.get("uid") or 0)
                    item_id = int(row.get("item_id") or 0)
                    level = int(row.get("level") or 0)
                    rank = int(row.get("rank") or 0)
                    equipped_doll_id = int(row.get("equipped_doll_id") or 0)
                except ValueError as exc:
                    raise ValueError(f"weapons.csv {index}행의 숫자 필드가 올바르지 않습니다.") from exc
                if uid <= 0:
                    continue
                candidates = _parse_id_list(row.get("item_id_candidates"))
                if item_id > 0 and item_id not in candidates:
                    candidates.insert(0, item_id)
                weapons[str(uid)] = {
                    "uid": uid, "item_id": max(0, item_id), "item_id_candidates": candidates,
                    "level": max(0, level), "rank": max(0, rank),
                    "equipped_doll_id": max(0, equipped_doll_id),
                }
    return {"schema": 1, "dolls": dolls, "weapons_by_uid": weapons}


def import_equipment_sidecar_csvs(
    repo: Repository,
    *,
    equipment_path: str | Path | None = None,
    weapons_path: str | Path | None = None,
    replace: bool = True,
) -> dict[str, int]:
    """Import equipment/key and weapon CSV sidecars produced by auxiliary tools.

    Only the components explicitly supplied are replaced. This prevents a user
    from accidentally wiping weapon data when importing only the doll/key CSV,
    or vice versa. In merge mode, imported rows are merged by their stable IDs.
    """
    equipment_file = Path(equipment_path) if equipment_path else None
    weapons_file = Path(weapons_path) if weapons_path else None
    if equipment_file is None and weapons_file is None:
        raise ValueError("가져올 장비/키 또는 무기 CSV가 없습니다.")

    missing = Path("__gfl2_missing_sidecar__.csv")
    parsed = _equipment_sidecar_from_csv_files(
        equipment_file if equipment_file is not None else missing,
        weapons_file if weapons_file is not None else missing,
    )

    target = repo.path.parent / "master_data" / "tactic_equipment_user.json"
    current: dict[str, Any] = {"schema": 1, "dolls": {}, "weapons_by_uid": {}}
    if target.is_file():
        raw = _read_json(target)
        if isinstance(raw, dict) and int(raw.get("schema") or 0) == 1:
            current = raw

    current_dolls = dict(current.get("dolls") or {})
    current_weapons = dict(current.get("weapons_by_uid") or {})
    imported_dolls = dict(parsed.get("dolls") or {})
    imported_weapons = dict(parsed.get("weapons_by_uid") or {})

    if equipment_file is not None:
        dolls = imported_dolls if replace else {**current_dolls, **imported_dolls}
    else:
        dolls = current_dolls
    if weapons_file is not None:
        weapons = imported_weapons if replace else {**current_weapons, **imported_weapons}
    else:
        weapons = current_weapons

    # Preserve optional full-account holdings when only equipment/weapon CSVs
    # are imported. These files are not represented in the two CSV sidecars.
    payload = {**current, "schema": 1, "dolls": dolls, "weapons_by_uid": weapons}
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(target, payload, ensure_ascii=False, indent=2)
    return {"equipment_dolls": len(imported_dolls), "weapons": len(imported_weapons)}


def _export_equipment_sidecar_csv(payload: dict[str, Any], root: Path) -> None:
    dolls = dict(payload.get("dolls") or {})
    with (root / "equipment_dolls.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["doll_id", "weapon_uid", "fixed_key_ids", "common_key_ids", "common_key_uids", "expansion_key_ids"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for doll_id, raw in sorted(dolls.items(), key=lambda item: int(item[0]) if str(item[0]).isdigit() else 0):
            row = dict(raw) if isinstance(raw, dict) else {}
            writer.writerow({
                "doll_id": doll_id,
                "weapon_uid": int(row.get("weapon_uid") or 0),
                "fixed_key_ids": " ".join(map(str, row.get("fixed_key_ids") or [])),
                "common_key_ids": " ".join(map(str, row.get("common_key_ids") or [])),
                "common_key_uids": " ".join(map(str, row.get("common_key_uids") or [])),
                "expansion_key_ids": " ".join(map(str, row.get("expansion_key_ids") or [])),
            })
    weapons = dict(payload.get("weapons_by_uid") or {})
    with (root / "weapons.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["uid", "item_id", "item_id_candidates", "level", "rank", "equipped_doll_id"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for uid, raw in sorted(weapons.items(), key=lambda item: int(item[0]) if str(item[0]).isdigit() else 0):
            row = dict(raw) if isinstance(raw, dict) else {}
            writer.writerow({
                "uid": int(row.get("uid") or uid or 0),
                "item_id": int(row.get("item_id") or 0),
                "item_id_candidates": " ".join(map(str, row.get("item_id_candidates") or [])),
                "level": int(row.get("level") or 0),
                "rank": int(row.get("rank") or 0),
                "equipped_doll_id": int(row.get("equipped_doll_id") or 0),
            })


@exclusive_data_operation("repo", attribute="path", parent=True)
def export_user_csv_bundle(repo: Repository, path: str | Path) -> Path:
    recover_account(repo)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gfl2-user-csv-") as td:
        root = Path(td)
        export_dolls_csv(repo, root / "dolls.csv")
        export_remoldings_csv(repo, root / "remoldings.csv")
        export_formations_csv(repo, root / "formations.csv")
        equipment = repo.path.parent / "master_data" / "tactic_equipment_user.json"
        if equipment.is_file():
            payload = _read_json(equipment)
            shutil.copy2(equipment, root / "equipment_user.json")
            _export_equipment_sidecar_csv(payload, root)
            export_optional_account_inventory(payload, root)
        write_extension(repo, root)
        manifest = {
            "schema_id": "gfl2-user-csv-backup", "schema_version": 1, "exported_at": _now(),
            "files": [p.name for p in root.iterdir() if p.is_file()],
        }
        if (root / STATUS_FILE).is_file():
            manifest["account_csv_schema"] = CSV_SCHEMA
            manifest["account_csv_files"] = sorted(
                path.name for path in root.iterdir() if path.name in OPTIONAL_FILES
            )
        atomic_write_json(root / "manifest.json", manifest, ensure_ascii=False, indent=2)
        _export_zip_atomically(root, target)
    return target


@exclusive_data_operation("repo", attribute="path", parent=True)
def import_user_csv_bundle(repo: Repository, path: str | Path, *, replace: bool = True) -> dict[str, int]:
    """Import the external CSV bundle, retaining optional account inventories.

    All CSVs and equipment projections are validated before changing SQLite.
    Multiple DB imports then run inside one transaction, so a malformed later
    file cannot leave only a partially imported owned roster. User equipment
    JSON is written only after the DB imports have succeeded.
    """
    from .data_backup import pending_restore_info
    if pending_restore_info(repo.path.parent):
        raise ValueError("전체 백업 복원을 완료한 후 가져오세요.")
    recover_account(repo)
    with tempfile.TemporaryDirectory(prefix="gfl2-user-csv-import-") as td:
        root = Path(td)
        # The contract check and the later V35 read must refer to the same
        # archive, even if the caller replaces the selected file meanwhile.
        snapshot = root / "source.zip"
        extracted = root / "extracted"
        extracted.mkdir()
        try:
            with Path(path).open("rb") as source, snapshot.open("wb") as dest:
                # Bound compressed input as well as the existing expansion limit.
                remaining = _MAX_IMPORT_TOTAL_BYTES + 16 * 1024 * 1024
                while chunk := source.read(1024 * 1024):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError("사용자 CSV ZIP 크기 제한을 초과했습니다.")
                    dest.write(chunk)
        except OSError as exc:
            raise ValueError(f"ZIP을 읽을 수 없습니다: {exc}") from exc
        root = extracted
        manifest = _inspect_user_manifest(snapshot, root)
        if not isinstance(manifest, dict):
            raise ValueError("사용자 CSV 묶음 manifest 형식이 올바르지 않습니다.")
        schema_id = str(manifest.get("schema_id") or "")
        if schema_id not in {"gfl2-user-csv-backup", "gfl2-user-csv-bundle"}:
            raise ValueError("지원하는 보조 툴 사용자 CSV 묶음이 아닙니다.")
        if int(manifest.get("schema_version") or 0) != 1:
            raise ValueError("지원하지 않는 사용자 CSV 묶음 버전입니다.")

        if str(manifest.get("export_reason") or "") in {"login_sync_incomplete", "cancelled_partial"}:
            raise ValueError("미완료 캡처는 전체 계정 백업으로 가져올 수 없습니다.")

        if "account_data_contract" in manifest:
            from .account_v35 import CONTRACT, import_v35
            if type(manifest["account_data_contract"]) is not int or manifest["account_data_contract"] not in (35, CONTRACT):
                raise ValueError("지원하지 않는 Exporter 계정 데이터 계약입니다.")
            return import_v35(repo, snapshot, replace=replace)

        # Only legacy bundles need CSV files on disk. V35 validates every
        # declared member directly from the same immutable snapshot.
        _extract_checked_zip(snapshot, root)
        required = ("dolls.csv", "remoldings.csv", "formations.csv")
        missing = [name for name in required if not (root / name).is_file()]
        if missing:
            raise ValueError("사용자 CSV 묶음에 필수 파일이 없습니다: " + ", ".join(missing))

        # Account CSV manifest is explicit: missing or extra capture files are
        # rejected before touching SQLite. Old 8-CSV bundles have no such key.
        declared = manifest.get("account_csv_files")
        if declared is not None or "account_csv_schema" in manifest:
            if (type(manifest.get("account_csv_schema")) is not int
                    or manifest["account_csv_schema"] != CSV_SCHEMA
                    or not isinstance(declared, list)
                    or len(set(map(str, declared))) != len(declared)
                    or any(not isinstance(name, str) or name not in OPTIONAL_FILES for name in declared)):
                raise ValueError("계정 CSV 목록 또는 형식 버전이 올바르지 않습니다.")
            found = {path.name for path in root.iterdir() if path.name in OPTIONAL_FILES}
            if set(declared) != found:
                raise ValueError("manifest의 계정 CSV 목록이 실제 파일과 다릅니다.")
        extension_document = prepare_extension(root)
        import hashlib
        digest = hashlib.sha256()
        with snapshot.open("rb") as archive_stream:
            for chunk in iter(lambda: archive_stream.read(1024 * 1024), b""):
                digest.update(chunk)
        archive_hash = digest.hexdigest()

        # Parse the optional datasets *before* changing any local user state.
        # The source table does not currently provide item names or a reliable
        # packed-attachment stat decoder, so retain IDs/raw fields as supplied.
        supplemental = read_optional_account_inventory(root)
        eq = root / "equipment_user.json"
        equipment_csv = root / "equipment_dolls.csv"
        weapons_csv = root / "weapons.csv"
        payload: dict[str, Any] | None = None
        if eq.is_file():
            raw = _read_json(eq)
            if not isinstance(raw, dict) or int(raw.get("schema") or 0) != 1:
                raise ValueError("장비/키 sidecar 형식이 올바르지 않습니다.")
            if not all(isinstance(raw.get(k, {}), dict) for k in ("dolls", "weapons_by_uid")):
                raise ValueError("장비/키 sidecar 항목은 객체여야 합니다.")
            payload = dict(raw)
        elif equipment_csv.is_file() or weapons_csv.is_file():
            payload = _equipment_sidecar_from_csv_files(equipment_csv, weapons_csv)
        if payload is not None or supplemental:
            payload = dict(payload or {"schema": 1, "dolls": {}, "weapons_by_uid": {}})
            # The separately exported CSV files are the authoritative source
            # for optional raw inventory when both copies are present.
            payload.update(supplemental)
            target = repo.path.parent / "master_data" / "tactic_equipment_user.json"
            current = {}
            if target.is_file():
                old = _read_json(target)
                if isinstance(old, dict) and int(old.get("schema") or 0) == 1:
                    current = old
            if not replace:
                merged = {**current, "schema": 1}
                for key in ("dolls", "weapons_by_uid", "attachments_by_uid", "common_keys_by_uid", "items_by_id"):
                    if key in payload:
                        merged[key] = {**dict(current.get(key) or {}), **dict(payload.get(key) or {})}
                payload = merged
            else:
                # If no equipment records were supplied, preserve them; the
                # caller may be importing only the optional account CSVs.
                if not eq.is_file() and not equipment_csv.is_file() and not weapons_csv.is_file():
                    for key in ("dolls", "weapons_by_uid"):
                        payload[key] = dict(current.get(key) or {})
                payload = {
                    "schema": 1,
                    **{k: dict(payload.get(k) or {}) for k in (
                        "dolls", "weapons_by_uid", "attachments_by_uid",
                        "common_keys_by_uid", "items_by_id", "v35_snapshot",
                    ) if k in payload},
                }

        results = {"dolls": 0, "remoldings": 0, "formations": 0, "equipment_dolls": 0, "weapons": 0}
        if payload is not None:
            results["equipment_dolls"] = len(payload.get("dolls") or {})
            results["weapons"] = len(payload.get("weapons_by_uid") or {})
            for key in ("attachments_by_uid", "common_keys_by_uid", "items_by_id"):
                if key in payload:
                    results[key] = len(payload[key])

        # Commit the SQLite changes and sidecar with a shared recovery journal.
        with account_import_transaction(repo, payload, atomic_write_json):
            results["dolls"] = import_dolls_csv(repo, root / "dolls.csv", replace=replace)
            results["remoldings"] = import_remoldings_csv(repo, root / "remoldings.csv", replace=replace)
            results["formations"] = import_formations_csv(repo, root / "formations.csv", replace=replace)
            if replace:
                save_import(
                    repo, extension_document, source_sha256=archive_hash,
                    source_schema=f"{schema_id}/{manifest['schema_version']}",
                )
        return results


# These granular helpers remain part of the import/export service API for CLI/tests
# and older integrations, even though the main GUI now exposes only four backup
# scopes. Keeping explicit references prevents them from being mistaken for dead
# code by the release audit.
_GRANULAR_COMPAT_API = (
    export_reference_dataset,
    import_reference_dataset,
    export_user_dataset,
    import_user_dataset,
    import_equipment_sidecar_csvs,
)
