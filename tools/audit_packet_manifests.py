"""Compare two explicit, local GF2 research-capture *indexes* without raw bytes.

This tool does not decode protobuf, inspect tcp/raw payloads, or reveal capture
metadata (timestamps, session IDs, flow IDs, filenames, tokens, markers).
Only aggregate type counts and integrity flags enter the report.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import zipfile

MAX_MANIFEST_SIZE = 512 * 1024
MAX_INDEX_SIZE = 4 * 1024 * 1024
MAX_RECORDS = 50_000
LOGIN_TYPES = frozenset({'11021', '11061', '11101', '11138', '11163', '11211', '23201'})


def _read_small(zf: zipfile.ZipFile, name: str, maximum: int) -> bytes:
    try:
        info = zf.getinfo(name)
    except KeyError as exc:
        raise ValueError(f'필수 인덱스 파일 누락: {name}') from exc
    if info.file_size > maximum:
        raise ValueError(f'인덱스 크기 제한 초과: {name}')
    data = zf.read(info)
    if len(data) > maximum:
        raise ValueError('인덱스 크기 제한 초과')
    return data


def read_capture_index(path: Path) -> dict:
    """Validate index consistency; never open raw/ or tcp/ members."""
    try:
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(_read_small(zf, 'manifest.json', MAX_MANIFEST_SIZE))
            index_bytes = _read_small(zf, 'payload_index.jsonl', MAX_INDEX_SIZE)
    except (zipfile.BadZipFile, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('캡처 ZIP/인덱스 형식 오류') from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get('payload_type_counts'), dict):
        raise ValueError('패킷 유형 집계가 없습니다')
    reported = manifest['payload_type_counts']
    if any(not isinstance(k, str) or not k.isdecimal() or type(v) is not int or v < 0
           for k, v in reported.items()):
        raise ValueError('잘못된 패킷 유형 집계')
    rows = index_bytes.splitlines()
    if len(rows) > MAX_RECORDS:
        raise ValueError('인덱스 건수 제한 초과')
    counts = Counter()
    shapes = {}
    try:
        for raw in rows:
            record = json.loads(raw)
            if not isinstance(record, dict):
                raise ValueError('인덱스 행 형식 오류')
            packet_type = record.get('payload_type')
            if type(packet_type) is not int or packet_type < 0:
                raise ValueError('인덱스 패킷 유형 오류')
            kind = record.get('shape_category')
            if kind not in ('protobuf_shaped', 'not_protobuf_shaped', 'empty_payload'):
                kind = 'unknown'
            counts[str(packet_type)] += 1
            shapes.setdefault(str(packet_type), set()).add(kind)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('인덱스 JSON 오류') from exc
    if dict(counts) != {k: v for k, v in reported.items() if v}:
        raise ValueError('인덱스와 manifest의 패킷 건수가 다릅니다')
    count = manifest.get('total_payloads')
    if type(count) is not int or count != len(rows):
        raise ValueError('전체 패킷 건수 불일치')
    return {
        'total_payloads': len(rows),
        'unique_packet_types': len(counts),
        'type_counts': dict(sorted(counts.items(), key=lambda kv: int(kv[0]))),
        'type_shapes': {k: sorted(shapes[k]) for k in sorted(shapes, key=int)},
        'login_expected_present': sorted(LOGIN_TYPES & set(counts), key=int),
        'login_expected_missing': sorted(LOGIN_TYPES - set(counts), key=int),
        'raw_truncated': manifest.get('raw_truncated') if type(manifest.get('raw_truncated')) is bool else None,
        'raw_skipped_records': manifest.get('raw_skipped_records') if type(manifest.get('raw_skipped_records')) is int else None,
    }


def compare_capture_indexes(first: Path, second: Path) -> dict:
    a = read_capture_index(first)
    b = read_capture_index(second)
    ca, cb = a['type_counts'], b['type_counts']
    shapes_a, shapes_b = a['type_shapes'], b['type_shapes']
    shared = set(ca) & set(cb)
    return {
        'source_and_certainty': 'local capture metadata only; packet semantics unverified',
        'first': {k: v for k, v in a.items() if k not in ('type_counts', 'type_shapes')},
        'second': {k: v for k, v in b.items() if k not in ('type_counts', 'type_shapes')},
        'shared_types': len(shared),
        'union_types': len(set(ca) | set(cb)),
        'first_only_types': {k: ca[k] for k in sorted(set(ca)-set(cb), key=int)},
        'second_only_types': {k: cb[k] for k in sorted(set(cb)-set(ca), key=int)},
        'exclusive_shape_categories': {
            'first': {k: shapes_a[k] for k in sorted(set(ca)-set(cb), key=int)},
            'second': {k: shapes_b[k] for k in sorted(set(cb)-set(ca), key=int)},
        },
        'shared_count_changes': {k: {'first': ca[k], 'second': cb[k]}
                                 for k in sorted(shared, key=int) if ca[k] != cb[k]},
        'notes': [
            '한 캡처에만 나타난 패킷이 신규 기능 또는 실제 계정 상태 변화를 뜻하지 않습니다.',
            '건수 일치 및 핵심 로그인 유형 존재는 개별 필드 의미나 수집 완전성을 보장하지 않습니다.',
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='로컬 연구용 캡처 인덱스 비교 (원시 데이터 미출력)')
    parser.add_argument('first', type=Path)
    parser.add_argument('second', type=Path)
    parser.add_argument('--output', type=Path, help='비식별 집계 JSON 저장 경로')
    args = parser.parse_args()
    report = compare_capture_indexes(args.first, args.second)
    content = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(content, encoding='utf-8')
    else:
        print(content, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
