"""Reviewed nominal key event results, with explicit event receipt.

A resource command is not a proof of trigger order or resource routing. This
module reports the nominal points for a confirmed event, without changing an
account, inventing a maximum gauge, or automatically executing a skill.
"""
from .combat_replay_limits import replay_event_limit
from .combat_key_catalog import KEY_CATALOG
from .doll_combat.registry import START_KEYS as _START, KEY_EVENTS as _EXTRA, TURN_LIMITS as _TURN_LIMITS
from .combat_key_effects import REVISION, _validate_key_ids

def key_event_rules():
    return _equipped_event_rules(dict.fromkeys([*sorted(_START), *sorted(_EXTRA)]))


def _equipped_event_rules(key_ids):
    rules = {}
    for kid in key_ids:
        if kid in _EXTRA:
            event, points, limit = _EXTRA[kid]
        elif kid in _START:
            event, points, limit = 'confirmed_battle_start_gain', 3, 'once_per_replay'
        else:
            continue
        row = dict(skill_id=KEY_CATALOG[kid][1], event=event,
                   nominal_remolding_points=points, limit=limit)
        if kid in _TURN_LIMITS:
            row['max_occurrences_per_turn'] = _TURN_LIMITS[kid]
        rules[kid] = row
    return rules


def replay_key_events(*, revision, key_ids, events):
    if revision != REVISION:
        raise ValueError('키 이벤트 리비전 불일치')
    _validate_key_ids(key_ids)  # same structural loadout validation
    if not isinstance(events,list) or len(events)>replay_event_limit():
        raise ValueError(f'키 이벤트는 0~{replay_event_limit()}개')
    seen, rows, points = set(), [], 0
    # No event can consume a rule for an unequipped key. Keep the public
    # catalog fresh and independent; only materialize equipped rules here.
    rules = _equipped_event_rules(key_ids) if events else {}
    last = {}
    last_turn, turn_counts, source_receipts = {}, {}, set()
    for event in events:
        if not isinstance(event,dict) or not {'event','key_id'} <= set(event):
            raise ValueError('키 이벤트 형식 오류')
        kid = event['key_id']
        if type(kid) is not int or kid not in key_ids or kid not in rules or event['event']!=rules[kid]['event']:
            raise ValueError('장착 또는 발동 미확인 이벤트')
        rule = rules[kid]
        if rule['limit']=='once_per_replay':
            if set(event)!={'event','key_id'} or kid in seen:
                raise ValueError('중복 시작 이벤트 또는 형식 오류')
            seen.add(kid)
        else:
            occurrence = event.get('occurrence')
            expected = {'event','key_id','occurrence'}
            if rule['limit'] == 'per_turn':
                expected.add('turn')
            elif rule['limit'] == 'per_source_whole_turn':
                expected.update(('whole_turn','source_unit'))
            if set(event)!=expected or type(occurrence) is not int or not 1<=occurrence<=1000000 or occurrence<=last.get(kid,0):
                raise ValueError('반복 발동은 키별 오름차순 확인 이벤트 번호 필요')
            last[kid]=occurrence
            if rule['limit'] in ('per_turn','per_source_whole_turn'):
                turn = event['turn' if rule['limit']=='per_turn' else 'whole_turn']
                if type(turn) is not int or not 1<=turn<=1000000 or turn<last_turn.get(kid,0):
                    raise ValueError('확인된 턴 번호는 양의 정수 및 오름차순 필요')
                last_turn[kid]=turn
                if rule['limit']=='per_turn':
                    slot=(kid,turn)
                    turn_counts[slot]=turn_counts.get(slot,0)+1
                    if turn_counts[slot]>rule['max_occurrences_per_turn']:
                        raise ValueError('턴당 키 획득 상한 초과')
                else:
                    source=event['source_unit']
                    if type(source) is not int or not 1<=source<=1000000 or (kid,turn,source) in source_receipts:
                        raise ValueError('유닛별 전체턴 획득 중복 또는 잘못된 유닛 번호')
                    source_receipts.add((kid,turn,source))
        amount = rule['nominal_remolding_points']
        points += amount
        rows.append(dict(event,skill_id=rule['skill_id'],nominal_remolding_points=amount))
    return {'revision':revision,'events':rows,'nominal_remolding_points':points,
            'scope':'confirmed event receipt, nominal resource amount only; no gauge cap/routing, automatic activation or battle state updates'}
