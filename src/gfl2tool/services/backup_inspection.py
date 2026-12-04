from __future__ import annotations

import json
import zipfile
from pathlib import Path

from .data_backup import MANIFEST_NAME as FULL_BACKUP_MANIFEST, PROGRAM_MANIFEST_NAME
from .data_exchange import USER_DATASET_LABELS, USER_EXCHANGE_SCHEMA


def inspect_backup_manifest(path: str | Path) -> tuple[str, dict]:
    # Inspect manifest metadata without extracting the archive. An archive
    # can claim an unbounded uncompressed manifest even when ZIP is small.
    limit = 2 * 1024 * 1024
    try:
        with zipfile.ZipFile(path, "r") as zf:
            for name, kind in ((FULL_BACKUP_MANIFEST, "full"),
                               (PROGRAM_MANIFEST_NAME, "program"),
                               ("manifest.json", "manifest")):
                try:
                    info = zf.getinfo(name)
                except KeyError:
                    continue
                if sum(entry.filename == name for entry in zf.infolist()) != 1:
                    raise ValueError("백업 ZIP에 중복 manifest가 있습니다.")
                if info.file_size > limit:
                    raise ValueError("백업 ZIP의 manifest 파일 크기가 비정상적으로 큽니다.")
                with zf.open(info) as handle:
                    raw = handle.read(limit + 1)
                if len(raw) > limit:
                    raise ValueError("백업 ZIP의 manifest 파일이 너무 큽니다.")
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("백업 manifest의 형식이 올바르지 않습니다.")
                return kind, payload
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile,
            UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"백업 ZIP을 읽을 수 없습니다: {exc}") from exc
    raise ValueError("지원하는 GF2Tools 백업 형식을 찾지 못했습니다.")


def backup_restore_route(path: str | Path) -> tuple[str, tuple[str, ...]]:
    """Classify only; actual import/restore still performs full validation."""
    kind, manifest = inspect_backup_manifest(path)
    if kind in ("full", "program"):
        return kind, ()
    schema_id = manifest.get("schema_id")
    if schema_id in ("gfl2-user-csv-backup", "gfl2-user-csv-bundle"):
        return "csv", ()
    if schema_id != USER_EXCHANGE_SCHEMA:
        raise ValueError("지원하는 GF2Tools 사용자/택틱 백업이 아닙니다.")
    entries = manifest.get("datasets")
    if not isinstance(entries, list):
        raise ValueError("백업 데이터 목록의 형식이 올바르지 않습니다.")
    keys = tuple(dict.fromkeys(
        entry["key"] for entry in entries if isinstance(entry, dict)
        and isinstance(entry.get("key"), str) and entry["key"] in USER_DATASET_LABELS
        and entry["key"] != "app_settings"
    ))
    if not keys:
        raise ValueError("복원할 사용자 데이터가 백업에 없습니다.")
    return "selected", keys
