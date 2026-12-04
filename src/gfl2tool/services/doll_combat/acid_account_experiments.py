"""Current CSV loadout candidates for prospective damage research, never game execution."""
from copy import deepcopy
from hashlib import sha256
import json

from ..combat_effect_rules import required_effect_state_fields
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import key_confirmation_template
from ..combat_remolding_effects import aggregate_remolding_option_ids, required_plan_remolding_fields
from .acid_element_context import ACID_SKILLS, PHYSICAL_SKILLS
from .acid_experiment_design import select_prediction_experiments
from .acid_formula_comparison import LITERAL
from .acid_loadout_research import resolve_acid_loadout_terms
from .acid_prospective_research import plan_acid_experiments
from .profile import _rank_catalog
from .receipts import _bool, _int, _shape
from .team_account import prepare_account_team

ACID_DOLLS = (1021, 1051, 1052)
OPERANDS = ('final_attack', 'target_defense', 'base_bonus_percent', 'crit_rate_percent',
            'crit_damage_percent', 'effective_resistance_raw', 'weakness_count', 'cover_reduction_permille')


def _token(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def _skills(did, rank):
    if rank is None:
        return []
    result = []
    for row in _rank_catalog()[0][did, rank]:
        sid = row['skill_id']
        if not 1 <= row['position'] <= 4 or sid not in LITERAL:
            continue
        if sid not in PHYSICAL_SKILLS and sid not in ACID_SKILLS:
            continue
        source, raw = LITERAL[sid]
        result.append(dict(skill_id=sid, execution_skill_id=source, coefficient_permille=raw,
                           element='acid' if sid in ACID_SKILLS else 'physical', position=row['position']))
    return sorted(result, key=lambda r: r['position'])


def account_acid_experiment_templates(bundle, *, revision, doll_ids):
    """Use the existing importer/owner graph, exposing only model IDs, not instance IDs."""
    if type(doll_ids) is not list or not doll_ids or any(type(d) is not int or d not in ACID_DOLLS for d in doll_ids):
        raise ValueError('산성 제대 인형 ID만 지원')
    digest = getattr(bundle, 'archive_sha256', None)
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('검증된 CSV 원본 해시 필요')
    prepared = prepare_account_team(bundle, revision=revision, doll_ids=doll_ids)
    rows = []
    for member in prepared['dolls']:
        did = member['doll_id']
        skills = _skills(did, member['rank'])
        reasons = []
        if not skills:
            reasons.append('rank_or_literal_skill_unavailable')
        if member['key_ids'] is None:
            reasons.append('key_loadout_unresolved')
        equipment = member.get('equipment') or {}
        event = equipment.get('candidate_event')
        if event is None:
            reasons.extend(equipment.get('reasons') or ['equipment_unresolved'])
        row = dict(doll_id=did, rank=member['rank'], skills=skills, reasons=reasons,
                   status='blocked' if reasons else 'current_loadout_candidate', template=None)
        if not reasons:
            common = [k for k in member['key_ids'] if KEY_CATALOG[k][0] == 2]
            effective = [r['option_id'] for r in aggregate_remolding_option_ids(event['rolled_option_ids'])]
            state = dict.fromkeys(('hp_permille', 'out_of_turn', 'shielded', 'melee', 'damage_kind', 'target_stability_broken'))
            state.update(dict.fromkeys(required_effect_state_fields(event['weapon_skill_id'], event['set_skill_id'])))
            state.update(dict.fromkeys(required_plan_remolding_fields(effective)))
            state.pop('element', None)
            state.pop('hit_weakness_count', None)
            row['loadout'] = dict(weapon_skill_id=event['weapon_skill_id'], set_skill_id=event['set_skill_id'],
                                  common_key_ids=common, effective_remolding_ids=effective,
                                  other_key_ids=[k for k in member['key_ids'] if KEY_CATALOG[k][0] != 2])
            row['template'] = dict(case_id=None, doll_id=did, skill_id=None, operands=dict.fromkeys(OPERANDS),
                                   state=state, key_confirmations=key_confirmation_template(common),
                                   other_damage_terms=None, confirmed_no_overlap=False, confirmed_loadout=False)
        rows.append(row)
    token = _token(dict(capture=digest, revision=revision, members=rows))
    return dict(revision=revision, capture_token=token, members=rows, runtime_activation_confirmed=False,
                scope='current_csv_candidates_only', final_damage_formula_confirmed=False)


def plan_account_acid_experiments(bundle, *, revision, doll_ids, compare_intermediate, cases, observations=None):
    """Build explicit hit conditions from current owned gear; never infer live operands.

    All non-loadout effects, effective final attack/crit/defense/cover/resistance,
    and trigger state remain caller assertions. No account data is modified.
    """
    templates = account_acid_experiment_templates(bundle, revision=revision, doll_ids=doll_ids)
    return _plan_templates(templates, compare_intermediate=compare_intermediate,
                           cases=cases, observations=observations)


def _plan_templates(templates, *, compare_intermediate, cases, observations=None, variants=None, scheduled_skills=None, scheduled_buffs=None):
    intermediate = _bool(compare_intermediate)
    members = {m['doll_id']: m for m in templates['members']}
    if type(cases) is not list or len(cases) > 256:
        raise ValueError('실험 조건 0~256개 필요')
    if observations is None:
        observations = []
    if type(observations) is not list or len(observations) > 4096:
        raise ValueError('실측 표본 목록 오류')
    seen, planned, blocked, provenance = set(), [], [], {}
    for case in cases:
        fields = ('case_id', 'doll_id', 'skill_id', 'operands', 'state', 'key_confirmations',
                  'other_damage_terms', 'confirmed_no_overlap', 'confirmed_loadout')
        _shape(case, fields + (('variant_id',) if variants is not None else ()))
        cid = _int(case['case_id'], 1, 1000000, '실험 ID')
        did = _int(case['doll_id'], 1, 1000000, '인형 ID')
        if cid in seen or did not in members:
            raise ValueError('중복 실험 ID 또는 제대 외 인형')
        seen.add(cid)
        row = members[did]
        if variants is not None:
            variant_id = case['variant_id']
            if not isinstance(variant_id, str) or (did, variant_id) not in variants:
                raise ValueError('현재 CSV의 인형별 장비 후보 필요')
            row = variants[did, variant_id]
        sid = _int(case['skill_id'], 1, 1000000000, '스킬 ID')
        if row['status'] == 'blocked':
            blocked.append(dict(case_id=cid, reasons=row['reasons']))
            continue
        skill = next((s for s in row['skills'] if s['skill_id'] == sid), None)
        if skill is None and scheduled_skills is not None:
            ref = scheduled_skills.get(cid)
            if ref is not None and (did, sid) == ref and sid in LITERAL:
                source, raw = LITERAL[sid]
                skill = dict(skill_id=sid, execution_skill_id=source, coefficient_permille=raw,
                             element='acid' if sid in ACID_SKILLS else 'physical', position=None,
                             nominal_schedule_only=True)
        if skill is None:
            raise ValueError('현재 돌파의 검토된 직접 스킬만 지원')
        operands = case['operands']
        _shape(operands, OPERANDS)
        state = case['state']
        if not isinstance(state, dict):
            raise ValueError('타격 상태 필요')
        overlap_confirmed = _bool(case['confirmed_no_overlap'])
        loadout_confirmed = _bool(case['confirmed_loadout'])
        if not overlap_confirmed or not loadout_confirmed:
            blocked.append(dict(case_id=cid, reasons=['loadout_or_no_overlap_not_confirmed']))
            continue
        if any(v is None for v in operands.values()) or any(state.get(k) is None for k in row['template']['state']):
            blocked.append(dict(case_id=cid, reasons=['missing_effective_operand_or_trigger_state']))
            continue
        automatic = None if scheduled_buffs is None else scheduled_buffs[cid]
        confirmations = case['key_confirmations']
        _shape(confirmations, row['template']['key_confirmations'])
        confirmations = dict(confirmations)
        if automatic is not None:
            for key,value in automatic.get('key_confirmations',{}).items():
                if key not in confirmations or (confirmations[key] is not None and confirmations[key] is not value):
                    raise ValueError('자동 각인과 수동 발동 조건 불일치')
                confirmations[key]=value
        if any(v is None for v in confirmations.values()) or case['other_damage_terms'] is None:
            blocked.append(dict(case_id=cid, reasons=['missing_key_or_other_effect_confirmation']))
            continue
        others = case['other_damage_terms']
        if type(others) is not list or len(others) > 64:
            raise ValueError('별도 피해 효과 목록 오류')
        occupied = []
        terms = []
        for term in others:
            _shape(term, ('buff_id', 'scalar', 'raw_permille'))
            bid = _int(term['buff_id'], 1, 2147483647, '버프 ID')
            if bid in occupied:
                raise ValueError('별도 버프 중복 입력')
            occupied.append(bid)
            terms.append({k: term[k] for k in ('scalar', 'raw_permille')})
        if automatic is not None:
            from .acid_schedule_buffs import MANAGED
            if set(occupied) & set(automatic.get('managed_ids', MANAGED)):
                raise ValueError('자동 관리 버프와 수동 피해 효과 중복')
            if automatic['unresolved']:
                blocked.append(dict(case_id=cid,reasons=automatic['unresolved']))
                continue
            for term in automatic['terms']:
                occupied.append(term['buff_id'])
                terms.append({k:term[k] for k in ('scalar','raw_permille')})
        context = {k: deepcopy(v) for k, v in row['loadout'].items() if k != 'other_key_ids'}
        context.update(confirmed_no_overlap=True, state=state, key_confirmations=confirmations)
        hit = dict(unit_id=did, acid_element_context=dict(observed_element_id=4 if skill['element'] == 'acid' else 0,
                   observed_weakness_count=_int(operands['weakness_count'], 0, 2, '약점 개수'),
                   observed_broken_before=_bool(state['target_stability_broken'])))
        resolved = resolve_acid_loadout_terms(context, hit, occupied)
        if resolved['unresolved']:
            blocked.append(dict(case_id=cid, reasons=['unresolved_loadout_effects'], unresolved=resolved['unresolved']))
            continue
        terms.extend({k: t[k] for k in ('scalar', 'raw_permille')} for t in resolved['terms'])
        candidate = dict(case_id=cid, element=skill['element'], coefficient_permille=skill['coefficient_permille'], terms=terms, **operands)
        token = _token(dict(capture_token=templates['capture_token'], candidate=candidate, case=case, intermediate=intermediate))
        provenance[cid] = dict(case_token=token, doll_id=did, rank=row['rank'], skill=skill, loadout=row['loadout'],
                               loadout_effects=resolved, other_damage_terms=deepcopy(others))
        if automatic is not None:
            provenance[cid]['nominal_attack_buff_terms'] = deepcopy(automatic['terms'])
            if automatic.get('key_confirmations'):
                provenance[cid]['nominal_imprint_confirmations'] = deepcopy(automatic['key_confirmations'])
        if variants is not None:
            provenance[cid]['variant_id'] = case['variant_id']
            provenance[cid]['weapon_model'] = row.get('weapon_model')
        planned.append(candidate)
    samples = []
    for sample in observations:
        _shape(sample, ('case_token', 'case_id', 'sample_id', 'observed_critical', 'damage_offered', 'actual_operands_confirmed'))
        cid = _int(sample['case_id'], 1, 1000000, '실험 ID')
        if cid not in provenance or sample['case_token'] != provenance[cid]['case_token']:
            raise ValueError('실험 조건 또는 CSV 변경: 실측 토큰 불일치')
        samples.append({k: v for k, v in sample.items() if k != 'case_token'})
    report = plan_acid_experiments(dict(compare_intermediate=intermediate, cases=planned, observations=samples)) if planned else None
    followup = None
    if report is not None:
        for case in report['cases']:
            info = provenance[case['case_id']]
            case['account_provenance'] = info
            case['observation_template']['case_token'] = info['case_token']
        survivors = report['observed_samples']['model_distinction']['exact_match_on_all_conditional_hits']
        if survivors is not None:
            records = [dict(identity=dict(case_id=r['case_id']), crit_rate_percent=r['exact_operands']['crit_rate_percent'],
                            models={k: v for k, v in r['models'].items() if k in survivors}) for r in report['cases']]
            followup = dict(surviving_models=survivors, status='no_exact_model' if not survivors else 'one_model_remains' if len(survivors) == 1 else 'more_evidence_needed',
                            design=select_prediction_experiments(records, scope='remaining_exact_fit_hypotheses') if len(survivors) > 1 else None,
                            formula_selection_confirmed=False)
    return dict(templates=templates, planned_count=len(planned), blocked=sorted(blocked, key=lambda r: r['case_id']),
                research=report, followup=followup, account_mutated=False, game_realizability_confirmed=False, damage_scoring=False)
