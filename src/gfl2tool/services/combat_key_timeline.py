"""Explicit single-owner resource/cooldown receipts, not a battle scheduler.

Only named skill variants with source/display crosschecks can receive a key
cooldown operation. All other state changes and the gauge cap are caller inputs.
"""
from .combat_replay_limits import replay_event_limit
from .combat_key_catalog import KEY_CATALOG
from .doll_combat.registry import COOLDOWN_RULES as _COOLDOWNS
from .combat_key_effects import REVISION, _validate_key_ids
from .combat_key_events import replay_key_events

def _equipped_cooldown_rules(key_ids):
    return {kid: {'skill_id': KEY_CATALOG[kid][1], 'command_record': record,
                  'source_selector': selector, 'target_skill_ids': list(targets),
                  'operation': operation, 'reduction': reduction, 'once_per_replay': once}
            for kid in key_ids if kid in _COOLDOWNS
            for record, selector, targets, operation, reduction, once in (_COOLDOWNS[kid],)}


def key_cooldown_rules():
    return _equipped_cooldown_rules(sorted(_COOLDOWNS))


def _integer(value, minimum, maximum):
    if type(value) is not int or not minimum<=value<=maximum:
        raise ValueError('정수 입력 범위 오류')
    return value


def _shape(event, names):
    if set(event)!=set(names):
        raise ValueError('타임라인 이벤트 필드 오류')


def replay_key_timeline(*, revision, key_ids, initial_points, point_cap, initial_cooldowns, events):
    if revision!=REVISION:
        raise ValueError('키 타임라인 리비전 불일치')
    _validate_key_ids(key_ids)
    cap=_integer(point_cap,1,1000)
    points=_integer(initial_points,0,cap)
    if not isinstance(initial_cooldowns,list) or len(initial_cooldowns)>32:
        raise ValueError('초기 쿨타임 0~32개 필요')
    cooldowns={}
    for item in initial_cooldowns:
        if not isinstance(item,dict) or set(item)!={'skill_id','remaining'}:
            raise ValueError('초기 쿨타임 입력 오류')
        sid=_integer(item['skill_id'],1,2**31-1)
        if sid in cooldowns:
            raise ValueError('스킬 중복')
        cooldowns[sid]=_integer(item['remaining'],0,1000)
    rules=_equipped_cooldown_rules(key_ids)
    for kid in key_ids:
        if kid in rules and len(set(cooldowns)&set(rules[kid]['target_skill_ids']))>1:
            raise ValueError('동일 대상 스킬 변형 중복')
    if not isinstance(events,list) or len(events)>replay_event_limit() or any(not isinstance(e,dict) or 'event' not in e for e in events):
        raise ValueError(f'타임라인 이벤트 0~{replay_event_limit()}개 필요')
    gains=[]
    for event in events:
        if event['event']=='key_gain':
            _shape(event,('event','receipt'))
            gains.append(event['receipt'])
    # Shared validation checks occurrence IDs, per-turn caps and ally receipts
    # across the entire timeline rather than independently at each step.
    verified=iter(replay_key_events(revision=revision,key_ids=key_ids,events=gains)['events'] if gains else ())
    result=[]
    last_occurrence={}
    total_wasted=0
    for event in events:
        kind=event['event']
        before_points=points
        row={'event':kind,'points_before':points}
        if kind in ('key_gain','confirmed_external_gain','confirmed_spend'):
            if kind=='key_gain':
                receipt=next(verified)
                amount=receipt['nominal_remolding_points']
                row['receipt']=receipt
            else:
                _shape(event,('event','points'))
                amount=_integer(event['points'],1,1000)
            if kind=='confirmed_spend':
                if amount>points:
                    raise ValueError('리몰딩 지수 부족: 명시적 소비를 재생할 수 없습니다.')
                points-=amount
                row['spent']=amount
            else:
                points=min(cap,points+amount)
                row.update(nominal_gain=amount,applied_gain=points-before_points,wasted_gain=amount-(points-before_points))
                total_wasted+=row['wasted_gain']
        elif kind == 'confirmed_outcome':
            _shape(event, ('event', 'gain', 'cooldown_changes'))
            gain = _integer(event['gain'], 0, 1000)
            changes = event['cooldown_changes']
            if not isinstance(changes, list) or len(changes) > 32:
                raise ValueError('시전 결과 쿨타임 변경 목록 오류')
            # Validate every target before applying any changes.
            updates = {}
            for change in changes:
                if not isinstance(change, dict):
                    raise ValueError('시전 결과 쿨타임 변경 오류')
                _shape(change, ('skill_id', 'operation', 'amount'))
                sid = _integer(change['skill_id'], 1, 2**31-1)
                if sid not in cooldowns or sid in updates:
                    raise ValueError('시전 결과 대상 쿨타임 미확인 또는 중복')
                operation = change['operation']
                amount = _integer(change['amount'], 0, 1000)
                old = cooldowns[sid]
                if operation == 'reset' and amount == 0:
                    new = 0
                elif operation == 'reduce' and amount > 0:
                    new = max(0, old-amount)
                else:
                    raise ValueError('시전 결과 쿨타임 연산 오류')
                updates[sid] = dict(skill_id=sid, operation=operation, cooldown_before=old, cooldown_after=new)
            points = min(cap, points+gain)
            wasted = gain-(points-before_points)
            total_wasted += wasted
            for sid, update in updates.items():
                cooldowns[sid] = update['cooldown_after']
            row.update(nominal_gain=gain, applied_gain=points-before_points, wasted_gain=wasted,
                       cooldown_changes=list(updates.values()))
        elif kind == 'confirmed_cast':
            _shape(event, ('event', 'skill_id', 'spent_points', 'cooldown_on_use', 'spend_all'))
            sid = _integer(event['skill_id'], 1, 2**31-1)
            if sid not in cooldowns:
                raise ValueError('시전 스킬 초기 쿨타임 미확인')
            if cooldowns[sid] != 0:
                raise ValueError('쿨타임 중인 스킬 시전 불가')
            spent = _integer(event['spent_points'], 0, 1000)
            new_cooldown = _integer(event['cooldown_on_use'], 0, 1000)
            if type(event['spend_all']) is not bool:
                raise ValueError('전체 지수 소비 여부 입력 오류')
            if spent > points or event['spend_all'] and (spent != points or spent == 0):
                raise ValueError('시전 소비량과 현재 지수 불일치')
            points -= spent
            cooldowns[sid] = new_cooldown
            row.update(skill_id=sid, spent=spent, cooldown_before=0, cooldown_after=new_cooldown)
        elif kind in ('confirmed_cooldown_set','confirmed_cooldown_elapsed','confirmed_cooldown_observation','key_cooldown'):
            sid=_integer(event.get('skill_id'),1,2**31-1)
            if sid not in cooldowns:
                raise ValueError('초기 쿨타임 미확인 스킬')
            old=cooldowns[sid]
            if kind=='confirmed_cooldown_set':
                _shape(event,('event','skill_id','remaining'))
                cooldowns[sid]=_integer(event['remaining'],0,1000)
            elif kind=='confirmed_cooldown_elapsed':
                _shape(event,('event','skill_id','units'))
                cooldowns[sid]=max(0,old-_integer(event['units'],1,1000))
            elif kind == 'confirmed_cooldown_observation':
                _shape(event, ('event', 'skill_id'))
            else:
                _shape(event,('event','skill_id','key_id','occurrence'))
                kid=_integer(event['key_id'],1,2**31-1)
                occurrence=_integer(event['occurrence'],1,1000000)
                rule=rules.get(kid)
                if kid not in key_ids or rule is None or sid not in rule['target_skill_ids']:
                    raise ValueError('장착 또는 쿨타임 대상 미확인')
                if occurrence<=last_occurrence.get(kid,0) or rule['once_per_replay'] and kid in last_occurrence:
                    raise ValueError('쿨타임 키 발동 중복 또는 역순')
                last_occurrence[kid]=occurrence
                cooldowns[sid]=0 if rule['operation']=='reset' else max(0,old-rule['reduction'])
                row.update(key_id=kid,occurrence=occurrence,operation=rule['operation'])
            row.update(skill_id=sid,cooldown_before=old,cooldown_after=cooldowns[sid])
        else:
            raise ValueError('미지원 타임라인 이벤트')
        row['points_after']=points
        result.append(row)
    return {'revision':revision,'events':result,'remaining_points':points,'point_cap':cap,
            'wasted_gain':total_wasted,'cooldowns':[{ 'skill_id':sid,'remaining':v} for sid,v in sorted(cooldowns.items())],
            'scope':'explicit single-owner receipts; caller-supplied cap, costs, cooldowns and external changes; explicit cast resource check only; no automatic trigger, turn clock, target selection or game gauge validation'}
