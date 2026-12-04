"""Read a manually prepared GF2 hit CSV, without game-process/data access."""
from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from gfl2tool.services.manual_observation_csv import read_manual_observation_csv
from gfl2tool.services.damage_observation_audit import (
    DAMAGE_FIELDS, compare_damage_observations,
)


def read_damage_csv(path: Path) -> list[dict]:
    """Load validated, manually entered research rows (no account discovery)."""
    return read_manual_observation_csv(path, DAMAGE_FIELDS)


def main() -> int:
    parser = argparse.ArgumentParser(description='GF2 전투 피해 실측 수치와 미검증 올림 가설 비교')
    parser.add_argument('csv', type=Path, help='직접 작성한 타격 관측 CSV')
    parser.add_argument('--tolerance', default='0', help='피해량 절대 오차 (기본 0)')
    parser.add_argument('--output', type=Path, help='JSON 결과 파일 경로')
    args = parser.parse_args()
    result = compare_damage_observations(read_damage_csv(args.csv), tolerance=args.tolerance)
    data = json.dumps(result, ensure_ascii=False, indent=2,
                      default=lambda item: str(item) if isinstance(item, Decimal)
                      else (_ for _ in ()).throw(TypeError(type(item).__name__))) + '\n'
    if args.output:
        args.output.write_text(data, encoding='utf-8')
    else:
        print(data, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
