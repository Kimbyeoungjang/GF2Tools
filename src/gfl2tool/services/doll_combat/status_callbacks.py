"""Reviewed status-linked support attack subset, not an automatic status engine.

Pinned source: BattleBuffData field26 and BattleSkillData literal pow;
Sharkry's fixed key is verified against TalentKeyData via KEY_CATALOG.
Base caps are restricted to explicitly confirmed unmodified scenarios.
"""
from decimal import Decimal, localcontext

from ..combat_formula_research import _number
from ..combat_key_catalog import KEY_CATALOG
from .profile import _identity

STATUS_EVENT = 'status_callback_observed'
STATUS_FORECAST_EVENT = 'status_callback_if_available'
STATUS_FORECAST_FIELDS = ('unit_id', 'target_id', 'status', 'status_applied', 'in_range',
                          'confirmed_base_limit', 'confirmed_other_conditions', 'effective_attack')
STATUS_FIELDS = ('status', 'status_applied', 'in_range', 'activation_observed', 'confirmed_base_limit')


def status_callback_reference(*, revision, doll_id, rank):
    module = _identity(revision, doll_id, rank)
    rules = getattr(module, 'STATUS_CALLBACKS', ())
    if not rules:
        return None
    introduced, status, buff, skill, raw, cap, key, excluded = next(row for row in reversed(rules) if row[0] <= rank)
    if key is not None and KEY_CATALOG[key][1] != skill:
        raise ValueError('고정키 스킬 참조 불일치')
    stability, potential = module.STATUS_CALLBACK_STATE_OPERANDS[skill]
    return dict(doll_id=doll_id, rank=rank, introduced_rank=introduced, status=status,
                stability_arguments=[dict(command_index=i, raw_value=v) for i,v in stability],
                opcode7_operands=[dict(command_index=i, raw_value=v) for i,v in potential],
                buff_id=buff, skill_id=skill, raw_pow=raw, base_turn_cap=cap,
                required_key=key, excluded_expansion_key=excluded,
                runtime_activation_confirmed=False,
                scope='Pinned typed source and reviewed base support description; only explicit observed application, range and activation, unmodified cap.')


def status_callback_component(*, revision, doll_id, rank, event, key_ids, used, predicted=False):
    ref = status_callback_reference(revision=revision, doll_id=doll_id, rank=rank)
    if (ref is None or type(event['buff_id']) is not int or type(event['skill_id']) is not int
            or (event['status'], event['buff_id'], event['skill_id']) != (ref['status'], ref['buff_id'], ref['skill_id'])):
        raise ValueError('현재 돌파 상태 지원 공격 참조 필요')
    if (any(event[k] is not True for k in ('status_applied', 'in_range', 'confirmed_base_limit'))
            or event['activation_observed'] is not (not predicted)):
        raise ValueError('상태 부여·사거리·발동·기본 횟수 확인 필요')
    if key_ids is None or (ref['required_key'] is not None and ref['required_key'] not in key_ids) or ref['excluded_expansion_key'] in key_ids:
        raise ValueError('확인된 기본 장착 키 조건 필요')
    if used >= ref['base_turn_cap']:
        raise ValueError('확인된 기본 턴당 지원 공격 횟수 초과')
    attack = _number(event['effective_attack'], '관측 유효 공격력')
    if attack < 0:
        raise ValueError('유효 공격력 범위 오류')
    with localcontext() as ctx:
        ctx.prec = 256
        nominal = attack * Decimal(ref['raw_pow']) / 1000
    return dict(ref, effective_attack=attack, nominal_attack_component=nominal,
                activation_observed=not predicted, status_applied=True, in_range=True,
                used_this_turn=used+1)
