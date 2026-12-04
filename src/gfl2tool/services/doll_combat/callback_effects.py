"""Opt-in callback hit context on the same reviewed equipment and key rules.

Only explicit observations. This never inserts a callback into the direct
hit ledger, advances counters, derives a trigger or infers an equipped key.
"""
from decimal import Decimal, localcontext
from .receipts import _shape
from .team_action_effects import hit_observation_fields

FIELD = 'callback_effect_context'


def validate_callback_effect_context(event):
    context = event[FIELD]
    _shape(context, ('confirmed_no_overlap',) + tuple(k for k in ('equipment','keys') if isinstance(context,dict) and k in context))
    if context['confirmed_no_overlap'] is not True or len(context)<2 or 'active_buff_context' not in event:
        raise ValueError('후속 공격 장비/키와 버프 전 패널의 중복 없음 확인 필요')
    if event['event']=='status_callback_if_available':
        raise ValueError('조건부 예측의 장비/키 효과 관측 미지원')
    for field, kind in (('equipment','team_equipment_hit'),('keys','team_key_hit')):
        if field in context:
            row = context[field]
            if not isinstance(row,dict) or 'event' in row:
                raise ValueError('후속 공격의 효과 관측 형식 오류')
            wrapped = dict(event=kind, **row)
            _shape(wrapped, hit_observation_fields(wrapped))
    return context


def resolve_callback_effects(event, origin, equipment, keys):
    context = validate_callback_effect_context(event)
    unit, n = event['unit_id'], event['occurrence']
    # A supplied context covers both registered classes. A missing registration
    # remains outside this explicitly partial effect model, not a zero assertion.
    if (('equipment' in context)!=(unit in equipment.loadouts) or
            ('keys' in context)!=(unit in keys.loadouts)):
        raise ValueError('후속 공격에 등록한 장비와 키 관측 전체 필요')
    gear = equipment.resolve_hit(unit,n,origin,context['equipment']) if 'equipment' in context else None
    key = keys.resolve_hit(unit,n,origin,context['keys']) if 'keys' in context else None
    if gear is not None and key is not None and any(
            gear['state'][k]!=key['guard_state'][k] for k in gear['state'].keys() & key['guard_state'].keys()):
        raise ValueError('후속 공격 키와 장비 관측 불일치')
    effects = {}
    ignore = Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 256
        for row in (gear,key):
            if row is None:
                continue
            for channel, amount in row['applied_effects'].items():
                effects[channel] = effects.get(channel,Decimal(0))+amount
            ignore += row['defense_ignore_percent']
    if ignore>100:
        raise ValueError('후속 공격 방어 무시 합계 100% 초과')
    return dict(equipment_receipt=gear,key_receipt=key,applied_effects=effects,
                defense_ignore_percent=ignore,confirmed_no_overlap=True,
                full_effects_confirmed=False, ranking_included=False)
