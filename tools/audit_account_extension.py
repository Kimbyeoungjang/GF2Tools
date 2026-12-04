"""Privacy-safe account capture coverage audit (no account rows or UIDs)."""
from __future__ import annotations

import argparse
import csv
import io
import json
import zipfile
from pathlib import Path

DOMAINS = ('dolls', 'remoldings', 'support_formations', 'support_chips',
           'support_unit_ids', 'achievement_states', 'wardrobe_11627')
ALLOWED = {'observed', 'missing', 'invalid', 'conflict',
           'core_mismatch', 'reference_mismatch'}
MAX_ZIP_SIZE = 32 * 1024 * 1024


def inspect_archive(path: Path) -> dict[str, object]:
    if path.stat().st_size > MAX_ZIP_SIZE:
        raise ValueError('백업 ZIP 용량 제한 초과')
    with zipfile.ZipFile(path) as z:
        if any(name.endswith('/') or name.startswith('/') or '..' in Path(name).parts for name in z.namelist()):
            raise ValueError('ZIP 경로 형식 오류')
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError('중복 ZIP 항목')
        if 'manifest.json' not in z.namelist():
            raise ValueError('manifest 없음')
        meta = z.getinfo('manifest.json')
        if meta.file_size > 512 * 1024:
            raise ValueError('manifest 크기 제한 초과')
        manifest = json.loads(z.read(meta).decode('utf-8-sig'))
        if not isinstance(manifest, dict) or manifest.get('schema_id') != 'gfl2-user-csv-backup':
            raise ValueError('지원하지 않는 백업 계약')
        # RC55: when both representations exist they must agree.  Earlier
        # versions silently trusted the manifest and ignored a contradictory
        # account_status.csv, even though users may import either one.
        status = manifest.get('account_extension_status')
        sidecar_status = None
        if 'account_status.csv' in z.namelist():
            info = z.getinfo('account_status.csv')
            if info.file_size > 1024 * 1024:
                raise ValueError('account_status 크기 제한 초과')
            reader = csv.DictReader(io.StringIO(z.read(info).decode('utf-8-sig'), newline=''))
            if reader.fieldnames != ['format_version', 'section', 'status']:
                raise ValueError('account_status CSV 헤더 오류')
            sidecar_status = {}
            for r in reader:
                section = str(r.get('section') or '')
                value = str(r.get('status') or '')
                if section in sidecar_status:
                    raise ValueError('account_status CSV 중복 영역 상태')
                if (None in r or r.get('format_version') != '1' or
                        section not in DOMAINS or value not in ALLOWED):
                    raise ValueError('account_status CSV 상태 계약 오류')
                sidecar_status[section] = value
            if set(sidecar_status) != set(DOMAINS):
                raise ValueError('account_status CSV 영역 누락')
        if status is None:
            if sidecar_status is None:
                return {'schema': 'legacy', 'coverage': 'unknown', 'missing': [], 'invalid': []}
            status = sidecar_status
        elif sidecar_status is not None and status != sidecar_status:
            raise ValueError('manifest와 account_status 상태 불일치')
        if not isinstance(status, dict) or set(status) != set(DOMAINS) or set(status.values()) - ALLOWED:
            raise ValueError('선택 데이터 상태 계약 오류')
        return {'schema': 'extension-v1',
                'coverage': f"{sum(v == 'observed' for v in status.values())}/{len(DOMAINS)}",
                'missing': sorted(k for k,v in status.items() if v == 'missing'),
                'invalid': sorted(k for k,v in status.items() if v not in ('observed', 'missing'))}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='계정 백업의 선택 데이터 수집 상태를 식별정보 없이 점검')
    parser.add_argument('archive', type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(inspect_archive(args.archive), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
