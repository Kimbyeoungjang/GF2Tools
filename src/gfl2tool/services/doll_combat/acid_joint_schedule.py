"""Compile a bounded, explicitly declared round plan into matched research hit cases.

This does not infer cooldowns, resources, AI decisions, or actual hit counts.
"""
from copy import deepcopy
from fractions import Fraction

from .acid_account_experiments import _token
from .acid_schedule_nominal import BASIC, ULT
from .acid_schedule_state import replay_schedule_state, enumerate_mechty_awakening_boundaries
from .receipts import _bool, _int, _shape
from .profile import _rank_catalog
from .skill_sources import raw_skill_source
from .resources import base_gauge_reference
from .acid_schedule_special import compile_special_schedule
from .acid_schedule_vitals import compile_target_vitals
from .acid_schedule_buffs import compile_schedule_buffs, MANAGED
from .acid_schedule_mechty import compile_mechty_schedule
from .acid_schedule_imprints import compile_imprint_schedule
from .acid_action_search import enumerate_action_candidates

MAX_CASES = 256
MAX_ROUNDS = 12
MAX_ACTIONS = 12
UTILITY_SKILLS = frozenset((10510401, 10510402, 10510403, 10510701, 10510702))


def _compile_casts(rounds, roster, state_enabled, resolve_hits, variant_count):
    slots, casts = [], []
    for turn, actions in enumerate(rounds, 1):
        if type(actions) is not list or not 1 <= len(actions) <= MAX_ACTIONS:
            raise ValueError('턴별 1~12개 명시 행동 필요')
        primary = set()
        for index, action in enumerate(actions, 1):
            _shape(action, ('doll_id', 'skill_position', 'kind', 'target_ids'))
            did = _int(action['doll_id'], 1, 1000000, '인형 ID')
            position = _int(action['skill_position'], 1, 4, '스킬 위치')
            kind = action['kind']
            if did not in roster or kind not in (('primary','extra','recast') if resolve_hits else ('primary','extra')):
                raise ValueError('등록 인형 및 주/추가 행동 필요')
            if (kind == 'primary' and did in primary) or (kind == 'extra' and did not in primary):
                raise ValueError('턴별 주 행동 한 번, 추가 행동은 주 행동 이후 필요')
            if kind == 'primary':
                primary.add(did)
            skill = next((s for s in roster[did]['skills'] if s['position'] == position), None)
            targets = action['target_ids']
            if type(targets) is not list or len(targets) > 16:
                raise ValueError('행동별 명시 타격 대상 0~16개 필요')
            utility = not targets
            if utility and state_enabled:
                skill = next((r for r in _rank_catalog()[0].get((did, roster[did]['rank']), ())
                              if r['position'] == position and r['skill_id'] in UTILITY_SKILLS), None)
            if skill is None or (utility and not state_enabled) or (not utility and skill['skill_id'] in UTILITY_SKILLS):
                raise ValueError('검토된 직접 피해 또는 상태 모델 지원 행동 필요')
            if kind=='recast' and (utility or did!=1052 or skill['skill_id'] not in ULT or not casts or
                    casts[-1]['turn']!=turn or casts[-1]['doll_id']!=did or casts[-1]['kind']=='recast' or
                    casts[-1]['skill_id']!=skill['skill_id']):
                raise ValueError('동일 행동 직전 결전기 재시전만 지원')
            casts.append(dict(turn=turn, action_index=index, kind=kind, doll_id=did,
                              skill_id=skill['skill_id'], skill_position=position, utility=utility))
            for hit, target in enumerate(targets, 1):
                _int(target, 1, 1000000, '실험 대상 번호')
                slots.append(dict(turn=turn, action_index=index, kind=kind, doll_id=did,
                                  skill_position=position, skill_id=skill['skill_id'], hit_index=hit, target_id=target))
                if len(slots)*variant_count > MAX_CASES:
                    raise ValueError('전체 장비 조합 타격 입력 256개 상한 초과')
    if not slots:
        raise ValueError('비교용 직접 타격 한 개 이상 필요')
    return slots, casts


def compile_joint_schedule(templates, schedule, supplied):
    """Build stable case IDs and blank input forms for each selected loadout."""
    _shape(schedule, ('variant_ids', 'rounds', 'confirmed_comparable_schedule')
           + tuple(k for k in ('input_schedule_token', 'state_models', 'resolve_nominal_hits', 'special_plan', 'target_vitals', 'attack_buff_plan', 'mechty_buff_plan', 'imprint_plan', 'awakening_search_variant', 'action_search') if isinstance(schedule, dict) and k in schedule))
    confirmed = _bool(schedule['confirmed_comparable_schedule'])
    resolve_hits = _bool(schedule.get('resolve_nominal_hits', False))
    if any(k in schedule for k in ('special_plan','target_vitals','attack_buff_plan','mechty_buff_plan', 'imprint_plan')) and not resolve_hits:
        raise ValueError('특수 피해 계획에 명목 타격 연결 필요')
    if 'awakening_search_variant' in schedule and not resolve_hits:
        raise ValueError('각성 후보 탐색에 명목 타격 연결 필요')
    if 'action_search' in schedule and 'state_models' not in schedule:
        raise ValueError('행동 후보 탐색에 상태 모델 필요')
    if resolve_hits and 'state_models' not in schedule:
        raise ValueError('자동 타격 연결에 상태 모델 필요')
    available = {v['variant_id']: v for v in templates['joint_variants']}
    ids = schedule['variant_ids']
    if (type(ids) is not list or not 2 <= len(ids) <= min(256, len(available))
            or any(type(v) is not str or v not in available for v in ids)
            or len(set(ids)) != len(ids) or 'current' not in ids):
        raise ValueError('현재 포함 고유 장비 조합 2~256개 필요')
    ids = ['current'] + sorted(set(ids)-{'current'})
    rounds = schedule['rounds']
    if type(rounds) is not list or not 1 <= len(rounds) <= MAX_ROUNDS:
        raise ValueError('1~12턴 계획 필요')
    roster = {m['doll_id']: m for m in available['current']['members']}
    slots, casts = _compile_casts(rounds, roster, 'state_models' in schedule, resolve_hits, len(ids))
    # Bind cases to the schedule (not to the confirmation toggle). A changed
    # turn, target, action kind or variant selection invalidates older receipts.
    token_data = dict(capture=templates['capture_token'], variants=ids, slots=slots)
    state_report = None
    awakening_search = None
    action_search = None
    if 'state_models' in schedule:
        variant_rosters = {vid:{m['doll_id']:m for m in available[vid]['members']} for vid in ids}
        targets = {}
        for slot in slots:
            targets.setdefault((slot['turn'],slot['action_index']), []).append(slot['target_id'])
        state_report = replay_schedule_state(schedule['state_models'], ids, roster, casts, len(rounds),
                                             variant_rosters=variant_rosters, targets=targets, resolve_hits=resolve_hits)
        if 'awakening_search_variant' in schedule:
            search_vid = schedule['awakening_search_variant']
            if type(search_vid) is not str or search_vid not in ids:
                raise ValueError('각성 후보 탐색 조합 오류')
            base_model = deepcopy(next(m for m in schedule['state_models'] if m['variant_id']==search_vid))
            base_model.pop('mechty_awaken',None)
            awakening_search = dict(variant_id=search_vid, **enumerate_mechty_awakening_boundaries(
                base_model,variant_rosters[search_vid],casts,len(rounds),targets=targets))
        if 'action_search' in schedule:
            config = schedule['action_search']
            search_vid = config.get('variant_id') if isinstance(config,dict) else None
            if type(search_vid) is not str or search_vid not in ids:
                raise ValueError('행동 탐색 조합 오류')
            model = next(m for m in schedule['state_models'] if m['variant_id']==search_vid)
            action_search = enumerate_action_candidates(config, rounds, model, variant_rosters[search_vid],
                                                        resolve_hits, _compile_casts)
        token_data['casts'] = casts
        token_data['state_models'] = sorted(schedule['state_models'], key=lambda m:m['variant_id'])
    if resolve_hits:
        token_data['resolve_nominal_hits'] = True
    forms, mapping, selections = [], [], []
    replays = {} if state_report is None else {v['variant_id']: v for v in state_report['variants']}
    signatures = []
    for vid in ids:
        members = {m['doll_id']: m for m in available[vid]['members']}
        case_ids = []
        for cast in casts:
            if cast['utility']:
                member = members[cast['doll_id']]
                if member['rank'] != roster[cast['doll_id']]['rank'] or member['template'] is None:
                    raise ValueError('장비 조합별 지원 행동 돌파 및 장착 상태 일치 필요')
        planned_slots = slots
        if resolve_hits:
            planned_slots = _resolved_slots(slots, replays[vid])
        signatures.append(planned_slots)
        for slot in planned_slots:
            member = members[slot['doll_id']]
            skill = next((s for s in member['skills'] if s['position'] == slot['skill_position']), None)
            if (member['template'] is None or member['rank'] != roster[slot['doll_id']]['rank'] or
                    (slot.get('hit_source') != 'nominal_support' and (skill is None or
                        skill['skill_id'] != slot.get('planned_skill_id', slot['skill_id'])))):
                raise ValueError('장비 조합별 동일 돌파 스킬 및 입력 양식 필요')
            cid = len(forms)+1
            if cid > MAX_CASES:
                raise ValueError('전체 장비 조합 타격 입력 256개 상한 초과')
            form = deepcopy(member['template'])
            form.update(case_id=cid, variant_id=vid, skill_id=slot['skill_id'])
            forms.append(form)
            mapping.append(dict(case_id=cid, variant_id=vid, **slot))
            case_ids.append(cid)
        selections.append(dict(variant_id=vid, case_ids=case_ids))
    matched = all(rows == signatures[0] for rows in signatures)
    if resolve_hits:
        token_data['resolved_mapping'] = mapping
    special = None
    if 'special_plan' in schedule:
        special = compile_special_schedule(schedule['special_plan'], replays, variant_rosters, mapping, len(rounds))
        token_data['special_plan'] = schedule['special_plan']
    vitals = None
    if 'target_vitals' in schedule:
        vitals = compile_target_vitals(schedule['target_vitals'], replays, mapping, special)
        token_data['target_vitals'] = schedule['target_vitals']
    buffs = None
    if 'attack_buff_plan' in schedule:
        buffs = compile_schedule_buffs(schedule['attack_buff_plan'], replays, variant_rosters, mapping, schedule['state_models'])
        token_data['attack_buff_plan'] = schedule['attack_buff_plan']
    walking = any(m.get('mechty_sleepwalking',False) for m in schedule.get('state_models',[]))
    if walking and ('mechty_buff_plan' not in schedule or special is None):
        raise ValueError('몽유 상태에 버프 및 특수 피해 계획 필요')
    mechty = None
    if 'mechty_buff_plan' in schedule:
        mechty = compile_mechty_schedule(schedule['mechty_buff_plan'], replays, variant_rosters, mapping, special)
        if special is not None:
            missing = {v['variant_id']:v['missing_sleepwalking_grenades'] for v in mechty['variants']}
            for v in special['variants']:
                if missing[v['variant_id']]:
                    v['complete'] = False
                    v['missing_sleepwalking_grenades'] = missing[v['variant_id']]
                    special['all_bases_available'] = False
        token_data['mechty_buff_plan'] = schedule['mechty_buff_plan']
        buffs = _merge_buffs(buffs, mechty)
    imprints = None
    if 'imprint_plan' in schedule:
        imprints = compile_imprint_schedule(schedule['imprint_plan'], replays, variant_rosters, mapping, schedule['state_models'])
        token_data['imprint_plan'] = schedule['imprint_plan']
        buffs = _merge_buffs(buffs, imprints)
    token = _token(token_data)
    if type(supplied) is not list or len(supplied) > len(forms):
        raise ValueError('생성된 타격 입력 범위 초과')
    if (supplied or 'input_schedule_token' in schedule) and schedule.get('input_schedule_token') != token:
        raise ValueError('스케줄 입력 토큰 불일치')
    observed_breaks = {} if vitals is None else {r['case_id']:r['before']['broken']
                        for v in vitals['variants'] for r in v['receipts'] if r['kind']=='direct'}
    seen = set()
    for case in supplied:
        if not isinstance(case, dict):
            raise ValueError('타격 입력 형식 오류')
        cid = _int(case.get('case_id'), 1, len(forms), '스케줄 실험 ID')
        form = forms[cid-1]
        if cid in seen or any(type(case.get(k)) is not type(form[k]) or case[k] != form[k]
                              for k in ('variant_id', 'doll_id', 'skill_id')):
            raise ValueError('스케줄 실험 ID 중복 또는 타격 연결 불일치')
        if resolve_hits:
            slot = mapping[cid-1]
            if not isinstance(case.get('state'),dict):
                raise ValueError('타격 상태 필요')
            if cid in observed_breaks and case['state'].get('target_stability_broken') is not observed_breaks[cid]:
                raise ValueError('타격 안정 붕괴 입력과 적 상태 관측 불일치')
            if slot['hit_source'] == 'nominal_support' and case.get('state', {}).get('damage_kind') not in (None, 'area'):
                raise ValueError('페리티아 지원은 범위 피해 입력 필요')
            if slot['skill_id'] in BASIC and case.get('state', {}).get('damage_kind') not in (None, 'single'):
                raise ValueError('미슈티 일반공격은 단일 피해 입력 필요')
        seen.add(cid)
        forms[cid-1] = deepcopy(case)
    eligible = confirmed and matched and (state_report is None or (state_report['all_legal_under_supplied_rules'] and (resolve_hits or not state_report.get('unpriced_nominal_support',False))))
    report = dict(
        scope='declared_round_direct_hits_only', schedule_token=token, mapping=mapping,
        case_templates=forms, missing_input_case_ids=sorted(set(range(1,len(forms)+1))-seen),
        round_count=len(rounds), automatic_battle_simulated=False, action_legality_confirmed=False,
        additional_attacks_inferred=False, final_damage_formula_confirmed=False)
    if resolve_hits:
        report.update(scope='declared_round_resolved_nominal_hits', matched_nominal_hit_schedule=matched,
                      nominal_hit_resolution=True, additional_attacks_inferred=False,
                      all_battle_damage_included=False)
    if state_report is not None:
        report['state_replay'] = state_report
        report['cast_mapping'] = casts
        report['state_source_references'] = [dict(doll_id=did, base_gauge=base_gauge_reference(did),
            skills=[dict(skill_id=sid, **raw_skill_source(sid)) for sid in sorted({a['skill_id'] for a in casts if a['doll_id']==did})])
            for did in sorted(roster)]
    if awakening_search is not None:
        report['awakening_search'] = awakening_search
    if action_search is not None:
        report['action_search'] = action_search
    if special is not None:
        report['special_damage'] = special
    if vitals is not None:
        report['target_vitals'] = vitals
    if buffs is not None:
        report['attack_buffs'] = buffs
    if mechty is not None:
        report['mechty_buffs'] = mechty
    if imprints is not None:
        report['imprints'] = imprints
    return forms, dict(confirmed_comparable_schedule=eligible, variants=selections), report


def _merge_buffs(left, right):
    if left is None:
        return deepcopy(right)
    for a,b in zip(left['cases'],right['cases'],strict=True):
        if a['case_id']!=b['case_id']:
            raise ValueError('자동 버프 타격 연결 불일치')
        a['terms'].extend(b['terms'])
        a['unresolved'].extend(b['unresolved'])
        a['managed_ids'] = sorted(set(a.get('managed_ids',MANAGED)) | set(b['managed_ids']))
        a.setdefault('key_confirmations',{}).update(b.get('key_confirmations',{}))
    left['unresolved_case_ids'] = [r['case_id'] for r in left['cases'] if r['unresolved']]
    return left


def _resolved_slots(slots, replay):
    """Explicit primary/secondary hit lists, attached after each source cast."""
    executed = {(a['turn'],a['action_index']):a['resolved_skill_id'] for a in replay['actions']}
    supports = {}
    for event in replay['nominal']['support_candidates']:
        supports.setdefault((event['turn'],event['action_index']), []).append(event)
    output = []
    for index, slot in enumerate(slots):
        key = slot['turn'], slot['action_index']
        output.append(dict(slot, planned_skill_id=slot['skill_id'], skill_id=executed.get(key,slot['skill_id']),
                           hit_source='declared_cast', cast_executed_under_rules=key in executed))
        if index+1 < len(slots) and key == (slots[index+1]['turn'],slots[index+1]['action_index']):
            continue
        for event in supports.get(key, ()):
            for hit, target in enumerate(event['hit_target_ids'], 1):
                output.append(dict(turn=key[0],action_index=key[1],kind='support',doll_id=1021,
                    skill_position=None,skill_id=event['skill_id'],hit_index=hit,target_id=target,
                    hit_source='nominal_support',support_index=event['support_index'],primary_target_id=event['target_id']))
    return output


def mark_nominal_support_predictions(schedule_report, research):
    """A support occurrence is priced only if every declared hit has a prediction."""
    predictions = set() if research is None else {c['case_id'] for c in research['cases']}
    mapping = {}
    for row in schedule_report['mapping']:
        if row.get('hit_source') == 'nominal_support':
            mapping.setdefault((row['variant_id'],row['turn'],row['support_index']), []).append(row['case_id'])
    state = schedule_report['state_replay']
    for variant in state['variants']:
        for event in variant['nominal']['support_candidates']:
            ids = mapping.get((variant['variant_id'],event['turn'],event['support_index']), [])
            event['damage_case_ids'] = ids
            event['damage_priced'] = len(ids)==len(event['hit_target_ids']) and set(ids)<=predictions
        variant['nominal']['unpriced_support'] = any(not e['damage_priced'] for e in variant['nominal']['support_candidates'])
    state['unpriced_nominal_support'] = any(v['nominal']['unpriced_support'] for v in state['variants'])


def schedule_round_totals(schedule_report, evaluation, research):
    """Preserve exact round totals only for a fully comparable schedule."""
    if evaluation['status'] != 'evaluated_research_models':
        return []
    predictions = {r['case_id']: r['models'] for r in research['cases']}
    totals = {}
    if 'state_replay' in schedule_report:
        for v in evaluation['variants']:
            for turn in range(1, schedule_report['round_count']+1):
                totals[v['variant_id'],turn] = dict.fromkeys(v['exact_expected_totals'], Fraction())
    for entry in schedule_report['mapping']:
        key = (entry['variant_id'], entry['turn'])
        models = totals.setdefault(key, {})
        for model, p in predictions[entry['case_id']].items():
            models[model] = models.get(model, Fraction()) + Fraction(p['exact_expected_damage'])
    return [dict(variant_id=vid, turn=turn, exact_expected_totals={m:str(n) for m,n in sorted(models.items())})
            for (vid, turn), models in sorted(totals.items())]
