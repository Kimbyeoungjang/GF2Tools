"""Target-local ice observations and Pro callback ordering; not a battle simulator."""
from .receipts import _shape, _int, _bool, _events
from .makiatto_pro import pro_observations
from .sentinel_makiatto import passive_target_effect

SLOW = (330101, 330102)
FROZEN = (330201, 330202)
STIFF = 330301
DURATION = {330101: 1, 330102: 2, 330201: 1, 330202: 2, STIFF: None}
PRO_EVENTS = ('pro_hit', 'callback_observed', 'slow_grant_observed')


def _snapshot(value):
    if not isinstance(value, list) or len(value) > 3:
        raise ValueError('빙결계 상태 0~3종 필요')
    result = {}
    for item in value:
        _shape(item, ('buff_id', 'stacks', 'remaining_turns'))
        bid = _int(item['buff_id'], 1, 10**10, '효과 ID')
        if bid not in DURATION or bid in result:
            raise ValueError('중복되지 않은 빙결계 상태 필요')
        stacks = _int(item['stacks'], 1, 2 if bid in SLOW else 1, '스택')
        duration = item['remaining_turns']
        if bid == STIFF:
            if duration is not None:
                raise ValueError('경직은 별도 시간 관측 없음')
        else:
            # Do not assume raw default duration is a hard runtime maximum.
            duration = _int(duration, 1, 64, '관측 잔여 턴')
        result[bid] = (stacks, duration)
    if any(all(b in result for b in group) for group in (SLOW, FROZEN)):
        raise ValueError('동일 계열의 두 변형 동시 관측은 미지원')
    return result


def _export(state):
    return [dict(buff_id=k, stacks=v[0], remaining_turns=v[1]) for k, v in sorted(state.items())]


def _passive(state, rank, element, chosen):
    if element not in ('physical', 'ice'):
        raise ValueError('물리/빙결 공격만 검토')
    active = sorted(b for b in state if b in SLOW+FROZEN)
    if chosen is not None:
        chosen = _int(chosen, 1, 10**10, '피해 조건 관측 ID')
        if chosen not in active:
            raise ValueError('타격 전 대상 상태와 피해 조건 불일치')
    # A single explicit pre-hit condition can be compared, never silently select priority.
    return dict(active_condition_ids=active, selected_condition_id=chosen,
                condition_missing=bool(active) and chosen is None,
                ambiguous_priority=len(active)>1,
                nominal_effect=None if chosen is None or len(active)>1 else passive_target_effect(rank, element, chosen))


def ice_observations(module, allowed, state, rank):
    _shape(state, ('key_ids', 'events'))
    events = list(_events(state['events']))
    keys = state['key_ids']
    if (not isinstance(keys, list) or any(type(k) is not int for k in keys)
            or len(keys)!=len(set(keys)) or not set(keys)<= {203401,203402,203403,203404,203405,921034,92103401}):
        raise ValueError('검토된 마키아토 키 목록 필요')
    pro_events = [e for e in events if e.get('event') in PRO_EVENTS]
    # Pure target-state comparisons are also available without the Pro key.
    pro_rows = {}
    if pro_events:
        pro = pro_observations(module, allowed, dict(key_ids=keys, events=pro_events), rank)
        pro_rows = {r['occurrence']:r for r in pro['observations']}
    targets, rows, pending = {}, [], None
    for e in events:
        n, kind = e['occurrence'], e.get('event')
        common = ('event', 'occurrence')
        row = dict(event=kind, occurrence=n)
        if pending is not None and kind != 'pro_slow_transition':
            raise ValueError('응고 부여 직후 대상 상태 관측 필요')
        if kind in PRO_EVENTS:
            row.update(pro_rows[n])
            if kind == 'pro_hit':
                target = row['target_id']
                if target not in targets:
                    raise ValueError('프로의 수단 공격 전 대상 상태 관측 필요')
                condition = e['direct_effects'].get('passive_target_buff_id')
                row['ice_condition'] = _passive(targets[target], rank, 'physical', condition)
                if row['ice_condition']['ambiguous_priority'] and condition is not None:
                    raise ValueError('응고/결빙 동시 적용 피해 우선순위 미확정')
            elif kind == 'slow_grant_observed':
                if row['target_id'] not in targets:
                    raise ValueError('응고 부여 전 대상 상태 관측 필요')
                pending = e
        else:
            target = _int(e.get('target_id'), 1, 1000000, '대상')
            before = targets.get(target)
            row['target_id'] = target
            if kind == 'state_observed':
                _shape(e, common+('target_id','buffs'))
                after = _snapshot(e['buffs'])
                if before is not None:
                    raise ValueError('초기 상태 중복; 별도 상태 변경 관측 필요')
            elif before is None:
                raise ValueError('대상 초기 상태 필요')
            elif kind == 'passive_probe':
                _shape(e, common+('target_id','element','selected_buff_id'))
                row.update(_passive(before, rank, e['element'], e['selected_buff_id']))
                after = before
            elif kind == 'pro_slow_transition':
                _shape(e, common+('target_id','grant_occurrence','buffs_after','isolated_observed'))
                ref = _int(e['grant_occurrence'], 1, n-1, '응고 부여 관측')
                if pending is None or ref != pending['occurrence'] or target != pending['target_id']:
                    raise ValueError('직전 동일 대상 응고 부여 관측 필요')
                after = _snapshot(e['buffs_after'])
                isolated = _bool(e['isolated_observed'])
                bid = pending['buff_id']
                expected = None
                if isolated and bid in SLOW and pending['stacks_granted']>0 and pending['duration_turns']>0 and not any(b in before for b in SLOW if b!=bid):
                    expected = min(2, before.get(bid, (0,None))[0]+pending['stacks_granted'])
                # Duration refresh, immunity and resistance are not inferred.
                row.update(grant_occurrence=ref,nominal_stacks_after=expected,
                           observed_stacks_after=after.get(bid,(0,None))[0],
                           stack_matches=None if expected is None else after.get(bid,(0,None))[0]==expected,
                           other_state_unchanged=all(before.get(b)==after.get(b) for b in DURATION if b!=bid),
                           automatic_freeze=False)
                pending = None
            elif kind == 'target_action_end':
                _shape(e, common+('target_id','buffs_after','isolated_observed'))
                after = _snapshot(e['buffs_after'])
                isolated = _bool(e['isolated_observed'])
                slow = next((b for b in SLOW if b in before and before[b][0]==2),None)
                sources = [b for b in (slow, STIFF) if b in before]
                expected = None
                if isolated and len(sources)==1 and not any(b in before for b in FROZEN):
                    expected = {b:v for b,v in before.items() if b!=sources[0]}
                    expected[330201] = (1,1)
                # Comparison is limited to conversion itself; other state changes are visible separately.
                row.update(conversion_source_ids=sources,displayed_conversion_eligible=bool(sources),
                           nominal_conversion=None if expected is None else _export(expected),
                           conversion_matches=None if expected is None else after==expected)
            elif kind == 'duration_observed':
                _shape(e, common+('target_id','buffs_after'))
                after = _snapshot(e['buffs_after'])
                for bid,(stacks,duration) in after.items():
                    if bid not in before or stacks!=before[bid][0] or (duration is not None and duration>before[bid][1]):
                        raise ValueError('잔여 시간 관측은 신규 효과/스택/시간 증가 불가')
                if STIFF in before and STIFF not in after:
                    raise ValueError('경직 제거는 별도 상태 변경으로 기록')
            elif kind == 'external_change_observed':
                _shape(e, common+('target_id','buffs_after','reason'))
                if e['reason'] not in ('cleanse','external_grant','unresolved'):
                    raise ValueError('외부 변경 사유 필요')
                after = _snapshot(e['buffs_after'])
                if e['reason']=='cleanse' and any(before.get(b)!=v for b,v in after.items()):
                    raise ValueError('정화 관측은 효과 제거만 지원')
                row['reason'] = e['reason']
            else:
                raise ValueError('검토되지 않은 빙결 상태 이벤트')
            targets[target] = after
            row.update(before=None if before is None else _export(before),after=_export(after))
        rows.append(row)
    if pending is not None:
        raise ValueError('마지막 응고 부여의 대상 상태 관측 누락')
    return dict(observations=rows,targets=[dict(target_id=k,buffs=_export(v)) for k,v in sorted(targets.items())],
                automatic_activation=False,duration_clock_confirmed=False,damage_scoring=False)
