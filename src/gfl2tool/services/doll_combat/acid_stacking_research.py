"""Exact, opt-in stacking/rounding hypotheses; not a game damage formula.

Only the already reviewed, explicitly observed damage scalar records are used.
Effective defense and cover are inherited, never modified again. The base
bonus must explicitly exclude all listed effects and resistance.
"""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations
from math import ceil, floor, prod

from ..combat_formula_research import _number
from .acid_formula_comparison import summarize_formula_comparisons
from .receipts import _int, _shape
from .acid_loadout_research import LOADOUT_SCALARS, resolve_acid_loadout_terms


SCALARS = ('hit_damage', 'element_add_poison', 'behit_damage', *LOADOUT_SCALARS)


def _terms(hit, active):
    terms, excluded = [], []

    def add(origin, bid, source, scalar, raw):
        entry = dict(origin=origin, buff_id=bid, source_unit_id=source, scalar=scalar, raw_permille=raw)
        if scalar not in SCALARS:
            excluded.append(dict(entry, reason='not_reviewed_damage_scalar'))
        elif scalar == 'element_add_poison' and hit['acid_element_context']['observed_element_id'] != 4:
            excluded.append(dict(entry, reason='not_acid_hit'))
        else:
            terms.append(entry)

    for b in hit['acid_attack_buffs']['comparisons']:
        add('attack_local', b['buff_id'], hit['unit_id'], b['scalar'], b['observed_permille'])
    for b in active:
        if b['recipient_id'] == hit['unit_id']:
            add('received', b['buff_id'], b['source_unit_id'], b['nominal_scalar'], b['nominal_permille'])
    for b in hit['acid_target_context']['target_buffs']:
        for s in b['raw_scalars']:
            add('target', b['buff_id'], b['source_unit_id'], s['name'], s['nominal_value'])
    return terms, excluded


def _round(value, mode):
    if mode == 'ceil':
        return ceil(value)
    if mode == 'floor':
        return floor(value)
    return floor(value + Fraction(1, 2))


def _prediction_models(*, attack, defense, coefficient, weakness, cover, base, terms, resistance,
                       crit_rate, crit_damage, offered=None, observed_critical=None, compare_intermediate=False):
    """Pure exact hypothesis engine; all inputs already reviewed or explicitly hypothetical.

    The optional stage order is a chosen research hypothesis, not a recovered
    runtime execution order. Legacy final-only predictions retain their names.
    """
    defense_factor = attack / (attack + defense)
    skill_basis = attack * coefficient
    common = skill_basis * defense_factor * weakness * cover
    grouped = {s: sum((Fraction(t['raw_permille'], 1000) for t in terms if t['scalar'] == s), Fraction()) for s in SCALARS}
    factors = {'additive': 1 + base + sum(grouped.values()),
               'scalar_grouped': (1 + base + grouped['hit_damage']) * prod(1 + grouped[s] for s in SCALARS if s != 'hit_damage'),
               'independent_records': (1 + base) * prod(1 + Fraction(t['raw_permille'], 1000) for t in terms)}
    if any(v < 0 for v in factors.values()) or any(1 + v < 0 for v in grouped.values()) or any(t['raw_permille'] < -1000 for t in terms):
        raise ValueError('음수 피해 증가 가설 배율은 지원하지 않음')
    crit = min(Fraction(1), crit_rate)
    rows = {}
    for name, factor in factors.items():
        unrounded = common * factor * resistance
        for rounding in ('ceil', 'floor', 'half_up'):
            # Final-only model: no rounding before the normal/critical branch.
            variants = {'final_only': (unrounded, [])}
            if compare_intermediate:
                variants['precritical'] = (Fraction(_round(unrounded, rounding)), [str(_round(unrounded, rounding))])
                # One deliberately fixed stage order, with the entire chosen
                # stacking factor applied once. No rounding of each buff term.
                value = skill_basis
                trace = [str(_round(value, rounding))]
                value = Fraction(trace[0])
                for stage in (defense_factor, weakness, cover, factor, resistance):
                    value = Fraction(_round(value * stage, rounding))
                    trace.append(str(value))
                variants['each_stage'] = (value, trace)
            for stage_model, (before_crit, trace) in variants.items():
                normal = _round(before_crit, rounding)
                critical = _round(before_crit * crit_damage, rounding)
                selected = None if observed_critical is None else critical if observed_critical else normal
                key = name + '_' + rounding
                if stage_model != 'final_only':
                    key += '_' + stage_model
                row = dict(exact_damage_factor=str(factor * resistance),
                    exact_precritical_unrounded=str(unrounded), exact_normal_hit=str(normal), exact_critical_hit=str(critical),
                    exact_expected_damage=str(normal * (1 - crit) + critical * crit),
                    exact_conditional_prediction=None if selected is None else str(selected),
                    exact_observed_offered=None if offered is None else str(offered),
                    exact_signed_error=None if selected is None or offered is None else str(offered - selected))
                if stage_model != 'final_only':
                    row.update(rounding_stage_model=stage_model, exact_stage_trace=trace,
                               exact_precritical_after_stage_rounding=str(before_crit))
                rows[key] = row
    return rows


def _predictions(hit, base, terms, resistance, compare_intermediate=False):
    c = hit['acid_formula_comparison']
    inp = c['inputs']
    return _prediction_models(attack=Fraction(inp['final_attack']),
        defense=Fraction(hit['acid_target_context']['exact_observed_defense']),
        coefficient=Fraction(inp['exact_coefficient_permille']) / 1000,
        weakness=1 + Fraction(hit['acid_element_context']['observed_weakness_count'], 10),
        cover=1 - Fraction(hit['acid_target_context']['cover']['reduction_permille'], 1000),
        base=base, terms=terms, resistance=resistance, crit_rate=Fraction(inp['crit_rate_percent']) / 100,
        crit_damage=Fraction(inp['crit_damage_percent']) / 100, offered=Fraction(c['exact_observed_offered']),
        observed_critical=c['observed_critical'], compare_intermediate=compare_intermediate)


def summarize_stacking(rows):
    """Summarize only identical named hypotheses, never select a winner."""
    names = sorted({name for row in rows for name in row.get('models', {})})
    return {name: summarize_formula_comparisons([r['models'][name] for r in rows if name in r.get('models', {})]) for name in names}


def summarize_model_distinction(rows):
    """Conditional observed damage separates hypotheses, not proof of a winner."""
    names = sorted({name for row in rows for name in row.get('models', {})})
    pairs = {pair: [0, 0] for pair in combinations(names, 2)}
    known, unknown, neither = 0, 0, 0
    candidates = set(names)
    for row in rows:
        models = row['models']
        conditional = {n: r['exact_conditional_prediction'] for n, r in models.items()}
        if any(v is None for v in conditional.values()):
            unknown += 1
            continue
        known += 1
        matching = {n for n, r in models.items() if r['exact_signed_error'] == '0'}
        if not matching:
            neither += 1
        candidates.intersection_update(matching)
        for (a, b), counts in pairs.items():
            if a in conditional and b in conditional:
                counts[int(conditional[a] != conditional[b])] += 1
    return dict(known_critical_hit_count=known, unknown_critical_hit_count=unknown,
                no_exact_match_hit_count=neither,
                exact_match_on_all_conditional_hits=sorted(candidates) if known else None,
                pairs=[dict(left=a, right=b, indistinguishable_count=c[0], distinguishable_count=c[1])
                       for (a, b), c in pairs.items()],
                formula_selection_confirmed=False)


def attach_stacking_research(observations, hits, checkpoints, roster, buff_report, compare_intermediate=False):
    if type(observations) is not list or len(observations) > 4096:
        raise ValueError('타격별 중첩 비교 목록 필요')
    points = {p['occurrence']: p for p in checkpoints}
    eligible = {(h['occurrence'], h['hit_index']): h for h in hits if 'acid_formula_comparison' in h}
    seen, rows, unresolved = set(), [], []
    has_mechty = any(m['doll_id'] == 1051 for m in roster.values())
    for row in observations:
        _shape(row, ('occurrence', 'hit_index', 'target_id', 'isolated_observed', 'base_scope', 'base_bonus_percent', 'resistance_model')
               + (('loadout_context',) if 'loadout_context' in row else ()))
        has_loadout = 'loadout_context' in row
        scope = 'excludes_reviewed_terms_equipment_and_resistance' if has_loadout else 'excludes_reviewed_terms_and_resistance'
        key = (_int(row['occurrence'], 1, 1000000, '발생 번호'), _int(row['hit_index'], 1, 128, '타격 순번'))
        if key not in eligible or key in seen or row['isolated_observed'] is not True or row['base_scope'] != scope:
            raise ValueError('고유 공식 비교 타격 및 중복 배제 기준 필요')
        hit = eligible[key]
        if _int(row['target_id'], 1, 1000000, '대상 ID') != hit['target_id']:
            raise ValueError('타격 대상 불일치')
        seen.add(key)
        base = Fraction(_number(row['base_bonus_percent'], '기준 피해 증감')) / 100
        if base < -1 or row['resistance_model'] not in ('omit', 'assume_effective_permille'):
            raise ValueError('기준 배율 또는 저항 가정 오류')
        inputs = dict(base_scope=row['base_scope'], exact_base_bonus_percent=str(base * 100), resistance_model=row['resistance_model'])
        if compare_intermediate:
            inputs['intermediate_rounding_research'] = True
        if has_loadout:
            inputs['loadout_context'] = deepcopy(row['loadout_context'])
        reasons = []
        if hit['acid_formula_comparison']['status'] != 'community_research_only':
            reasons.append('formula_context_incomplete')
        if 'acid_attack_buffs' not in hit:
            reasons.append('reviewed_attack_local_snapshot_missing_or_unsupported')
        if has_mechty and (buff_report is None or buff_report['incomplete']):
            reasons.append('mechty_buff_ledger_missing_or_incomplete')
        if not reasons:
            raw = hit['acid_element_context']['observed_resistance_raw']
            resistance = Fraction(1) if row['resistance_model'] == 'omit' else 1 - Fraction(raw, 1000)
            if resistance < 0:
                reasons.append('negative_resistance_factor')
        if reasons:
            unresolved.append(dict(occurrence=key[0], hit_index=key[1], reasons=reasons))
            hit['acid_stacking_research'] = dict(inputs=inputs, status='context_incomplete', reasons=reasons)
            continue
        active = points[hit['pre_event_context_occurrence']]['active_buffs']
        terms, excluded = _terms(hit, active)
        loadout = None
        if has_loadout:
            occupied = {t['buff_id'] for t in terms + excluded}
            occupied.update(b['buff_id'] for b in hit['acid_target_context']['target_buffs'])
            loadout = resolve_acid_loadout_terms(row['loadout_context'], hit, occupied)
            if loadout['unresolved']:
                reasons = ['loadout_rules_incomplete']
                unresolved.append(dict(occurrence=key[0], hit_index=key[1], reasons=reasons))
                hit['acid_stacking_research'] = dict(inputs=inputs, status='context_incomplete', reasons=reasons, loadout=loadout)
                continue
            terms.extend(loadout['terms'])
            excluded.extend(loadout['excluded'])
        comparison = dict(inputs=inputs, status='stacking_hypotheses_only', terms=terms, excluded=excluded,
                          exact_resistance_factor=str(resistance), models=_predictions(hit, base, terms, resistance, compare_intermediate),
                          final_damage_formula_confirmed=False, full_buff_state_confirmed=False)
        if loadout is not None:
            comparison['loadout'] = loadout
        hit['acid_stacking_research'] = comparison
        rows.append(comparison)
    missing = [dict(occurrence=n, hit_index=i) for n, i in sorted(eligible.keys() - seen)]
    return dict(eligible_hit_count=len(eligible), calculated_count=len(rows), missing_hits=missing, unresolved_hits=unresolved,
                incomplete=bool(missing or unresolved), models=summarize_stacking(rows),
                model_distinction=summarize_model_distinction(rows), damage_scoring=False,
                formula_selection_confirmed=False)
