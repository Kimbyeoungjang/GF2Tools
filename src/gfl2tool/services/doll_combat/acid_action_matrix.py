"""Bounded loadout × action research matrix, not a full battle optimizer."""
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction

from .acid_account_experiments import _token
from .acid_action_search import enumerate_action_candidates
from .acid_joint_schedule import _compile_casts, _resolved_slots, _merge_buffs
from .acid_schedule_nominal import BASIC
from .acid_schedule_buffs import compile_schedule_buffs
from .acid_schedule_mechty import compile_mechty_schedule
from .acid_schedule_imprints import compile_imprint_schedule
from .acid_schedule_special import compile_special_schedule
from .acid_matrix_vitals import compile_matrix_vitals
from .acid_matrix_followup import compile_matrix_followup
from .receipts import _bool, _int, _shape

MAX_PAIRS = 256
MAX_HITS = 256


def compile_action_matrix(templates, request, supplied, compare_intermediate):
    """Bind each independent replay and its hit forms to a new matrix token."""
    _shape(request, ('variant_ids','rounds','state_models','search','confirmed_static_comparison',
                     'resolve_nominal_hits') + tuple(k for k in ('input_matrix_token','attack_buff_plan','mechty_buff_plan','imprint_plan','extended_state','special_plan','target_vitals','followup_plan') if k in request))
    confirmed = _bool(request['confirmed_static_comparison'])
    resolve = _bool(request['resolve_nominal_hits'])
    intermediate = _bool(compare_intermediate)
    extended = _bool(request.get('extended_state',False))
    if (extended or 'special_plan' in request) and not resolve:
        raise ValueError('확장 상태/특수 피해에는 명목 타격 해석 필요')
    if 'special_plan' in request and not extended:
        raise ValueError('특수 피해에는 확장 상태 선택 필요')
    use_vitals = 'target_vitals' in request
    if 'followup_plan' in request and not use_vitals:
        raise ValueError('후속 탐색에는 적 상태 관측 필요')
    if use_vitals and not resolve:
        raise ValueError('행렬 적 상태에는 명목 타격 해석 필요')
    use_buffs = any(k in request for k in ('attack_buff_plan','mechty_buff_plan','imprint_plan'))
    if use_buffs and not resolve:
        raise ValueError('행동 행렬 자동 버프는 명목 타격 해석 필요')
    available = {v['variant_id']:v for v in templates['joint_variants']}
    ids = request['variant_ids']
    if (type(ids) is not list or not 2<=len(ids)<=MAX_PAIRS or
            any(type(v) is not str or v not in available for v in ids) or len(set(ids))!=len(ids) or 'current' not in ids):
        raise ValueError('행동 행렬 현재 포함 고유 장비 조합 필요')
    ids = ['current',*sorted(set(ids)-{'current'})]
    rounds = request['rounds']
    if type(rounds) is not list or not 1<=len(rounds)<=12:
        raise ValueError('행동 행렬 1~12턴 필요')
    search = request['search']
    _shape(search, ('domains','permute_turns','extra_skill_rules_by_variant'))
    models = request['state_models']
    rules = search['extra_skill_rules_by_variant']
    if type(models) is not list or len(models)!=len(ids) or type(rules) is not dict or set(rules)!=set(ids):
        raise ValueError('행동 행렬 조합별 전체 규칙 필요')
    indexed = {}
    for model in models:
        vid = model.get('variant_id') if isinstance(model,dict) else None
        if type(vid) is not str or vid not in ids or vid in indexed:
            raise ValueError('행동 행렬 조합별 상태 중복 또는 미등록')
        if not extended and (model.get('mechty_sleepwalking',False) or 'mechty_awaken' in model):
            raise ValueError('행동 행렬 몽유/각성 및 특수 피해 계획 미지원')
        indexed[vid] = model
    rosters = {vid:{m['doll_id']:m for m in available[vid]['members']} for vid in ids}
    baseline = rosters['current']
    _compile_casts(rounds, baseline, True, resolve, 1)
    forms, mapping, pairs, scheduled_skills = [], [], [], {}
    canonical_rounds = None
    buff_context = {}
    for vid in ids:
        roster = rosters[vid]
        if set(roster)!=set(baseline) or any(m['rank']!=baseline[did]['rank'] or m['template'] is None for did,m in roster.items()):
            raise ValueError('행동 행렬 동일 인형 및 돌파/장착 양식 필요')
        config = dict(variant_id=vid, domains=search['domains'],permute_turns=search['permute_turns'],extra_skill_rules=rules[vid])
        candidates = enumerate_action_candidates(config,rounds,indexed[vid],roster,resolve,_compile_casts,include_replay=True,candidate_limit=MAX_PAIRS//len(ids),extended_state=extended)
        if candidates['candidate_count']*len(ids)>MAX_PAIRS:
            raise ValueError('장비 × 행동 행렬 256개 상한 초과')
        order = [c['rounds'] for c in candidates['candidates']]
        if canonical_rounds is None:
            canonical_rounds = order
        elif order!=canonical_rounds:
            raise ValueError('행동 행렬 후보 순서 불일치')
        for candidate in candidates['candidates']:
            replay = candidate.pop('replay')
            slots = candidate.pop('slots')
            replay_model = candidate.pop('replay_model')
            pair_id = len(pairs)+1
            row = dict(pair_id=pair_id,variant_id=vid,**candidate,case_ids=[],state_replay=replay)
            if candidate['status']=='legal_under_supplied_rules':
                if not resolve and replay.get('nominal',{}).get('support_candidates'):
                    row['status']='blocked_unresolved_support'
                else:
                    slots = _resolved_slots(slots,replay) if resolve else slots
                    if resolve:
                        expected = Counter({(e['turn'],e['support_index']):len(e['hit_target_ids']) for e in replay['nominal']['support_candidates']})
                        mapped = Counter((s['turn'],s['support_index']) for s in slots if s['hit_source']=='nominal_support')
                        if expected!=mapped:
                            row['status']='blocked_unresolved_support'
                            pairs.append(row)
                            continue
                    if use_buffs or extended or use_vitals:
                        buff_context[pair_id] = (vid, replay, roster, replay_model)
                    for slot in slots:
                        cid = len(forms)+1
                        if cid>MAX_HITS:
                            raise ValueError('행동 행렬 타격 입력 256개 상한 초과')
                        member = roster[slot['doll_id']]
                        form = deepcopy(member['template'])
                        form.update(case_id=cid,variant_id=vid,skill_id=slot['skill_id'])
                        forms.append(form)
                        mapping.append(dict(case_id=cid,pair_id=pair_id,variant_id=vid,**slot))
                        row['case_ids'].append(cid)
                        if resolve and (slot['hit_source']=='nominal_support' or slot['skill_id']!=slot['planned_skill_id']):
                            scheduled_skills[cid]=(slot['doll_id'],slot['skill_id'])
            pairs.append(row)
    token_data = dict(capture=templates['capture_token'],variants=ids,rounds=rounds,
                        state_models=[indexed[v] for v in ids],search=search,resolve=resolve,
                        intermediate=intermediate,mapping=mapping)
    buffs = None
    if 'attack_buff_plan' in request:
        buffs = _compile_matrix_buffs(request['attack_buff_plan'], buff_context, mapping)
        token_data['attack_buff_plan'] = request['attack_buff_plan']
    auxiliary = {}
    specials = {}
    if extended:
        token_data['extended_state'] = True
        if 'special_plan' in request:
            specials = _compile_matrix_special(request['special_plan'],buff_context,mapping,len(rounds))
            token_data['special_plan'] = request['special_plan']
            auxiliary['special_damage'] = dict(scope='independent_pair_special_nominal_bases_only',pairs=list(specials.values()),
                all_bases_available=bool(specials) and all(v['all_bases_available'] for v in specials.values()),final_damage_formula_confirmed=False)
        auxiliary['extended_state'] = dict(special_plan_supplied='special_plan' in request,
            mechty_plan_supplied='mechty_buff_plan' in request,
            walking_pair_ids=[p['pair_id'] for p in pairs if p['state_replay'].get('mechty_sleepwalking_initial')],
            recast_pair_ids=[p['pair_id'] for p in pairs if any(a['kind']=='recast' for turn in p['rounds'] for a in turn)],
            actual_action_legality_confirmed=False)
    for field, name in (('mechty_buff_plan','mechty_buffs'),('imprint_plan','imprints')):
        if field in request:
            result = _compile_matrix_auxiliary(request[field], buff_context, mapping, name, specials=specials, extended=extended)
            auxiliary[name] = result
            buffs = _merge_buffs(buffs, result)
            token_data[field] = request[field]
    if 'mechty_buffs' in auxiliary and specials:
        for row in auxiliary['mechty_buffs']['pairs']:
            missing = row['missing_sleepwalking_grenades']
            if missing:
                special = specials[row['pair_id']]
                special['all_bases_available'] = False
                special['variants'][0]['complete'] = False
                special['variants'][0]['missing_sleepwalking_grenades'] = missing
        auxiliary['special_damage']['all_bases_available'] = all(v['all_bases_available'] for v in specials.values())
    if specials and 'mechty_buff_plan' not in request:
        for pid in auxiliary['extended_state']['walking_pair_ids']:
            if pid in specials:
                specials[pid]['all_bases_available'] = False
                specials[pid]['variants'][0]['complete'] = False
                specials[pid]['missing_mechty_plan'] = True
        auxiliary['special_damage']['all_bases_available'] = all(v['all_bases_available'] for v in specials.values())
    observed_breaks = {}
    if use_vitals:
        vitals = compile_matrix_vitals(request['target_vitals'], buff_context, mapping, specials)
        auxiliary['target_vitals'] = vitals
        token_data['target_vitals'] = request['target_vitals']
        if 'followup_plan' in request:
            auxiliary['target_followup'] = compile_matrix_followup(request['followup_plan'],pairs,buff_context,vitals,extended=extended,use_buffs=use_buffs,compare_intermediate=intermediate)
            token_data['followup_plan'] = request['followup_plan']
        observed_breaks = {r['case_id']:r['before']['broken'] for v in vitals['pairs']
                           for r in v['receipts'] if r['kind']=='direct'}
    token = _token(token_data)
    if type(supplied) is not list or len(supplied)>len(forms):
        raise ValueError('행동 행렬 생성 타격 범위 초과')
    if (supplied or 'input_matrix_token' in request) and request.get('input_matrix_token')!=token:
        raise ValueError('행동 행렬 입력 토큰 불일치')
    seen = set()
    for case in supplied:
        if not isinstance(case,dict):
            raise ValueError('행동 행렬 타격 입력 형식 오류')
        cid = _int(case.get('case_id'),1,len(forms),'행동 행렬 타격 ID')
        form = forms[cid-1]
        if cid in seen or any(type(case.get(k)) is not type(form[k]) or case[k]!=form[k] for k in ('variant_id','doll_id','skill_id')):
            raise ValueError('행동 행렬 타격 연결 불일치')
        slot = mapping[cid-1]
        state = case.get('state')
        if not isinstance(state,dict):
            raise ValueError('행동 행렬 타격 상태 필요')
        if cid in observed_breaks and state.get('target_stability_broken') is not observed_breaks[cid]:
            raise ValueError('타격 안정 붕괴 입력과 적 상태 관측 불일치')
        if resolve and slot['hit_source']=='nominal_support' and (state.get('damage_kind') not in (None,'area') or state.get('out_of_turn') not in (None,True)):
            raise ValueError('지원 공격 범위/턴 외 피해 입력 필요')
        if resolve and slot['skill_id'] in BASIC and state.get('damage_kind') not in (None,'single'):
            raise ValueError('미슈티 일반공격 단일 피해 입력 필요')
        seen.add(cid)
        forms[cid-1]=deepcopy(case)
    report = dict(scope='declared_static_direct_and_resolved_support_only',
        matrix_token=token,confirmed_static_comparison=confirmed,pair_count=len(pairs),round_count=len(rounds),
        legal_pair_count=sum(p['status']=='legal_under_supplied_rules' for p in pairs),pairs=pairs,mapping=mapping,
        case_templates=forms,missing_input_case_ids=sorted(set(range(1,len(forms)+1))-seen),
        excluded_variant_ids=sorted(set(available)-set(ids)),all_inventory_or_actions_searched=False,
        actual_action_legality_confirmed=False,final_damage_formula_confirmed=False,
        automatic_battle_simulated=False,all_battle_damage_included=False,recommendation_changed=False)
    report.update(auxiliary)
    if use_vitals:
        report['scope'] = 'observed_target_vitals_and_unranked_damage_research'
    if buffs is not None:
        if 'mechty_buffs' in auxiliary or 'imprints' in auxiliary:
            buffs['included_plans'] = [k for k in ('attack_buff_plan','mechty_buff_plan','imprint_plan') if k in request]
        report['attack_buffs'] = buffs
    return scheduled_skills, report


def _compile_matrix_buffs(plan, contexts, mapping):
    """Apply the existing single-schedule compiler independently per legal pair."""
    _shape(plan, ('pairs',))
    configs = plan['pairs']
    if type(configs) is not list or len(configs)!=len(contexts):
        raise ValueError('실행 가능한 모든 행렬 조합 버프 계획 필요')
    indexed, initial_by_variant = {}, {}
    for cfg in configs:
        _shape(cfg, ('pair_id','initial_zeal','boss_hits','support_movement','acid_debuff_counts'))
        pid = _int(cfg['pair_id'],1,MAX_PAIRS,'버프 조합 ID')
        if pid not in contexts or pid in indexed:
            raise ValueError('행렬 버프 조합 중복 또는 미등록')
        vid = contexts[pid][0]
        if initial_by_variant.setdefault(vid,cfg['initial_zeal'])!=cfg['initial_zeal']:
            raise ValueError('동일 장비 조합의 초기 호승심 일치 필요')
        indexed[pid] = cfg
    by_pair = defaultdict(list)
    for hit in mapping:
        by_pair[hit['pair_id']].append(hit)
    cases, summaries = [], []
    for pid, (vid,replay,roster,model) in sorted(contexts.items()):
        config = {k:v for k,v in indexed[pid].items() if k!='pair_id'}
        config['variant_id'] = vid
        result = compile_schedule_buffs(dict(variants=[config]), {vid:replay}, {vid:roster}, by_pair[pid], [model])
        cases.extend(result['cases'])
        summaries.append(dict(pair_id=pid,**result['variants'][0]))
    return dict(scope='independent_pair_nominal_attack_terms',cases=cases,pairs=summaries,
                unresolved_case_ids=[r['case_id'] for r in cases if r['unresolved']],
                complete_buff_state_confirmed=False,actual_damage_application_confirmed=False)



def _compile_matrix_auxiliary(plan, contexts, mapping, name, *, specials=None, extended=False):
    """Replay candidate-local night buffs or source-owner imprint confirmations.

    Only initial conditions must agree within the same loadout; action-local
    observations intentionally use each candidate's reordered action numbers.
    """
    _shape(plan, ('pairs',))
    configs = plan['pairs']
    if type(configs) is not list or len(configs)!=len(contexts):
        raise ValueError('실행 가능한 모든 행렬 조합 보조 버프 계획 필요')
    mechty = name=='mechty_buffs'
    fields = ('initial_vitals','night_casts','activations') if mechty else ('klukai_initial_ready',)
    indexed = {}
    for cfg in configs:
        _shape(cfg, ('pair_id',*fields) + tuple(k for k in ('leap_actions','dispel_observations') if mechty and extended and k in cfg))
        pid = _int(cfg['pair_id'],1,MAX_PAIRS,'보조 버프 조합 ID')
        if pid not in contexts or pid in indexed:
            raise ValueError('행렬 보조 버프 조합 중복 또는 미등록')
        indexed[pid] = cfg
    by_pair = defaultdict(list)
    for hit in mapping:
        by_pair[hit['pair_id']].append(hit)
    cases, summaries, initial_by_variant = [], [], {}
    for pid,(vid,replay,roster,model) in sorted(contexts.items()):
        config = {k:v for k,v in indexed[pid].items() if k!='pair_id'}
        config['variant_id'] = vid
        args = (dict(variants=[config]),{vid:replay},{vid:roster},by_pair[pid])
        if mechty:
            result = compile_mechty_schedule(*args, (specials or {}).get(pid))
            initial = sorted(config['initial_vitals'],key=lambda r:r['doll_id'])
        else:
            result = compile_imprint_schedule(*args,[model])
            initial = config['klukai_initial_ready']
        if initial_by_variant.setdefault(vid,initial)!=initial:
            raise ValueError('동일 장비 조합의 초기 아군 상태/각인 준비 일치 필요')
        cases.extend(result['cases'])
        summaries.append(dict(pair_id=pid,**result['variants'][0]))
    return dict(scope='independent_pair_'+name,cases=cases,pairs=summaries,
                unresolved_case_ids=[r['case_id'] for r in cases if r['unresolved']],
                complete_buff_state_confirmed=False,actual_damage_application_confirmed=False)


def _compile_matrix_special(plan, contexts, mapping, round_count):
    """Reuse the special ledger per candidate; never compare mixed bases."""
    _shape(plan, ('declared_complete','pairs') + (('lifecycle',) if 'lifecycle' in plan else ()))
    complete = _bool(plan['declared_complete'])
    lifecycle = _bool(plan.get('lifecycle',False))
    rows = plan['pairs']
    if type(rows) is not list or len(rows)!=len(contexts):
        raise ValueError('실행 가능한 모든 행렬 조합 특수 피해 계획 필요')
    result = {}
    for row in rows:
        _shape(row, ('pair_id','events'))
        pid = _int(row['pair_id'],1,MAX_PAIRS,'특수 피해 조합 ID')
        if pid not in contexts or pid in result:
            raise ValueError('행렬 특수 피해 조합 중복 또는 미등록')
        vid,replay,roster,_ = contexts[pid]
        cfg = dict(declared_complete=complete,lifecycle=lifecycle,variants=[dict(variant_id=vid,events=row['events'])])
        result[pid] = dict(pair_id=pid,**compile_special_schedule(cfg,{vid:replay},{vid:roster},
            [h for h in mapping if h['pair_id']==pid],round_count))
    return dict(sorted(result.items()))


def evaluate_action_matrix(matrix, cases, research):
    """Exact totals and Pareto comparison only across complete static scenarios."""
    predictions = {} if research is None else {c['case_id']:c for c in research['cases']}
    source = {c['case_id']:c for c in cases}
    output = dict(status='blocked_unconfirmed_static_comparison',models={},pairs=[],
                  nondominated_pair_ids=[],unanimous_best_pair_ids=[],equal_prediction_groups=[],round_totals=[],
                  final_damage_formula_confirmed=False,global_damage_optimality_confirmed=False,recommendation_changed=False)
    legal = [p for p in matrix['pairs'] if p['status']=='legal_under_supplied_rules']
    missing = {str(p['pair_id']):[cid for cid in p['case_ids'] if cid not in predictions] for p in legal}
    output['missing_cases'] = {k:v for k,v in missing.items() if v}
    if 'target_vitals' in matrix:
        output['status']='blocked_target_vitals_research'
        return output
    if not matrix['confirmed_static_comparison']:
        return output
    if any(p['status']=='blocked_unresolved_support' for p in matrix['pairs']):
        output['status']='blocked_unresolved_support'
        return output
    extended = matrix.get('extended_state',{})
    if extended.get('walking_pair_ids') and (not extended['mechty_plan_supplied'] or not extended['special_plan_supplied']):
        output['status']='blocked_missing_extended_plans'
        return output
    if 'special_damage' in matrix or extended.get('walking_pair_ids') or extended.get('recast_pair_ids'):
        output['status']='blocked_extended_damage_formula'
        return output
    if matrix.get('attack_buffs',{}).get('unresolved_case_ids'):
        output['status']='blocked_unresolved_attack_buffs'
        return output
    if output['missing_cases']:
        output['status']='blocked_missing_predictions'
        return output
    if not legal:
        output['status']='blocked_no_legal_pairs'
        return output
    # Target number denotes a fixed scenario target, not a receipt. Different
    # elements may have different resistance/weakness, but same physical state.
    targets, elements = {}, {}
    for slot in matrix['mapping']:
        cid = slot['case_id']
        case = source[cid]
        o = case['operands']
        target = slot['target_id']
        sig = (Fraction(str(o['target_defense'])),Fraction(str(o['cover_reduction_permille'])),case['state']['target_stability_broken'])
        key = (target,predictions[cid]['element'])
        esig = (Fraction(str(o['effective_resistance_raw'])),Fraction(str(o['weakness_count'])))
        if targets.setdefault(target,sig)!=sig or elements.setdefault(key,esig)!=esig:
            output['status']='blocked_inconsistent_static_target'
            return output
    names = sorted(next(iter(predictions.values()))['models'])
    if not names or any(sorted(predictions[cid]['models'])!=names for p in legal for cid in p['case_ids']):
        raise ValueError('행동 행렬 피해 모델 집합 불일치')
    totals = {}
    groups = defaultdict(list)
    for p in legal:
        pid = p['pair_id']
        vector = tuple(sum((Fraction(predictions[cid]['models'][m]['exact_expected_damage']) for cid in p['case_ids']),Fraction()) for m in names)
        totals[pid]=vector
        groups[vector].append(pid)
        output['pairs'].append(dict(pair_id=pid,variant_id=p['variant_id'],candidate_id=p['candidate_id'],
                                   exact_expected_totals=dict(zip(names,map(str,vector),strict=True))))
    current = {p['candidate_id']:totals[p['pair_id']] for p in legal if p['variant_id']=='current'}
    for row in output['pairs']:
        vector = totals[row['pair_id']]
        for label,base in (('exact_delta_from_current_same_action',current.get(row['candidate_id'])),
                           ('exact_delta_from_current_baseline',current.get(1))):
            row[label] = None if base is None else {m:str(v-b) for m,v,b in zip(names,vector,base,strict=True)}
    rounds = {(p['pair_id'],t):dict.fromkeys(names,Fraction()) for p in legal for t in range(1,matrix['round_count']+1)}
    for slot in matrix['mapping']:
        values = rounds[slot['pair_id'],slot['turn']]
        for m in names:
            values[m] += Fraction(predictions[slot['case_id']]['models'][m]['exact_expected_damage'])
    output['round_totals'] = [dict(pair_id=pid,turn=t,exact_expected_totals={m:str(v) for m,v in values.items()})
                              for (pid,t),values in sorted(rounds.items())]
    winners = set(totals)
    for i,m in enumerate(names):
        best = max(v[i] for v in totals.values())
        tied = sorted(pid for pid,v in totals.items() if v[i]==best)
        winners.intersection_update(tied)
        output['models'][m]=dict(exact_best_total=str(best),best_pair_ids=tied)
    output.update(status='evaluated_static_research_models',unanimous_best_pair_ids=sorted(winners),
        equal_prediction_groups=[ids for ids in groups.values() if len(ids)>1],
        nondominated_pair_ids=sorted(pid for v,ids in groups.items() if not any(other!=v and all(a>=b for a,b in zip(other,v,strict=True)) for other in groups) for pid in ids))
    return output
