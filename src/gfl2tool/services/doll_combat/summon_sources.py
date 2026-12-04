"""Static summon links and explicitly observed nominal attack components."""
from decimal import Decimal, localcontext
from fractions import Fraction
from collections import defaultdict
from .summon_source_catalog import SUMMON_LINKS, SUMMON_RECORDS, DISPATCH_OPERANDS, SUMMON_PROPERTY_OPERANDS
from ..combat_formula_research import _number
from .receipts import _shape, _int

# Reviewed raw basis/affine operands, not inheritance or final damage.
# skill: command, property, formula_id, intercept, input reference/weight, stability command/value
BASIS_COMPONENTS = {
    1047090801: (0, "max_hp", 1047090801, 500, (("1:1:1047090843", 50),), (1, 2)),
    106410101: (1, "pow", 106410801, 800, (("2:1:106410810", 800),), (2, 4)),
    106410102: (1, "pow", 106410802, 800, (("2:1:106410840", 800),), (2, 4)),
    10721101: (0, "pow", 10721401, 1100, (("2:1:107208013", 50), ("2:1:10720501", 100), ("2:1:10720511", 100), ("2:1:10720502", 200), ("2:1:10720512", 200)), (1, 2)),
    106111101: (0, "shield_armor", None, 1000, (), (1, 3)),
    106112101: (0, "shield_armor", None, 1000, (), (1, 3)),
    106113101: (0, "shield_armor", None, 1000, (), (1, 3)),
}

def _basis_reference(skill):
    j, prop, formula, base, inputs, stability = BASIS_COMPONENTS[skill]
    return dict(skill_id=skill, command_index=j, basis_property=prop, formula_id=formula, intercept=base,
                input_references=[dict(reference=r, weight=w) for r,w in inputs],
                stability_arguments=[dict(command_index=stability[0], raw_value=stability[1])],
                inheritance_rule_confirmed=False, final_damage_confirmed=False)

def summon_attack_fields(event):
    """Require exactly one input path; keep raw-basis arithmetic out of damage model."""
    if "persona_observation" in event:
        if any(k in event for k in ("basis_observation", "summon_attack", "damage_context", "followup_state")):
            raise ValueError("페르소나 원시 수식 관측과 다른 공격 입력 혼용 금지")
        return ("persona_observation",)
    if "basis_observation" in event:
        if "summon_attack" in event or "damage_context" in event:
            raise ValueError("기준 능력치 관측과 기존 공격력/피해 모델의 혼용 금지")
        row=event["basis_observation"]
        _shape(row, ("property", "value", "formula_id", "inputs", "confirmed")
               + (("paired_stats",) if isinstance(row, dict) and "paired_stats" in row else ()))
        if row["confirmed"] is not True or not isinstance(row["inputs"], dict):
            raise ValueError("기준 능력치 및 수식 입력 명시 확인 필요")
        return ("basis_observation",)
    return ("summon_attack",) + (("damage_context",) if "damage_context" in event else ())

def observed_summon_basis_component(*, revision,doll_id,rank,root_type,root_id,source_type,source_id,
                                     summon_command_index,summon_model_id,skill_id,attack_command_index,basis_observation):
    record=resolve_summon_source(revision=revision,doll_id=doll_id,rank=rank,root_type=root_type,root_id=root_id,
                     source_type=source_type,source_id=source_id,summon_command_index=summon_command_index,summon_model_id=summon_model_id)
    summon_attack_fields(dict(basis_observation=basis_observation))
    if type(skill_id) is not int or skill_id not in record[0] or skill_id not in BASIS_COMPONENTS:
        raise ValueError("해당 소환물의 검토된 기준 능력치 공격 필요")
    j,prop,formula,base,inputs,stability=BASIS_COMPONENTS[skill_id]
    row=basis_observation
    if (type(attack_command_index) is not int or attack_command_index!=j or row["property"]!=prop
        or type(row["formula_id"]) is not type(formula) or row["formula_id"]!=formula
        or set(row["inputs"])!={r for r,_ in inputs}):
        raise ValueError("원본 기준 능력치/수식/입력 참조 불일치")
    basis=_number(row["value"], "관측 기준 능력치")
    if basis<0:
        raise ValueError("음수 기준 능력치 금지")
    values={r:_int(row["inputs"][r],0,1000000,"원본 수식 입력") for r,_ in inputs}
    coefficient=base+sum(w*values[r] for r,w in inputs)
    if skill_id == 10721101:
        # Reuse the reviewed raw formula's count bounds and exact arithmetic.
        from .raw_formula_operands import calculate_formula_operands
        coefficient=calculate_formula_operands(revision=revision,doll_id=doll_id,rank=rank,
                    formula_id=formula,operands=values,confirmed=True)['raw_result']
    pair = _paired_stats(row, basis, summon_model_id, prop) if 'paired_stats' in row else None
    with localcontext() as ctx:
        ctx.prec=256
        nominal=basis*Decimal(coefficient)/1000
    result = dict(doll_id=doll_id,rank=rank,source_id=source_id,summon_model_id=summon_model_id,skill_id=skill_id,
                basis_reference=_basis_reference(skill_id), observed_basis_value=basis, observed_formula_inputs=values,
                raw_basis_coefficient=coefficient, nominal_basis_component=nominal,
                stability_arguments=[dict(command_index=stability[0],raw_value=stability[1])],
                runtime_activation_confirmed=False, scope="Explicit raw operand arithmetic only; not final damage, inheritance, or automatic activation.")
    if pair is not None:
        result['paired_stat_comparison'] = pair
    return result


def _paired_stats(row, basis, model, prop):
    """Same attack checkpoint, explicitly observed pair; no inferred stat or inheritance."""
    pair = row['paired_stats']
    _shape(pair, ('owner_value','summon_value','basis_role'))
    role = pair['basis_role']
    if role not in ('owner','summon'):
        raise ValueError('기준 능력치 관측 주체 필요')
    owner = _number(pair['owner_value'], '동시점 소환자 능력치')
    summon = _number(pair['summon_value'], '동시점 소환물 능력치')
    if min(owner,summon) < 0 or basis != (owner if role == 'owner' else summon):
        raise ValueError('관측 능력치 음수 또는 지정 기준값 불일치')
    ratio = Fraction(summon)/Fraction(owner) if owner else None
    raw = dict(SUMMON_PROPERTY_OPERANDS[model][1] or ()).get(prop)
    return dict(property=prop,basis_role=role,owner_value=owner,summon_value=summon,
                observed_ratio=None if ratio is None else dict(numerator=ratio.numerator,denominator=ratio.denominator),
                raw_model_property_operand=raw,inheritance_rule_confirmed=False,
                scope='Paired observed values at this attack only; not an inferred inheritance ratio or source of future stats.')



def _index(rows):
    result=defaultdict(list)
    for (kind,sid,j),target in rows.items():
        result[kind,sid].append((j,target))
    return dict(result)

_SUMMON = _index(SUMMON_LINKS)
_DISPATCH = _index(DISPATCH_OPERANDS)


def node_summon_references(kind, sid):
    result=[]
    for j,model in _SUMMON.get((kind,sid),()):
        first,aux,literal=SUMMON_RECORDS[model]
        base, pairs = SUMMON_PROPERTY_OPERANDS[model]
        result.append(dict(command_index=j,summon_model_id=model,field2_skill_ids=list(first),
                           field5_raw_reference=base,
                           field19_20_property_operands=None if pairs is None else [dict(property=k,raw_value=v) for k,v in pairs],
                           inheritance_rule_confirmed=False,
                           basis_attack_references=[_basis_reference(i) for i in first if i in BASIS_COMPONENTS],
                           field3_references=[dict(reference_id=i,skill_record=s,buff_record=b) for i,s,b in aux],
                           literal_attack_components=[dict(skill_id=i,command_index=k,raw_pow=v,
                               stability_arguments=[dict(command_index=a,raw_value=b) for a,b in stability]) for i,k,v,stability in literal],
                           activation_confirmed=False))
    return result


def node_dispatch_references(kind,sid):
    return [dict(command_index=j,raw_actor_operand=target,activation_confirmed=False)
            for j,target in _DISPATCH.get((kind,sid),())]


def resolve_summon_source(*, revision,doll_id,rank,root_type,root_id,source_type,source_id,
                          summon_command_index,summon_model_id):
    """Validate static reachability only, not runtime activation."""
    from .skill_graph import inspect_doll_skill_graph
    if root_type == 'reviewed_passive_spawn':
        from .sentinel_liushih import PEGASUS_PASSIVE_SPAWN
        if type(doll_id) is not int or doll_id != 1072 or type(rank) is not int or rank not in PEGASUS_PASSIVE_SPAWN:
            raise ValueError('검토된 류시 패시브 소환만 지원')
        passive,_,callback,model = PEGASUS_PASSIVE_SPAWN[rank]
        if (type(root_id) is not int or root_id != passive or source_type != 'skill'
                or source_id != callback or summon_command_index != 0 or summon_model_id != model):
            raise ValueError('현재 돌파의 페가수스 패시브 소환 경로 불일치')
        # This is the only reviewed exception to the generic upgrade guard.
    elif root_type in ('rank_upgrade_history', 'rank_upgrade'):
        raise ValueError('돌파 변경 참조만으로 소환 모델 선택 미지원')
    graph=inspect_doll_skill_graph(revision=revision,doll_id=doll_id,rank=rank,root_type=root_type,root_id=root_id)
    if source_type not in ('skill','buff') or any(type(i) is not int or i<0 for i in (source_id,summon_command_index,summon_model_id)):
        raise ValueError('소환물 명령 참조 오류')
    if not any(n['record_type']==source_type and n['reference_id']==source_id for n in graph['nodes']):
        raise ValueError('현재 인형 돌파의 그래프 내 소환 명령 필요')
    if SUMMON_LINKS.get((source_type,source_id,summon_command_index))!=summon_model_id:
        raise ValueError('원본 소환 명령 및 모델 불일치')
    return SUMMON_RECORDS[summon_model_id]


def observed_summon_component(*, revision,doll_id,rank,root_type,root_id,source_type,source_id,
                              summon_command_index,summon_model_id,skill_id,attack_command_index,summon_attack):
    """Resolve one explicit observed summon-model attack; no inheritance or activation inferred."""
    record=resolve_summon_source(revision=revision,doll_id=doll_id,rank=rank,root_type=root_type,root_id=root_id,
                                 source_type=source_type,source_id=source_id,summon_command_index=summon_command_index,
                                 summon_model_id=summon_model_id)
    if any(type(i) is not int or i<0 for i in (skill_id,attack_command_index)):
        raise ValueError('소환물 공격 명령 참조 오류')
    match=[(v,st) for i,j,v,st in record[2] if (i,j)==(skill_id,attack_command_index)]
    if len(match)!=1:
        raise ValueError('검토된 단일 원본 공격 계수 필요')
    attack=_number(summon_attack,'관측한 소환물 공격력')
    if attack<0:
        raise ValueError('소환물 공격력 범위 오류')
    value,stability=match[0]
    with localcontext() as ctx:
        ctx.prec=256
        nominal=attack*Decimal(value)/1000
    return dict(doll_id=doll_id,rank=rank,source_id=source_id,summon_model_id=summon_model_id,skill_id=skill_id,
                raw_pow=value,nominal_attack_component=nominal,
                stability_arguments=[dict(command_index=j,raw_value=v) for j,v in stability],
                runtime_activation_confirmed=False,scope='One explicit observed summon attack component before defense, crit and other modifiers. No summon existence, owner stat inheritance, hit count, triggers or actual stability loss inferred.')


def resolve_formula_summon(*, revision,doll_id,rank,root_type,root_id,source_type,source_id,
                           summon_command_index,summon_model_id,model_formula_observation):
    """Review explicit raw formula inputs and an independently observed model, not a game selector."""
    from .profile import _identity
    from .skill_graph import inspect_doll_skill_graph
    module = _identity(revision,doll_id,rank)
    if (root_type!='rank_skill' or source_type!='skill' or type(source_id) is not int
            or source_id!=root_id or type(summon_command_index) is not int or type(summon_model_id) is not int):
        raise ValueError('현재 기본 시전의 수식형 소환 참조 필요')
    graph = inspect_doll_skill_graph(revision=revision,doll_id=doll_id,rank=rank,root_type=root_type,root_id=root_id)
    rule = getattr(module,'MODEL_FORMULA_CASTS',{}).get(root_id)
    row = model_formula_observation
    _shape(row, ('formula_id','inputs','confirmed_inputs'))
    if (rule is None or type(row['formula_id']) is not int or rule!=(summon_command_index,row['formula_id'])
            or row['confirmed_inputs'] is not True or not any(n['record_type']=='skill' and n['reference_id']==source_id
                and n['command_opcodes']==[10] for n in graph['nodes'])):
        raise ValueError('정확한 수식형 소환 명령과 입력 관측 필요')
    terms = module.MODEL_FORMULA_INPUTS
    _shape(row['inputs'],tuple(ref for ref,_ in terms))
    values = {ref:_int(row['inputs'][ref],0,1000000,'소환 모델 수식 입력') for ref,_ in terms}
    model = sum(values[ref]*weight for ref,weight in terms)
    if model!=summon_model_id or model not in module.MODEL_FORMULA_MODELS:
        raise ValueError('원시 수식 결과와 확인된 소환 모델 불일치')
    return dict(formula_id=row['formula_id'],inputs=values,input_weights=dict(terms),resolved_model_id=model,
                input_semantics_confirmed=False,automatic_input_inference=False,direct_attack_reference_confirmed=False)
