"""Explicit hypothetical test conditions, without fabricated observed damage."""
from fractions import Fraction

from ..combat_formula_research import _number
from .acid_experiment_design import select_prediction_experiments
from .acid_stacking_research import SCALARS, _prediction_models, summarize_stacking, summarize_model_distinction
from .receipts import _bool, _int, _shape


def plan_acid_experiments(payload):
    """Plan discriminating test conditions; does not prove equipment/trigger legality."""
    _shape(payload, ('compare_intermediate', 'cases') + (('observations',) if 'observations' in payload else ()))
    intermediate = _bool(payload['compare_intermediate'])
    cases = payload['cases']
    if type(cases) is not list or not 1 <= len(cases) <= 256:
        raise ValueError('명시적 가설 조건 1~256개 필요')
    seen, rows, records = set(), [], []
    for case in cases:
        _shape(case, ('case_id','element','final_attack','target_defense','coefficient_permille',
                      'weakness_count','cover_reduction_permille','base_bonus_percent','terms',
                      'effective_resistance_raw','crit_rate_percent','crit_damage_percent'))
        cid = _int(case['case_id'],1,1000000,'실험 조건 ID')
        if cid in seen or case['element'] not in ('physical','acid'):
            raise ValueError('고유 실험 ID와 물리/산성 조건 필요')
        seen.add(cid)
        number_fields = ('final_attack','target_defense','coefficient_permille','base_bonus_percent','crit_rate_percent','crit_damage_percent')
        values = {k: Fraction(_number(case[k],k)) for k in number_fields}
        if values['final_attack'] <= 0 or values['target_defense'] < 0 or values['coefficient_permille'] < 0 or values['base_bonus_percent'] < -100 or values['crit_rate_percent'] < 0 or values['crit_damage_percent'] < 100:
            raise ValueError('가설 능력치 범위 오류')
        weakness = _int(case['weakness_count'],0,2,'약점 개수')
        cover = _int(case['cover_reduction_permille'],0,1000,'유효 엄폐 감소')
        raw = case['effective_resistance_raw']
        resistance = Fraction(1) if raw is None else 1 - Fraction(_int(raw,-1000000000,1000,'유효 저항 원시 계수'),1000)
        if type(case['terms']) is not list or len(case['terms']) > 64:
            raise ValueError('가설 피해 효과 레코드 0~64개 필요')
        terms, excluded = [], []
        for term in case['terms']:
            _shape(term, ('scalar','raw_permille'))
            scalar = term['scalar']
            if scalar not in SCALARS:
                raise ValueError('검토된 피해 계열만 가설 입력 가능')
            raw = _int(term['raw_permille'],-1000,1000000,'피해 효과 원시 계수')
            entry = dict(scalar=scalar, raw_permille=raw)
            if (scalar == 'element_add_poison' and case['element'] != 'acid') or (scalar == 'element_add_physics' and case['element'] != 'physical'):
                excluded.append(dict(entry, reason='different_element'))
            else:
                terms.append(entry)
        models = _prediction_models(attack=values['final_attack'], defense=values['target_defense'],
            coefficient=values['coefficient_permille']/1000, weakness=1+Fraction(weakness,10),
            cover=1-Fraction(cover,1000), base=values['base_bonus_percent']/100, terms=terms,
            resistance=resistance, crit_rate=values['crit_rate_percent']/100, crit_damage=values['crit_damage_percent']/100,
            compare_intermediate=intermediate)
        rows.append(dict(case_id=cid, element=case['element'], exact_operands={k:str(v) for k,v in values.items()},
            weakness_count=weakness,cover_reduction_permille=cover,effective_resistance_raw=case['effective_resistance_raw'],
            exact_resistance_factor=str(resistance),terms=terms,excluded=excluded,models=models,
            observation_template=dict(case_id=cid, sample_id=1, observed_critical=None, damage_offered=None,
                actual_operands_confirmed=False)))
        records.append(dict(identity=dict(case_id=cid),crit_rate_percent=values['crit_rate_percent'],models=models))
    comparison = compare_experiment_samples(payload.get('observations', []), rows)
    return dict(model_status='prospective_research_only',compare_intermediate=intermediate,
                observed_samples=comparison,
                cases=sorted(rows,key=lambda r:r['case_id']),
                experiment_design=select_prediction_experiments(records,scope='explicit_hypothetical_operands_without_observations'),
                actual_loadout_validated=False, final_damage_formula_confirmed=False, damage_scoring=False)


def compare_experiment_samples(samples, cases):
    """Compare only explicitly matched conditions; keep incomplete samples separate."""
    if type(samples) is not list or len(samples) > 4096:
        raise ValueError('실험 피해 표본 0~4096개 필요')
    indexed = {r['case_id']: r for r in cases}
    seen, rows, excluded = set(), [], []
    for sample in samples:
        _shape(sample, ('case_id','sample_id','observed_critical','damage_offered','actual_operands_confirmed'))
        cid = _int(sample['case_id'],1,1000000,'실험 조건 ID')
        sid = _int(sample['sample_id'],1,1000000,'표본 ID')
        if cid not in indexed or (cid,sid) in seen:
            raise ValueError('실험 조건/표본 참조 중복 또는 불일치')
        seen.add((cid,sid))
        confirmed = _bool(sample['actual_operands_confirmed'])
        critical = None if sample['observed_critical'] is None else _bool(sample['observed_critical'])
        damage = None if sample['damage_offered'] is None else Fraction(_number(sample['damage_offered'],'상한 전 관측 피해'))
        if damage is not None and damage < 0:
            raise ValueError('관측 피해는 음수 불가')
        receipt = dict(case_id=cid,sample_id=sid,actual_operands_confirmed=confirmed,
                       observed_critical=critical,exact_damage_offered=None if damage is None else str(damage))
        reasons = []
        if not confirmed:
            reasons.append('actual_operands_not_confirmed')
        if damage is None:
            reasons.append('missing_offered_damage')
        case = indexed[cid]
        rate = Fraction(case['exact_operands']['crit_rate_percent'])
        if (critical is True and rate == 0) or (critical is False and rate >= 100):
            reasons.append('observed_critical_outcome_disagrees_with_input_rate')
        if reasons:
            excluded.append(dict(receipt, reasons=reasons))
            continue
        models = {}
        for name, model in case['models'].items():
            selected = None if critical is None else Fraction(model['exact_critical_hit' if critical else 'exact_normal_hit'])
            models[name] = dict(model, exact_observed_offered=str(damage),
                exact_conditional_prediction=None if selected is None else str(selected),
                exact_signed_error=None if selected is None else str(damage-selected))
        rows.append(dict(receipt,models=models))
    return dict(submitted_count=len(samples), compared_count=len(rows),
                excluded_samples=sorted(excluded,key=lambda r:(r['case_id'],r['sample_id'])),
                compared_samples=sorted(rows,key=lambda r:(r['case_id'],r['sample_id'])),
                models=summarize_stacking(rows), model_distinction=summarize_model_distinction(rows),
                by_case={cid:summarize_stacking([r for r in rows if r['case_id']==cid]) for cid in sorted({r['case_id'] for r in rows})},
                operand_confirmation_is_caller_assertion=True, formula_selection_confirmed=False)
