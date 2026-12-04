"""Exact, conditional pairwise repetition design for offline dummy experiments."""
from fractions import Fraction
from math import comb
import re

from .receipts import _int, _shape
from .dummy_validation import MAX_RUNS

MAX_DISTINCT_TESTS = 256
MAX_OPERAND_BITS = 32


def repetition_options(options):
    _shape(options, ('error_probability', 'max_runs'))
    raw = options['error_probability']
    if type(raw) is not str or not 1 <= len(raw) <= 32 or not re.fullmatch(r'[0-9]+(?:[./][0-9]+)?', raw):
        raise ValueError('오판 확률은 유리수 문자열 필요')
    try:
        error = Fraction(raw)
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError('오판 확률 오류') from exc
    if not 0 < error < Fraction(1, 2) or error.denominator.bit_length() > MAX_OPERAND_BITS:
        raise ValueError('오판 확률 0~1/2 사이의 제한된 유리수 필요')
    return error, _int(options['max_runs'], 1, MAX_RUNS, '반복 실험 상한')


def _cdf(n, p):
    """Integer cumulative mass numerators for X<=0,...,n, common denominator."""
    a, b = p.numerator, p.denominator
    weights = [comb(n, k) * a**k * (b-a)**(n-k) for k in range(n+1)]
    running, cumulative = 0, []
    for weight in weights:
        running += weight
        cumulative.append(running)
    return cumulative, b**n


def _threshold(n, p, q, error):
    left, ld = _cdf(n, p)
    right, rd = _cdf(n, q)
    # Choose the smallest threshold whose right-side false-left probability
    # satisfies the bound. Left-side false-right increases with threshold.
    for k in range(1, n+1):
        tail = rd-right[k-1]
        if tail*error.denominator <= error.numerator*rd:
            if left[k-1]*error.denominator <= error.numerator*ld:
                return dict(runs=n, left_if_event_count_at_least=k,
                            false_right_given_left=str(Fraction(left[k-1], ld)), false_left_given_right=str(Fraction(tail, rd)))
            break
    return None


def _exclusive(probability, error, limit):
    if (1-probability)**limit > error:
        return None
    lo, hi = 1, limit
    while lo < hi:
        mid = (lo+hi)//2
        if (1-probability)**mid <= error:
            hi = mid
        else:
            lo = mid+1
    return lo


def _design(p, q, error, limit):
    if p.denominator.bit_length() > MAX_OPERAND_BITS or q.denominator.bit_length() > MAX_OPERAND_BITS:
        return dict(status='probability_precision_limit')
    counts, n = [], 1
    while n < limit:
        counts.append(n)
        n *= 2
    counts.append(limit)
    for n in counts:
        result = _threshold(n, p, q, error)
        if result is not None:
            return dict(status='bounded_pairwise_rule', **result)
    return dict(status='no_rule_on_tested_counts')


def plan_repetitions(groups, contrasts, *, options, eligible, cache):
    error, limit = options
    rows = []
    # Same probability pair can occur across multiple group comparisons and
    # conditions. Cache only the count rule, never the actual damage event.
    masses = {tuple(ids): mass for ids, mass in groups}
    for index, contrast in enumerate(contrasts):
        row = dict(contrast_index=index)
        if not eligible:
            rows.append(dict(row, status='ineligible_protocol'))
            continue
        a = masses[tuple(contrast['left_candidate_ids'])]
        b = masses[tuple(contrast['right_candidate_ids'])]
        event = sorted(d for d in a.keys() | b.keys() if a.get(d, 0)>b.get(d, 0))
        p = sum((a.get(d, 0) for d in event), Fraction(0))
        q = sum((b.get(d, 0) for d in event), Fraction(0))
        key = (p, q)
        if key not in cache:
            if len(cache) >= MAX_DISTINCT_TESTS:
                rows.append(dict(row, status='distinct_test_budget'))
                continue
            cache[key] = _design(p, q, error, limit)
        row.update(cache[key], event_damage=event, left_event_probability=str(p), right_event_probability=str(q))
        for side in ('left', 'right'):
            probability = Fraction(contrast[side+'_exclusive_probability'])
            # An exclusive observation rules out the other conditional model;
            # absence of such an observation is NOT a rejection rule.
            row[side+'_exclusive_detection_runs'] = (_exclusive(probability, error, limit)
                if probability.denominator.bit_length() <= MAX_OPERAND_BITS else None)
        rows.append(row)
    covered = sum(len(c['left_candidate_ids'])*len(c['right_candidate_ids'])
                  for c,r in zip(contrasts, rows) if r['status']=='bounded_pairwise_rule')
    return dict(contrasts=rows, bounded_pair_count=covered,
                max_suggested_runs=max((r['runs'] for r in rows if 'runs' in r), default=None),
                all_separated_pairs_have_rule=all(r['status']=='bounded_pairwise_rule' for r in rows) and bool(rows))
