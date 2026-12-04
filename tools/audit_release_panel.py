"""Explicit offline integrated CSV backup audit. Default output is aggregate only."""
import argparse
import csv
import json
import zipfile
from fractions import Fraction
from pathlib import Path

from gfl2tool.services.account_reference_bridge import read_application_session
from gfl2tool.services.manual_observation_csv import read_manual_observation_csv
from gfl2tool.services.panel_calculation import AccountPanel
from gfl2tool.services.panel_release_audit import FIELDS, audit_panel, template_rows


def encode(value):
    if isinstance(value, Fraction):
        return str(value)
    raise TypeError('unsupported JSON value')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle', type=Path)
    p.add_argument('--data-root', type=Path, help='local trusted reference cache root')
    p.add_argument('--template', type=Path, help='new PRIVATE observation CSV')
    p.add_argument('--observations', type=Path, help='filled PRIVATE observation CSV')
    p.add_argument('--private-detail', type=Path, help='new PRIVATE JSON with exact values and doll IDs')
    args = p.parse_args()
    try:
        session, bundle = read_application_session(args.bundle, args.data_root, include_bundle=True)
        # External sidecars can change independently of the ZIP hash. Do not
        # bind observations to such a snapshot; require integrated states.
        if (args.template or args.observations or args.private_detail) and not bundle.embedded_states:
            raise ValueError('통합 상태 CSV가 포함된 백업 필요')
        panel = AccountPanel(session)
        rows = read_manual_observation_csv(args.observations, FIELDS, max_bytes=2*1024*1024) if args.observations else []
        report, details = audit_panel(panel, rows)
        if args.template:
            with args.template.open('x', encoding='utf-8-sig', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows(template_rows(panel))
        if args.private_detail:
            with args.private_detail.open('x', encoding='utf-8') as stream:
                json.dump(details, stream, ensure_ascii=False, indent=2, default=encode)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if not args.observations:
            return 0
        counts = report['observations']
        if counts.get('mismatch'):
            return 1
        if counts.get('blocked') or counts.get('tie_candidate_match') or not counts.get('match'):
            return 2
        return 0
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile):
        # Avoid leaking account identifiers or input paths in terminal logs.
        print('검증 중단: 입력, 참조, 백업 상태 또는 출력 파일을 확인하세요.')
        return 3


if __name__ == '__main__':
    raise SystemExit(main())
