"""Bounded account editor receipt scopes, never inferred game counter ownership."""
from copy import deepcopy

from .acid_dummy_attribution import validate_filter
from .acid_schedule_nominal import AREA
from .acid_matrix_global_ultimate import GLOBAL_ULTS
from .peritya_support import nominal_support_skill
from .receipts import _bool


def scope_choices(rows, turns, effects=None):
    """Enumerate declared receipt keys, including *possible* enabled support casts."""
    keys = []
    for row, turn in zip(rows, turns):
        keys.append(dict(turn=turn, doll_id=row['doll_id'], skill_id=row['skill_id'], source='declared_cast'))
    support = effects.get('support') if effects is not None else None
    if support:
        for rule in support['rules']:
            if not rule['enabled']:
                continue
            index = rule['source_case_id'] - 1
            if rows[index]['skill_id'] not in AREA:
                raise ValueError('지원 출발 행동 불일치')
            for leap, used in ((False, 1), (True, 3)):
                if leap and not support['leap']:
                    continue
                keys.append(dict(turn=turns[index], doll_id=1021,
                                 skill_id=nominal_support_skill(support['rank'], leap, used),
                                 source='hypothetical_peritya_support'))
    for grant in ((effects or {}).get('extra_actions') or {}).get('grants', ()):
        turn = turns[grant['source_case_id']-1]
        keys.append(dict(turn=turn, doll_id=grant['recipient_doll_id'], skill_id=grant['skill_id'], source='hypothetical_extra_action'))
        if support and any((choice.get('support') or {}).get('enabled') for choice in [grant,*grant.get('fallback',())]):
            for leap, used in ((False, 1), (True, 3)):
                if not leap or support['leap']:
                    keys.append(dict(turn=turn, doll_id=1021, skill_id=nominal_support_skill(support['rank'], leap, used), source='hypothetical_peritya_support'))
    acid = (effects or {}).get('acid') or {}
    area = ((effects or {}).get('extra_actions') or {}).get('ultimate_area')
    if area:
        grants = (effects or {})['extra_actions']['grants']
        for cast in area['casts']:
            if not cast['secondary_targets']:
                continue
            cid = cast['case_id']
            if cid<=len(rows):
                turn, sid = turns[cid-1], rows[cid-1]['skill_id']
            else:
                grant = grants[cid-21]
                turn, sid = turns[grant['source_case_id']-1], grant['skill_id']
            keys.append(dict(turn=turn,doll_id=1052,skill_id=sid,source='ultimate_secondary'))
    if ((effects or {}).get('extra_actions') or {}).get('global_ultimate'):
        field_turns = {turn for row,turn in zip(rows,turns) if row['skill_id'] in GLOBAL_ULTS}
        field_turns.update(turns[g['source_case_id']-1] for g in (effects or {})['extra_actions']['grants'] if g['skill_id'] in GLOBAL_ULTS)
        for turn in sorted(field_turns):
            for source in ('global_ultimate_tick','toxic_forced_burst','toxic_death_burst'):
                keys.append(dict(turn=turn,doll_id=1052,source=source))
    if 'lifecycle' in acid:
        for boundary in acid['lifecycle']['boundaries']:
            keys.append(dict(turn=boundary['before_turn'], doll_id=1052, source='strong_acid_tick'))
    if 'multi_target' in acid:
        for choice in (acid['multi_target'].get('fallback') or {}).get('choices',()):
            index = choice['base_case_id']-1
            keys.append(dict(turn=turns[index],doll_id=rows[index]['doll_id'],skill_id=rows[index]['skill_id'],source='hypothetical_skill_choice'))
            if support and (choice.get('support') or {}).get('enabled'):
                for leap, used in ((False, 1), (True, 3)):
                    if not leap or support['leap']:
                        keys.append(dict(turn=turns[index],doll_id=1021,
                            skill_id=nominal_support_skill(support['rank'],leap,used),source='hypothetical_peritya_support'))
        for turn in sorted(set(turns)):
            keys.append(dict(turn=turn,doll_id=1052,source='toxic_death_burst'))
    return keys


def apply_scope(experiment, rows, turns, effects=None, *, damage_filter=None, assume_receipt_counter_matches=False):
    """Bind a nonempty conjunctive scope; no mutation and no silent confirmation."""
    confirmed = _bool(assume_receipt_counter_matches)
    if damage_filter is None:
        if confirmed:
            raise ValueError('분리 피해 범위 선택 필요')
        return experiment
    validate_filter(damage_filter, experiment['protocol']['turns'])
    if not damage_filter or not any(all(k in key and key[k] == v for k, v in damage_filter.items())
                                    for key in scope_choices(rows, turns, effects)):
        raise ValueError('선언 행동에 해당하는 분리 피해 범위 필요')
    result = deepcopy(experiment)
    result['protocol']['damage_filter'] = dict(damage_filter)
    if confirmed:
        if not experiment['protocol']['coverage_confirmed']:
            raise ValueError('추가 행동 탐색 또는 미확인 전투는 분리 피해 검정 불가')
        result['protocol']['assume_receipt_counter_matches'] = True
    return result
