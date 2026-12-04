"""Capture history from category-specific account CSVs and older JSON backups.

Legacy eight-CSV archives remain first-class. An absent capture is unknown,
not an empty account. All historical imports live in the SQLite backup and do
not modify manually maintained game-plan or affinity data.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..account_extension import (
    NAME, TYPES, ExtensionCollector, read_document,
)
from ..account_csv import OPTIONAL_FILES, STATUS_FILE, import_files, serialize


MAX_CSV_ROWS = 200_000


def _core_ids(root: Path) -> tuple[list[str], list[str]]:
    result = []
    for filename, field in (("dolls.csv", "doll_id"), ("remoldings.csv", "uid")):
        values: list[str] = []
        seen: set[str] = set()
        with (root / filename).open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if field not in (reader.fieldnames or []):
                raise ValueError(f"{filename}에 {field} 필드가 없습니다.")
            for index, row in enumerate(reader, 1):
                if index > MAX_CSV_ROWS:
                    raise ValueError("계정 데이터가 허용된 행 수를 초과했습니다.")
                token = str(row.get(field) or "").strip()
                if filename == "remoldings.csv" and token.startswith("U"):
                    token = token[1:]
                if not token.isascii() or not token.isdecimal() or int(token) <= 0:
                    # Legacy manually entered remolding UIDs need not be numeric,
                    # but cannot be cross-matched with a packet extension.
                    if filename == "remoldings.csv":
                        token = "manual:" + token
                    else:
                        raise ValueError("인형 ID를 확인할 수 없습니다.")
                if token in seen:
                    raise ValueError("계정 데이터에 중복된 ID가 있습니다.")
                seen.add(token)
                values.append(token)
        result.append(values)
    return result[0], result[1]


def prepare_extension(root: Path) -> dict[str, Any]:
    """Read per-domain CSVs or old account_extension.json, before any DB mutation.

    New CSV presence is explicit and authoritative; never silently disregard a
    partially corrupted data group or merge observations from unrelated dumps.
    """
    present = {name for name in OPTIONAL_FILES if (root / name).is_file()}
    legacy = (root / NAME).is_file()
    if legacy and present:
        raise ValueError('구형 확장 JSON과 새로운 계정 CSV가 동시에 있습니다.')
    if present:
        if STATUS_FILE not in present:
            raise ValueError('계정 상태 CSV가 없고 새 데이터 파일만 있습니다.')
        dolls, remoldings = _core_ids(root)
        document = import_files(root, doll_ids=dolls, remolding_uids=remoldings)
        if document is None:
            raise ValueError('계정 상태 CSV를 읽지 못했습니다.')
        return document
    if not legacy:
        return ExtensionCollector().document()
    path = root / NAME
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('추가 계정 데이터 크기 제한을 초과했습니다.')
    dolls, remoldings = _core_ids(root)
    return read_document(path.read_bytes(), doll_ids=dolls, remolding_uids=remoldings)


def _core_rows(repo):
    dolls = [list(row) for row in repo.con.execute(
        "SELECT doll_id,level,rank FROM dolls ORDER BY doll_id"
    )]
    remoldings = [list(row) for row in repo.con.execute(
        "SELECT uid,raw_contents_hex FROM remoldings ORDER BY uid"
    )]
    return dolls, remoldings


def _fingerprint_rows(dolls, remoldings):
    raw = json.dumps([dolls, remoldings], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def core_fingerprint(repo) -> str:
    """Invalidate observed account states when the current core inventory changes."""
    with repo.read_transaction():
        return _fingerprint_rows(*_core_rows(repo))


def save_import(repo, document: dict[str, Any], *, source_sha256: str, source_schema: str) -> None:
    """Call inside the same Repository.transaction as the core CSV import."""
    repo.con.execute(
        """INSERT INTO account_captures
        (source_sha256,source_schema,imported_at,core_fingerprint,extension_json)
        VALUES(?,?,?,?,?)""",
        (source_sha256, source_schema, datetime.now(timezone.utc).isoformat(),
         core_fingerprint(repo), json.dumps(document, ensure_ascii=False, separators=(",", ":"))),
    )


def current_capture(repo) -> dict[str, Any] | None:
    with repo.read_transaction():
        row = repo.con.execute(
            "SELECT id,source_schema,source_sha256,imported_at,core_fingerprint,extension_json "
            "FROM account_captures ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        dolls, remoldings = _core_rows(repo)
    stale = row["core_fingerprint"] != _fingerprint_rows(dolls, remoldings)
    try:
        raw = str(row["extension_json"])
        if len(raw.encode("utf-8")) > 16 * 1024 * 1024:
            return None
        document = json.loads(raw)
        from ..account_extension import validate_document
        doll_ids = [int(r[0]) for r in dolls]
        remolding_uids = [str(r[0]) for r in remoldings]
        validate_document(document, doll_ids=doll_ids, remolding_uids=remolding_uids)
    except (ValueError, TypeError, AttributeError, KeyError, json.JSONDecodeError):
        return None
    return {
        "id": int(row["id"]), "source_schema": str(row["source_schema"]),
        "source_sha256": str(row["source_sha256"]),
        "imported_at": str(row["imported_at"]), "stale": stale,
        "document": document if not stale else None,
    }


def format_capture_summary(repo) -> str:
    info = current_capture(repo)
    if info is None:
        return "추가 계정 데이터 기록이 없습니다."
    if info["stale"]:
        return "가져온 뒤 인형 또는 리몰딩 데이터가 변경되어 추가 계정 정보가 만료되었습니다."
    document = info["document"]
    titles = {
        "dolls": "인형 결합도·코어·스킬 원시 정보",
        "remoldings": "리몰딩 모델·원시 옵션",
        "support_formations": "협동대열 편성",
        "support_chips": "협동대열 소자",
        "support_unit_ids": "지원 유닛",
        "achievement_states": "업적 기록",
        "wardrobe_11627": "의상 관련 원시 상태",
    }
    counts = {
        "dolls": lambda s: len(s["rows"]),
        "remoldings": len,
        "support_formations": lambda s: len(s["formations"]),
        "support_chips": lambda s: len(s["normal"]) + len(s["special"]),
        "support_unit_ids": len,
        "achievement_states": lambda s: len(s["rows"]),
        "wardrobe_11627": len,
    }
    lines = []
    if info['source_schema'] in ('exporter-v35/35', 'exporter-v35/36'):
        from .account_v35 import read_saved_v35
        try:
            session = read_saved_v35(repo)
        except (ValueError, OSError, KeyError, TypeError):
            session = None
        if session is not None:
            from .account_reference_bridge import account_preview, saved_formations, support_formations
            preview = account_preview(session)
            states = preview['sidecar_status']
            groups = saved_formations(session)
            supports = support_formations(session)
            count = len(session['rows']) + sum(state == 'valid' for state in states.values())
            unknown = sum(not row['rank'] for row in session['rows']['dolls.csv'])
            lines.extend([f"Exporter 1.6.0 · CSV {count}종", f"돌파 미관측: {unknown}명",
                          f"능력치 상태: {'확인' if states['panel_state']=='valid' else '미수집'}",
                          f"장비 상태: {'확인' if states['equipment_state']=='valid' else '미수집'}",
                          f"저장 제대: {len(groups)}개 · 슬롯 {sum(len(g['slots']) for g in groups)}개",
                          f"지원소대: {len(supports)}개", ""])
        else:
            lines.append('원본 V35 관측 자료를 확인할 수 없습니다.')
    for key in TYPES.values():
        status = document["status"].get(key, "missing")
        section = document["sections"].get(key)
        lines.append(f"{titles[key]}: {counts[key](section):,}개" if status == "observed" else f"{titles[key]}: 미수집")
    from .costume_source_audit import compare_costume_sources
    wardrobe = compare_costume_sources(document)
    if wardrobe['comparable']:
        lines.append(
            f"의상 상태 원시값 비교(11101/11627): 일치 {wardrobe['matching']}개, "
            f"상이 {wardrobe['conflicting']}개, 미확정 {wardrobe['unknown']}개"
        )
        if wardrobe['conflicting']:
            lines.append("※ 두 수집 영역의 값이 다릅니다. 필드 의미 또는 갱신 시점의 차이일 수 있어 임의로 병합하지 않습니다. 현재 착장은 인형별 기록(11101)을 우선 확인하세요.")
    lines.append("\n미수집은 0개가 아니라 ZIP에 해당 정보가 없다는 뜻입니다.")
    return "\n".join(lines)


def write_extension(repo, root: Path) -> bool:
    """Export fresh observations as independent, category-specific CSVs only.

    An old account_extension.json capture stored in DB is transparently
    converted to the same per-domain CSV representation on export.
    """
    info = current_capture(repo)
    if info is None or info['stale']:
        return False
    from ..atomic_io import atomic_write_bytes
    csv_files = serialize(info['document'])
    for filename, data in csv_files.items():
        atomic_write_bytes(root / filename, data)
    return bool(csv_files)
