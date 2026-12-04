"""Preregistered fixed-size manual dummy tests, conditional on independent runs.

Bonferroni controls the family of directional binomial tests without assuming
independence between tests. No fitting, automatic policy inference or certification.
"""
from fractions import Fraction
from itertools import combinations

from .acid_dummy_experiments import prepare_acid_experiment_plan, _minimum_cover
from .acid_dummy_repetitions import repetition_options, _design, _threshold, _cdf
from .dummy_observation_csv import HEADER, read_dummy_observation_csv
from .dummy_validation import _damage, _token
from .receipts import _shape, _int

MAX_CONTRASTS = 256


def _options(statistics):
    _shape(statistics, ('error_probability', 'max_runs', 'assume_independent_runs'))
    if statistics['assume_independent_runs'] is not True:
        raise ValueError('독립 동일분포 반복 가정 명시 필요')
    return repetition_options({k: statistics[k] for k in ('error_probability', 'max_runs')})


def _schedule(plan, options):
    error, limit = options
    # Re-select among whole counters and explicitly assumed scoped counters.
    # An unconfirmed receipt scope cannot displace a viable measurement.
    candidates = [e for e in plan['experiments'] if e['eligible_for_manual_selection']]
    eligible = [e for e in candidates if not e['receipt_scope_requires_game_counter_check']]
    evidence = []
    for e in eligible:
        evidence.append({tuple(sorted((i,j))): Fraction(c['total_variation'])
                         for c in e['contrasts'] for i in c['left_candidate_ids'] for j in c['right_candidate_ids']})
    chosen = _minimum_cover(evidence, set().union(*(set(x) for x in evidence)))
    conditions = [eligible[i] for i in chosen]
    count = sum(len(e['contrasts']) for e in conditions)
    over_budget = []
    if count > MAX_CONTRASTS:
        if not any('nominal_defense' in c.get('axes', {}) for c in plan['candidates']):
            raise ValueError('동시 통계 대비 256개 상한 초과')
        # Preserve the complete preview but never silently select a subset of
        # the hypothesis family or allocate an invalid significance level.
        over_budget = [dict(label=e['label'], reason='nominal_defense_contrast_budget_exceeded') for e in conditions]
        conditions, count = [], 0
    alpha = error/(2*count) if count else None
    cache, schedule = {}, []
    skipped = over_budget + [dict(label=e['label'], reason='receipt_scope_not_game_counter_confirmed')
               for e in candidates if e['receipt_scope_requires_game_counter_check']]
    for e in conditions:
        label = e['label']
        masses = {tuple(g['candidate_ids']): {r['damage']: Fraction(r['probability']) for r in g['outcomes']}
                  for g in e['distribution_groups']}
        tests = []
        for index, contrast in enumerate(e['contrasts']):
            left, right = contrast['left_candidate_ids'], contrast['right_candidate_ids']
            a, b = masses[tuple(left)], masses[tuple(right)]
            event = sorted(d for d in a.keys() | b.keys() if a.get(d, 0)>b.get(d, 0))
            p = sum((a.get(d, 0) for d in event), Fraction(0))
            q = sum((b.get(d, 0) for d in event), Fraction(0))
            if (p, q) not in cache:
                cache[p, q] = _design(p, q, alpha, limit)
            rule = cache[p, q]
            if rule['status'] != 'bounded_pairwise_rule':
                skipped.append(dict(label=label, contrast_index=index, reason=rule['status']))
                continue
            tests.append(dict(contrast_index=index, left_candidate_ids=left, right_candidate_ids=right,
                              event_damage=event, left_probability=str(p), right_probability=str(q),
                              suggested_runs=rule['runs']))
        if not tests:
            continue
        n = max(t['suggested_runs'] for t in tests)
        for t in tests:
            # Recheck power at the common fixed count, rather than assume monotonicity.
            rule = _threshold(n, Fraction(t['left_probability']), Fraction(t['right_probability']), alpha)
            t['common_count_pairwise_rule'] = rule
        schedule.append(dict(label=label, experiment_token=e['plan_token'], protocol=e['protocol'],
                             fixed_runs=n, csv_header=','.join(HEADER), tests=tests,
                             distribution_groups=e['distribution_groups']))
    universe = set(combinations(sorted(c['candidate_id'] for c in plan['candidates']), 2))
    covered = {tuple(sorted((i,j))) for e in schedule for t in e['tests']
               if t['common_count_pairwise_rule'] is not None
               for i in t['left_candidate_ids'] for j in t['right_candidate_ids']}
    return dict(experiments=schedule, skipped=skipped, family_error_probability=str(error),
                allocated_directional_tests=2*count, per_test_alpha=str(alpha) if alpha is not None else None,
                scheduled_directional_tests=2*sum(len(e['tests']) for e in schedule),
                total_requested_runs=sum(e['fixed_runs'] for e in schedule),
                correction='bonferroni', fixed_sample_only=True, minimum_total_runs_proven=False,
                bounded_pair_count=len(covered), unresolved_pairs=[list(p) for p in sorted(universe-covered)],
                actual_game_independence_confirmed=False, rule_identified=False)


def prepare_acid_statistical_plan(*, experiments, variants, statistics):
    options = _options(statistics)
    design = prepare_acid_experiment_plan(experiments=experiments, variants=variants)
    token = _token({'kind':'acid_statistics'}, dict(experiments=experiments, variants=variants, statistics=statistics))
    result = dict(plan_token=token, model_version=design['model_version'], candidates=design['candidates'],
                  distribution_design_unresolved_pairs=design['unresolved_pairs'], **_schedule(design, options), optimizer_changed=False)
    effects = [dict(label=e['label'], candidates=e['nominal_effect_previews'])
               for e in design['experiments'] if 'nominal_effect_previews' in e]
    if effects:
        result['nominal_effect_previews'] = effects
    defense = [dict(label=e['label'], protocol=e['protocol'], candidates=e['nominal_defense_previews'],
                    distribution_groups=e['distribution_groups'], excluded_candidate_ids=e['excluded_candidate_ids'])
               for e in design['experiments'] if 'nominal_defense_previews' in e]
    if defense:
        result['nominal_defense_previews'] = defense
    scoped = [dict(label=e['label'], protocol=e['protocol'],
                   distribution_groups=e['distribution_groups'], excluded_candidate_ids=e['excluded_candidate_ids'],
                   receipt_scope_requires_game_counter_check=e['receipt_scope_requires_game_counter_check'])
              for e in design['experiments'] if e['protocol'].get('damage_filter')]
    if scoped:
        result['scoped_damage_previews'] = scoped
    return result


def _samples(raw, n, turns):
    rows = read_dummy_observation_csv(raw)
    if len(rows) != n:
        raise ValueError('사전 지정 반복 횟수와 실측 행 수 불일치')
    ids = set()
    values = []
    for r in rows:
        rid = _int(r['run_id'], 1, 1000000, '실측 번호')
        if rid in ids:
            raise ValueError('중복 실측 번호')
        ids.add(rid)
        if not r['same_setup'] or not r['completed'] or r['path_matches'] is not True or r['turns'] != turns:
            raise ValueError('통계 검정은 모든 고정 표본의 동일 조건·완료·경로 확인 필요')
        values.append((rid, _damage(r['damage'])))
    return values


def _tails(n, k, p, q):
    left, ld = _cdf(n, p)
    right, rd = _cdf(n, q)
    return Fraction(left[k], ld), Fraction(rd-right[k-1], rd) if k else Fraction(1)


def compare_acid_statistical_runs(*, experiments, variants, statistics, plan_token, observations):
    plan = prepare_acid_statistical_plan(experiments=experiments, variants=variants, statistics=statistics)
    if plan['plan_token'] != plan_token:
        raise ValueError('통계 실험 계획 토큰 불일치')
    labels = {e['label'] for e in plan['experiments']}
    if not isinstance(observations, dict) or not observations or set(observations)-labels:
        raise ValueError('사전 지정 실험 CSV 필요')
    alpha = Fraction(plan['per_test_alpha'])
    rejected, incompatible, checked, results = set(), set(), set(), []
    for e in plan['experiments']:
        label = e['label']
        if label not in observations:
            continue
        n = e['fixed_runs']
        values = _samples(observations[label], n, e['protocol']['turns'])
        support_rows, tests = [], []
        for g in e['distribution_groups']:
            support = {r['damage'] for r in g['outcomes']}
            outside = [rid for rid, damage in values if damage not in support]
            if outside:
                incompatible.update(g['candidate_ids'])
            support_rows.append(dict(candidate_ids=g['candidate_ids'], outside_support_run_ids=outside))
        for t in e['tests']:
            event = set(t['event_damage'])
            k = sum(d in event for _, d in values)
            lp, rp = _tails(n, k, Fraction(t['left_probability']), Fraction(t['right_probability']))
            left, right = t['left_candidate_ids'], t['right_candidate_ids']
            checked.update(left+right)
            if lp <= alpha:
                rejected.update(left)
            if rp <= alpha:
                rejected.update(right)
            tests.append(dict(contrast_index=t['contrast_index'], event_count=k, left_p_value=str(lp), right_p_value=str(rp),
                              left_rejected=lp<=alpha, right_rejected=rp<=alpha))
        row = dict(label=label, fixed_runs=n, tests=tests, support_checks=support_rows)
        if e['protocol'].get('damage_filter'):
            row.update(damage_filter=dict(e['protocol']['damage_filter']), assume_receipt_counter_matches=True)
        results.append(row)
    ids = {r['candidate_id'] for r in plan['candidates']}
    pending = sorted(labels-set(observations))
    return dict(plan_token=plan_token, model_version=plan['model_version'], results=results,
                family_error_probability=plan['family_error_probability'], per_test_alpha=plan['per_test_alpha'],
                allocated_directional_tests=plan['allocated_directional_tests'],
                pending_experiments=pending, complete=not pending,
                bounded_pair_count=plan.get('bounded_pair_count'), unresolved_pairs=plan.get('unresolved_pairs'),
                statistically_rejected_candidate_ids=sorted(rejected), outside_support_candidate_ids=sorted(incompatible),
                not_rejected_tested_candidate_ids=sorted(checked-rejected-incompatible),
                untested_candidate_ids=sorted(ids-checked), rule_identified=False, optimizer_changed=False,
                scope='Fixed preregistered sample only; conditional iid and any explicit receipt-counter mapping assumptions; no repeated looks, rule certification or inferred automatic policy.')
