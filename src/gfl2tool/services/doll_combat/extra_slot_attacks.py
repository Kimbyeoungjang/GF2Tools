"""Extra rank slots are not general casts or inferred passive triggers."""
from decimal import Decimal, localcontext
from ..combat_formula_research import _number
from .receipts import _int, _shape
from .followup_state import state_fields
from .skill_graph_catalog import GRAPH_NODES, SKILL_OPCODE2_OPERANDS

EXTRA_ATTACK_EVENT = 'extra_slot_attack_observed'
EXTRA_ATTACK_FIELDS = ('unit_id','target_id','position','skill_id','attack_command_index','effective_attack','activation_observed')


def extra_attack_fields(event):
    return EXTRA_ATTACK_FIELDS + (('formula_observation',) if 'formula_observation' in event else ()) + state_fields(event,summon=True)


def extra_attack_reference(doll_id, rank, position, skill_id):
    from .profile import _rank_catalog
    from .registry import BY_DOLL
    _int(doll_id,1,1000000,'인형 ID')
    _int(rank,0,6,'돌파')
    _int(position,5,7,'추가 스킬 위치')
    _int(skill_id,1,10**12,'추가 스킬 ID')
    if not any(r['position']==position and r['skill_id']==skill_id for r in _rank_catalog()[0].get((doll_id,rank),())):
        raise ValueError('현재 돌파의 정확한 추가 스킬 위치 필요')
    rule = getattr(BY_DOLL[doll_id],'EXTRA_SLOT_ATTACKS',{}).get(skill_id)
    if rule is None:
        return None
    command, raw, stab_index, stab = rule
    node = GRAPH_NODES['skill',skill_id]
    if (node[2].count(1)!=1 or node[2][command]!=1 or node[2][stab_index]!=2
            or node[3]!=(((command,raw),) if isinstance(raw,int) else ())
            or SKILL_OPCODE2_OPERANDS.get(skill_id,())!=(((stab_index,stab),) if isinstance(stab,int) else ())):
        raise ValueError('추가 스킬 원본 명령 참조 불일치')
    return dict(position=position,skill_id=skill_id,attack_command_index=command,raw_pow_rule=raw,
                stability_command_index=stab_index,raw_stability_rule=stab,
                runtime_activation_confirmed=False,automatic_input_inference=False,final_damage_supported=False)


def observed_extra_attack(doll_id,rank,event):
    ref=extra_attack_reference(doll_id,rank,event['position'],event['skill_id'])
    if ref is None or event['activation_observed'] is not True or _int(event['attack_command_index'],0,1024,'피해 명령')!=ref['attack_command_index']:
        raise ValueError('검토된 추가 공격의 실제 발동 관측 필요')
    raw,stab=ref['raw_pow_rule'],ref['raw_stability_rule']
    formulas={str(r[0]):r for r in (raw,stab) if isinstance(r,tuple)}
    values={}
    if formulas:
        obs=event.get('formula_observation')
        _shape(obs,('inputs','confirmed_inputs'))
        _shape(obs['inputs'],tuple(formulas))
        if obs['confirmed_inputs'] is not True:
            raise ValueError('원시 수식 입력 명시 확인 필요')
        for fid,(_,_,terms) in formulas.items():
            refs=tuple(dict.fromkeys(r for _,rs in terms for r in rs))
            inputs=obs['inputs'][fid]
            _shape(inputs,refs)
            values[fid]={r:_int(inputs[r],0,1000000,'원시 수식 입력') for r in refs}
    elif 'formula_observation' in event:
        raise ValueError('고정 추가 공격의 수식 입력 금지')
    def resolve(rule):
        if isinstance(rule,int):
            return rule
        fid,base,terms=rule
        result=base
        for weight,refs in terms:
            value=weight
            for r in refs:
                value*=values[str(fid)][r]
            result+=value
        return result
    attack=_number(event['effective_attack'],'관측 유효 공격력')
    if attack<0:
        raise ValueError('유효 공격력 범위 오류')
    power,stability=resolve(raw),resolve(stab)
    with localcontext() as ctx:
        ctx.prec=256
        nominal=attack*Decimal(power)/1000
    result=dict(extra_slot_reference=ref,skill_id=event['skill_id'],attack_command_index=ref['attack_command_index'],
                raw_pow=power,effective_attack=attack,nominal_attack_component=nominal,
                stability_arguments=[dict(command_index=ref['stability_command_index'],raw_value=stability)],
                opcode7_operands=[],activation_observed=True,runtime_activation_confirmed=False,
                ranking_included=False,scope='Explicit extra-slot attack nominal component; not a general cast, automatic trigger or final damage.')
    if formulas:
        result['formula_observation']=dict(inputs=values,raw_pow=power,raw_stability=stability,
                                          input_semantics_confirmed=False,automatic_input_inference=False)
    return result
