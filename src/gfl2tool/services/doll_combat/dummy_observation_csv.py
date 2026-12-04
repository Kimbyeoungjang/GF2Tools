"""Explicitly selected, manually entered dummy run totals. No automatic capture."""
import csv
import io
import re

from .dummy_validation import MAX_RUNS

HEADER = ('run_id','same_setup','completed','turns','damage','path_matches')
MAX_BYTES = 64 * 1024


def read_dummy_observation_csv(raw):
    if not isinstance(raw, bytes) or len(raw)>MAX_BYTES:
        raise ValueError('실측 CSV 64 KiB 이하 필요')
    try:
        text = raw.decode('utf-8-sig')
        reader = csv.reader(io.StringIO(text, newline=''),strict=True)
        if tuple(next(reader, ())) != HEADER:
            raise ValueError('실측 CSV 헤더 불일치')
        rows = []

        def integer(value):
            if re.fullmatch(r'[0-9]{1,13}',value) is None:
                raise ValueError('실측 CSV 정수 형식 오류')
            return int(value)

        def boolean(value, nullable=False):
            if nullable and value=='':
                return None
            if value not in ('true','false'):
                raise ValueError('실측 CSV 확인값 true/false 필요')
            return value=='true'

        for row in reader:
            if len(row)!=len(HEADER) or len(rows)>=MAX_RUNS:
                raise ValueError('실측 CSV 열 또는 200회 제한 오류')
            rid, same, done, turns, damage, match = row
            rows.append(dict(run_id=integer(rid),same_setup=boolean(same),completed=boolean(done),
                             turns=integer(turns),damage=integer(damage) if damage else None,
                             path_matches=boolean(match,nullable=True)))
    except (UnicodeError,csv.Error) as exc:
        raise ValueError('실측 CSV UTF-8 또는 형식 오류') from exc
    if not rows:
        raise ValueError('실측 CSV 기록 최소 1회 필요')
    return rows
