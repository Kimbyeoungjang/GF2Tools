"""Reviewed rank-specific callbacks with unresolved trigger semantics.

Different condition opcodes do not establish a common support trigger. These
components are available for an explicitly observed attack, outside team ranking.
"""
from decimal import Decimal, localcontext

from ..combat_formula_research import _number
from .observed_attack_damage import observed_attack_damage
from .profile import _identity
from .skill_graph import inspect_doll_skill_graph


def typed_callback_reference(*, revision, doll_id, rank):
    module = _identity(revision, doll_id, rank)
    transitions = getattr(module, 'OBSERVED_TYPED_CALLBACKS', ())
    if not transitions:
        return None
    introduced, source_type, root, buff, skill, raw, conditions = next(row for row in reversed(transitions) if row[0] <= rank)
    if source_type not in ('rank_upgrade', 'rank_auxiliary'):
        raise ValueError('검토된 유형 콜백 원본 종류 필요')
    root_type = 'rank_upgrade_history' if source_type == 'rank_upgrade' and introduced < rank else source_type
    graph = inspect_doll_skill_graph(revision=revision, doll_id=doll_id, rank=rank,
        root_type=root_type, root_id=root)
    nodes = {(n['record_type'], n['reference_id']): n for n in graph['nodes']}
    origin, attack = nodes.get(('buff', buff)), nodes.get(('skill', skill))
    if origin is None or attack is None or not any(e['field'] == 26 and e['target_type'] == 'skill'
            and e['target_id'] == skill and e['traversable'] for e in origin['edges']):
        raise ValueError('검토된 유형 콜백 참조 불일치')
    literal = attack['literal_pow_arguments']
    if (attack['command_opcodes'].count(1) != 1 or len(literal) != 1 or literal[0]['raw_value'] != raw
            or tuple(origin['condition_opcodes']) != conditions):
        raise ValueError('검토된 유형 콜백 원본 계수 또는 조건 불일치')
    return dict(doll_id=doll_id, rank=rank, introduced_rank=introduced, grade_reference_id=root, root_type=root_type,
        buff_id=buff, skill_id=skill, raw_pow=raw, condition_opcodes=list(conditions),
        attack_command_index=literal[0]['command_index'], stability_arguments=attack['opcode2_operands'],
        opcode7_operands=attack['opcode7_operands'], runtime_activation_confirmed=False,
        ranking_included=False, scope='Explicit observation only; condition opcodes do not imply a support/counter/kill trigger, cap or automatic execution.')


def observed_typed_callback_component(*, revision, doll_id, rank, buff_id, skill_id,
                                      effective_attack, activation_observed, damage_context=None):
    ref = typed_callback_reference(revision=revision, doll_id=doll_id, rank=rank)
    if (ref is None or type(buff_id) is not int or type(skill_id) is not int
            or (buff_id, skill_id) != (ref['buff_id'], ref['skill_id'])):
        raise ValueError('현재 돌파의 검토된 유형 콜백 참조 필요')
    if activation_observed is not True:
        raise ValueError('실제 콜백 발동 명시 관측 필요')
    attack = _number(effective_attack, '관측 유효 공격력')
    if attack < 0:
        raise ValueError('유효 공격력 범위 오류')
    with localcontext() as ctx:
        ctx.prec = 256
        nominal = attack * Decimal(ref['raw_pow']) / 1000
    result = dict(ref, activation_observed=True, effective_attack=attack, nominal_attack_component=nominal)
    if damage_context is not None:
        result['modeled_damage'] = observed_attack_damage(ref, attack, damage_context)
    return result
