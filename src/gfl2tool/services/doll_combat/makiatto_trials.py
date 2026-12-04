"""Repeated, validated manual replays; exact errors, never automatic calibration."""
from fractions import Fraction
from .receipts import _shape, _int
from .makiatto_sequence import sequence_observations


def _sample(row, run_id, bridge, owner):
    comparison = row['conversion_comparison']
    enhancement = comparison.get('enhancement_comparison')
    candidates = {f'base_{key}': value for key, value in comparison['candidates'].items()}
    if enhancement is not None:
        candidates.update({f'enhanced_{key}': value for key, value in enhancement['candidates'].items()})
    actual = Fraction(comparison['exact_observed_delta'])
    predictions = {name: Fraction(value['exact_capped_gain']) for name, value in candidates.items()}
    recipient = 'provider' if row.get('recipient_id', owner) == bridge['provider_id'] else 'ally'
    commands = None if enhancement is None else sorted(enhancement['command_buff_ids'])
    return dict(run_id=run_id, occurrence=row['occurrence'], provider_rank=bridge['provider_rank'],
                recipient_role=recipient, formula_id=comparison['formula_id'], command_buff_ids=commands,
                exact_observed_gain=str(actual), exact_remaining_capacity=comparison['exact_remaining_capacity'],
                observed_above_cap=comparison['observed_above_cap'],
                distinguishable=len(set(predictions.values())) > 1,
                exact_matches=[name for name, value in predictions.items() if actual == value],
                candidates={name: dict(exact_prediction=str(value), exact_signed_error=str(actual-value))
                            for name, value in predictions.items()})


def _cohort_summary(samples):
    informative = [s for s in samples if s['distinguishable']]
    names = list(samples[0]['candidates'])
    metrics = {}
    for name in names:
        errors = [abs(Fraction(s['candidates'][name]['exact_signed_error'])) for s in samples]
        info_errors = [abs(Fraction(s['candidates'][name]['exact_signed_error'])) for s in informative]
        metrics[name] = dict(exact_matches=errors.count(0),
            exclusive_matches=sum(s['exact_matches'] == [name] for s in samples),
            exact_mean_absolute_error=str(sum(errors)/len(errors)),
            exact_informative_mean_absolute_error=str(sum(info_errors)/len(info_errors)) if info_errors else None,
            exact_max_absolute_error=str(max(errors)))
    consistent = [name for name in names if all(name in s['exact_matches'] for s in samples)]
    return dict(sample_count=len(samples), run_count=len({s['run_id'] for s in samples}),
                informative_count=len(informative), nondiscriminating_count=len(samples)-len(informative),
                unmatched_count=sum(not s['exact_matches'] for s in samples),
                above_cap_count=sum(s['observed_above_cap'] for s in samples),
                all_samples_exact_candidates=consistent, metrics=metrics,
                status='no_consistent_candidate' if not consistent else 'single_consistent_candidate' if len(consistent)==1 else 'ambiguous',
                runtime_confirmed=False)


def _stability_sample(row, run_id):
    receipt = row['target_receipt']
    raw = receipt['nominal_stability_damage']
    before, after = receipt['before']['stability'], receipt['after']['stability']
    observed = before-after
    missed = row.get('hit_observed') is False or row.get('chain_hit', {}).get('hit_observed') is False
    expected = min(before, raw) if raw is not None and not missed else None
    extra = {}
    if row['event'] in ('alva_ultimate', 'alva_ultimate_multi', 'alva_echo_hit'):
        models = row.get('ultimate',row.get('attack'))['models']
        raw_operand = models.get('raw_operand',{}).get('nominal_stability_damage')
    else:
        raw_operand = None
    if raw_operand is not None:
        extra = dict(raw_operand_nominal=raw_operand, raw_operand_clamped=min(before, raw_operand),
                     raw_operand_signed_error=observed-min(before, raw_operand))
    return dict(run_id=run_id, occurrence=row['occurrence'], target_id=receipt['target_id'],
                event=row['event'], before=before, after=after, nominal_argument=raw,
                observed_decrease=observed, nominal_clamped_decrease=expected,
                nominal_clipped=None if expected is None else before < raw,
                observed_zero_after=after == 0,
                uncapped_decrease_comparable=(not missed and raw is not None and before > 0
                                              and after > 0 and observed >= 0 and before >= raw),
                signed_error=None if expected is None else observed-expected,
                status='missed' if missed else 'unknown_nominal' if raw is None else 'net_recovery' if observed < 0 else
                'zero_gauge' if before == 0 else 'exact_match' if observed == expected else 'mismatch', **extra)


def _damage_sample(row, indexed, rid, rank, keys, provider_rank):
    """Use only explicit offered damage; never use capped HP/shield losses as a proxy."""
    event = row['event']
    target = row.get('target_receipt', {})
    before = (target.get('before') or {}).get('stability')
    after = (target.get('after') or {}).get('stability')
    models, offered, critical, missing, missed, skill = {}, None, None, False, False, None
    if event == 'alva_counter_damage':
        hit = indexed[row['counter_occurrence']]['counter']
        skill = hit['skill_id']
        offered = row['damage']['observed_damage_offered']
        critical = row['damage']['critical_observed']
        comparison = row.get('damage_comparison')
        if comparison is not None:
            models['current'] = comparison['model']
        key_baseline = row.get('before_attack_key_comparison')
        if key_baseline is not None:
            models['without_attack_key_counter'] = key_baseline['model']
        baseline = row.get('before_effect_comparison')
        if baseline is not None:
            models['without_alva_effect'] = baseline['model']
    elif event in ('alva_ultimate', 'alva_ultimate_multi','alva_echo_hit','alva_direct_attack'):
        hit = row.get('ultimate',row.get('attack'))
        skill = hit['skill_id']
        offered = hit['damage_observation']['observed_damage_offered']
        critical = hit['damage_observation']['critical_observed']
        models['current'] = hit['models']['displayed_spend']['damage']
        if 'raw_operand' in hit['models']:
            models['raw_operand'] = hit['models']['raw_operand']['damage']
        if 'alva_attack_key_projection' in hit:
            for label, model in hit['alva_attack_key_projection']['baseline_models'].items():
                models['without_attack_key_'+label] = model['damage']
    elif event == 'ambush_hit_confirmed':
        parent = indexed[row['ambush_occurrence']]
        hit = parent['ambush']
        skill = hit['skill_id']
        missed = not row['hit_observed']
        damage = row.get('damage_observation', {})
        offered, critical = damage.get('observed_damage_offered'), damage.get('critical_observed')
        projection = hit.get('alva_ally_ice_projection', {})
        comparison = hit.get('damage_comparison')
        if comparison is not None:
            models['without_alva_effect' if projection else 'current'] = comparison['model']
        if projection.get('damage_comparison') is not None:
            models['current'] = projection['damage_comparison']['after']['model']
        ice = parent.get('ice_receipt', {})
        missing = ice.get('condition_missing', False) or ice.get('ambiguous_priority', False)
    elif event in ('chain_first_hit', 'chain_second_hit'):
        hit = row['chain_hit']
        skill, critical = hit['skill_id'], hit['critical_observed']
        missed = not hit['hit_observed']
        projection = hit.get('alva_ally_ice_projection', {})
        offered = projection.get('observed_damage_offered')
        missing = not hit['ice_condition_complete']
        if hit['damage'] is not None:
            models['without_alva_effect' if projection else 'current'] = hit['damage']
            if projection.get('after') is not None:
                models['current'] = projection['after']
        elif hit['conditional_branches']:
            for name, model in hit['conditional_branches'].items():
                models['without_alva_effect_'+name if projection else name] = model
            for name, model in (projection.get('after_branches') or {}).items():
                models[name] = model
    elif event == 'ice' and row.get('ice_receipt', {}).get('event') == 'pro_hit':
        hit = row['ice_receipt']
        event, skill = 'pro_hit', hit['skill_id']
        offered, critical = hit['damage_offered'], hit['observed_critical']
        ice = hit['ice_condition']
        missing = ice['condition_missing'] or ice['ambiguous_priority']
        models['current'] = hit['after']
    else:
        return None
    status = ('missed' if missed else 'missing_offered' if offered is None else
              'incomplete_condition' if missing else 'unknown_critical' if critical is None else
              'unknown_branch' if models and 'current' not in models and any('if_first_' in k for k in models) else
              'missing_model' if 'current' not in models else 'comparable')
    actual = Fraction(offered) if offered is not None else None
    predictions = {}
    if actual is not None and not missed and not missing:
        for name, model in models.items():
            for flag in ((False, True) if critical is None else (critical,)):
                field = 'critical_hit' if flag else 'normal_hit'
                prediction = Fraction(model[field])
                label = name + ('_critical' if flag else '_normal') if critical is None else name
                predictions[label] = dict(exact_prediction=str(prediction), exact_signed_error=str(actual-prediction))
    extra = (dict(spent_points=hit['spent_points'], raw_potential_operand=hit['raw_potential_operand'])
             if event in ('alva_ultimate', 'alva_ultimate_multi','alva_echo_hit') else {})
    if 'alva_attack_key_projection' in hit:
        extra['alva_attack_key_stacks'] = hit['alva_attack_key_projection']['stacks']
    leap = hit.get('alva_ally_ice_projection',{}).get('leap_defense')
    if leap:
        extra['alva_leap_defense_permille'] = leap['defense_ignore_permille']
    return dict(run_id=rid, occurrence=row['occurrence'], event=event, skill_id=skill,
                makiatto_rank=rank, key_ids=sorted(keys), provider_rank=provider_rank,
                target_id=target.get('target_id', hit.get('target_id')),
                stability_before=before, stability_after=after,
                gauge_state='unknown' if before is None else 'zero' if before == 0 else 'positive',
                critical_observed=critical, exact_observed_offered=None if actual is None else str(actual),
                status=status, predictions=predictions, **extra)


def _damage_cohorts(samples):
    groups = {}
    for s in samples:
        if s['status'] != 'comparable':
            continue
        key = (s['event'], s['skill_id'], s['makiatto_rank'], tuple(s['key_ids']), s['provider_rank'],
               s['gauge_state'], s['critical_observed'], s.get('spent_points'), s.get('raw_potential_operand'),
               s.get('alva_attack_key_stacks'), s.get('alva_leap_defense_permille'), tuple(sorted(s['predictions'])))
        groups.setdefault(key, []).append(s)
    output = []
    for key, rows in groups.items():
        metrics = {}
        for name in key[-1]:
            errors = [Fraction(s['predictions'][name]['exact_signed_error']) for s in rows]
            metrics[name] = dict(exact_matches=errors.count(0),
                                 exact_mean_signed_error=str(sum(errors)/len(errors)),
                                 exact_mean_absolute_error=str(sum(map(abs, errors))/len(errors)),
                                 exact_max_absolute_error=str(max(map(abs, errors))))
        output.append(dict(event=key[0], skill_id=key[1], makiatto_rank=key[2], key_ids=list(key[3]),
                           provider_rank=key[4], gauge_state=key[5], critical_observed=key[6],
                           sample_count=len(rows), run_count=len({s['run_id'] for s in rows}),
                           metrics=metrics, samples=[dict(run_id=s['run_id'], occurrence=s['occurrence'], **({'hit_index':s['hit_index'], 'target_id':s['target_id']} if 'hit_index' in s else {})) for s in rows],
                           controlled_conditions_confirmed=False, stability_break_confirmed=False,
                           **(dict(alva_attack_key_stacks=key[9]) if key[9] is not None else {}),
                           **(dict(alva_leap_defense_permille=key[10]) if key[10] is not None else {}),
                           **(dict(spent_points=key[7], raw_potential_operand=key[8]) if key[0] in ('alva_ultimate', 'alva_ultimate_multi','alva_echo_hit') else {})))
    return output


def _thorn_base_sample(row, rid, provider_rank):
    """Compare offered damage to nominal BASE values, not final damage models."""
    hit = row['thorn']
    actual = Fraction(hit['damage_observation']['observed_damage_offered'])
    candidates = {'displayed_base': Fraction(hit['exact_displayed_base'])}
    if hit['exact_raw_base'] is not None:
        candidates['raw_base'] = Fraction(hit['exact_raw_base'])
    leap = hit.get('leap_key_candidate')
    if leap:
        candidates['leap_displayed_base'] = Fraction(leap['exact_displayed_base'])
    return dict(run_id=rid, occurrence=row['occurrence'], target_id=hit['target_id'],
                provider_rank=provider_rank, skill_id=hit['skill_id'], absorbed=hit['absorbed'],
                raw_count_operand=hit['raw_count_operand'], critical_observed=hit['damage_observation']['critical_observed'],
                exact_observed_offered=str(actual), distinguishable=len(set(candidates.values())) > 1,
                exact_matches=[name for name, value in candidates.items() if value == actual],
                candidates={name: dict(exact_prediction=str(value), exact_signed_error=str(actual-value))
                            for name, value in candidates.items()},
                observed_above_cap=False, final_damage_formula_confirmed=False,
                **(dict(leap_key_observed=True) if leap else {}))


def _thorn_base_cohorts(samples):
    groups = {}
    for sample in samples:
        key = (sample['provider_rank'], sample['skill_id'], sample['raw_count_operand'], sample['critical_observed'], bool(sample.get('leap_key_observed')))
        groups.setdefault(key, []).append(sample)
    output = []
    for key, rows in groups.items():
        summary = _cohort_summary(rows)
        summary.pop('above_cap_count')
        if key[2] is None:
            summary['status'] = 'raw_operand_missing'
        output.append(dict(provider_rank=key[0], skill_id=key[1], raw_count_operand=key[2], critical_observed=key[3],
                           samples=rows, **summary, final_damage_formula_confirmed=False,
                           comparison_scope='offered_damage_vs_base_only', **(dict(leap_key_observed=True) if key[4] else {})))
    return output


def repeated_observations(module, allowed, state, rank):
    """Revalidate each run, then aggregate only comparable explicit observations."""
    _shape(state, ('runs',))
    runs = state['runs']
    if not isinstance(runs, list) or not 1 <= len(runs) <= 32:
        raise ValueError('반복 관측 1~32개 필요')
    ids, cohorts, stability, summaries, damage = set(), {}, [], [], []
    thorn_bases, cycle_samples, stability_key_samples, attack_key_samples = [], [], [], []
    multi_runs, ally_stability_samples, survival_samples = [], [], []
    hit_resolutions = []
    for run in runs:
        _shape(run, ('run_id', 'state'))
        rid = _int(run['run_id'], 1, 1000000, '실험 ID')
        if rid in ids:
            raise ValueError('실험 ID 중복')
        ids.add(rid)
        result = sequence_observations(module, allowed, run['state'], rank)
        if (result['open_action_ids'] or result['pending_chain_first_hit'] is not None
                or result.get('vitals', {}).get('pending_cast_occurrence') is not None):
            raise ValueError('종료된 적 행동 및 연속 타격 관측 필요')
        conversion_count = 0
        stability_count = 0
        damage_count = 0
        thorn_count = 0
        indexed = {r['occurrence']: r for r in result['observations']}
        cycle_count = 0
        ally_stability_count = 0
        survival_count = 0
        resolution_count = 0
        for row in result['observations']:
            if 'ally_hit_resolution' in row:
                hit_resolutions.append(dict(run_id=rid, action_id=row['action_id'], occurrence=row['occurrence'],
                                            outcome=row['outcome'], **row['ally_hit_resolution']))
                resolution_count += 1
            if row['event'] == 'ally_stability_damage':
                ally_stability_samples.append(dict(run_id=rid, occurrence=row['occurrence'], **row['ally_stability']))
                ally_stability_count += 1
                if 'ally_survival' in row:
                    survival_samples.append(dict(run_id=rid, occurrence=row['occurrence'], **row['ally_survival']))
                    survival_count += 1
            if row['event'] == 'alva_cycle_gain':
                cycle_samples.append(dict(run_id=rid, occurrence=row['occurrence'], provider_rank=result['alva_bridge']['provider_rank'], **row['alva_cycle']))
                cycle_count += 1
            elif row['event'] == 'alva_attack_key_gain':
                attack_key_samples.append(dict(run_id=rid, occurrence=row['occurrence'], provider_rank=result['alva_bridge']['provider_rank'], **row['alva_cycle']))
                cycle_count += 1
            elif row['event'] == 'alva_stability_key_observation':
                stability_key_samples.append(dict(run_id=rid, occurrence=row['occurrence'], **row['alva_cycle']))
                cycle_count += 1
        if any(r['event']=='alva_ultimate_multi' for r in result['observations']):
            multi_runs.append(rid)
        # Keep cast identity while presenting every observed target as its own sample.
        expanded = []
        for row in result['observations']:
            if row['event'] == 'alva_echo':
                for hit in row['echo']['hits']:
                    expanded.append(dict(event='alva_echo_hit', occurrence=row['occurrence'], **hit))
                continue
            if row['event'] != 'alva_ultimate_multi':
                expanded.append(row)
                continue
            multi = row['ultimate_multi']
            for hit in multi['hits']:
                expanded.append(dict(event=row['event'], occurrence=row['occurrence'],
                                     conversion_scope='per_target', **hit))
            if multi['conversions']:
                expanded.append(dict(event='alva_ultimate_total_conversion', occurrence=row['occurrence'],
                                     conversion_scope='cast_total', conversions=multi['conversions']))
        for row in expanded:
            if row['event'] == 'alva_thorn_break_attack':
                thorn_bases.append(_thorn_base_sample(row, rid, result['alva_bridge']['provider_rank']))
                thorn_count += 1
            sample = _damage_sample(row, indexed, rid, rank, run['state']['key_ids'],
                                    result.get('alva_bridge', {}).get('provider_rank'))
            if sample is not None:
                if 'hit_index' in row:
                    sample['hit_index'] = row['hit_index']
                damage.append(sample)
                damage_count += sample['exact_observed_offered'] is not None
            conversions = [row] if row['event'] == 'alva_shield_conversion' else []
            if row['event'] in ('alva_ultimate', 'alva_ultimate_multi'):
                conversions = [dict(occurrence=row['occurrence'], recipient_id=c['recipient_id'],
                                    conversion_comparison=c['comparison']) for c in row['ultimate']['conversions']]
            if row['event'] == 'alva_ultimate_total_conversion':
                conversions = [dict(occurrence=row['occurrence'], recipient_id=c['recipient_id'],
                                    conversion_comparison=c['comparison']) for c in row['conversions']]
            for conversion in conversions:
                sample = _sample(conversion, rid, result['alva_bridge'], run['state']['owner_id'])
                scope = row.get('conversion_scope', 'single_target') if row['event'] != 'alva_shield_conversion' else 'counter'
                if 'hit_index' in row:
                    sample.update(hit_index=row['hit_index'], target_id=row['target_receipt']['target_id'])
                sample['conversion_scope'] = scope
                commands = sample['command_buff_ids']
                key = (sample['provider_rank'], sample['formula_id'], sample['recipient_role'],
                       None if commands is None else tuple(commands), scope)
                cohorts.setdefault(key, []).append(sample)
                conversion_count += 1
            if 'nominal_stability_damage' in row.get('target_receipt', {}):
                sample = _stability_sample(row, rid)
                if 'hit_index' in row:
                    sample['hit_index'] = row['hit_index']
                stability.append(sample)
                stability_count += 1
        if not conversion_count and not stability_count and not damage_count and not thorn_count and not cycle_count and not ally_stability_count and not resolution_count:
            raise ValueError('반복 실험마다 보호막 전환, 추적 타격, 상한 전 피해 또는 앨바 자원/안정 효과 관측 필요')
        summaries.append(dict(run_id=rid, conversion_count=conversion_count, stability_count=stability_count, damage_count=damage_count, thorn_base_count=thorn_count,
                              **(dict(ally_stability_count=ally_stability_count) if ally_stability_count else {}),
                              **(dict(ally_survival_count=survival_count) if survival_count else {}),
                              **(dict(ally_hit_resolution_count=resolution_count) if resolution_count else {})))
    groups = [dict(provider_rank=key[0], formula_id=key[1], recipient_role=key[2],
                   command_buff_ids=None if key[3] is None else list(key[3]), conversion_scope=key[4],
                   samples=samples, **_cohort_summary(samples)) for key, samples in cohorts.items()]
    counts = {status: sum(s['status']==status for s in stability) for status in
              ('missed','unknown_nominal','net_recovery','zero_gauge','exact_match','mismatch')}
    comparable = [s for s in stability if s['status'] in ('exact_match','mismatch')]
    by_event = {}
    for sample in stability:
        group = by_event.setdefault(sample['event'], [])
        group.append(sample)
    uncapped = [s for s in comparable if s['uncapped_decrease_comparable']]
    stability_groups = {}
    for event, samples in by_event.items():
        valid = [s for s in samples if s['status'] in ('exact_match','mismatch')]
        full = [s for s in valid if s['uncapped_decrease_comparable']]
        stability_groups[event] = dict(sample_count=len(samples), comparable_count=len(valid),
            uncapped_comparable_count=len(full), zero_after_count=sum(s['observed_zero_after'] for s in valid),
            exact_uncapped_mean_absolute_error=str(Fraction(sum(abs(s['signed_error']) for s in full),len(full))) if full else None,
            exact_match_count=sum(s['status']=='exact_match' for s in valid),
            exact_mean_absolute_error=str(Fraction(sum(abs(s['signed_error']) for s in valid),len(valid))) if valid else None)
    cycle_groups = {}
    for sample in cycle_samples:
        cycle_groups.setdefault((sample['provider_rank'], sample['reason']), []).append(sample)
    extra_cycle = dict(alva_cycle_samples=cycle_samples, alva_stability_key_samples=stability_key_samples,
        alva_cycle_cohorts=[dict(provider_rank=k[0], reason=k[1], sample_count=len(v), run_count=len({s['run_id'] for s in v}),
            points_exact_matches=sum(s['observed_points_minus_nominal']==0 for s in v),
            stacks_exact_matches=sum(s['observed_stacks_minus_nominal']==0 for s in v),
            exact_points_mae=str(Fraction(sum(abs(s['observed_points_minus_nominal']) for s in v),len(v))),
            exact_stacks_mae=str(Fraction(sum(abs(s['observed_stacks_minus_nominal']) for s in v),len(v))))
            for k,v in cycle_groups.items()]) if cycle_samples or stability_key_samples else {}
    ally_groups = {}
    for sample in ally_stability_samples:
        key = (sample['provider_rank'], sample['recipient_role'], sample['key_active_observed'], sample.get('observed_multi_hit',False))
        ally_groups.setdefault(key, []).append(sample)
    ally_cohorts = [dict(provider_rank=k[0], recipient_role=k[1], key_active_observed=k[2],
                        **(dict(observed_multi_hit=True) if k[3] else {}),
                        sample_count=len(v), run_count=len({s['run_id'] for s in v}),
                        distinguishable_count=sum(s['distinguishable'] for s in v),
                        baseline_exact_matches=sum(s['baseline_signed_error']==0 for s in v),
                        key_exact_matches=sum(s['key_signed_error']==0 for s in v),
                        exact_baseline_mae=str(Fraction(sum(abs(s['baseline_signed_error']) for s in v),len(v))),
                        exact_key_mae=str(Fraction(sum(abs(s['key_signed_error']) for s in v),len(v))),
                        runtime_confirmed=False) for k,v in ally_groups.items()]
    survival_groups = {}
    for sample in survival_samples:
        survival_groups.setdefault((sample['run_id'], sample['recipient_id']), []).append(sample)
    survival_totals = [dict(run_id=k[0], recipient_id=k[1], hit_count=len(v),
        exact_hp_lost=str(sum(s['hp_lost'] for s in v)),
        exact_shield_lost=str(sum(s['shield_lost'] for s in v)),
        exact_applied_damage=str(sum(s['applied_damage'] for s in v)),
        observed_stability_decrease=sum(s['stability_before']-s['stability_after'] for s in v))
        for k,v in survival_groups.items()]
    return dict(runs=summaries, shield_cohorts=groups,
                **(dict(ally_hit_resolutions=hit_resolutions) if hit_resolutions else {}),
                **(dict(ally_survival_samples=survival_samples,ally_survival_totals=survival_totals) if survival_samples else {}),
                **(dict(ally_stability_samples=ally_stability_samples,ally_stability_cohorts=ally_cohorts) if ally_stability_samples else {}),
                **extra_cycle, **(dict(alva_attack_key_samples=attack_key_samples) if attack_key_samples else {}), **(dict(source_single_target_ultimate=True, hypothetical_multi_run_ids=multi_runs) if multi_runs else {}), stability_samples=stability, stability_by_event=stability_groups,
                damage_samples=damage, damage_cohorts=_damage_cohorts(damage),
                thorn_base_samples=thorn_bases, thorn_base_cohorts=_thorn_base_cohorts(thorn_bases),
                damage_status_counts={status: sum(s['status']==status for s in damage) for status in
                    ('missed','missing_offered','incomplete_condition','unknown_critical','unknown_branch','missing_model','comparable')},
                stability_status_counts=counts, stability_comparable_count=len(comparable),
                stability_uncapped_comparable_count=len(uncapped),
                exact_stability_uncapped_mean_absolute_error=str(Fraction(sum(abs(s['signed_error']) for s in uncapped),len(uncapped))) if uncapped else None,
                exact_stability_mean_absolute_error=str(Fraction(sum(abs(s['signed_error']) for s in comparable),len(comparable))) if comparable else None,
                automatic_activation=False, damage_scoring=False, calibrated=False, stability_formula_confirmed=False,
                scope='Explicit manual replay samples; no inferred missing events, automatic ordering, stability break or whole-battle damage confirmation.')
