"""Reproducible synthetic allocation benchmark (contains NO account data).

Usage (from project root):
  PYTHONPATH=src python tools/benchmark_allocation_baseline.py --keys 233 --parts 960

Wall time and traced Python allocation peak are diagnostic measurements, not
performance requirements; the input generation and random seed are fixed.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import tracemalloc
from pathlib import Path

# Allow invocation from a source checkout without installing the project.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from gfl2tool.services.account_reference import empty_reference
from gfl2tool.services.key_allocation import allocate_keys, ATTACK_RATIO, CRIT_INDEX
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION


def scenario(keys: int, parts: int, seed: int = 3901):
    """Build realistic-size *synthetic* UID pools with three equipment slots."""
    if keys < 3 or parts < 3 or parts % 3 or keys > 10000 or parts > 30000:
        raise ValueError('3개 이상의 키 및 3의 배수 파츠가 필요합니다 (상한: 10,000/30,000).')
    rng = random.Random(seed)
    payload = empty_reference()
    payload.update(
        source_table_version='1212770',
        common_key_properties=[
            {'id': 92000 + i, 'property_raw': {
                '2': rng.randrange(0, 101), '29': rng.randrange(0, 600),
                '9': rng.randrange(0, 101), '10': rng.randrange(0, 101)}}
            for i in range(keys)],
        doll_base_properties=[{'id': 5, 'property_raw': {
            '2': 100, '3': 100, '5': 100, '9': 300, '10': 2000}}],
        doll_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
        weapon_models=[{'id': 11, 'weapon_type_id': 4,
                        'property_raw': {'2': 100, '9': 0, '10': 0}}],
        weapon_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
        part_models=[{'id': 21 + i, 'part_type_id': 1 + i} for i in range(3)],
        part_types=[{'id': 1 + i, 'slot_type_raw': 1 + i,
                     'weapon_type_id': 4} for i in range(3)],
    )
    key_rows = {f'k{i:05d}': {'key_id': 92000 + i} for i in range(keys)}
    item_rows = {}
    for slot in range(3):
        for pos in range(parts // 3):
            values = [rng.randrange(1, 101) for _ in range(4)]
            packed = sum((code * 256 + value) << (16 * index)
                         for index, (code, value) in enumerate(zip((1, 29, 9, 10), values)))
            item_rows[f'p{slot}-{pos:05d}'] = {
                'weapon_uid': 55 if pos == 0 else 0,
                'part_id': 21 + slot, 'effect_id': 0,
                'state_raw': 0, 'packed_stats': packed, 'packed_calibration': 0,
            }
    imported = {
        'dolls': {'5': {'common_key_uids': ['k00000', 'k00001', 'k00002'],
                        'weapon_uid': '55'}},
        'weapons_by_uid': {'55': {'item_id': 11, 'level': 60, 'equipped_doll_id': 5}},
        'common_keys_by_uid': key_rows,
        'attachments_by_uid': item_rows,
    }
    return payload, imported


def profile(label, func):
    """Isolate tracemalloc counters for one measured operation."""
    tracemalloc.start()
    begin = time.perf_counter()
    try:
        result = func()
    finally:
        elapsed = time.perf_counter() - begin
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    if result.get('reason'):
        raise RuntimeError(f'{label}: {result["reason"]}')
    record = {'case': label, 'elapsed_ms': round(elapsed * 1000, 3),
              'peak_python_kib': round(peak / 1024, 1),
              'rows': len(result['rows']), 'changes': result['changed']}
    row = result['rows'][0] if result['rows'] else {}
    for key in ('search_mode', 'candidate_combinations', 'possible_combinations',
                'candidate_limited', 'searched_candidates'):
        if key in row:
            record[key] = row[key]
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keys', type=int, default=233)
    parser.add_argument('--parts', type=int, default=960)
    parser.add_argument('--seed', type=int, default=3901)
    args = parser.parse_args(argv)
    payload, imported = scenario(args.keys, args.parts, seed=args.seed)
    results = [
        profile('keys_attack_topk', lambda: allocate_keys(
            payload, imported, [(5, 60)], objective=ATTACK_RATIO,
            candidate_limit=args.keys)),
        profile('keys_critical_shortlist', lambda: allocate_keys(
            payload, imported, [(5, 60)], objective=CRIT_INDEX)),
        profile('parts_critical', lambda: allocate_parts(
            payload, imported, [(5, 60)], objective=CRIT_EXPECTATION)),
    ]
    print(json.dumps({'synthetic_only': True, 'seed': args.seed, 'keys': args.keys,
                      'parts': args.parts, 'results': results},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
