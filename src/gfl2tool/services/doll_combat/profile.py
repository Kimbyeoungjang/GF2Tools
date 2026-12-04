"""Revision-pinned doll profile and explicit resource receipts.

Rank lists are reference observations, not automatic unlock/cast rules.
Common keys are transferable; origin is provenance, not ownership.
"""
import csv
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from gf2_account_import.reference_data import load_index
from ..combat_replay_limits import replay_event_limit
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import REVISION, key_effect_rules, _validate_key_ids
from ..combat_key_events import key_event_rules
from ..combat_key_timeline import key_cooldown_rules, replay_key_timeline
from ..combat_skill_coefficients import coefficient_reference, current_skill_coefficients
from ..combat_key_capture import current_key_projection
from ..panel_calculation import VALIDATED_PANEL_REFERENCE
from .registry import BY_DOLL
from .resources import base_gauge_reference
from .raw_formula_operands import raw_formula_references


@lru_cache(maxsize=1)
def _rank_catalog():
    path = Path(__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json'
    snapshot = load_index(path)
    if snapshot.sha256 != VALIDATED_PANEL_REFERENCE:
        raise ValueError('인형 참조 팩 불일치')
    grades, key_links = defaultdict(list), defaultdict(list)
    for name, destination in (('doll_grade_current_skill_reference.csv', grades),
                              ('doll_grade_key_skill_reference.csv', key_links)):
        data = snapshot.data['static_tables/'+name]
        for row in csv.DictReader(data.decode('utf-8-sig').splitlines()):
            did, rank = int(row['doll_id']), int(row['rank'])
            if did not in BY_DOLL or did == 0 or not 0 <= rank <= 6:
                raise ValueError('인형 돌파 참조 오류')
            destination[did, rank].append({k:int(v) for k,v in row.items()})
    if set(grades) != {(did, rank) for did in BY_DOLL if did for rank in range(7)}:
        raise ValueError('인형 돌파 참조 누락')
    for (did, rank), rows in grades.items():
        if len({r['position'] for r in rows}) != len(rows):
            raise ValueError('돌파별 스킬 위치 중복')
    for did, module in BY_DOLL.items():
        valid = {r['skill_id'] for rank in range(7) for r in grades[did,rank]} if did else set()
        if not (set(module.SKILL_GAINS) | set(module.SKILL_TERMS) | set(module.SKILL_RECAST_RULES) | set(module.SKILL_COMPONENTS) | set(getattr(module, 'SKILL_OUTCOMES', {})) | set(getattr(module, 'SKILL_CRITICAL_CHAINS', {})) | set(getattr(module, 'SKILL_RECAST_ELIGIBILITY', {})) | set(getattr(module, 'FIXED_SPLASH', {})) | set(getattr(module, 'DIRECT_RECEIPTS', {})) | set(getattr(module, 'SHIELD_RECEIPTS', {}))
                | set(getattr(module, 'AFFINE_RECEIPTS', {})) | set(getattr(module, 'SUMMON_REPLAY', {})) | set(getattr(module, 'POTENTIAL_REPLAY', {}).get('skill_gains', {})) | set(getattr(module, 'SUPPORT_REPLAY', {}).get('ultimate_ids', ())) | set(getattr(module, 'STACK_MECHANICS', {}).get('ultimate', {})) | set(getattr(module, 'STACK_MECHANICS', {}).get('gain_skill', {}))) <= valid:
            raise ValueError('인형 스킬 획득 규칙 소유자 불일치')
        from .skill_graph_catalog import GRAPH_NODES, SKILL_OPCODE2_OPERANDS
        for sid, grants in getattr(module, 'DIRECT_GRANT_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            node = GRAPH_NODES.get(('skill', sid))
            if (sid not in active or not node or not grants or node[1] or node[2] != (5,) * len(grants)
                    or node[0] != tuple((17,j,'buff',bid,5) for j,bid in grants)
                    or grants != tuple((r[0],r[2]) for r in module.SKILL_REFERENCE_NODES[sid][1])):
                raise ValueError('직접 버프 시전 원본 참조 불일치')
        for sid, refs in getattr(module, 'PARTIAL_BUFF_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            node = GRAPH_NODES.get(('skill', sid))
            if (sid not in active or not node or not refs or not set(node[2]) <= ({5,6,24} | set(getattr(module, 'PARTIAL_UNRESOLVED_OPCODES', {}).get(sid, ())))
                    or 5 not in node[2] or refs != tuple((j,bid,op) for f,j,kind,bid,op in node[0]
                        if f==17 and kind=='buff' and op in (5,6))):
                raise ValueError('부분 버프 시전 원본 참조 불일치')
        from .summon_source_catalog import SUMMON_LINKS
        for sid, (edge, source, index, model) in getattr(module, 'CHILD_SUMMON_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            node = GRAPH_NODES.get(('skill', sid))
            if (sid not in active or not node or node[2] or (3,edge,'skill',source,2) not in node[0]
                    or SUMMON_LINKS.get(('skill',source,index)) != model
                    or not any(f==3 and k=='skill' and any(f2==17 and k2=='buff' and op==5
                               for f2,j2,k2,b,op in GRAPH_NODES.get(('skill',s),((),))[0])
                               for f,j,k,s,tag in node[0])):
                raise ValueError('후속 소환 시전 원본 참조 불일치')
        for sid, (index, model) in getattr(module, 'DIRECT_SUMMON_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            node = GRAPH_NODES.get(('skill',sid))
            if sid not in active or not node or node[2] != (10,) or SUMMON_LINKS.get(('skill',sid,index)) != model:
                raise ValueError('직접 소환 명령 원본 불일치')
        for sid, (index, operand) in getattr(module, 'OPCODE13_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            node = GRAPH_NODES.get(('skill',sid))
            if sid not in active or not node or node[2] != (13,) or (17,index,'skill',operand,13) not in node[0]:
                raise ValueError('opcode13 원본 참조 불일치')
        for sid, (edge, child, index, formula, base, terms, stab_index, stab) in getattr(module, 'CHILD_FORMULA_ATTACK_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            parent = GRAPH_NODES.get(('skill',sid))
            node = GRAPH_NODES.get(('skill',child))
            if (sid not in active or not parent or (3,edge,'skill',child,2) not in parent[0]
                    or not node or node[2].count(1)!=1 or node[2][index]!=1 or node[3]
                    or SKILL_OPCODE2_OPERANDS.get(child,())!=((stab_index,stab),) or formula<=0 or base<0 or not terms
                    or len({ref for ref,_ in terms})!=len(terms) or any(weight<=0 for _,weight in terms)):
                raise ValueError('수식형 후속 피해 원본 참조 불일치')
        for sid, (index, formula) in getattr(module, 'MODEL_FORMULA_CASTS', {}).items():
            active = {r['skill_id'] for rank in range(7) for r in grades[did,rank] if 1 <= r['position'] <= 4}
            node = GRAPH_NODES.get(('skill',sid))
            if (sid not in active or not node or node[2]!=(10,) or index!=0 or formula<=0
                    or tuple(weight for _,weight in module.MODEL_FORMULA_INPUTS)!=module.MODEL_FORMULA_MODELS
                    or len({ref for ref,_ in module.MODEL_FORMULA_INPUTS})!=len(module.MODEL_FORMULA_MODELS)):
                raise ValueError('수식형 소환 명령 원본 참조 불일치')
        commands = getattr(module, 'SKILL_GAIN_COMMANDS', {})
        grant_refs = getattr(module, 'SKILL_GAIN_RECIPIENT_GRANTS', {})
        if set(commands) != {sid for sid, rule in module.SKILL_GAINS.items() if rule[0] in ('fixed', 'per_ally')}:
            raise ValueError('지수 명령 참조 누락 또는 소유자 불일치')
        if set(grant_refs) != {sid for sid, rule in module.SKILL_GAINS.items() if rule[0] == 'per_ally'}:
            raise ValueError('아군 지수 수신 명령 참조 누락')
        outcome_commands = getattr(module, 'SKILL_OUTCOME_COMMANDS', {})
        if any(sid not in getattr(module, 'SKILL_OUTCOMES', {}) or module.SKILL_OUTCOMES[sid][5] != buff
               or not indices or len(indices) != len(set(indices)) for sid, (buff, indices) in outcome_commands.items()):
            raise ValueError('쿨타임 원본 명령 참조 불일치')
        for sid, (index, bid) in grant_refs.items():
            if not any(r[0] == index and r[2] == bid for r in module.SKILL_REFERENCE_NODES[sid][1]):
                raise ValueError('아군 지수 수신 명령 참조 불일치')
    return grades, key_links


def _identity(revision, doll_id, rank):
    if revision != REVISION:
        raise ValueError('인형 전투 참조 리비전 불일치')
    if type(doll_id) is not int or doll_id == 0 or doll_id not in BY_DOLL:
        raise ValueError('원본 인형 ID 필요')
    if type(rank) is not int or not 0 <= rank <= 6:
        raise ValueError('명시적 돌파 단계 0~6 필요')
    return BY_DOLL[doll_id]


def _key_record(kid, effects, gains, cooldowns):
    typ, skill, prop, source, parent = KEY_CATALOG[kid]
    return dict(key_id=kid, key_type=typ, skill_id=skill or None, base_property_id=prop or None,
                source_doll_id=source or None, parent_key_id=parent or None,
                transferable=typ==2, effects=effects.get(kid, []),
                gain_rule=gains.get(kid), cooldown_rule=cooldowns.get(kid))



def _term_record(term):
    if term is None:
        return None
    mode, base, step, stability, source, stability_source, name = term
    return dict(mode=mode, name=name, base_permille=base, per_spent_permille=step,
                stability_per_spent=stability, source_id=source,
                stability_source_id=stability_source or None,
                scope='reviewed single component, not complete damage or cast semantics')


def _recast_record(rule):
    if rule is None:
        return None
    mode, reduction, threshold, bonus, source, name = rule
    return dict(mode=mode, reduction=reduction, threshold=threshold,
                conditional_damage_bonus_permille=bonus, source_id=source, name=name,
                scope='reviewed display condition and command; one explicit receipt per cast; not complete execution')


def _recast_receipt(rule, evidence):
    mode = rule['mode']
    if mode == 'target_defense_debuff':
        if type(evidence) is not bool:
            raise ValueError('대상 방어 디버프 확인 필요')
        factor = int(evidence)
    else:
        if type(evidence) is not int or not 0 <= evidence <= 64:
            raise ValueError('확인된 명중 또는 버프 개수 0~64 필요')
        factor = evidence if mode == 'per_enemy' else int(evidence >= rule['threshold'])
    return rule['reduction'] * factor, rule['conditional_damage_bonus_permille'] * int(bool(factor))


def _outcome_record(rule, allowed):
    if rule is None:
        return None
    mode, gain, families, operation, amount, source, name = rule
    targets = []
    for family in families:
        found = set(family) & allowed
        if len(found) != 1:
            raise ValueError('시전 결과의 현재 돌파 대상 스킬 불일치')
        targets.append(next(iter(found)))
    if len(targets) != len(set(targets)):
        raise ValueError('시전 결과 대상 중복')
    return dict(mode=mode, nominal_gain=gain, target_skill_ids=targets, operation=operation,
                reduction=amount, source_id=source, name=name,
                scope='confirmed displayed outcome and rank-bound target IDs; no automatic trigger or helper dispatch')


def _component_record(rule):
    if rule is None:
        return None
    first, second, step, child, calc, buff, name = rule
    return dict(name=name, first_permille=first, second_base_permille=second,
                second_per_stack_permille=step, child_skill_id=child,
                calculate_id=calc or None, stack_buff_id=buff or None,
                scope='two reviewed components; explicit target stack evidence; not automatic execution')


def resolve_doll_skill_components(*, revision, doll_id, rank, skill_id, second_target_stacks):
    module = _identity(revision, doll_id, rank)
    grades, _ = _rank_catalog()
    if type(skill_id) is not int or skill_id not in {r['skill_id'] for r in grades[doll_id, rank]}:
        raise ValueError('현재 돌파 참조에 없는 스킬')
    rule = _component_record(module.SKILL_COMPONENTS.get(skill_id))
    if rule is None:
        raise ValueError('검토된 다중 피해 구성 요소 없음')
    if not isinstance(second_target_stacks, list) or not 1 <= len(second_target_stacks) <= 64:
        raise ValueError('확인된 후속 타격 대상 1~64개 필요')
    step = rule['second_per_stack_permille']
    rows = []
    for index, evidence in enumerate(second_target_stacks):
        if step:
            if type(evidence) is not int or not 0 <= evidence <= 64:
                raise ValueError('후속 타격 대상별 확인된 스택 수 필요')
        elif evidence is not None:
            raise ValueError('해당 돌파 변형은 후속 대상 스택 입력을 받지 않습니다.')
        raw = rule['second_base_permille'] + step * (evidence or 0)
        rows.append(dict(target_index=index + 1, stack_count=evidence, raw_coefficient=raw, multiplier=Decimal(raw)/1000))
    return dict(revision=revision, doll_id=doll_id, rank=rank, skill_id=skill_id, rule=rule,
                first_component=dict(raw_coefficient=rule['first_permille'], multiplier=Decimal(rule['first_permille'])/1000),
                second_components=rows,
                scope='first component and separately observed second targets only; not combined target damage, hit routing, stack cap, cast or kill logic')


def resolve_doll_skill_term(*, revision, doll_id, rank, skill_id, spent_points=None):
    module = _identity(revision, doll_id, rank)
    grades, _ = _rank_catalog()
    if type(skill_id) is not int or skill_id not in {r['skill_id'] for r in grades[doll_id, rank]}:
        raise ValueError('현재 돌파 참조에 없는 스킬')
    term = _term_record(module.SKILL_TERMS.get(skill_id))
    if term is None:
        raise ValueError('검토된 인형별 피해 계수 항목 없음')
    if term['mode'] == 'spend_all':
        if type(spent_points) is not int or not 1 <= spent_points <= 1000:
            raise ValueError('확인된 소비 지수 1~1000 필요')
        spent = spent_points
    else:
        if spent_points is not None:
            raise ValueError('이 계수는 소비 지수 입력을 받지 않습니다.')
        spent = 0
    raw = term['base_permille'] + term['per_spent_permille'] * spent
    return dict(revision=revision, doll_id=doll_id, rank=rank, skill_id=skill_id, term=term,
                spent_points=spent_points, raw_coefficient=raw, multiplier=Decimal(raw)/1000,
                stability_damage=term['stability_per_spent'] * spent if term['stability_per_spent'] is not None else None,
                scope='display-described consumed count; not runtime potential offset, rounding, additional hits or cast availability')


def doll_combat_catalog(*, revision):
    from .active_buffs import SCALAR_RULES
    if revision != REVISION:
        raise ValueError('인형 전투 참조 리비전 불일치')
    grades, _ = _rank_catalog()
    rows = []
    for did, module in BY_DOLL.items():
        if not did:
            continue
        skill_ids = {r['skill_id'] for rank in range(7) for r in grades[did, rank]}
        keys = {kid for kid, row in KEY_CATALOG.items() if row[3] == did and row[0] not in (0, 2)}
        covered = keys & (set(module.KEY_EFFECTS) | set(module.START_KEYS) | set(module.KEY_EVENTS) | set(module.COOLDOWN_RULES))
        rows.append(dict(doll_id=did, name_en=module.DOLL_NAME_EN, name_ko=module.DOLL_NAME_KO,
                         role=module.DOLL_ROLE, module=module.__name__.rsplit('.', 1)[-1],
                         personal_key_count=len(keys), keys_with_reviewed_rules=len(covered),
                         distinct_rank_skill_ids=len(skill_ids),
                         literal_coefficient_candidates=sum(coefficient_reference(sid)['multiplier'] is not None for sid in skill_ids),
                         skill_gain_rules=len(module.SKILL_GAINS), skill_term_rules=len(module.SKILL_TERMS),
                         skill_recast_rules=len(module.SKILL_RECAST_RULES),
                         skill_component_rules=len(module.SKILL_COMPONENTS),
                         skill_outcome_rules=len(getattr(module, 'SKILL_OUTCOMES', {})),
                         direct_receipt_skills=len(getattr(module, 'DIRECT_RECEIPTS', {})),
                         affine_receipt_skills=len(getattr(module, 'AFFINE_RECEIPTS', {})),
                         summon_replay_skills=len(getattr(module, 'SUMMON_REPLAY', {})),
                         skill_reference_nodes=len(getattr(module, 'SKILL_REFERENCE_NODES', {})),
                         rank_skills_with_links=sum(any(getattr(module, 'SKILL_REFERENCE_NODES', {}).get(sid, ())) for sid in skill_ids),
                         shield_receipt_skills=len(getattr(module, 'SHIELD_RECEIPTS', {})),
                         display_matched_buff_ids=len({r[2] for n in getattr(module, 'SKILL_REFERENCE_NODES', {}).values() for r in n[1]} & SCALAR_RULES.keys()),
                         buff_quantity_formulas=len(getattr(module,'BUFF_QUANTITY_FORMULAS',{})),
                         reviewed_mechanics=[name for name, field in (('critical_chain', 'SKILL_CRITICAL_CHAINS'), ('stack_replay', 'STACK_MECHANICS'), ('recast_eligibility', 'SKILL_RECAST_ELIGIBILITY'), ('potential_replay', 'POTENTIAL_REPLAY'), ('support_replay', 'SUPPORT_REPLAY'), ('fixed_splash', 'FIXED_SPLASH'), ('summon_replay', 'SUMMON_REPLAY'), ('makiatto_resource_observations', 'RESOURCE_OBSERVATIONS')) if getattr(module, field, None)]))
    return dict(revision=revision, dolls=sorted(rows, key=lambda row: (row['role'], row['name_en'].casefold())),
                scope='reference and reviewed partial-rule counts; not complete character implementation')


def doll_combat_profile(*, revision, doll_id, rank):
    module = _identity(revision,doll_id,rank)
    grades, key_links = _rank_catalog()
    effects, gains, cooldowns = key_effect_rules(), key_event_rules(), key_cooldown_rules()
    personal, originated = [], []
    for kid, entry in sorted(KEY_CATALOG.items()):
        if entry[3] != doll_id or not entry[0]:
            continue
        record = _key_record(kid,effects,gains,cooldowns)
        (originated if entry[0]==2 else personal).append(record)
    from .skill_sources import raw_skill_source, replacement_references, special_key_stage_reference
    from .skill_graph import grade_auxiliary_references, grade_upgrade_references, resource_field_evidence, variant_difference
    from .callback_components import reviewed_single_callback_reference
    from .status_callbacks import status_callback_reference
    from .typed_callbacks import typed_callback_reference
    for record in personal:
        record['special_key_stage_reference'] = special_key_stage_reference(record['key_id'])
    skills=[]
    from .extra_slot_attacks import extra_attack_reference
    from .extra_slot_effects import extra_effect_reference
    from .buff_chains import chain_references
    from .chain_scalar_data import CHAIN_SCALARS, PER_STACK_IDS, DISPLAY_REFERENCE_IDS
    from .reference_scalars import REFERENCE_RULES
    from .skill_buff_data import ADDITIONAL_SCALARS, CONDITIONAL_SCALARS
    allowed = {r['skill_id'] for r in grades[doll_id,rank]}
    for row in grades[doll_id,rank]:
        sid=row['skill_id']
        gain=module.SKILL_GAINS.get(sid)
        command_index = getattr(module, 'SKILL_GAIN_COMMANDS', {}).get(sid)
        grant_ref = getattr(module, 'SKILL_GAIN_RECIPIENT_GRANTS', {}).get(sid)
        command_reference = None if command_index is None else dict(field=17, command_index=command_index,
            activation_observation_required=True,
            recipient_grant_reference=None if grant_ref is None else dict(command_index=grant_ref[0], buff_id=grant_ref[1],
                                                                          confirmed_recipient_equivalence_required=True))
        dispatch = getattr(module, 'DISPATCH_COMMANDS', {}).get(sid)
        skills.append(dict(position=row['position'],**coefficient_reference(sid),
                           extra_slot_effect_reference=extra_effect_reference(doll_id,rank,row['position'],sid) if row['position']>4 else None,
                           extra_slot_attack_reference=extra_attack_reference(doll_id,rank,row['position'],sid) if row['position']>4 else None,
                           dispatch_command_reference=None if dispatch is None else dict(field=17,command_index=dispatch[0],raw_actor_operand=dispatch[1],summon_creation_confirmed=False),
                           multi_dispatch_cast_references=[dict(edge_index=edge,source_skill_id=source,command_index=j,raw_actor_operand=operand) for edge,source,j,operand in getattr(module,'MULTI_DISPATCH_CASTS',{}).get(sid,())],
                           cast_attack_component_references=[dict(edge_index=edge,source_skill_id=source,command_index=j,raw_pow=raw,stability_command_index=k,raw_stability=stab) for edge,source,j,raw,k,stab in getattr(module,'CAST_ATTACK_COMPONENTS',{}).get(sid,())],
                           source_fields=raw_skill_source(sid),
                           resource_field_evidence=resource_field_evidence(doll_id,rank,sid),
                           skill_gain_rule=dict(mode=gain[0], points=gain[1], name=gain[2]) if gain else None,
                           skill_gain_command_reference=command_reference,
                           direct_grant_cast_reference=[dict(command_index=j,buff_id=bid,activation_observation_required=True) for j,bid in getattr(module,'DIRECT_GRANT_CASTS',{}).get(sid,())],
                           partial_buff_cast_reference=[dict(command_index=j,buff_id=bid,opcode=op,activation_observation_required=True) for j,bid,op in getattr(module,'PARTIAL_BUFF_CASTS',{}).get(sid,())],
                           partial_unresolved_opcodes=list(getattr(module,'PARTIAL_UNRESOLVED_OPCODES',{}).get(sid,())),
                           child_formula_attack_cast_reference=None if sid not in getattr(module,'CHILD_FORMULA_ATTACK_CASTS',{}) else dict(zip(('edge_index','source_skill_id','command_index','formula_id','base_raw_pow','input_weights','stability_command_index','raw_stability'),module.CHILD_FORMULA_ATTACK_CASTS[sid])),
                           child_attack_cast_reference=None if sid not in getattr(module,'CHILD_ATTACK_CASTS',{}) else dict(zip(('edge_index','source_skill_id','command_index','raw_pow','stability_command_index','raw_stability'),module.CHILD_ATTACK_CASTS[sid])),
                           model_formula_cast_reference=None if sid not in getattr(module,'MODEL_FORMULA_CASTS',{}) else dict(command_index=module.MODEL_FORMULA_CASTS[sid][0],formula_id=module.MODEL_FORMULA_CASTS[sid][1],input_weights=dict(module.MODEL_FORMULA_INPUTS),supported_models=list(module.MODEL_FORMULA_MODELS),automatic_input_inference=False),
                           direct_summon_cast_reference=None if sid not in getattr(module,'DIRECT_SUMMON_CASTS',{}) else dict(zip(('command_index','summon_model_id'),module.DIRECT_SUMMON_CASTS[sid])),
                           opcode13_cast_reference=None if sid not in getattr(module,'OPCODE13_CASTS',{}) else dict(zip(('command_index','raw_operand'),module.OPCODE13_CASTS[sid])),
                           child_summon_cast_reference=None if sid not in getattr(module,'CHILD_SUMMON_CASTS',{}) else dict(zip(('edge_index','source_skill_id','command_index','summon_model_id'),module.CHILD_SUMMON_CASTS[sid])),
                           skill_damage_term=_term_record(module.SKILL_TERMS.get(sid)),
                           skill_recast_rule=_recast_record(module.SKILL_RECAST_RULES.get(sid)),
                           skill_components=_component_record(module.SKILL_COMPONENTS.get(sid)),
                           skill_reference_summary=dict(zip(('field3_edges','buff_commands','opcode13_commands','unresolved_commands'), [len(x) for x in getattr(module,'SKILL_REFERENCE_NODES',{}).get(sid,((),(),(),()))])),
                           shield_receipt_rule=dict(zip(('buff_id','basis','raw_rate','raw_cap','per_other_ally_bonus','displayed_extra_bonus','target_mode'),getattr(module,'SHIELD_RECEIPTS',{})[sid])) if sid in getattr(module,'SHIELD_RECEIPTS',{}) else None,
                           direct_receipts=[dict(kind=k,basis=b,raw_value=v,command_index=j) for k,b,v,j in getattr(module, 'DIRECT_RECEIPTS', {}).get(sid, ())],
                           affine_receipts=[dict(kind=k,formula_id=f,source_buff_id=b,base=v,step=t) for k,f,b,v,t in getattr(module, 'AFFINE_RECEIPTS', {}).get(sid, ())],
                           summon_replay_rule=dict(zip(('summon_gain','round_upkeep'),getattr(module, 'SUMMON_REPLAY', {})[sid])) if sid in getattr(module, 'SUMMON_REPLAY', {}) else None,
                           skill_outcome_command_reference=(dict(field=30,buff_id=module.SKILL_OUTCOME_COMMANDS[sid][0],
                               command_indices=list(module.SKILL_OUTCOME_COMMANDS[sid][1]),activation_observation_required=True)
                               if sid in getattr(module,'SKILL_OUTCOME_COMMANDS',{}) else None),
                           skill_outcome_rule=_outcome_record(getattr(module, 'SKILL_OUTCOMES', {}).get(sid), allowed),
                           requires_special_mechanic=('critical_chain' if sid in getattr(module, 'SKILL_CRITICAL_CHAINS', {}) else 'recast_eligibility' if sid in getattr(module, 'SKILL_RECAST_ELIGIBILITY', {}) else 'fixed_splash' if sid in getattr(module, 'FIXED_SPLASH', {}) else 'potential_replay' if sid in getattr(module, 'POTENTIAL_REPLAY', {}).get('skill_gains', {}) else None)))
    if doll_id == 1072:
        from .sentinel_liushih import BASIC_COEFFICIENT_RULE, SINGLE_COEFFICIENT_RULES
        sid, base, step, increment, cap = BASIC_COEFFICIENT_RULE
        for skill in skills:
            if skill['skill_id'] == sid:
                skill['display_coefficient_candidate'] = dict(base_percent=base, initial_attack_step=step,
                    passive_increment_pp=increment, passive_cap_pp=cap, runtime_formula_confirmed=False,
                    single_buff_rules=[dict(buff_id=bid, coefficient_pp_per_stack=pp, critical_rate_pp_per_stack=crit)
                                       for bid, (pp, crit, ranks) in SINGLE_COEFFICIENT_RULES.items() if rank in ranks])
    replacements=replacement_references(doll_id,rank)
    for ref in replacements:
        ref['resource_only_gain_references']=[dict(source_skill_id=sid, actual_skill_id=row[1],field=17,command_index=row[2],nominal_gain=row[3])
            for sid,row in getattr(module,'RESOURCE_ONLY_VARIANT_GAINS',{}).items() if row[0]==ref['record_id'] and sid in ref['current_rank_source_ids'] and row[1] in ref['variant_skill_ids']]
        dispatches = getattr(module, 'DISPATCH_COMMANDS', {})
        ref['dispatch_command_references'] = [dict(source_skill_id=link['source_skill_id'],actual_skill_id=link['actual_skill_id'],field=17,command_index=dispatches[link['actual_skill_id']][0],raw_actor_operand=dispatches[link['actual_skill_id']][1],summon_creation_confirmed=False) for link in ref['resource_only_gain_references'] if link['actual_skill_id'] in dispatches]
        ref['direct_variant_differences']=[variant_difference(link['source_skill_id'],link['variant_skill_id']) for link in ref['field10_links']]
    chain_effects = chain_references(module,rank,include_effects=True)
    reachable = set(chain_effects['commands']) | {row['buff_id'] for rows in chain_effects['commands'].values() for row in rows if row['opcode']==5}
    scalar_rules = CHAIN_SCALARS | ADDITIONAL_SCALARS
    scalar_refs = [dict(buff_id=bid, name=scalar_rules[bid][0], supported_stacks=scalar_rules[bid][1],
                        stack_mode='per_stack' if bid in PER_STACK_IDS or bid in ADDITIONAL_SCALARS else 'single_observed_stack',
                        display_reference_only=bid in DISPLAY_REFERENCE_IDS, automatic_activation_confirmed=False)
                   for bid in sorted(reachable & scalar_rules.keys())]
    from .mirage_sources import rank_mirage_references
    return dict(revision=revision,doll_id=doll_id,rank=rank,module=module.__name__.rsplit('.',1)[-1],
                name_en=module.DOLL_NAME_EN,name_ko=module.DOLL_NAME_KO,role=module.DOLL_ROLE,
                raw_formula_operand_references=raw_formula_references(doll_id,rank),
                reviewed_mirage_references=rank_mirage_references(doll_id,rank),
                reviewed_passive_spawn_reference=None if rank not in getattr(module,'PEGASUS_PASSIVE_SPAWN',{}) else dict(
                    zip(('root_id','introduced_rank','source_id','summon_model_id'),module.PEGASUS_PASSIVE_SPAWN[rank]),
                    root_type='reviewed_passive_spawn',source_type='skill',summon_command_index=0,
                    automatic_activation_confirmed=False),
                reviewed_persona_attack_reference=None if doll_id != 1058 else dict(
                    selector_id=581+rank, source_field=20,
                    attacks=[dict(parent_skill_id=parent,skill_id=sid,formula_id=module.PERSONA_ATTACK_FORMULAS[sid],
                                  command_index=0) for parent,sid in module.PERSONA_ATTACK_PAIRS[rank].items()],
                    activation_confirmed=False, inheritance_confirmed=False),
                buff_chain_references=chain_references(module,rank),
                buff_chain_effect_references=chain_effects,
                buff_chain_scalar_references=scalar_refs,
                buff_chain_conditional_scalar_references=[dict(buff_id=bid, required_skill_category=CONDITIONAL_SCALARS[bid][0],
                    channel=CONDITIONAL_SCALARS[bid][1], value=CONDITIONAL_SCALARS[bid][2],
                    linked_raw_buff_id=CONDITIONAL_SCALARS[bid][3], automatic_activation_confirmed=False)
                    for bid in sorted(reachable & CONDITIONAL_SCALARS.keys())],
                buff_chain_basis_references=[dict(buff_id=bid, name=REFERENCE_RULES[bid][0], basis_kind=REFERENCE_RULES[bid][1],
                    basis_owner=REFERENCE_RULES[bid][2], percent=REFERENCE_RULES[bid][3], supported_stacks=1,
                    reference_value_evaluated=False, automatic_activation_confirmed=False)
                    for bid in sorted(reachable & REFERENCE_RULES.keys())],
                skills=skills, observed_typed_callback_reference=typed_callback_reference(revision=revision, doll_id=doll_id, rank=rank), observed_status_callback_reference=status_callback_reference(revision=revision, doll_id=doll_id, rank=rank), observed_single_callback_reference=reviewed_single_callback_reference(revision=revision, doll_id=doll_id, rank=rank), grade_auxiliary_references=grade_auxiliary_references(doll_id,rank), grade_upgrade_references=grade_upgrade_references(doll_id,rank), skill_replacement_references=replacements, base_gauge=base_gauge_reference(doll_id), rank_key_skill_references=[dict(row) for row in key_links.get((doll_id,rank),[])],
                personal_keys=personal,originated_common_keys=originated,
                shared_common_key_count=sum(entry[0]==2 for entry in KEY_CATALOG.values()),
                scope='rank references and reviewed partial rules; not a cast/unlock list; common-key origin is not an equip restriction')


def current_doll_combat_profiles(bundle, *, revision, doll_ids):
    keys=current_key_projection(bundle,revision=revision,doll_ids=doll_ids)['dolls']
    skills=current_skill_coefficients(bundle,revision=revision,doll_ids=doll_ids)['dolls']
    output={}
    for did in doll_ids:
        key=str(did)
        rank=skills[key]['rank']
        profile=None if rank is None or did not in BY_DOLL or did==0 else doll_combat_profile(revision=revision,doll_id=did,rank=rank)
        module=BY_DOLL.get(did) if did else None
        identity=dict(name_en=module.DOLL_NAME_EN,name_ko=module.DOLL_NAME_KO,role=module.DOLL_ROLE,module=module.__name__.rsplit('.',1)[-1],base_gauge=base_gauge_reference(did)) if module else None
        output[key]=dict(identity=identity,profile=profile,observed_keys=keys[key],observed_tactics=skills[key])
    return dict(revision=revision,dolls=output,scope='observed slots and tactics kept separate from rank references; missing rank not assumed zero')


def reviewed_cast_skills(module):
    """Skill IDs accepted by the existing explicit cast receipt path."""
    existing = (set(module.SKILL_TERMS) | set(module.SKILL_GAINS) | set(module.SKILL_RECAST_RULES)
                | set(module.SKILL_COMPONENTS) | set(getattr(module, 'SKILL_OUTCOMES', {}))
                | set(getattr(module, 'SKILL_CRITICAL_CHAINS', {})))
    # The first four grade slots are the normal action slots in this pinned
    # reference. Direct/affine commands prove partial skill semantics, NOT
    # resource cost, cooldown, or legality; those still require confirmation.
    # Do not promote passive/extra slots or arbitrary child references.
    if not module.DOLL_ID:
        return existing
    grades, _ = _rank_catalog()
    active = {r['skill_id'] for rank in range(7) for r in grades[module.DOLL_ID, rank]
              if 1 <= r['position'] <= 4}
    commands = (set(getattr(module, 'DIRECT_RECEIPTS', {}))
                | set(getattr(module, 'SHIELD_RECEIPTS', {}))
                | set(getattr(module, 'AFFINE_RECEIPTS', {}))
                | set(getattr(module, 'SKILL_RECAST_ELIGIBILITY', {}))
                | set(getattr(module, 'STACK_MECHANICS', {}).get('gain_skill', {}))
                | set(getattr(module, 'DIRECT_GRANT_CASTS', {})) | set(getattr(module, 'PARTIAL_BUFF_CASTS', {})) | set(getattr(module, 'CHILD_SUMMON_CASTS', {})) | set(getattr(module, 'DIRECT_SUMMON_CASTS', {})) | set(getattr(module, 'OPCODE13_CASTS', {})) | set(getattr(module, 'MODEL_FORMULA_CASTS', {})) | set(getattr(module, 'MULTI_DISPATCH_CASTS', {})) | set(getattr(module, 'CAST_ATTACK_COMPONENTS', {})))
    return existing | (active & commands)


def replay_doll_timeline(*, revision, doll_id, rank, key_ids, initial_points, point_cap, initial_cooldowns, events):
    module=_identity(revision,doll_id,rank)
    _validate_key_ids(key_ids)
    if any(KEY_CATALOG[kid][0]!=2 and KEY_CATALOG[kid][3]!=doll_id for kid in key_ids):
        raise ValueError('다른 인형 전용 키')
    grades,_=_rank_catalog()
    allowed={r['skill_id'] for r in grades[doll_id,rank]}
    if not isinstance(initial_cooldowns,list) or any(not isinstance(r,dict) or type(r.get('skill_id')) is not int or r['skill_id'] not in allowed for r in initial_cooldowns):
        raise ValueError('현재 돌파 참조에 없는 쿨타임 스킬')
    if not isinstance(events,list) or len(events)>replay_event_limit():
        raise ValueError(f'인형 타임라인 이벤트 0~{replay_event_limit()}개 필요')
    translated, traces=[],{}
    last=0
    latest_cast = None
    latest_replacement = False
    recast_seen = False
    outcome_seen = False
    linked_gain_seen = False
    legacy_gain_seen = False
    outcome_window = False
    for index,event in enumerate(events):
        if not isinstance(event,dict):
            raise ValueError('인형 이벤트 형식 오류')
        kind = event.get('event')
        if kind in ('confirmed_cast', 'confirmed_outcome'):
            raise ValueError('인형 타임라인에는 인형 전용 시전/결과 이벤트 사용 필요')
        if kind not in ('confirmed_skill_cast', 'confirmed_skill_reduction', 'confirmed_skill_outcome', 'confirmed_skill_cast_gain', 'confirmed_variant_skill_cast_gain'):
            outcome_window = False
        if kind == 'confirmed_skill_cast':
            required = {'event', 'skill_id', 'occurrence', 'spent_points', 'cooldown_on_use', 'other_requirements_confirmed'}
            if 'replacement' in event:
                required.add('replacement')
            if set(event) != required or event['other_requirements_confirmed'] is not True:
                raise ValueError('시전 입력 및 기타 시전 조건 확인 필요')
            sid, occurrence = event['skill_id'], event['occurrence']
            reviewed = reviewed_cast_skills(module)
            if type(sid) is not int or sid not in allowed or sid not in reviewed:
                raise ValueError('현재 돌파의 검토된 시전 스킬 필요')
            if type(occurrence) is not int or not last < occurrence <= 1000000:
                raise ValueError('시전 발생 번호 중복 또는 역순')
            last = occurrence
            replacement = None
            if 'replacement' in event:
                from .variant_casts import validate_variant_cast
                replacement = validate_variant_cast(revision, doll_id, rank, sid, event['replacement'])
            term = module.SKILL_TERMS.get(sid)
            spend_all = term is not None and term[0] == 'spend_all'
            spent = event['spent_points']
            if type(spent) is not int or not 0 <= spent <= 1000:
                raise ValueError('시전 소비량 정수 0~1000 필요')
            resolved = None if term is None else resolve_doll_skill_term(revision=revision, doll_id=doll_id, rank=rank, skill_id=sid, spent_points=spent if spend_all else None)
            translated.append(dict(event='confirmed_cast', skill_id=sid, spent_points=spent,
                                   cooldown_on_use=event['cooldown_on_use'], spend_all=spend_all))
            traces[index] = dict(cast=True, occurrence=occurrence, skill_id=sid,
                                 damage_term=resolved, coefficient_reference=coefficient_reference(sid),
                                 skill_components=_component_record(module.SKILL_COMPONENTS.get(sid)))
            if replacement is not None:
                traces[index]['replacement'] = replacement
                traces[index]['coefficient_reference'] = coefficient_reference(replacement['selection']['skill_id'])
            latest_cast = (sid, occurrence)
            latest_replacement = replacement
            recast_seen = False
            outcome_seen = False
            linked_gain_seen = False
            legacy_gain_seen = False
            outcome_window = True
            continue
        if latest_replacement and kind in ('confirmed_skill_outcome', 'confirmed_skill_cast_gain', 'confirmed_skill_reduction', 'confirmed_skill_gain', 'confirmed_skill_spend'):
            raise ValueError('교체 시전에 기존 스킬의 지수·감소 규칙 자동 상속 미지원')
        if kind == 'confirmed_skill_outcome':
            fields = {'event', 'skill_id', 'cast_occurrence', 'evidence'}
            if 'source_buff_id' in event or 'command_indices' in event:
                fields |= {'source_buff_id', 'command_indices'}
            if set(event) != fields:
                raise ValueError('시전 결과 입력 오류')
            sid, occurrence, evidence = event['skill_id'], event['cast_occurrence'], event['evidence']
            if type(sid) is not int or type(occurrence) is not int or latest_cast != (sid, occurrence) or outcome_seen or not outcome_window:
                raise ValueError('직전 시전과 일치하는 미처리 결과 필요')
            rule = _outcome_record(getattr(module, 'SKILL_OUTCOMES', {}).get(sid), allowed)
            if rule is None or type(evidence) is not bool or (rule['mode'] == 'confirmed' and not evidence):
                raise ValueError('검토된 시전 결과 및 발동 확인 필요')
            command_reference = None
            if 'source_buff_id' in event:
                ref = getattr(module, 'SKILL_OUTCOME_COMMANDS', {}).get(sid)
                indices = event['command_indices']
                if (ref is None or evidence is not True or type(event['source_buff_id']) is not int
                        or event['source_buff_id'] != ref[0] or not isinstance(indices,list)
                        or any(type(i) is not int for i in indices) or tuple(indices) != ref[1]):
                    raise ValueError('관측된 쿨타임 버프의 전체 원본 명령 참조 필요')
                command_reference = dict(field=30,buff_id=ref[0],command_indices=list(ref[1]),activation_observed=True)
            gain = rule['nominal_gain'] if evidence else 0
            changes = [dict(skill_id=target, operation=rule['operation'], amount=rule['reduction'])
                       for target in rule['target_skill_ids']] if evidence else []
            translated.append(dict(event='confirmed_outcome', gain=gain, cooldown_changes=changes))
            traces[index] = dict(outcome=True, skill_id=sid, cast_occurrence=occurrence, rule=rule, evidence=evidence)
            if command_reference is not None:
                traces[index]['command_reference'] = command_reference
            outcome_seen = True
            continue
        if kind == 'confirmed_variant_skill_cast_gain':
            sid, occurrence = event.get('skill_id'), event.get('cast_occurrence')
            ref = latest_replacement.get('resource_only_gain_reference') if latest_replacement else None
            if (set(event) != {'event','skill_id','cast_occurrence','actual_skill_id','command_index'}
                    or type(sid) is not int or type(occurrence) is not int or latest_cast != (sid,occurrence)
                    or not outcome_window or linked_gain_seen or legacy_gain_seen or ref is None
                    or type(event['actual_skill_id']) is not int or type(event['command_index']) is not int
                    or event['actual_skill_id'] != ref['actual_skill_id'] or event['command_index'] != ref['command_index']):
                raise ValueError('직전 교체 시전의 독립 지수 명령 필요')
            translated.append(dict(event='confirmed_outcome',gain=ref['nominal_gain'],cooldown_changes=[]))
            traces[index] = dict(linked_gain=True,skill_id=sid,cast_occurrence=occurrence,mode='fixed',
                                 points_per_receipt=ref['nominal_gain'],recipient_count=1,variant_gain_reference=dict(ref))
            linked_gain_seen=True
            continue
        if kind == 'confirmed_skill_cast_gain':
            sid, occurrence = event.get('skill_id'), event.get('cast_occurrence')
            if type(sid) is not int or type(occurrence) is not int or latest_cast != (sid, occurrence) or not outcome_window or linked_gain_seen or legacy_gain_seen or sid not in module.SKILL_GAINS:
                raise ValueError('직전 시전과 일치하는 미처리 획득 기록 필요')
            mode, points, name = module.SKILL_GAINS[sid]
            fields = {'event', 'skill_id', 'cast_occurrence'}
            if mode != 'fixed':
                fields.add('recipient_count')
            if set(event) != fields:
                raise ValueError('시전 연결 획득 입력 오류')
            count = 1 if mode == 'fixed' else event['recipient_count']
            if type(count) is not int or not 0 <= count <= 64:
                raise ValueError('확인된 대상 수 0~64 필요')
            translated.append(dict(event='confirmed_outcome', gain=points*count, cooldown_changes=[]))
            traces[index] = dict(linked_gain=True, skill_id=sid, cast_occurrence=occurrence, mode=mode, points_per_receipt=points, recipient_count=count, name=name)
            linked_gain_seen = True
            continue
        if kind == 'confirmed_skill_reduction':
            if set(event) != {'event', 'skill_id', 'cast_occurrence', 'evidence'}:
                raise ValueError('스킬 쿨타임 감소 입력 오류')
            sid, occurrence = event['skill_id'], event['cast_occurrence']
            if type(sid) is not int or type(occurrence) is not int or latest_cast != (sid, occurrence) or recast_seen or not outcome_window:
                raise ValueError('직전 시전과 일치하는 미처리 감소 기록 필요')
            rule = _recast_record(module.SKILL_RECAST_RULES.get(sid))
            if rule is None:
                raise ValueError('검토된 스킬 쿨타임 감소 규칙 없음')
            amount, bonus = _recast_receipt(rule, event['evidence'])
            # Zero evidence is a valid no-op; the shared engine still checks skill state.
            translated.append(dict(event='confirmed_cooldown_elapsed', skill_id=sid, units=amount) if amount else
                              dict(event='confirmed_cooldown_observation', skill_id=sid))
            traces[index] = dict(recast=True, cast_occurrence=occurrence, rule=rule, evidence=event['evidence'],
                                 nominal_reduction=amount, conditional_damage_bonus_permille=bonus)
            recast_seen = True
            continue
        if kind == 'confirmed_skill_spend':
            sid, occurrence = event.get('skill_id'), event.get('occurrence')
            if set(event) != {'event','skill_id','occurrence','spent_points'} or type(occurrence) is not int or not last < occurrence <= 1000000:
                raise ValueError('스킬 소비 확인 이벤트 번호 또는 형식 오류')
            term = resolve_doll_skill_term(revision=revision, doll_id=doll_id, rank=rank, skill_id=sid, spent_points=event['spent_points'])
            if term['term']['mode'] != 'spend_all':
                raise ValueError('지수 전체 소비 스킬 필요')
            last = occurrence
            translated.append({'event':'confirmed_spend','points':event['spent_points']})
            traces[index] = dict(spend_term=term, occurrence=occurrence)
            continue
        if event.get('event')!='confirmed_skill_gain':
            translated.append(event)
            continue
        sid=event.get('skill_id')
        occurrence=event.get('occurrence')
        if type(sid) is not int or sid not in allowed or sid not in module.SKILL_GAINS:
            raise ValueError('현재 돌파의 지수 획득 스킬 미확인')
        if latest_cast is not None and latest_cast[0] == sid:
            if linked_gain_seen:
                raise ValueError('시전 연결 획득과 독립 획득 중복 금지')
            legacy_gain_seen = True
        mode, points, name=module.SKILL_GAINS[sid]
        fields={'event','skill_id','occurrence'}
        if mode!='fixed':
            fields.add('recipient_count')
        if set(event)!=fields or type(occurrence) is not int or not last<occurrence<=1000000:
            raise ValueError('스킬 획득 확인 이벤트 번호 또는 형식 오류')
        last=occurrence
        count=1 if mode=='fixed' else event['recipient_count']
        if type(count) is not int or not 1<=count<=64:
            raise ValueError('확인된 수신/명중 대상 수 1~64 필요')
        translated.append({'event':'confirmed_external_gain','points':points*count})
        traces[index]=dict(skill_id=sid,occurrence=occurrence,mode=mode,points_per_receipt=points,recipient_count=count,name=name)
    result=replay_key_timeline(revision=revision,key_ids=key_ids,initial_points=initial_points,point_cap=point_cap,
                               initial_cooldowns=initial_cooldowns,events=translated)
    for index,trace in traces.items():
        if trace.get('cast'):
            result['events'][index].update(event='confirmed_skill_cast', skill_receipt=trace)
        elif trace.get('outcome'):
            result['events'][index].update(event='confirmed_skill_outcome', skill_receipt=trace)
        elif trace.get('linked_gain'):
            result['events'][index].update(event='confirmed_variant_skill_cast_gain' if 'variant_gain_reference' in trace else 'confirmed_skill_cast_gain', skill_receipt=trace)
        elif trace.get('recast'):
            result['events'][index].update(event='confirmed_skill_reduction', skill_receipt=trace)
        elif 'spend_term' in trace:
            if result['events'][index]['points_after'] != 0:
                raise ValueError('전체 소비 기록과 현재 지수 불일치')
            result['events'][index].update(event='confirmed_skill_spend', skill_receipt=trace)
        else:
            result['events'][index].update(event='confirmed_skill_gain',skill_receipt=trace)
    return dict(result,doll_id=doll_id,rank=rank,
                scope='rank-bound explicit receipts; reviewed cast checks, linked gains and outcomes only; no automatic targeting, final gauge, variant substitution or cooldown scheduling')
