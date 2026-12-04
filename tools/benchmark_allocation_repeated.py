"""Repeatable, synthetic-only performance checks for RC40 allocators.

Run from the project root::
    python tools/benchmark_allocation_repeated.py --repeat 3 --keys 233 --parts 960

Traced Python allocation peak and optional sampled RSS are diagnostic, NOT
hard limits or Windows performance guarantees. No account files are read.
"""
from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
from pathlib import Path

from benchmark_allocation_baseline import scenario, profile
from gfl2tool.services.key_allocation import allocate_keys, ATTACK_RATIO, CRIT_INDEX
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION

try:
    import psutil
except ImportError:  # optional for minimal source-only environments
    psutil = None


def profile_with_rss(label, action):
    """RSS sampling is process-wide, sampled (not exact high-water) memory."""
    peak = None
    baseline = None
    stop = threading.Event()
    thread = None
    if psutil is not None:
        proc = psutil.Process()
        baseline = proc.memory_info().rss
        peak = [baseline]
        def sample():
            while not stop.wait(0.005):
                try:
                    peak[0] = max(peak[0], proc.memory_info().rss)
                except (psutil.Error, OSError):
                    break
        thread = threading.Thread(target=sample, daemon=True)
        thread.start()
    try:
        result = profile(label, action)
    finally:
        stop.set()
        if thread is not None:
            thread.join(timeout=1)
    if peak is not None:
        peak[0] = max(peak[0], psutil.Process().memory_info().rss)
        result['peak_sampled_rss_mib'] = round(peak[0] / (1024 ** 2), 2)
        result['rss_baseline_mib'] = round(baseline / (1024 ** 2), 2)
    return result


def run_cases(payload, imported, keys, repeat):
    cases = {
        'keys_attack_topk': lambda: allocate_keys(
            payload, imported, [(5, 60)], objective=ATTACK_RATIO, candidate_limit=keys),
        'keys_critical_shortlist': lambda: allocate_keys(
            payload, imported, [(5, 60)], objective=CRIT_INDEX),
        'parts_critical': lambda: allocate_parts(
            payload, imported, [(5, 60)], objective=CRIT_EXPECTATION),
    }
    # Repeat each case on the same deterministic input, keeping each execution
    # separate for tracemalloc. This is not an isolated process RSS benchmark.
    outputs = {}
    for label, action in cases.items():
        measurements = [profile_with_rss(label, action) for _ in range(repeat)]
        if any((m['rows'], m['changes']) != (measurements[0]['rows'], measurements[0]['changes'])
               for m in measurements):
            raise RuntimeError(f'{label}: non-deterministic result summary')
        outputs[label] = {
            'run_count': repeat,
            'elapsed_ms_median': round(statistics.median(m['elapsed_ms'] for m in measurements), 3),
            'elapsed_ms_min': min(m['elapsed_ms'] for m in measurements),
            'elapsed_ms_max': max(m['elapsed_ms'] for m in measurements),
            'python_peak_kib_max': max(m['peak_python_kib'] for m in measurements),
            'sampled_rss_mib_max': max((m['peak_sampled_rss_mib'] for m in measurements
                                       if 'peak_sampled_rss_mib' in m), default=None),
            'search_mode': measurements[0].get('search_mode'),
            'rows': measurements[0]['rows'],
            'changes': measurements[0]['changes'],
        }
    return outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keys', type=int, default=233)
    parser.add_argument('--parts', type=int, default=960)
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--seed', type=int, default=3901)
    args = parser.parse_args(argv)
    if not 1 <= args.repeat <= 20:
        parser.error('--repeat: 1~20')
    payload, imported = scenario(args.keys, args.parts, args.seed)
    results = run_cases(payload, imported, args.keys, args.repeat)
    print(json.dumps({'synthetic_only': True, 'seed': args.seed,
                      'keys': args.keys, 'parts': args.parts,
                      'rss_sampling_interval_ms': 5 if psutil is not None else None,
                      'results': results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
