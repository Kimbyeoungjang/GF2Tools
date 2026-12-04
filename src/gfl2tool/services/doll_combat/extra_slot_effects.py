"""Rank-bound extra-slot nonattack observations, never inferred activations."""
from decimal import Decimal, localcontext
from .receipts import _int, _shape
from .buff_receipts import _nonnegative
from .skill_graph_catalog import GRAPH_NODES
from .summon_source_catalog import DISPATCH_OPERANDS

EXTRA_EFFECT_EVENT = 'extra_slot_effect_observed'


def extra_effect_reference(doll_id, rank, position, skill_id):
    from .profile import _rank_catalog
    from .registry import BY_DOLL
    _int(doll_id,1,1000000,'인형 ID')
    _int(rank,0,6,'돌파')
    _int(position,5,7,'추가 스킬 위치')
    _int(skill_id,1,10**12,'추가 스킬 ID')
    if not any(r['position']==position and r['skill_id']==skill_id for r in _rank_catalog()[0].get((doll_id,rank),())):
        raise ValueError('현재 돌파의 정확한 추가 스킬 위치 필요')
    rules=getattr(BY_DOLL[doll_id],'EXTRA_SLOT_EFFECTS',{}).get(skill_id,())
    if not rules:
        return None
    edges,_,ops,*_=GRAPH_NODES['skill',skill_id]
    for j,op,value in rules:
        if ops[j]!=op or (op in (5,6) and (17,j,'buff',value,op) not in edges) or (op==13 and (17,j,'skill',value,13) not in edges) or (op==24 and DISPATCH_OPERANDS.get(('skill',skill_id,j))!=value):
            raise ValueError('추가 슬롯 원본 명령 불일치')
    return dict(position=position,skill_id=skill_id,commands=[dict(command_index=j,opcode=op,raw_operand=v) for j,op,v in rules],automatic_activation_confirmed=False)


def validate_extra_effect(event, *, sequence=False):
    common=('event','unit_id','position','skill_id','command_index','opcode','activation_observed')
    op=_int(event.get('opcode'),3,24,'명령 opcode')
    fields={3:('recipient_id','basis_value','hp_recovered'),5:('recipient_id','observed_stacks','remaining_confirmed_ticks'),6:('recipient_id',),13:('raw_operand',),24:('raw_operand',)}
    if op not in fields or event.get('activation_observed') is not True:
        raise ValueError('검토된 명령의 명시 발동 관측 필요')
    _shape(event,common+fields[op]+(('occurrence',) if sequence else ()))
    _int(event['unit_id'],1,1000000,'인형')
    _int(event['position'],5,7,'추가 위치')
    _int(event['skill_id'],1,10**12,'스킬')
    _int(event['command_index'],0,1024,'명령 번호')
    if 'recipient_id' in event:
        _int(event['recipient_id'],1,1000000,'수신 대상')
    if op==5:
        _int(event['observed_stacks'],1,1000000,'확인 스택')
        if event['remaining_confirmed_ticks'] is not None:
            _int(event['remaining_confirmed_ticks'],1,1000000,'남은 지속 단위')
    if op==3:
        _nonnegative(event['basis_value'],'확인 최대 체력 기준값')
        _nonnegative(event['hp_recovered'],'관측 회복량')
    if op in (13,24):
        _int(event['raw_operand'],1,10**12,'원시 인자')


class ExtraSlotEffects:
    def __init__(self,roster):
        self.roster=roster
        self.seen=set()
        self.manual=set()
        self.receipts=[]

    def record_manual(self,event,turn):
        from .active_buffs import SKILL_BUFF_EVENTS
        if event['event'] not in SKILL_BUFF_EVENTS or 'replacement' in event:
            return
        unit=event.get('source_unit_id')
        member=self.roster.get(unit) if type(unit) is int else None
        if not member or event.get('source_skill_id')!=event.get('skill_id'):
            return
        from .profile import _rank_catalog
        sid=_int(event['skill_id'],1,10**12,'추가 스킬')
        if not any(r['position']>4 and r['skill_id']==sid for r in _rank_catalog()[0][member['doll_id'],member['rank']]):
            return
        key=(turn,unit,sid,_int(event.get('command_index'),0,1024,'명령 번호'),_int(event.get('recipient_id'),1,1000000,'수신 대상'))
        if key in self.seen:
            raise ValueError('추가 슬롯 버프 관측 중복')
        self.manual.add(key)

    def apply(self,event,turn,survival):
        validate_extra_effect(event,sequence=True)
        unit=event['unit_id']
        sid=event['skill_id']
        j=event['command_index']
        op=event['opcode']
        member=self.roster.get(unit)
        if not turn or not member or survival.allies.get(unit,{}).get('hp')==0:
            raise ValueError('턴 및 생존한 등록 인형 필요')
        ref=extra_effect_reference(member['doll_id'],member['rank'],event['position'],sid)
        rule=next((r for r in ref['commands'] if r['command_index']==j and r['opcode']==op),None) if ref else None
        if rule is None:
            raise ValueError('검토된 추가 슬롯 명령 필요')
        value=rule['raw_operand']
        recipient=event.get('recipient_id')
        key=(turn,unit,sid,j,recipient)
        if key in self.seen or key in self.manual:
            raise ValueError('동일 턴 추가 슬롯 명령 중복')
        result=dict(occurrence=event['occurrence'],turn=turn,unit_id=unit,position=event['position'],skill_id=sid,**rule,activation_observed=True,automatic_activation_confirmed=False,ranking_included=False)
        buff=None
        if op in (13,24):
            if event['raw_operand']!=value:
                raise ValueError('원시 호출 인자 불일치')
            result.update(operand_semantics_confirmed=False,summon_creation_confirmed=False,damage_confirmed=False)
        elif op in (5,6):
            buff=dict(event='observe_apply' if op==5 else 'observe_skill_remove',occurrence=event['occurrence'],source_unit_id=unit,skill_id=sid,source_skill_id=sid,command_index=j,buff_id=value,recipient_id=recipient)
            if op==5:
                buff.update(observed_stacks=event['observed_stacks'],remaining_confirmed_ticks=event['remaining_confirmed_ticks'])
            result.update(buff_id=value,recipient_id=recipient)
        else:
            basis=_nonnegative(event['basis_value'],'확인 최대 체력 기준값')
            with localcontext() as ctx:
                ctx.prec=256
                nominal=basis*Decimal(value)/1000
            result.update(basis='max_hp',basis_value=basis,nominal_heal=nominal,observed_change=survival.apply_extra_heal(recipient,event['hp_recovered']),basis_owner_confirmed=False)
        self.seen.add(key)
        self.receipts.append(result)
        return result,buff
