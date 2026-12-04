"""Rank-bound skill links and confirmed shield/buff observations, never an execution graph."""
from decimal import Decimal, localcontext
from ..combat_formula_research import _number
from .receipts import _shape, _int
from .buff_reference_data import BUFF_SCALARS


def _root(module, allowed, sid):
    nodes = getattr(module, 'SKILL_REFERENCE_NODES', {})
    if type(sid) is not int or sid not in allowed or sid not in nodes:
        raise ValueError('현재 돌파의 스킬 참조 필요')
    f3, _, calls, _ = nodes[sid]
    linked = {x[2] for x in f3} | {x[1] for x in calls if x[2]}
    return {i: nodes[i] for i in sorted(linked | {sid})}


def _grant_record(row):
    j, selector, bid, amount, flags = row
    return dict(command_index=j, raw_selector=selector, buff_id=bid,
                literal_quantity=amount if type(amount) is int else None,
                quantity_formula_id=amount[1] if isinstance(amount, tuple) else None,
                raw_flags=list(flags), scalar_reference_count=len(BUFF_SCALARS.get(bid, ())))


def skill_links(module, allowed, state, rank):
    _shape(state, ('skill_id',))
    sid = state['skill_id']
    nodes = _root(module, allowed, sid)
    result = []
    for i, (f3, grants, calls, unresolved) in nodes.items():
        result.append(dict(skill_id=i, is_parent=i==sid,
                           field3_references=[dict(index=j, raw_tag=tag, skill_id=child) for j,tag,child in f3],
                           buff_commands=[_grant_record(row) for row in grants],
                           opcode13_references=[dict(index=j, raw_operand=v, exact_skill_id=v if exact else None, raw_flags=list(flags)) for j,v,exact,flags in calls],
                           unresolved_commands=[dict(field=f,index=j) for f,j in unresolved]))
    return dict(skill_id=sid, nodes=result,
                scope='parent and exact one-hop skill references only; raw selector/tag/flags are not target or timing rules; opcode13 non-ID operands are unresolved; no automatic execution')


def buff_receipts(module, allowed, state, rank):
    _shape(state, ('skill_id','receipts'))
    nodes = _root(module, allowed, state['skill_id'])
    receipts = state['receipts']
    if not isinstance(receipts,list) or not 1 <= len(receipts) <= 128:
        raise ValueError('확인된 버프 수신 1~128개 필요')
    seen = set()
    out = []
    for r in receipts:
        _shape(r, ('source_skill_id','command_index','recipient_id','observed_quantity'))
        source = _int(r['source_skill_id'],1,10**12,'스킬 ID')
        j = _int(r['command_index'],0,1024,'명령 번호')
        recipient = _int(r['recipient_id'],1,1000000,'수신 대상 ID')
        quantity = _int(r['observed_quantity'],1,1000000,'확인된 수신량')
        if source not in nodes:
            raise ValueError('현재 돌파의 직접 또는 1단계 후속 스킬만 허용')
        commands = {row[0]:row for row in nodes[source][1]}
        if j not in commands:
            raise ValueError('확인된 버프 명령 번호 필요')
        row = commands[j]
        bid = row[2]
        # Do not conflate repeated grant commands with a final active buff.
        # Same command/recipient observation can be submitted only once.
        key = (source,j,recipient)
        if key in seen:
            raise ValueError('동일 버프 명령 수신 중복')
        seen.add(key)
        out.append(dict(source_skill_id=source,recipient_id=recipient,observed_quantity=quantity,
                        **_grant_record(row),
                        scalar_operands=[dict(property_index=k,property_name=name,operand_slot=slot,raw_value=v) for k,name,slot,v in BUFF_SCALARS.get(bid,())]))
    return dict(skill_id=state['skill_id'],receipts=out,
                scope='confirmed receipt and literal scalar operands only; no multiplication by quantity, no stack/refresh/recipient selection, no units inferred from operand slot, no automatic panel or damage application')


def _nonnegative(value,label):
    number = _number(value,label)
    if not 0 <= number <= 10**9:
        raise ValueError(f'{label} 범위 오류')
    return number


def shield_receipts(module, allowed, state, rank):
    _shape(state, ('skill_id','source_id','source_basis_value','recipients','confirmed_other_allies'))
    sid = state['skill_id']
    rules = getattr(module,'SHIELD_RECEIPTS',{})
    if type(sid) is not int or sid not in allowed or sid not in rules:
        raise ValueError('현재 돌파의 검토된 보호막 스킬 필요')
    bid,basis,rate,cap,step,extra,target_mode = rules[sid]
    source_id = _int(state['source_id'],1,1000000,'보호막 제공자 ID')
    source = _nonnegative(state['source_basis_value'],'확인된 기준 능력치')
    count = _int(state['confirmed_other_allies'],0,64,'확인된 다른 아군 수')
    if not step and count:
        raise ValueError('아군 수 비례 효과가 없는 스킬')
    recipients = state['recipients']
    if not isinstance(recipients,list) or not 1 <= len(recipients) <= 64:
        raise ValueError('확인된 보호막 수신 대상 1~64개 필요')
    # Suomi single-target shield excludes caster. Peri is self-only.
    if target_mode in ('one_other','self') and len(recipients)!=1:
        raise ValueError('단일 보호막 대상 필요')
    seen=set()
    rows=[]
    with localcontext() as ctx:
        ctx.prec=256
        nominal=source*Decimal(rate)/1000
        for r in recipients:
            _shape(r, ('target_id','target_max_hp'))
            target=_int(r['target_id'],1,1000000,'보호막 수신 대상 ID')
            if target in seen or (target_mode=='one_other' and target==source_id) or (target_mode=='self' and target!=source_id):
                raise ValueError('중복 또는 보호막 대상 조건 불일치')
            seen.add(target)
            hp=_nonnegative(r['target_max_hp'],'대상 최대 체력')
            if hp<=0:
                raise ValueError('대상 최대 체력은 양수 필요')
            if basis=='effective_max_hp' and hp!=source:
                raise ValueError('자신의 최대 체력과 보호막 기준값 불일치')
            ceiling=hp*Decimal(cap)/1000 if cap is not None else None
            rows.append(dict(target_id=target,nominal_base=nominal,raw_cap=ceiling,
                             base_capped_without_other_modifiers=min(nominal,ceiling) if ceiling is not None else nominal))
    return dict(skill_id=sid,buff_id=bid,basis=basis,base_multiplier=Decimal(rate)/1000,
                cap_multiplier=Decimal(cap)/1000 if cap is not None else None,
                displayed_grant_bonus_percent=Decimal(step*count+extra)/10,targets=rows,
                scope='base shield and displayed cap only; separate displayed grant bonus, no assumed cap order, stacking, rounding, existing shield replacement, absorption or game proof')


def buff_quantity_formula(module, allowed, state, rank):
    _shape(state, ('skill_id','source_skill_id','command_index','confirmed_arguments'))
    nodes = _root(module, allowed, state['skill_id'])
    source = _int(state['source_skill_id'],1,10**12,'스킬 ID')
    j = _int(state['command_index'],0,1024,'명령 번호')
    if source not in nodes:
        raise ValueError('현재 돌파의 직접 또는 1단계 후속 스킬만 허용')
    command = next((r for r in nodes[source][1] if r[0]==j),None)
    if command is None or not isinstance(command[3],tuple):
        raise ValueError('계산식 참조 버프 명령 필요')
    formula = command[3][1]
    rule = getattr(module,'BUFF_QUANTITY_FORMULAS',{}).get(formula)
    if rule is None:
        raise ValueError('검토된 버프 수량 계산식 없음')
    base, coefficients, refs = rule
    args = state['confirmed_arguments']
    if not isinstance(args,list) or len(args)!=len(coefficients):
        raise ValueError('확인된 원본 인자 수 불일치')
    values = [_int(v,0,1000000,'확인된 원본 인자') for v in args]
    result = base + sum(c*v for c,v in zip(coefficients,values,strict=True))
    return dict(skill_id=state['skill_id'],source_skill_id=source,command_index=j,buff_id=command[2],
                formula_id=formula,source_references=list(refs),confirmed_arguments=values,raw_quantity=result,
                scope='literal integer formula arithmetic only; caller confirms actual source arguments, no automatic stack cap, source evaluation timing or grant')
