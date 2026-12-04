"""Explicit state readings at observed callback/summon attacks.

Raw command operands establish source identity, not runtime gauge arithmetic.
No forecast can mutate the observed state ledger.
"""
from .receipts import _bool, _int, _shape

FIELD = 'observed_state_after'


def state_fields(event, *, summon=False):
    if FIELD not in event:
        return ()
    if event.get('event') == 'status_callback_if_available':
        raise ValueError('예측 공격의 실제 상태 변경 금지')
    state = event[FIELD]
    allowed = {'stability'} if summon else {'stability', 'potential'}
    if not isinstance(state, dict) or not state or set(state) - allowed:
        raise ValueError('후속 공격 상태 관측 항목 오류')
    if 'stability' in state:
        row = state['stability']
        _shape(row, ('command_index', 'current_before', 'broken_before', 'current_after', 'broken_after'))
        for key in ('command_index', 'current_before', 'current_after'):
            _int(row[key], 0, 1000000, key)
        _bool(row['broken_before'])
        _bool(row['broken_after'])
    if 'potential' in state:
        row = state['potential']
        _shape(row, ('command_index', 'points_before', 'points_after'))
        for key in row:
            _int(row[key], 0, 1000, key)
    return (FIELD,)


def raw_operand(attack, field, index):
    matches = [r['raw_value'] for r in attack.get(field, []) if r['command_index'] == index]
    if len(matches) != 1:
        raise ValueError('후속 공격의 검토된 원본 명령 번호 필요')
    return matches[0]


def apply_followup_state(event, attack, stability, resources, turn, *, summon=False):
    if not state_fields(event, summon=summon):
        return {}
    state = event[FIELD]
    result = dict(occurrence=event['occurrence'], unit_id=attack['unit_id'],
                  target_id=attack['target_id'], skill_id=attack['skill_id'],
                  source_kind='summon' if summon else 'callback',
                  provenance='declared_linked_observation', automatic_rule_confirmed=False)
    if 'stability' in state:
        row = state['stability']
        raw = raw_operand(attack, 'stability_arguments', row['command_index'])
        result['stability'] = stability.apply_followup(attack, row, raw)
    if 'potential' in state:
        row = state['potential']
        raw = raw_operand(attack, 'opcode7_operands', row['command_index'])
        if raw <= 0:
            raise ValueError('양수 원본 지수 인자 필요')
        result['potential'] = resources.apply_followup_gain(attack, row, raw, turn)
    return result
