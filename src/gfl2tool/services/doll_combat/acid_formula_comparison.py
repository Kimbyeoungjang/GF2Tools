"""Opt-in community formula residuals; never apply damage or score a roster."""
from decimal import Decimal, localcontext
from fractions import Fraction

from ..combat_formula_research import research_damage_scenario, _number
from .acid_target_context import _eligible
from .receipts import _bool, _int, _shape

# (execution skill, raw literal pow). Parent cast IDs retain their identity.
LITERAL = {sid: (sid, coef) for ids, coef in (
    ((10520701, 10520702, 10210701, 10210702, 10210711, 10210712), 900),
    ((10520703,), 1100), ((10520101, 10520501, 10510101, 10510102), 800),
    ((10520502, 10210401, 10210402, 10210403), 1000),
    ((102108011, 102108031, 102109081), 500),
    ((10210501, 10210502, 10210511, 10210512), 850),
    ((10510501, 10510502, 10510511, 10510512), 1300),
) for sid in ids}
LITERAL.update({sid: (sid * 10 + 1, 1000) for sid in
                (10520401, 10520402, 10520403, 10520411, 10520412, 10520413)})


def coefficient(hit):
    sid = hit['skill_id']
    event = hit['event']
    if event in ('precision_secondary', 'tusk_attack'):
        raw = hit['research_comparison']['exact_permille']
        if sid in (105205012, 105205022, 105209081) and raw is not None:
            return sid, Fraction(raw), 'existing_reviewed_dynamic_candidate'
        return None
    if sid in LITERAL and (not event.startswith('ally_') or 'klukai_ally_conditions' in hit):
        source, raw = LITERAL[sid]
        return source, Fraction(raw), 'reviewed_literal_command'
    return None


def _decimal(value):
    number = Fraction(value)
    return Decimal(number.numerator) / Decimal(number.denominator)


def summarize_formula_comparisons(rows):
    compared = [r for r in rows if r['exact_signed_error'] is not None]
    errors = [Fraction(r['exact_signed_error']) for r in compared]
    return dict(calculated_count=len(rows), conditional_compared_count=len(compared),
                exact_match_count=sum(e == 0 for e in errors),
                exact_mean_absolute_error=str(sum(map(abs, errors), Fraction()) / len(errors)) if errors else None,
                exact_signed_error_total=str(sum(errors, Fraction())) if errors else None,
                exact_max_absolute_error=str(max(map(abs, errors))) if errors else None,
                exact_mean_offered_minus_expected=str(sum((Fraction(r['exact_observed_offered']) - Fraction(r['exact_expected_damage']) for r in rows), Fraction()) / len(rows)) if rows else None,
                expectation_difference_is_descriptive=True)


def attach_formula_comparisons(observations, hits, target_report, element_report):
    if type(observations) is not list or len(observations) > 4096:
        raise ValueError('타격별 공식 비교 목록 필요')
    eligible = {(h['occurrence'], h['hit_index']): h for h in hits if _eligible(h) and coefficient(h) is not None}
    blocked = {(r['occurrence'], r['hit_index']) for report in (target_report, element_report)
               for field in ('missing_hits', 'unresolved_hits', 'same_occurrence_gaps') for r in report.get(field, [])}
    seen, unresolved, rows = set(), [], []
    for row in observations:
        _shape(row, ('occurrence', 'hit_index', 'target_id', 'isolated_observed', 'model',
                     'final_attack', 'damage_bonus_percent', 'crit_rate_percent', 'crit_damage_percent', 'observed_critical'))
        key = (_int(row['occurrence'], 1, 1000000, '발생 번호'), _int(row['hit_index'], 1, 128, '타격 순번'))
        if key not in eligible or key in seen or row['isolated_observed'] is not True or row['model'] != 'assume_community_final_operands':
            raise ValueError('고유 직접 타격 및 최종 능력치 가정 필요')
        hit = eligible[key]
        if _int(row['target_id'], 1, 1000000, '대상 ID') != hit['target_id']:
            raise ValueError('타격 대상 불일치')
        seen.add(key)
        critical = None if row['observed_critical'] is None else _bool(row['observed_critical'])
        names = ('final_attack', 'damage_bonus_percent', 'crit_rate_percent', 'crit_damage_percent')
        values = {name: _number(row[name], name) for name in names}
        if values['final_attack'] <= 0 or values['damage_bonus_percent'] < -100 or values['crit_rate_percent'] < 0 or values['crit_damage_percent'] < 100:
            raise ValueError('최종 능력치 범위 오류')
        source, raw, provenance = coefficient(hit)
        target, element = hit.get('acid_target_context'), hit.get('acid_element_context')
        inputs = dict(model=row['model'], execution_skill_id=source, exact_coefficient_permille=str(raw),
                      coefficient_provenance=provenance, **{name: str(Fraction(v)) for name, v in values.items()})
        if key in blocked or target is None or element is None:
            unresolved.append(dict(occurrence=key[0], hit_index=key[1], reason='context_incomplete'))
            hit['acid_formula_comparison'] = dict(inputs=inputs, status='context_incomplete')
            continue
        # Existing target snapshots must be effective values: do not reapply listed
        # armor/cover modifiers. The explicit final bonus includes any assumed resistance effect.
        with localcontext() as ctx:
            ctx.prec = 256
            model = research_damage_scenario(**values, target_defense=_decimal(target['exact_observed_defense']),
                skill_multiplier=_decimal(raw / 1000), weakness_count=element['observed_weakness_count'],
                cover_multiplier=Decimal(1) - Decimal(target['cover']['reduction_permille']) / 1000)
        selected = None if critical is None else model['critical_hit' if critical else 'normal_hit']
        offered = Fraction(hit['exact_observed_offered'])
        comparison = dict(inputs=inputs, status='community_research_only', observed_critical=critical,
            exact_normal_hit=str(Fraction(model['normal_hit'])), exact_critical_hit=str(Fraction(model['critical_hit'])),
            exact_expected_damage=str(Fraction(model['expected_damage'])), exact_conditional_prediction=None if selected is None else str(Fraction(selected)),
            exact_observed_offered=str(offered), exact_signed_error=None if selected is None else str(offered - Fraction(selected)),
            final_damage_formula_confirmed=False)
        hit['acid_formula_comparison'] = comparison
        rows.append(dict(comparison, unit_id=hit['unit_id']))
    missing = [dict(occurrence=n, hit_index=i) for n, i in sorted(eligible.keys()-seen)]
    unsupported = [dict(occurrence=h['occurrence'], hit_index=h['hit_index']) for h in hits if _eligible(h) and coefficient(h) is None]
    return dict(eligible_hit_count=len(eligible), observed_hit_count=len(seen), missing_hits=missing,
                unresolved_hits=unresolved, unsupported_hits=unsupported, incomplete=bool(missing or unresolved or unsupported),
                summary=summarize_formula_comparisons(rows), by_unit={u: summarize_formula_comparisons([r for r in rows if r['unit_id']==u]) for u in sorted({r['unit_id'] for r in rows})},
                model_status='community_research_only', damage_scoring=False)
