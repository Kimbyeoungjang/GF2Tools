"""Deterministic experiment suggestions from exact hypothesis predictions."""
from fractions import Fraction
from itertools import combinations


def _indices(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def select_prediction_experiments(records, *, scope):
    """Greedy pair coverage, conditional on an explicitly known crit outcome.

    Each record contains a stable identity, input critical probability and the
    predicted integer normal/critical outcomes. No measured damage is required.
    Pair sets are compact bit masks so wider model sets stay bounded in memory.
    """
    names = sorted({n for record in records for n in record['models']})
    pairs = list(combinations(names, 2))
    cases = []
    for record in records:
        rate = Fraction(record['crit_rate_percent'])
        for outcome in ('normal', 'critical'):
            if (outcome == 'normal' and rate >= 100) or (outcome == 'critical' and rate <= 0):
                continue
            field = 'exact_' + outcome + '_hit'
            predicted = {n: Fraction(m[field]) for n, m in record['models'].items()}
            mask = sum(1 << i for i, (a, b) in enumerate(pairs) if a in predicted and b in predicted and predicted[a] != predicted[b])
            if mask:
                cases.append(dict(identity=record['identity'], required_outcome=outcome, predictions=predicted, mask=mask))
    remaining = (1 << len(pairs)) - 1
    selected = []
    while remaining:
        coverage = max(((c['mask'] & remaining).bit_count() for c in cases), default=0)
        if not coverage:
            break
        eligible = [c for c in cases if (c['mask'] & remaining).bit_count() == coverage]
        # Maximize novel pair coverage, then the smallest novel gap. Stable
        # identity makes ties independent of input order.
        def gap(case):
            predictions = case['predictions']
            return min(abs(predictions[pairs[i][0]] - predictions[pairs[i][1]]) for i in _indices(case['mask'] & remaining))
        best = min(eligible, key=lambda c: (-gap(c), tuple(sorted(c['identity'].items())), c['required_outcome']))
        new = best['mask'] & remaining
        selected.append(dict(best['identity'], required_outcome=best['required_outcome'],
            predictions={n: str(v) for n, v in sorted(best['predictions'].items())},
            newly_distinguished_pairs=[list(pairs[i]) for i in _indices(new)], exact_minimum_new_gap=str(gap(best))))
        remaining ^= new
    return dict(model_count=len(names), pair_count=len(pairs), candidate_hit_count=len(records),
                candidate_outcome_count=len(cases), covered_pair_count=len(pairs)-remaining.bit_count(),
                unresolved_pairs=[list(pairs[i]) for i in _indices(remaining)], suggested_cases=selected,
                scope=scope, greedy_not_global_optimum=True, requires_observed_critical_outcome=True,
                respects_input_crit_rate=True, game_realizability_confirmed=False, formula_selection_confirmed=False)


def design_stacking_experiments(hits):
    """Suggest repeats of computed hit operands, never infer a new loadout."""
    records = []
    for hit in hits:
        comparison = hit.get('acid_stacking_research', {})
        if comparison.get('status') != 'stacking_hypotheses_only':
            continue
        records.append(dict(identity={k: hit[k] for k in ('occurrence','hit_index','unit_id','target_id')},
            crit_rate_percent=hit['acid_formula_comparison']['inputs']['crit_rate_percent'], models=comparison['models']))
    return select_prediction_experiments(records, scope='reuse_existing_hypothetical_hit_operands')
