"""Source-bound Mechty buff observations on the unified acid clock.

Only explicit snapshots change state. No inferred ticks, trigger eligibility,
stacking formula, targeting, or final damage multiplication.
"""
from copy import deepcopy
from .receipts import _int, _shape, _events

# (cap, nominal tick bound, scalar key, permille per stack)
RULES = {105107: (1, 2, None, 0), 10510712: (1, 3, None, 0), 1051072: (1, None, 'hit_damage', 300),
         105107011: (2, 2, 'hit_damage', 100), 105107021: (3, 2, 'hit_damage', 100),
         1051091815: (999, 1, 'element_add_poison', 50)}


def buff_events(scenario):
    return [dict(occurrence=e['occurrence'], event='mechty_buff_'+str(e.get('event')), detail=e)
            for e in _events(scenario.get('mechty_buff_observations', []))]


def _snapshot(value, bid):
    if value is None:
        return None
    _shape(value, ('stacks', 'remaining_confirmed_ticks'))
    cap, duration, _, _ = RULES[bid]
    ticks = value['remaining_confirmed_ticks']
    if duration is None:
        if ticks is not None:
            raise ValueError('조건부 버프 시간 상한 미확정')
    elif ticks is not None:
        _int(ticks, 1, duration, '버프 남은 관측 틱')
    return dict(stacks=_int(value['stacks'], 1, cap, '버프 스택'), remaining_confirmed_ticks=ticks)


def _expected_grants(cycle):
    result = {}
    for e in cycle['events']:
        n, u, d = e['occurrence'], e['unit_id'], e['detail']
        if e['event'] == 'night_cast':
            for r in d['recipients']:
                result[n,u,r,105107] = 1
            if d['nominal_self_stacks']:
                result[n,u,u,d['self_stack_buff_id']] = d['nominal_self_stacks']
        elif e['event'] == 'leap_turn_start':
            result[n,u,u,d['stack_buff_id']] = RULES[d['stack_buff_id']][0]
            if d['points_consumed']:
                for r in d['recipients']:
                    result[n,u,r,1051091815] = d['points_consumed']
    return result


def replay_buffs(rows, cycle, roster, turns, direct_actors):
    expected = _expected_grants(cycle)
    active, origins, seen, consumed = {}, {}, set(), set()
    checkpoints, receipts = {}, []
    for row in rows:
        e, n = row['detail'], row['occurrence']
        kind = e.get('event')
        common = ('event','occurrence','source_unit_id','recipient_id','buff_id','before','after','isolated_observed')
        extra = {'grant': ('source_occurrence',), 'activate': ('parent_buff_id',), 'update': (),
                 'remove': ('reason',), 'consume': ('attack_occurrence',)}
        if type(kind) is not str or kind not in extra:
            raise ValueError('미슈티 버프 관측 이벤트 오류')
        _shape(e, common+extra[kind])
        if e['isolated_observed'] is not True:
            raise ValueError('미슈티 버프 명시 관측 필요')
        u = _int(e['source_unit_id'],1,1000000,'버프 제공자')
        r = _int(e['recipient_id'],1,1000000,'버프 대상')
        bid = _int(e['buff_id'],1,10**10,'버프 ID')
        if u not in cycle['initial'] or r not in roster or bid not in RULES:
            raise ValueError('미슈티 버프 제공자/대상/ID 오류')
        key = (u,r,bid)
        before, after = _snapshot(e['before'],bid), _snapshot(e['after'],bid)
        if before != active.get(key):
            raise ValueError('미슈티 버프 관측 연속성 오류')
        detail = {}
        if kind == 'grant':
            source = _int(e['source_occurrence'],1,n-1,'버프 부여 원인')
            # Both reviewed child paths exist; do not infer which condition
            # selects the 2- or 3-tick parent. Track each observed identity.
            ref = (source,u,r,105107 if bid==10510712 else bid)
            receipt_key = (source,*key)
            if ref not in expected or receipt_key in seen or turns[source]!=turns[n] or after is None:
                raise ValueError('동일 턴 미슈티 버프 부여 출처/중복 오류')
            if any(s>source and s<n and (v,w,b)==ref[1:] for s,v,w,b in expected):
                raise ValueError('더 최근 버프 부여 원인 필요')
            seen.add(receipt_key)
            detail.update(source_occurrence=source,nominal_grant_stacks=expected[ref],
                          observed_stacks_after=after['stacks'],stack_rule_confirmed=False)
            origins[key]=n
        elif kind == 'activate':
            parent = _int(e['parent_buff_id'],1,10**10,'조건부 부모 버프')
            if bid!=1051072 or parent not in (105107,10510712) or before is not None or after is None or (u,r,parent) not in active:
                raise ValueError('조건부 피해 증가 부모 버프 활성 관측 필요')
            origins[key]=n
            detail.update(parent_buff_id=parent,trigger_eligibility_confirmed=False)
        elif kind == 'update':
            if before is None or after is None or after==before or after['stacks']>before['stacks']:
                raise ValueError('관측 버프 감소/시간 확인 필요')
            b,a = before['remaining_confirmed_ticks'],after['remaining_confirmed_ticks']
            if b is not None and (a is None or a>b):
                raise ValueError('새 부여 없는 버프 틱 증가/소실 불가')
        else:
            if before is None or after is not None:
                raise ValueError('활성 버프 제거 관측 필요')
            if kind == 'consume':
                attack = _int(e['attack_occurrence'],origins[key]+1,n-1,'버프 소비 공격')
                if bid!=1051072 or direct_actors.get(attack)!=r or turns[attack]!=turns[n] or (key,attack) in consumed:
                    raise ValueError('동일 대상의 선행 직접 공격 소비 관측 필요')
                consumed.add((key,attack))
                detail.update(attack_occurrence=attack,trigger_eligibility_confirmed=False)
            else:
                if e['reason'] not in ('expired','dispelled','other_observed'):
                    raise ValueError('버프 제거 관측 사유 오류')
                detail['reason']=e['reason']
        if after is None:
            active.pop(key,None)
            origins.pop(key,None)
        else:
            active[key]=after
        checkpoints[n]=[dict(source_unit_id=s,recipient_id=t,buff_id=b,**deepcopy(active[s,t,b]),
                              nominal_scalar=RULES[b][2],nominal_permille=RULES[b][3]*active[s,t,b]['stacks'])
                        for s,t,b in sorted(active)]
        receipts.append(dict(occurrence=n,turn=turns[n],event=kind,source_unit_id=u,recipient_id=r,buff_id=bid,
                             before=before,after=after,detail=detail))
    covered = {(n,u,r,105107 if b==10510712 else b) for n,u,r,b in seen}
    missing=[dict(source_occurrence=n,source_unit_id=u,recipient_id=r,buff_id=b,nominal_grant_stacks=expected[n,u,r,b])
             for n,u,r,b in sorted(expected.keys()-covered)]
    return dict(events=receipts,checkpoints=checkpoints,missing_grants=missing,incomplete=bool(missing),
                final=deepcopy(checkpoints[rows[-1]['occurrence']]) if rows else [],
                automatic_tick=False,damage_application_confirmed=False,full_buff_state_confirmed=False)
