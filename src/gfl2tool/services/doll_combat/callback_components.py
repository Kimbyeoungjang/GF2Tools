"""Rank-bound observed callback components for reviewed dolls.

Only an explicitly observed single damage component is modeled. The current
rank root and the typed buff field26 -> skill edge are rechecked. A static
edge does not establish activation, cap, targeting, or runtime effects.
"""
from decimal import Decimal, localcontext

from .profile import _identity
from .skill_graph import inspect_doll_skill_graph
from .observed_attack_damage import observed_attack_damage
from ..combat_formula_research import _number


def reviewed_single_callback_reference(*, revision, doll_id, rank):
    module = _identity(revision, doll_id, rank)
    transitions = getattr(module, 'OBSERVED_SINGLE_CALLBACKS', ())
    if not transitions:
        return None
    introduced, root_type, root, buff, skill, raw = next(row for row in reversed(transitions) if row[0] <= rank)
    if root_type == 'rank_upgrade' and introduced < rank:
        root_type = 'rank_upgrade_history'
    graph = inspect_doll_skill_graph(revision=revision, doll_id=doll_id, rank=rank,
                                     root_type=root_type, root_id=root)
    nodes = {(n['record_type'], n['reference_id']): n for n in graph['nodes']}
    origin, attack = nodes.get(('buff', buff)), nodes.get(('skill', skill))
    if origin is None or attack is None or not any(
            e['field'] == 26 and e['target_type'] == 'skill' and e['target_id'] == skill and e['traversable']
            for e in origin['edges']):
        raise ValueError('검토된 버프 field26 공격 연결 불일치')
    literal = attack['literal_pow_arguments']
    if attack['command_opcodes'].count(1) != 1 or len(literal) != 1 or literal[0]['raw_value'] != raw:
        raise ValueError('검토된 단일 공격 계수 불일치')
    return dict(doll_id=doll_id, rank=rank, root_type=root_type, grade_reference_id=root,
                introduced_rank=introduced, buff_id=buff, skill_id=skill, raw_pow=raw,
                attack_command_index=literal[0]['command_index'],
                stability_arguments=attack['opcode2_operands'], opcode7_operands=attack['opcode7_operands'],
                buff_condition_opcodes=origin['condition_opcodes'], runtime_activation_confirmed=False,
                scope='Rank-bound static callback reference only; no runtime activation, range, cap, resource or buff semantics inferred.')


def observed_single_callback_component(*, revision, doll_id, rank, buff_id, skill_id, effective_attack,
                                       activation_observed, damage_context=None):
    reference = reviewed_single_callback_reference(revision=revision, doll_id=doll_id, rank=rank)
    if (reference is None or type(buff_id) is not int or type(skill_id) is not int
            or (buff_id, skill_id) != (reference['buff_id'], reference['skill_id'])):
        raise ValueError('현재 돌파의 검토된 단일 콜백 참조 필요')
    if activation_observed is not True:
        raise ValueError('실제 후속 공격 발동 명시 관측 필요')
    attack = _number(effective_attack, '관측 유효 공격력')
    if attack < 0:
        raise ValueError('유효 공격력 범위 오류')
    with localcontext() as ctx:
        ctx.prec = 256
        nominal = attack * Decimal(reference['raw_pow']) / 1000
    result = dict(reference, effective_attack=attack, nominal_attack_component=nominal,
                  activation_observed=True)
    if damage_context is not None:
        result['modeled_damage'] = observed_attack_damage(reference, attack, damage_context)
    return result
