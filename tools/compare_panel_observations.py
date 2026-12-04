"""Offline manual CSV hypothesis comparison; never reads game files or packets."""
from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from gfl2tool.services.manual_observation_csv import read_manual_observation_csv
from gfl2tool.services.panel_formula_audit import compare_panel_observations, PANEL_FIELDS


def read_observations_csv(path: Path) -> list[dict]:
    """Load validated, manually entered research rows (no account discovery)."""
    return read_manual_observation_csv(path, PANEL_FIELDS)


def main() -> int:
    parser = argparse.ArgumentParser(description='GF2 정비실 공격력 관측값 수식 비교 (미검증 연구 전용)')
    parser.add_argument('csv', type=Path, help='수동 작성한 관측 CSV (계정 데이터 불필요)')
    parser.add_argument('--tolerance', default='0.01', help='절대 오차 허용량. 기본 0.01')
    parser.add_argument('--output', type=Path, help='미지정하면 표준 출력에 JSON 기록')
    args = parser.parse_args()
    report = compare_panel_observations(read_observations_csv(args.csv), tolerance=args.tolerance)
    def encode(value):
        if isinstance(value, Decimal):
            return str(value)
        raise TypeError(type(value).__name__)
    data = json.dumps(report, ensure_ascii=False, indent=2, default=encode) + '\n'
    if args.output:
        args.output.write_text(data, encoding='utf-8')
    else:
        print(data, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
