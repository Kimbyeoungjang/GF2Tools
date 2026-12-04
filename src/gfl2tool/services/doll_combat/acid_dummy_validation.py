"""Offline comparison of conditional acid-policy distributions with manual counters.

No game control, account identifiers, automatic-policy inference or coefficient fitting.
"""
from fractions import Fraction
import json

from ..._version import __version__
from .acid_matrix_dynamic import compile_dynamic_preview
from .acid_dummy_attribution import attribution_distribution, validate_filter, receipt_ledger
from .dummy_validation import MAX_RUNS, _damage, _text, _token
from .dummy_observation_csv import read_dummy_observation_csv
from .receipts import _bool, _int, _shape
from ..combat_formula_research import _number


_FIELDS = ('config', 'states', 'alternatives', 'timelines', 'checkpoint',
           'future_actions', 'compare_intermediate')
_PROTOCOL = ('stage', 'game_build', 'setup_label', 'turns', 'mode',
             'damage_scope', 'coverage_confirmed')


def _distribution(model, metric, selector=None):
    paths = model['paths']
    masses = {}
    complete_mass = Fraction(0)
    total = Fraction(0)
    for path in paths:
        weight = Fraction(path['probability'])
        if weight <= 0:
            raise ValueError('실측 비교 확률 경로 오류')
        total += weight
        if path['complete']:
            complete_mass += weight
            damage = _damage(path[metric])
            masses[damage] = masses.get(damage, Fraction(0)) + weight
    if total != 1 or complete_mass != Fraction(model['complete_probability']):
        raise ValueError('실측 비교 확률 합계 불일치')
    common = dict(model=model['model'], break_timing=model['break_timing'],
                  complete=complete_mass == 1, complete_probability=str(complete_mass),
                  blocked_probability=str(1-complete_mass), path_count=len(paths))
    if complete_mass != 1:
        return dict(common, expected=None, variance=None, minimum=None, maximum=None, outcomes=None)
    mean = sum((x*w for x,w in masses.items()), Fraction(0))
    if mean != Fraction(model['conditional_expectations'][metric]):
        raise ValueError('실측 비교 기대값 불일치')
    if selector is not None:
        selected, breakdown, present = attribution_distribution(model, metric, selector)
        return dict(common, **selected, receipt_breakdown=breakdown, receipt_filter=dict(selector),
                    total_expected=str(mean), receipt_reconciled=True, receipt_filter_present=present)
    variance = sum(((x-mean)**2*w for x,w in masses.items()), Fraction(0))
    return dict(common, expected=str(mean), variance=str(variance), minimum=min(masses),
                maximum=max(masses), outcomes=[dict(damage=x, probability=str(w)) for x,w in sorted(masses.items())])


def _nominal_effect_states(model, policy):
    # Only the isolated ledger and explicitly declared support are summarized here.
    acid = policy.get('klukai_resource', {}).get('strong_acid')
    ledger = isinstance(acid, dict)
    lifecycle = ledger and 'toxic_lifecycle' in acid and 'tick_damage' in acid
    ledger = ledger and ('boundaries' not in acid or lifecycle)
    multi = lifecycle and bool(model['paths']) and len(model['paths'][0]['projected_targets']) > 1
    support = 'peritya_support' in policy
    extras = 'extra_actions' in policy
    leap_area = support and policy['peritya_support'].get('assume_leap_declared_area',False)
    if not (ledger or support or extras) or not model['complete']:
        return None
    masses = {}
    for path in model['paths']:
        stacks = tuple(sorted(path['projected_strong_acid_stacks'].items())) if ledger else ()
        used = path['projected_support_used'] if support else None
        key = stacks, used
        if lifecycle:
            key += (tuple(sorted(path['projected_strong_acid_durations'].items())),
                    tuple(sorted(path['projected_toxic_durations'].items())),
                    tuple(path['strong_acid_conditional_tick_totals'][k] for k in ('assumed_damage','effective_hp_loss','overkill')))
        if multi:
            targets = tuple((i,s['hp'],s['stability'],s['broken']) for i,s in sorted(path['projected_targets'].items()))
            burst = tuple(sum(v[i] for k,v in receipt_ledger(path).items() if k[-1]=='toxic_death_burst') for i in range(3))
            key += (targets, burst)
            # Preserve exact joint occurrence receipts, including the no-burst path.
            hits = [dict(turn=r['turn'], action_index=r['action_index'], origin=b['origin'],
                         target_id=h['target_id'], damage=h['assumed_damage'],
                         formula=h['formula_receipt'])
                    for r in path.get('death_chains',()) for b in r['bursts']
                    for h in b['hits'] if 'formula_receipt' in h]
            key += (json.dumps(hits, sort_keys=True),)
            if policy.get('assume_first_alive_fallback'):
                key += (tuple((a['turn'],a['action_index'],a['skill_selection']['base_case_id'],h['target_id'],h['case_id']!=a['skill_selection']['base_case_id'])
                              for a in path['actions'] for h in a['hits'] if h['hit_source'] in ('declared_cast','hypothetical_skill_choice','hypothetical_extra_action')),)
                if support:
                    key += (tuple((a['turn'],a['action_index'],a['hits'][0]['target_id'],
                                   a['peritya_support']['used_before'],a['peritya_support']['used_after'],
                                   a['peritya_support']['fired'],a['peritya_support'].get('reason',''),
                                   a['peritya_support']['case_id'] or 0) for a in path['actions'] if a['hits']),)
        if extras:
            trace = [dict(turn=a['turn'], action_index=a['action_index'], doll_id=a['doll_id'],
                          skill_id=a['skill_id'], kind=a['action_kind'],
                          direct_case_id=a['hits'][0]['case_id'], target_id=a['hits'][0]['target_id'],
                          granted=a['granted_extra_slot_case_ids'], consumed=a['consumed_extra_slot_case_id'])
                     for a in path['actions']]
            for item, action in zip(trace, path['actions']):
                if policy.get('assume_extra_first_alive_fallback'):
                    selection = action['skill_selection']
                    item['declared_target_ids'] = selection['declared_target_ids']
                    item['fallback_used'] = selection['selected_case_id'] != selection['base_case_id']
                if 'global_ultimate' in action:
                    item['global_ultimate'] = action['global_ultimate']
                if 'ultimate_area' in action:
                    area = action['ultimate_area']
                    item['ultimate_area'] = {k:area[k] for k in ('hit_target_ids','boss_hit','direct_killed_target_ids',
                        'nominal_recast_eligible','recast_granted','recast_executed','count_bonus_percent','secondary_hits') if k in area}
                    if 'recast_resource_mode' in area:
                        item['ultimate_area']['recast_resource_mode'] = area['recast_resource_mode']
            key += (json.dumps(dict(actions=trace, unspent=path['unspent_extra_slot_case_ids'],
                                    final_resources=path['projected_resources']), sort_keys=True),)
        if leap_area:
            area_trace = [dict(turn=a['turn'],action_index=a['action_index'],
                occurrence=a['peritya_support'], hits=[dict(case_id=h['case_id'],target_id=h['target_id'],
                    skill_id=h['skill_id'],damage=h['predicted_damage']) for h in a['hits'] if h['hit_source']=='hypothetical_peritya_support'])
                for a in path['actions']]
            key += (json.dumps(area_trace,sort_keys=True),)
        masses[key] = masses.get(key, Fraction(0)) + Fraction(path['probability'])
    rows = []
    for key, probability in sorted(masses.items()):
        stacks, used = key[:2]
        row = dict(strong_acid_stacks=[dict(target_id=t, stacks=n) for t, n in stacks] if ledger else None,
                   final_turn_support_used=used, probability=str(probability))
        if lifecycle:
            acid_durations, toxic_durations, totals = key[2:5]
            row.update(strong_acid_durations=[dict(target_id=t,duration=d) for t,d in acid_durations],
                       toxic_durations=[dict(target_id=t,duration=d) for t,d in toxic_durations],
                       conditional_tick_totals=dict(zip(('assumed_damage','effective_hp_loss','overkill'), totals)))
        if multi:
            targets, burst, formula_hits = key[5:8]
            if policy.get('assume_first_alive_fallback'):
                row['target_selections'] = [dict(turn=t,action_index=a,base_case_id=c,target_id=i,fallback_used=f) for t,a,c,i,f in key[8]]
                if support:
                    row['support_selections'] = [dict(turn=t,action_index=a,target_id=i,used_before=b,used_after=n,fired=f,reason=r or None,case_id=c or None) for t,a,i,b,n,f,r,c in key[9]]
            row.update(final_targets=[dict(target_id=i,hp=h,stability=s,broken=b) for i,h,s,b in targets],
                       conditional_death_burst_totals=dict(zip(('predicted_damage','effective_hp_loss','overkill'),burst)))
            if formula_hits != '[]':
                row['conditional_death_formula_hits'] = json.loads(formula_hits)
        if extras:
            row['extra_action_trace'] = json.loads(key[-2] if leap_area else key[-1])
        if leap_area:
            row['leap_area_trace'] = json.loads(key[-1])
        rows.append(row)
    return rows



def _nominal_defense_states(model):
    """Exact marginal receipt snapshots, including the mass of omitted hits."""
    if not model['complete']:
        return None
    cases = {}
    for path in model['paths']:
        probability = Fraction(path['probability'])
        seen = set()
        for action in path['actions']:
            for hit in action['hits']:
                case = hit['case_id']
                if case in seen:
                    raise ValueError('명목 방어 타격 ID 중복')
                seen.add(case)
                row = hit['target_modifier_hypothesis']
                key = (row['strong_acid_stacks'], row['base_defense'], row['effective_defense'],
                       row['defense_reduction_permille'], hit['before']['broken'])
                entry = cases.setdefault(case, dict(skill_id=hit['skill_id'], hit_source=hit['hit_source'], target_id=hit['target_id'], states={}))
                if entry['target_id'] != hit['target_id']:
                    raise ValueError('명목 방어 고정 대상 불일치')
                mass = entry['states']
                mass[key] = mass.get(key, Fraction(0)) + probability
    return [dict(case_id=case, skill_id=entry['skill_id'], hit_source=entry['hit_source'], target_id=entry['target_id'],
                 absent_probability=str(1-sum(entry['states'].values())),
                 states=[dict(stacks=k[0], base_defense=k[1], effective_defense=k[2], reduction_permille=k[3],
                              broken=k[4], probability=str(v)) for k,v in sorted(entry['states'].items())])
            for case, entry in sorted(cases.items())]


def prepare_acid_dummy_plan(*, protocol, scenario):
    """Recompute a bounded preview; bind a counter delta window, not an auto AI."""
    _shape(protocol, _PROTOCOL + tuple(k for k in ('damage_filter', 'assume_receipt_counter_matches')
                                      if isinstance(protocol, dict) and k in protocol))
    for k in ('stage','game_build','setup_label'):
        _text(protocol[k])
    end_turn = _int(protocol['turns'], 1, 64, '실측 종료 턴')
    _bool(protocol['coverage_confirmed'])
    selector = protocol.get('damage_filter')
    if 'damage_filter' in protocol:
        validate_filter(selector,end_turn)
    if 'assume_receipt_counter_matches' in protocol:
        if not selector or not _bool(protocol['assume_receipt_counter_matches']) or protocol['mode'] != 'manual_replay' or not protocol['coverage_confirmed']:
            raise ValueError('분리 피해 수동 측정 범위 명시 확인 필요')
    if protocol['mode'] not in ('auto','manual_replay') or protocol['damage_scope'] not in ('predicted_damage','effective_hp_loss'):
        raise ValueError('실측 모드 및 피해 범위 오류')
    if not isinstance(scenario,dict):
        raise ValueError('산성 실측 시나리오 필요')
    _shape(scenario, _FIELDS+tuple(k for k in ('chain_rank','skill_roster') if k in scenario))
    checkpoint = scenario['checkpoint']
    if not isinstance(checkpoint,(tuple,list)) or len(checkpoint)!=2:
        raise ValueError('실측 시작 경계 필요')
    start = (_int(checkpoint[0],1,end_turn,'실측 시작 턴'), _int(checkpoint[1],0,1000000,'실측 시작 행동'))
    cfg = scenario['config']
    if not isinstance(cfg,dict) or not isinstance(cfg.get('critical_branching'),dict):
        raise ValueError('확률 분기 연구 설정 필요')
    if isinstance(cfg.get('skill_policy'),dict) and 'extra_actions' in cfg['skill_policy'] and protocol['coverage_confirmed']:
        raise ValueError('추가 행동 순서 탐색은 예측 전용이며 실측 범위 확인 불가')
    limit = _int(cfg.get('max_actions'),1,12,'실측 행동 상한')
    for row in cfg.get('conditions', []):
        rate = _number(row['operands']['crit_rate_percent'], '치명률')
        if row['critical'] is not None and 0 < rate < 100:
            raise ValueError('실측 확률 비교에 미확정 치명타 고정 불가')
    pairs = scenario['alternatives']
    actions = scenario['future_actions']
    if not isinstance(pairs,list) or not 1<=len(pairs)<=16 or not isinstance(actions,dict):
        raise ValueError('실측 비교 경로 필요')
    ids = [_int(p['pair_id'],1,1000000,'비교 경로 ID') for p in pairs]
    if len(set(ids))!=len(ids) or set(ids)!=set(actions) or not isinstance(scenario['timelines'],dict) or set(ids)!=set(scenario['timelines']):
        raise ValueError('실측 비교 경로 ID 불일치')
    for pid in ids:
        steps = actions[pid]
        if not isinstance(steps,list) or not 1<=len(steps)<=limit:
            raise ValueError('실측 행동 누락 또는 절단')
        bounds = [(_int(a['turn'],1,end_turn,'실측 행동 턴'),_int(a['action_index'],1,1000000,'실측 행동 번호')) for a in steps]
        if bounds[0]<=start or bounds!=sorted(set(bounds)) or bounds[-1][0]!=end_turn:
            raise ValueError('실측 시작/종료 경계 불일치')
        if any((r['turn'],r['action_index'])>bounds[-1] for r in scenario['timelines'][pid]):
            raise ValueError('실측 종료 경계 이후 타격 포함')
    # Use the original compiler, not caller-supplied result receipts.
    report = compile_dynamic_preview(**dict(scenario,checkpoint=start))
    defense = report.get('skill_policy', {}).get('klukai_resource', {}).get('nominal_defense_research')
    rows = []
    for pair in report['pairs']:
        models = []
        for m in pair['models']:
            result = _distribution(m, protocol['damage_scope'], selector)
            effects = _nominal_effect_states(m, cfg.get('skill_policy', {}))
            if effects is not None:
                result['nominal_effect_states'] = effects
            if defense is not None:
                result['nominal_defense_research'] = dict(defense)
                result['nominal_defense_states'] = _nominal_defense_states(m)
            models.append(result)
        rows.append(dict(pair_id=pair['pair_id'], models=models))
    return dict(plan_token=_token(protocol,scenario), model_version=__version__, protocol=dict(protocol),
                start_checkpoint=list(start), end_turn=end_turn, pairs=rows,
                counter_delta_required=True, actual_auto_policy_confirmed=False,
                calibrated=False, optimizer_changed=False)


def compare_acid_dummy_runs(*, protocol, scenario, plan_token, raw_csv):
    """Compare all hypotheses separately, with exact fractions and explicit exclusions."""
    runs = read_dummy_observation_csv(raw_csv)
    if not 1<=len(runs)<=MAX_RUNS:
        raise ValueError('실측 기록 수 오류')
    plan = prepare_acid_dummy_plan(protocol=protocol,scenario=scenario)
    if plan_token != plan['plan_token']:
        raise ValueError('실측 계획 토큰 불일치')
    ids = set()
    samples, matched, excluded = [], [], []
    for r in runs:
        rid = _int(r['run_id'],1,1000000,'실측 번호')
        if rid in ids:
            raise ValueError('중복 실측 번호')
        ids.add(rid)
        _int(r['turns'],0,64,'실측 종료 턴')
        if r['damage'] is not None:
            _damage(r['damage'])
        if not r['same_setup'] or not r['completed'] or r['turns']!=protocol['turns']:
            excluded.append(dict(r))
            continue
        damage = _damage(r['damage'])
        samples.append(damage)
        if r['path_matches'] is True:
            matched.append((rid,damage))
    if not samples:
        raise ValueError('동일 조건 완료 실측 최소 1회 필요')
    n = len(samples)
    mean = Fraction(sum(samples),n)
    variance = sum(((x-mean)**2 for x in samples),Fraction(0))/(n-1) if n>1 else None
    flags = []
    if not protocol['coverage_confirmed']:
        flags.append('unconfirmed_damage_scope')
    if 'damage_filter' in protocol and protocol['damage_filter']:
        flags.append('receipt_scope_not_game_counter_attribution')
    if protocol['mode']=='auto':
        flags.append('automatic_policy_not_confirmed')
    if len(matched)!=n:
        flags.append('path_unconfirmed_or_different')
    if len(plan['pairs'])!=1:
        flags.append('multiple_alternative_paths')
    if any(not m['complete'] for pair in plan['pairs'] for m in pair['models']):
        flags.append('incomplete_models_present')
    if any(m.get('receipt_filter_present') is False for pair in plan['pairs'] for m in pair['models']):
        flags.append('receipt_filter_not_present_in_model')
    if excluded:
        flags.append('excluded_attempts_present')
    if n==1:
        flags.append('single_sample')
    for pair in plan['pairs']:
        for model in pair['models']:
            model.update(observed_minus_predicted=None, relative_error_percent=None,
                         checked_count=0, outside_conditional_support_run_ids=None)
            if model['complete'] and model.get('receipt_filter_present',True):
                expected = Fraction(model['expected'])
                error = mean-expected
                model.update(observed_minus_predicted=str(error),
                             relative_error_percent=str(error/expected*100) if expected else None)
                # Support mismatch is diagnostic only for explicitly matched manual paths.
                if protocol['coverage_confirmed'] and protocol['mode']=='manual_replay' and matched and len(plan['pairs'])==1:
                    support = {o['damage'] for o in model['outcomes']}
                    model.update(checked_count=len(matched),outside_conditional_support_run_ids=[rid for rid,x in matched if x not in support])
    return dict(plan, status='descriptive_only' if flags else 'matched_conditional_comparison',
                coverage_flags=flags, attempt_count=len(runs), excluded_attempts=excluded,
                observed=dict(count=n,mean=str(mean),sample_variance=str(variance) if variance is not None else None,
                              minimum=min(samples),maximum=max(samples),path_matched_count=len(matched)),
                scope='Conditional hypotheses only; no automatic policy identification, fitted parameters or accuracy certification.')
