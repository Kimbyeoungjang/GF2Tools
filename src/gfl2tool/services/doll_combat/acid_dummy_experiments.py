"""Select supplied offline experiment conditions by exact distribution separation.

No automatic generation of feasible game conditions or statistical certification.
"""
from fractions import Fraction
from itertools import combinations

from ..._version import __version__
from .acid_dummy_hypotheses import prepare_acid_hypothesis_plan
from .dummy_validation import _text, _token
from .receipts import _shape
from .acid_dummy_repetitions import repetition_options, plan_repetitions

MAX_EXPERIMENTS = 6


def _minimum_cover(evidence, distinguishable):
    """At most 63 nonempty subsets; maximize coverage before minimizing count.

    For ties prefer stronger best-per-pair separation, not assumed joint odds.
    """
    if not distinguishable:
        return ()
    indices = [i for i,e in enumerate(evidence) if e]
    for size in range(1,len(indices)+1):
        best, best_score = None, None
        for subset in combinations(indices,size):
            if set().union(*(set(evidence[i]) for i in subset)) != distinguishable:
                continue
            strongest = [max(evidence[i].get(p,0) for i in subset) for p in distinguishable]
            score = (sum(v==1 for v in strongest), sum(strongest,Fraction(0)))
            if best_score is None or score>best_score:
                best, best_score = subset, score
        if best is not None:
            return best
    raise ValueError('실험 분리 가능 쌍 집합 불일치')


def _score_plans(plans, *, repetitions=None):
    """Align candidates by axes, never by local position alone."""
    identities = {}
    reports, evidence = [], []
    comparable = set()
    repeat_cache = {}
    for label, plan in plans:
        local = {}
        for candidate in plan['candidates']:
            identity = (candidate['variant'], tuple(sorted(candidate['axes'].items())))
            if identity in local:
                raise ValueError('중복 가설 식별자')
            local[identity] = candidate['candidate_id']
        if not identities:
            identities = {key: i for i, key in enumerate(local, 1)}
        if set(local) != set(identities):
            raise ValueError('실험 간 가설 집합 불일치')
        lookup = {value: identities[key] for key, value in local.items()}
        groups = []
        seen = set()
        for group in plan['distribution_groups']:
            ids = sorted(lookup[i] for i in group['candidate_ids'])
            if not ids or seen.intersection(ids) or len(set(ids)) != len(ids):
                raise ValueError('실험 분포 그룹 오류')
            seen.update(ids)
            mass = {r['damage']: Fraction(r['probability']) for r in group['outcomes']}
            if len(mass) != len(group['outcomes']) or sum(mass.values()) != 1 or any(p <= 0 for p in mass.values()):
                raise ValueError('실험 확률 분포 오류')
            groups.append((ids, mass))
        separated = {}
        contrasts = []
        for (left, a), (right, b) in combinations(groups, 2):
            tv = sum((abs(a.get(d, 0)-b.get(d, 0)) for d in a.keys() | b.keys()), Fraction(0))/2
            if not tv:
                continue
            a_only = sum((a[d] for d in a.keys()-b.keys()), Fraction(0))
            b_only = sum((b[d] for d in b.keys()-a.keys()), Fraction(0))
            for i in left:
                for j in right:
                    separated[tuple(sorted((i, j)))] = tv
            contrasts.append(dict(left_candidate_ids=left, right_candidate_ids=right,
                                  total_variation=str(tv), left_exclusive_probability=str(a_only),
                                  right_exclusive_probability=str(b_only),
                                  left_only_damage=sorted(a.keys()-b.keys()), right_only_damage=sorted(b.keys()-a.keys())))
        protocol = plan['protocol']
        eligible = protocol['mode']=='manual_replay' and protocol['coverage_confirmed'] is True
        if eligible:
            comparable.update(combinations(sorted(seen), 2))
        reports.append(dict(label=label, plan_token=plan['plan_token'], protocol=protocol,
                            eligible_for_manual_selection=eligible, receipt_scope_requires_game_counter_check=bool(protocol.get('damage_filter')) and protocol.get('assume_receipt_counter_matches') is not True,
                            complete_candidate_count=len(seen),
                            excluded_candidate_ids=sorted(set(identities.values())-seen),
                            separated_pair_count=len(separated), disjoint_pair_count=sum(v==1 for v in separated.values()),
                            distribution_groups=[dict(candidate_ids=ids,outcomes=[dict(damage=d,probability=str(p)) for d,p in sorted(mass.items())]) for ids,mass in groups],
                            contrasts=contrasts))
        effects = [dict(candidate_id=lookup[c['candidate_id']], states=c['nominal_effect_states'])
                   for c in plan['candidates'] if 'nominal_effect_states' in c]
        if effects:
            reports[-1]['nominal_effect_previews'] = effects
        defense = [dict(candidate_id=lookup[c['candidate_id']], assumptions=c['nominal_defense_research'],
                        receipts=c['nominal_defense_states']) for c in plan['candidates'] if 'nominal_defense_research' in c]
        if defense:
            reports[-1]['nominal_defense_previews'] = defense
        if repetitions is not None:
            reports[-1]['repetition_plan'] = plan_repetitions(groups, contrasts, options=repetitions, eligible=eligible, cache=repeat_cache)
        evidence.append(separated if eligible else {})
    universe = set(combinations(sorted(identities.values()), 2))
    distinguishable = set().union(*(set(e) for e in evidence))
    chosen = _minimum_cover(evidence, distinguishable)
    remaining = set(universe)
    selected = []
    available = set(chosen)
    while available:
        def score(index):
            newly = remaining.intersection(evidence[index])
            return (len(newly), sum(evidence[index][p]==1 for p in newly),
                    sum((evidence[index][p] for p in newly), Fraction(0)), -index)
        best = max(available, key=score)
        newly = remaining.intersection(evidence[best])
        selected.append(dict(label=reports[best]['label'], newly_separated_pair_count=len(newly),
                             newly_disjoint_pair_count=sum(evidence[best][p]==1 for p in newly)))
        remaining.difference_update(newly)
        available.remove(best)
    return dict(candidates=[dict(candidate_id=i,variant=key[0],axes=dict(key[1])) for key,i in identities.items()],
                experiments=reports, candidate_pair_count=len(universe), selected_experiments=selected,
                separated_pair_count=len(universe)-len(remaining), unresolved_pairs=[list(p) for p in sorted(remaining)],
                unresolved_same_distribution_pairs=[list(p) for p in sorted(remaining & comparable)],
                unresolved_no_joint_complete_manual_pairs=[list(p) for p in sorted(remaining-comparable)],
                selection_method='exact_minimum_cover_then_max_disjoint_then_max_total_variation_then_input_order',
                minimum_experiment_count_proven=True, sample_size_estimated=False, rule_identified=False)


def prepare_acid_experiment_plan(*, experiments, variants, repetitions=None):
    """Compare the same candidate definitions across up to six supplied conditions."""
    if not isinstance(experiments,list) or not 1<=len(experiments)<=MAX_EXPERIMENTS:
        raise ValueError('실험 조건 1~6개 필요')
    repeat_options = repetition_options(repetitions) if repetitions is not None else None
    labels, tokens, plans = set(), set(), []
    build = None
    for entry in experiments:
        _shape(entry, ('label','protocol','scenario'))
        label = _text(entry['label'])
        if label in labels:
            raise ValueError('중복 실험 이름')
        labels.add(label)
        plan = prepare_acid_hypothesis_plan(protocol=entry['protocol'],scenario=entry['scenario'],variants=variants)
        if build is None:
            build = plan['protocol']['game_build']
        if build != plan['protocol']['game_build']:
            raise ValueError('실험 간 게임 빌드 불일치')
        if plan['plan_token'] in tokens:
            raise ValueError('중복 실험 조건')
        tokens.add(plan['plan_token'])
        plans.append((label,plan))
    inputs = dict(experiments=experiments, variants=variants)
    if repeat_options is not None:
        inputs['repetitions'] = repetitions
    result = dict(model_version=__version__, plan_token=_token({'kind':'acid_experiments'},inputs),
                **_score_plans(plans, repetitions=repeat_options), optimizer_changed=False,
                scope='Conditional design over supplied scenarios. No actual game feasibility, independent repetitions, policy matching or rule certification inferred.')

    if repeat_options is not None:
        result['repetition_assumptions'] = dict(error_probability_per_direction=str(repeat_options[0]), max_runs=repeat_options[1],
            independent_identically_distributed_runs_required=True, simultaneous_error_control=False, minimum_pairwise_runs_proven=False,
            tested_counts='powers_of_two_and_explicit_limit', distinct_test_budget=256, actual_game_independence_confirmed=False,
            selection_unchanged_by_repeat_budget=True, actual_statistical_validation_performed=False)
        result['sample_size_estimated'] = any(e['repetition_plan']['bounded_pair_count'] for e in result['experiments'])
    return result
