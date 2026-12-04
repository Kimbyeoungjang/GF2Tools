"""Local, sparse hit observations and bounded exact critical outcome diagnostics."""
from fractions import Fraction

from .critical_distribution import critical_outcome_distribution
from .dummy_validation import prepare_dummy_plan, _damage
from .receipts import _int, _shape


def _scope_rows(plan):
    return [r for r in plan['ledger']['hits'] if plan['protocol']['damage_scope']=='all_recorded' or r['kind']=='engine_hit']


def inspect_dummy_distribution(*, protocol, scenario):
    plan = prepare_dummy_plan(protocol=protocol, scenario=scenario)
    result = critical_outcome_distribution(_scope_rows(plan))
    return dict(plan_token=plan['plan_token'], coverage_flags=plan['coverage_flags'], distribution=result,
                predicted_expected=plan['predicted_expected'], full_battle_confirmed=False)


def compare_dummy_hits(*, protocol, scenario, plan_token, observations, research_damage_offered_confirmed=False):
    """Compare explicitly identified hits, not align arbitrary game totals to a replay.

    Unknown critical flags and missing first-hit evidence retain all feasible
    alternatives. A match to one alternative never establishes its probability.
    """
    plan = prepare_dummy_plan(protocol=protocol, scenario=scenario)
    if plan_token != plan['plan_token']:
        raise ValueError('검증 계획 토큰 불일치')
    if type(research_damage_offered_confirmed) is not bool:
        raise ValueError('연구 피해 관측 확인 여부는 true/false 필요')
    rows = {r['occurrence']:r for r in _scope_rows(plan)}
    if not isinstance(observations,list) or not 1<=len(observations)<=200:
        raise ValueError('1~200개 타격 관측 필요')
    seen, runs = set(), {}
    for item in observations:
        _shape(item, ('run_id','occurrence','damage','critical'))
        rid = _int(item['run_id'],1,1000000,'반복 번호')
        occurrence = _int(item['occurrence'],1,1000000000,'타격 번호')
        if occurrence not in rows or (rid,occurrence) in seen:
            raise ValueError('타격 번호 불일치 또는 중복')
        if item['critical'] is not None and type(item['critical']) is not bool:
            raise ValueError('치명 관측 true/false/null 필요')
        _damage(item['damage'])
        seen.add((rid,occurrence))
        runs.setdefault(rid,{})[occurrence] = item

    def first_flags(row, observed):
        p = Fraction(row['critical_probability'])
        return {flag for flag, damage, prob in ((False,row['normal_hit'],1-p),(True,row['critical_hit'],p))
                if prob>0 and (observed['critical'] is None or observed['critical']==flag)
                and (observed['damage']==damage)}

    def possibilities(row, observed, first, allowed_first=None):
        if row['expected_damage'] is None:
            return []
        if not row['conditional_critical']:
            p = Fraction(row['critical_probability'])
            candidates = [(False,row['normal_hit'],1-p),(True,row['critical_hit'],p)]
        else:
            branch = row['critical_branches']
            p = Fraction(branch['first_critical_probability'])
            candidates = []
            for flag, weight, suffix in ((False,1-p,'normal'),(True,p,'critical')):
                if allowed_first is not None and flag not in allowed_first:
                    continue
                if first is not None and first['critical'] is not None and first['critical'] != flag:
                    continue
                hit = branch[f'if_first_{suffix}']
                q = Fraction(branch[f'if_first_{suffix}_probability'])
                candidates.extend([(False,hit['normal_hit'],weight*(1-q)),(True,hit['critical_hit'],weight*q)])
        return sorted({int(v) for flag,v,prob in candidates if prob>0 and (observed['critical'] is None or observed['critical']==flag)})

    results, pairs = [], []
    for rid, items in sorted(runs.items()):
        for occurrence, observed in sorted(items.items()):
            row = rows[occurrence]
            first = items.get(row.get('first_hit'))
            # If the first damage disagrees with the model, retain the original
            # flag-only diagnosis for the second; do not turn an upstream damage
            # mismatch into a spurious second-hit impossibility.
            allowed = first_flags(rows[row['first_hit']], first) if first is not None else None
            candidates = possibilities(row, observed, first, allowed or None)
            if row['conditional_critical'] and first is not None:
                joint = [flag for flag in sorted(allowed)
                         if observed['damage'] in possibilities(row, observed, first, {flag})]
                pairs.append(dict(run_id=rid, first_occurrence=row['first_hit'], second_occurrence=occurrence,
                                  unit_id=row['unit_id'], first_compatible_critical_flags=sorted(allowed),
                                  joint_compatible_first_flags=joint,
                                  status='compatible_joint_outcome' if joint else 'incompatible_joint_outcome'))
            actual = observed['damage']
            status = ('missing_model' if row['expected_damage'] is None else 'impossible_critical_state' if not candidates
                      else 'exact_match' if candidates == [actual] else 'compatible_alternative' if actual in candidates
                      else 'damage_mismatch')
            nearest = min((abs(actual-v) for v in candidates),default=None)
            results.append(dict(run_id=rid,occurrence=occurrence,unit_id=row['unit_id'],turn=row['turn'],skill_id=row['skill_id'],
                                kind=row['kind'],observed_damage=actual,observed_critical=observed['critical'],
                                possible_modeled_damage=candidates,status=status,nearest_absolute_error=nearest))
    counts = {s:sum(r['status']==s for r in results) for s in ('exact_match','compatible_alternative','damage_mismatch','impossible_critical_state','missing_model')}
    units = {}
    for r in results:
        unit = units.setdefault(r['unit_id'],{})
        unit[r['status']] = unit.get(r['status'],0)+1
    research = {}
    if research_damage_offered_confirmed:
        if protocol['damage_scope'] != 'all_recorded' or protocol['mode'] != 'manual_replay':
            raise ValueError('동일 수동 재생의 상한 전 피해 관측 필요')
        research['research_hypothesis_comparison'] = _compare_research_hypotheses(rows, runs)
    return dict(plan_token=plan_token,coverage_flags=plan['coverage_flags'],results=results,status_counts=counts,by_unit=units, **research,
                observed_hit_count=len(results),conditional_pair_diagnostics=pairs,full_battle_confirmed=False,calibrated=False,optimizer_changed=False,
                scope='Manually aligned hits only; sparse observations are not complete battle totals. Critical alternatives are conditional on fixed replay, not actual AI or trigger probabilities. Joint diagnostics use both observed damage values when available; a mismatch is not a probability estimate.')


def _compare_research_hypotheses(rows, runs):
    """Use identical explicit pre-cap samples for both attenuation hypotheses.

    Unknown critical status uses nearest compatible arithmetic outcome, not a
    fitted critical probability or a claim of actual automatic-combat accuracy.
    """
    names = ('whole_component_atk_defense', 'hp_component_bypasses_defense')
    samples = []
    skipped = 0
    for run_id, items in sorted(runs.items()):
        for occurrence, observed in sorted(items.items()):
            model = rows[occurrence].get('compound_damage_comparison', {}).get('model', {})
            if model.get('hypothesis') != 'compare_hp_attenuation':
                skipped += 1
                continue
            candidates = (model, model['alternatives'][0])
            if candidates[1]['hypothesis'] != names[1]:
                raise ValueError('비교 가설 구조 불일치')
            flag = observed['critical']
            outcomes = [sorted({int(c[key]) for key in ('normal_hit', 'critical_hit')
                                if flag is None or (key == 'critical_hit') == flag}) for c in candidates]
            actual = observed['damage']
            errors = [min(abs(actual-v) for v in values) for values in outcomes]
            samples.append(dict(run_id=run_id, occurrence=occurrence, unit_id=rows[occurrence]['unit_id'],
                                observed_damage=actual, observed_critical=flag,
                                distinguishes_predictions=outcomes[0]!=outcomes[1],
                                exact_match_hypotheses=[name for name, error in zip(names,errors) if error==0],
                                hypotheses={name:dict(possible_damage=values, nearest_absolute_error=error)
                                            for name, values, error in zip(names,outcomes,errors)}))
    if not samples:
        raise ValueError('비교 가능한 복합 피해 연구 관측 필요')
    informative = [s for s in samples if s['distinguishes_predictions']]
    summary = {}
    for name in names:
        errors = [s['hypotheses'][name]['nearest_absolute_error'] for s in samples]
        info_errors = [s['hypotheses'][name]['nearest_absolute_error'] for s in informative]
        summary[name] = dict(sample_count=len(samples), exact_match_count=errors.count(0),
            exclusive_match_count=sum(s['exact_match_hypotheses']==[name] for s in samples),
            exact_mean_nearest_absolute_error=str(Fraction(sum(errors),len(errors))),
            informative_mean_nearest_absolute_error=str(Fraction(sum(info_errors),len(info_errors))) if info_errors else None)
    return dict(samples=samples, hypotheses=summary, compared_count=len(samples), skipped_count=skipped,
                informative_count=len(informative), unknown_critical_count=sum(s['observed_critical'] is None for s in samples),
                hypothesis_confirmed=False, calibrated=False, optimizer_changed=False,
                scope='Same manually aligned pre-cap hits; nearest arithmetic error, not a probability or full battle estimate.')
