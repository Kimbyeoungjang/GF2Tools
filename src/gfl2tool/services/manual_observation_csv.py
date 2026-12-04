"""Shared boundary for manually authored research CSVs.

This is *not* an account CSV importer.  It never probes account folders or
packs private values into release artifacts; the caller explicitly supplies a
path to a small observation table.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Collection

MAX_OBSERVATION_CSV_BYTES = 128 * 1024


def read_manual_observation_csv(path: Path, allowed_fields: Collection[str], *,
                                max_bytes: int = MAX_OBSERVATION_CSV_BYTES) -> list[dict[str, str]]:
    """Read a bounded UTF-8 CSV, rejecting malformed/extra columns.

    ``csv.DictReader`` normally accepts surplus values under a ``None`` key.
    Rejecting that case here avoids silently accepting a malformed research
    observation that would otherwise be rejected much later by a model parser.
    """
    source = Path(path)
    if not source.is_file() or source.stat().st_size > max_bytes:
        raise ValueError('CSV 파일이 없거나 최대 크기를 초과했습니다')
    try:
        raw = source.read_bytes()
        if len(raw) > max_bytes or b'\x00' in raw:
            raise ValueError('CSV 크기 또는 문자 형식 오류')
        content = raw.decode('utf-8-sig')
        reader = csv.DictReader(io.StringIO(content, newline=''), strict=True)
        headers = reader.fieldnames
        allowed = set(allowed_fields)
        if (not headers or len(headers) != len(set(headers))
                or any(not isinstance(name, str) or not name or name not in allowed
                       for name in headers)):
            raise ValueError('중복되거나 지원하지 않는 CSV 헤더')
        records = list(reader)
        if any(None in record for record in records):
            raise ValueError('CSV 행에 헤더보다 많은 값이 있습니다')
        return records
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError('CSV 인코딩 또는 행 형식 오류') from exc
