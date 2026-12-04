"""Compare special damage to reviewed nominal bases, not direct-hit formulas."""
from fractions import Fraction
from math import ceil, floor


def _row(hit, kind, bases, source):
    offered = Fraction(hit['exact_observed_offered'])
    applied = Fraction(hit['exact_applied_damage'])
    models = {}
    for name, raw in bases.items():
        basis = Fraction(raw)
        if basis < 0:
            raise ValueError('음수 특수 피해 기준값')
        predictions = dict(unrounded=basis, ceil=ceil(basis), floor=floor(basis),
                           half_up=floor(basis + Fraction(1, 2)))
        models[name] = dict(exact_nominal_basis=str(basis), comparisons={
            mode: dict(exact_prediction=str(value), exact_signed_error=str(offered-value))
            for mode, value in predictions.items()})
    return dict(occurrence=hit['occurrence'], hit_index=hit.get('hit_index'),
                unit_id=hit['unit_id'], target_id=hit['target_id'], kind=kind,
                source=source, exact_observed_offered=str(offered), exact_applied_damage=str(applied),
                exact_offered_minus_applied=str(offered-applied), models=models,
                status='nominal_basis_only' if models else 'coefficient_unresolved',
                final_damage_formula_confirmed=False, direct_formula_applied=False)


def special_damage_report(hits, transitions, chain):
    """Use explicit chain receipts. Never replace applied damage or infer a missing hit."""
    events = {e['occurrence']: e['detail'] for e in chain['events']}
    rows = []
    for hit in hits:
        event = hit['event']
        if event == 'acid_tick':
            detail = events[hit['occurrence']]
            bases = {k: detail[k]['exact_basis'] for k in ('display_basis', 'leap_display_candidate')}
            rows.append(_row(hit, event, bases, dict(stacks=detail['stacks'], zeal=detail['zeal'],
                trigger=detail['trigger'], source_id=detail['source_id'], raw_formula_operand_mapping_confirmed=False)))
        elif event in ('toxic_death', 'toxic_forced'):
            detail = events[hit['occurrence']]
            basis = hit['research_comparison']['exact_nominal_damage_basis']
            rows.append(_row(hit, event, {'display_basis': basis}, dict(trigger=detail['trigger'],
                source_id=detail['source_id'], source_skill_id=detail['skill_id'],
                exact_permille=hit['research_comparison']['exact_permille'])))
    for hit in transitions:
        kind = hit['kind']
        ref = hit.get('research_comparison', {})
        if kind == 'mechty_observed_fixed_damage':
            rows.append(_row(hit, kind, {'fixed_attack_basis': ref['exact_nominal_damage_basis']},
                dict(skill_id=ref['skill_id'], source_occurrence=ref['source_occurrence'])))
        elif kind == 'mechty_leap_observed_damage':
            rows.append(_row(hit, kind, {}, dict(display_reference_id=ref['display_reference_id'],
                skill_id=None, action_occurrence=ref['action_occurrence'],
                dictionary_alternating_attacks=True, dictionary_basic_coefficient_permille=1300,
                dictionary_dream_burst_radius_bonus=2, observed_attack_variant_confirmed=False)))
    rows.sort(key=lambda r: (r['occurrence'], r['hit_index'] or 0))
    return dict(rows=rows, summary=summarize_special_damage(rows), damage_scoring=False,
                full_damage_coverage_confirmed=False)


def summarize_special_damage(rows):
    summary = {}
    for kind in sorted({row['kind'] for row in rows}):
        subset = [row for row in rows if row['kind'] == kind]
        models = {}
        for row in subset:
            for name, model in row['models'].items():
                for mode, comparison in model['comparisons'].items():
                    models.setdefault(name + '_' + mode, []).append(Fraction(comparison['exact_signed_error']))
        summary[kind] = dict(observed_count=len(subset),
            unresolved_count=sum(not row['models'] for row in subset),
            exact_offered_total=str(sum((Fraction(r['exact_observed_offered']) for r in subset), Fraction())),
            exact_applied_total=str(sum((Fraction(r['exact_applied_damage']) for r in subset), Fraction())),
            models={name: dict(compared_count=len(errors), exact_match_count=sum(e == 0 for e in errors),
                exact_mean_absolute_error=str(sum(map(abs, errors), Fraction())/len(errors)),
                exact_max_absolute_error=str(max(map(abs, errors)))) for name, errors in sorted(models.items())})
    return summary
