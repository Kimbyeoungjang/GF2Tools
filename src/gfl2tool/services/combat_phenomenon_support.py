"""Reviewed remaining phenomenon magnitudes and explicit receipt/event research.

No automatic aura targeting, panel rebasing, healing, summon or battle execution.
The receipt list describes confirmed propagation, not inferred from membership.
"""
from collections import Counter
from decimal import Decimal, localcontext

from .combat_effect_rules import REVISION
from .combat_formula_research import _number
from .combat_phenomenon_effects import known_phenomenon_skills, supported_phenomenon_hit_rules

# signed tenths of one percent; separate own, receipt, and event scopes.
_OWN = {
    40000090: ('heal_bonus_percent', 120, None, None),
    40000100: ('shield_bonus_percent', 120, None, None),
    40000120: ('received_damage_bonus_percent', -50, 'cover_protected', False),
    40000130: ('max_hp_bonus_percent', 120, 'self_stability_positive', True),
    40010010: ('own_summon_damage_bonus_percent', 80, None, None),
    40010270: ('received_damage_bonus_percent', -50, 'attacker_electric_debuff', True),
    40010280: ('received_damage_bonus_percent', -50, 'attacker_water_debuff', True),
    40020010: ('attack_bonus_percent', 80, None, None),
    40020020: ('max_hp_bonus_percent', 80, None, None),
    40020030: ('attack_and_max_hp_bonus_percent', 40, None, None),
    40020040: ('received_element_damage_bonus_percent', -50, None, None),
    40020110: ('defense_bonus_percent', 80, None, None),
}
# Per-recipient confirmed receipt only. Separate channels where skill scope differs.
_RECEIPT = {
    40000080: ('damage_bonus_percent', 40, 'diminishing', None, None),
    40000110: ('attack_bonus_percent', 30, 'nonstacking', None, None),
    40000140: ('received_damage_bonus_percent', -20, 'three', None, None),
    40000170: ('defense_bonus_percent', 30, 'nonstacking', None, None),
    40010140: ('received_heal_bonus_percent', 80, 'nonstacking', 'hp_at_most_half', True),
    40010160: ('defense_bonus_percent', 50, 'nonstacking', 'frost_shield', True),
    40010170: ('ice_damage_bonus_percent', 10, 'selected_stacks', None, None),
    40010180: ('fire_damage_bonus_percent', 10, 'selected_stacks', None, None),
    40010190: ('acid_damage_bonus_percent', 10, 'selected_stacks', None, None),
    40010200: ('electric_damage_bonus_percent', 10, 'selected_stacks', None, None),
    40010210: ('water_damage_bonus_percent', 10, 'selected_stacks', None, None),
    40010220: ('defense_ignore_percent', 50, 'nonstacking', 'physical_unit', True),
    40010230: ('defense_bonus_percent', 50, 'nonstacking', 'cover_buff', True),
    40010320: ('allied_summon_damage_bonus_percent', 40, 'single_source', None, None),
    40010330: ('defense_bonus_percent', 50, 'nonstacking', None, None),
    40010380: ('damage_bonus_percent', 50, 'nonstacking', 'ballistic_physical_hit', True),
}
_EVENT = {40000070: ('critical_stability', 3, 2), 40000160: ('critical_stability', 6, 1),
          40010150: ('lethal_heal', 80, 1)}


def phenomenon_support_rules():
    """Return a fresh catalog, with distinct magnitude/receipt/event scope."""
    return {
        **{i: dict(scope='own', channel=c, units_tenth_percent=v, field=f, expected=e)
           for i, (c, v, f, e) in _OWN.items()},
        **{i: dict(scope='receipt', channel=c, units_tenth_percent=v, stacking=s, field=f, expected=e)
           for i, (c, v, s, f, e) in _RECEIPT.items()},
        **{i: dict(scope='event', event=k, amount=v, per_turn_limit=n)
           for i, (k, v, n) in _EVENT.items()},
    }


def _validate_members(members):
    known = known_phenomenon_skills()
    if not isinstance(members, dict) or not 1 <= len(members) <= 12:
        raise ValueError('제대원 1~12명 필요')
    for name, ids in members.items():
        if (not isinstance(name, str) or not name or len(name) > 64 or not isinstance(ids, list)
                or len(ids) > 6 or any(type(i) is not int or i not in known for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('제대원별 확인된 현상 스킬 0~6개, 중복 불가')
    return members


def _bool_state(state, fields):
    if not isinstance(state, dict) or set(state) != fields or any(type(v) is not bool for v in state.values()):
        raise ValueError('필요한 현상 조건의 명시적 참/거짓 입력 필요')


def _row(sid, channel, units, active=True, **extra):
    return dict(skill_id=sid, channel=channel, percent=Decimal(units)/10, active=active, **extra)


def resolve_phenomenon_support(*, revision, members, own_states, receipts):
    """Review explicit per-member state and confirmed aura receipts.

    Missing receipts are NOT evidence of absent effects: all potential aura
    providers are returned. Nonstacking providers must be explicitly selected.
    No totals across different channels, or automatic stat application.
    """
    if revision != REVISION:
        raise ValueError('현상 참조 리비전 오류')
    _validate_members(members)
    if not isinstance(own_states, dict) or set(own_states) != set(members):
        raise ValueError('전체 제대원 상태 필요')
    result = {}
    for name, ids in members.items():
        fields = {_OWN[i][2] for i in ids if i in _OWN and _OWN[i][2] is not None}
        _bool_state(own_states[name], fields)
        own = []
        for sid in ids:
            if sid in _OWN:
                c, v, f, e = _OWN[sid]
                own.append(_row(sid, c, v, f is None or own_states[name][f] == e))
        result[name] = {'own': own, 'received': [], 'own_hit_skill_ids': [i for i in ids if i in supported_phenomenon_hit_rules()],
                        'event_skill_ids': [i for i in ids if i in _EVENT]}
    potential = {sid: [name for name, ids in members.items() if sid in ids] for sid in _RECEIPT}
    potential = {sid: names for sid, names in potential.items() if names}
    if not isinstance(receipts, list) or len(receipts) > 192:
        raise ValueError('확인된 수신 기록 최대 192개')
    seen, top_counts = set(), Counter()
    for receipt in receipts:
        if not isinstance(receipt, dict) or set(receipt) != {'recipient','skill_id','providers','state','stacks'}:
            raise ValueError('수신 기록 입력 오류')
        target, sid, providers, state, stacks = (receipt[k] for k in ('recipient','skill_id','providers','state','stacks'))
        if not isinstance(target,str) or target not in members or type(sid) is not int or sid not in potential:
            raise ValueError('수신 대상/현상 제공자 미확인')
        if (not isinstance(providers,list) or not providers or any(not isinstance(p,str) or p not in potential[sid] for p in providers)
                or len(set(providers))!=len(providers) or (target,sid) in seen):
            raise ValueError('제공자 또는 수신 중복 오류')
        seen.add((target,sid))
        c,v,mode,f,e = _RECEIPT[sid]
        fields = {f} if f else set()
        if sid in (40000140,40010330):
            fields.add('provider_condition_confirmed')
        _bool_state(state,fields)
        if sid in (40000140,40010330) and not state['provider_condition_confirmed']:
            raise ValueError('제공자 조건 충족 확인 필요')
        if sid == 40000140 and target in providers:
            raise ValueError('자기 자신에게 안정 지수 오라 적용 불가')
        if type(stacks) is not int or not 1 <= stacks <= 3:
            raise ValueError('수신 스택은 1~3 정수 필요')
        if mode in ('nonstacking','single_source','selected_stacks') and len(providers)!=1:
            raise ValueError('단일 제공자를 명시적으로 선택해야 합니다.')
        if mode in ('nonstacking','single_source') and stacks!=1:
            raise ValueError('중첩 불가 또는 단일 확인 효과')
        if mode in ('diminishing','three') and stacks!=len(providers):
            raise ValueError('확인된 스택과 제공자 수 불일치')
        if sid in (40000110,40000170):
            key=(providers[0],sid)
            top_counts[key]+=1
            if top_counts[key]>2:
                raise ValueError('상위 2기 효과 수신 한도 초과')
        amount = (0,40,70,90)[stacks] if mode=='diminishing' else v*stacks
        result[target]['received'].append(_row(sid,c,amount,f is None or state[f]==e,providers=list(providers),stacks=stacks))
    return {'revision':revision,'members':result,'potential_providers':potential,
            'scope':'explicit confirmed receipts only; missing receipts are not proof of no effect; no automatic targeting, stat rebasing, stack priority or damage aggregation'}


def replay_phenomenon_events(*, revision, members, events):
    """Replay confirmed critical and lethal-prevention events, per full turn.

    Shared critical buff roots block ambiguous dual variants on one member.
    Nominal recovery only; no survival inference or HP/stability mutation.
    """
    if revision != REVISION:
        raise ValueError('현상 참조 리비전 오류')
    _validate_members(members)
    if not isinstance(events,list) or len(events)>256:
        raise ValueError('최대 256개 이벤트')
    used=Counter()
    healed=set()
    last=-1
    trace=[]
    for event in events:
        if not isinstance(event,dict) or not {'event','turn','actor','skill_id','target'} <= set(event):
            raise ValueError('현상 이벤트 입력 오류')
        kind,turn,actor,sid,target=(event[k] for k in ('event','turn','actor','skill_id','target'))
        if (not isinstance(kind,str) or kind not in ('critical_stability','lethal_heal') or type(turn) is not int
                or not 0<=turn<=99999 or turn<last or not isinstance(actor,str) or actor not in members
                or type(sid) is not int or sid not in members[actor] or sid not in _EVENT or _EVENT[sid][0]!=kind
                or not isinstance(target,str) or not target or len(target)>64):
            raise ValueError('현상 이벤트 참조 또는 턴 오류')
        if set(event)!={'event','turn','actor','skill_id','target'} | ({'target_max_hp'} if kind=='lethal_heal' else set()):
            raise ValueError('현상 이벤트 항목 오류')
        if kind=='critical_stability' and {40000070,40000160} <= set(members[actor]):
            raise ValueError('공유 버프의 두 치명 안정 피해 변형 동시 처리 미확정')
        if kind=='lethal_heal' and target not in members:
            raise ValueError('회복 대상 아군 미확인')
        _,value,limit=_EVENT[sid]
        with localcontext() as ctx:
            ctx.prec=256
            nominal=Decimal(value)
            if kind=='lethal_heal':
                hp=_number(event['target_max_hp'],'target_max_hp')
                if hp<=0:
                    raise ValueError('최대 체력은 양수 필요')
                nominal=hp*value/1000
        if turn!=last:
            used.clear()
            healed.clear()
            last=turn
        key=(actor,sid)
        # The shared recipient lock is verified by the description. A provider
        # limit is deliberately conservative pending multi-recipient execution.
        allowed=used[key]<limit and (kind!='lethal_heal' or target not in healed)
        if allowed:
            used[key]+=1
            if kind=='lethal_heal':
                healed.add(target)
        trace.append(dict(event=kind,turn=turn,actor=actor,target=target,skill_id=sid,
                          applied=allowed,nominal_amount=nominal if allowed else Decimal(0)))
    return {'revision':revision,'events':trace,'scope':'confirmed eligible events only; conservative provider and recipient limits, no automatic critical/near-death trigger or rounding'}
