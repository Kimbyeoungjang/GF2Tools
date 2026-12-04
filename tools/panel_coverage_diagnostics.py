"""Aggregate panel coverage without exposing account identifiers or values.

Counts are per doll/metric, not per term. Resolving a blocker does not
necessarily resolve the metric; exclusive counts describe structural coverage
only, not proof of the corresponding game rule.
"""
from collections import Counter
from fractions import Fraction
from gfl2tool.services.panel_calculation import METRICS, coverage_summary


def _metric_state(metric):
    groups = (metric['base']['terms'], metric['bonus_pp']['terms'], {'emblem': metric['emblem']}) if 'base' in metric else (metric['terms'],)
    reasons, sources = set(), set()
    for group in groups:
        for source, term in group.items():
            if term['value'] is None:
                sources.add(source)
                reasons.update(term['blockers'] or ('input_missing',))
    modeled = metric.get('modeled_total') if 'base' in metric else metric['value']
    if modeled is None and not reasons:
        reasons.add('unclassified_incomplete')
    if modeled is not None and reasons:
        raise ValueError('inconsistent panel coverage')
    return reasons, sources, set(metric['unresolved_rules']), None if modeled is None else Fraction(modeled)


def _states(results):
    return {(did, name): _metric_state(doll['metrics'][name])
            for did, doll in results.items() for name in METRICS}


def diagnose_coverage(results):
    states = _states(results)
    blockers, sole_blockers, sources, sole_sources, rules, overlaps = (Counter() for _ in range(6))
    for reasons, missing_sources, rule_set, _ in states.values():
        blockers.update(reasons)
        sources.update(missing_sources)
        rules.update(rule_set)
        if len(reasons) == 1:
            sole_blockers.update(reasons)
        if len(missing_sources) == 1:
            sole_sources.update(missing_sources)
        if reasons:
            overlaps[len(reasons)] += 1
    def rows(count, sole):
        return [{'name': k, 'affected_metrics': n, 'sole_missing_metrics': sole[k]}
                for k, n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {'coverage': coverage_summary(results), 'blockers': rows(blockers, sole_blockers),
            'sources': rows(sources, sole_sources), 'rule_counts': dict(sorted(rules.items())),
            'missing_reason_count_distribution': dict(sorted(overlaps.items())),
            'confirmed_final_values': 0}


def compare_coverage(before, after):
    """Keep numeric changes separate from newly missing or rule-only changes."""
    a, b = _states(before), _states(after)
    if set(a) != set(b):
        raise ValueError('panel metric identity mismatch')
    out = dict.fromkeys(('newly_incomplete', 'newly_summable', 'both_incomplete',
                         'both_summable_equal', 'both_summable_changed', 'rule_set_changed'), 0)
    for key, (_, _, ar, av) in a.items():
        _, _, br, bv = b[key]
        if av is None and bv is None:
            out['both_incomplete'] += 1
        elif av is None:
            out['newly_summable'] += 1
        elif bv is None:
            out['newly_incomplete'] += 1
        else:
            out['both_summable_equal' if av == bv else 'both_summable_changed'] += 1
        out['rule_set_changed'] += ar != br
    return out
