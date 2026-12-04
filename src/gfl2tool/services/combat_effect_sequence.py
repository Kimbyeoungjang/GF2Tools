"""Explicit event replay for reviewed persistent counters.

Events are supplied by the caller, not inferred from attacks, damage or turns.
The initial counter must be specified (including any battle-start stack).
No probabilities, target HP updates, cooldowns, or automatic trigger timing.
"""
from .combat_effect_rules import compare_effect_scenarios, required_effect_state_fields, supported_effect_rules
from .combat_scenarios import MAX_GROUPS

# The event names refer to confirmed increments, not attempted actions.
_COUNTERS = {
    'acid_damage_stacks': ('acid_damage_stack_gained', 5),
    'summon_count_stacks': ('summon_stack_gained', 3),
    'ultimate_stacks': ('ultimate_stack_gained', 4),
    'patrol_stacks': ('patrol_stack_gained', 8),
    'fire_damage_stacks': ('fire_damage_stack_gained', 5),
    'out_of_turn_stacks': ('out_of_turn_stack_gained', 2),
    'support_ready_stacks': ('support_ready_stack_gained', 4),
    'support_crit_stacks': ('support_crit_stack_gained', 3),
    'kill_damage_stacks': ('kill_damage_stack_gained', 2),
    'acid_debuff_attack_stacks': ('acid_debuff_attack_stack_gained', 2),
    'electric_debuff_attack_stacks': ('electric_debuff_attack_stack_gained', 2),
    'remolding_spent_stacks': ('remolding_spent_stack_gained', 5),
    'ally_buff_grant_stacks': ('ally_buff_grant_stack_gained', 10),
    'phase_weapon_stacks': ('phase_weapon_stack_gained', 6),
    'extra_active_acid_stacks': ('extra_active_acid_stack_gained', 3),
    'same_turn_damage_stacks': ('same_turn_damage_stack_gained', 4),
    'normal_crit_stacks': ('normal_crit_stack_gained', 5),
}


# Explicit duration ticks are observed expiration boundaries, not assumed turns.
_TIMERS = {'morale_buff_active': ('morale_buff',2),
           'virtue_water_active': ('virtue_water_buff',2),
           'defensive_support_active': ('defensive_support_buff',2)}


def _side(spec):
    base = {'weapon_skill_id','set_skill_id','initial_counters'}
    if not isinstance(spec, dict) or not base <= set(spec) or set(spec)-base-{'initial_timers'}:
        raise ValueError('전투 이벤트 장비 및 초기 스택 입력 필요')
    equipment = {k:spec[k] for k in ('weapon_skill_id','set_skill_id')}
    required = required_effect_state_fields(**equipment)
    counters = spec['initial_counters']
    keys = required.keys() & _COUNTERS.keys()
    if not isinstance(counters,dict) or set(counters)!=keys:
        raise ValueError('선택 장비의 초기 누적 스택을 모두 지정해야 합니다.')
    caps = {key:_COUNTERS[key][1] for key in keys}
    rules = supported_effect_rules()
    for sid in equipment.values():
        for effect in rules.get(sid,{}).get('effects',()):
            scale = effect.get('scale')
            if scale and scale[0] in caps:
                caps[scale[0]] = min(caps[scale[0]],scale[1])
    if 'support_ready_stacks' in caps:
        caps['support_ready_stacks'] = (2,2,3,3,4,4)[equipment['weapon_skill_id']%10-1]
    for key,value in counters.items():
        if type(value) is not int or not 0<=value<=caps[key]:
            raise ValueError('초기 누적 스택 범위 오류')
    timers = spec.get('initial_timers',{})
    if not isinstance(timers,dict) or set(timers)- (required.keys() & _TIMERS.keys()):
        raise ValueError('선택 장비에서 확인되지 않은 지속 효과')
    for key,value in timers.items():
        if type(value) is not int or not 0<=value<=_TIMERS[key][1]:
            raise ValueError('초기 지속 효과 범위 오류')
    return equipment,dict(counters),caps,dict(timers)


def _advance_state(ids, counters, caps, timers, events):
    """Advance explicit equipment observations; shared by both replay paths."""
    by_event = {}
    if 'support_ready_stacks' in counters:
        by_event['support_ready_confirmed_buff_received'] = ('support_ready_stacks','buff_received')
    for key in counters:
        base = _COUNTERS[key][0].removesuffix('_gained')
        for action in ('gained','consumed','reset'):
            by_event[base+'_'+action] = (key,action)
    timer_events = {prefix+'_'+action:(key,action) for key in timers for prefix in (_TIMERS[key][0],) for action in ('applied','tick','removed')}
    if not isinstance(events,list) or len(events)>256:
        raise ValueError('타격 전 이벤트는 최대 256개입니다.')
    for event in events:
        if not isinstance(event,str):
            raise ValueError('전투 이벤트 형식 오류')
        if event in timer_events:
            key,action=timer_events[event]
            if action=='applied':
                timers[key]=_TIMERS[key][1]
            elif action=='tick':
                timers[key]=max(0,timers[key]-1)
            else:
                timers[key]=0
            continue
        if event not in by_event:
            raise ValueError('선택 장비에 해당하지 않는 전투 이벤트')
        key, action = by_event[event]
        if action == 'buff_received':
            gain = 2 if ids['weapon_skill_id'] == 5110446 else 1
            counters[key] = min(counters[key]+gain,caps[key])
        elif action == 'gained':
            counters[key] = min(counters[key]+1,caps[key])
        elif action == 'consumed':
            if counters[key] == 0:
                raise ValueError('보유하지 않은 스택 소비 이벤트')
            counters[key] -= 1
        else:
            counters[key] = 0


def compare_effect_sequence(*, revision, stacking_model, before, after, equipment, hits):
    """Replay explicit stack gain, consumption and reset before each single hit.

    `equipment` holds fixed before/after IDs and initial counters. Each hit
    contains the normal scenario fields and `before_state`, `after_state`,
    `before_events`, `after_events`. Events are ordered and saturate at caps.
    A hit never automatically changes counters. Resets and consumptions are
    explicit observations. Use a new sequence after an equipment change.
    """
    if not isinstance(equipment,dict) or set(equipment)!={'before','after'}:
        raise ValueError('기존·추천 장비 입력 필요')
    sides={k:_side(equipment[k]) for k in ('before','after')}
    if not isinstance(hits,list) or not 1<=len(hits)<=MAX_GROUPS:
        raise ValueError('타격은 1~64개여야 합니다.')
    prepared=[]
    trace=[]
    for hit in hits:
        fields={side+'_'+kind for side in sides for kind in ('events','state')}
        if not isinstance(hit,dict) or not fields<=set(hit) or type(hit.get('count')) is not int or hit['count']!=1:
            raise ValueError('이벤트 재생은 명시적 상태·이벤트가 있는 단일 타격만 지원합니다.')
        row={k:v for k,v in hit.items() if k not in fields}
        if 'before_context' in row or 'after_context' in row:
            raise ValueError('이벤트 재생에 별도 장비 상태를 지정할 수 없습니다.')
        entry={}
        for side,(ids,counters,caps,timers) in sides.items():
            state=hit[side+'_state']
            events=hit[side+'_events']
            if not isinstance(state,dict) or state.keys() & (counters.keys() | timers.keys()):
                raise ValueError('재생 스택과 수동 스택 입력을 중복할 수 없습니다.')
            start=dict(counters)
            timer_start=dict(timers)
            _advance_state(ids, counters, caps, timers, events)
            entry[side]={'initial':start,'events':list(events),'pre_hit':dict(counters)}
            if timers:
                entry[side]['timer_initial']=timer_start
                entry[side]['timer_pre_hit']=dict(timers)
            row[side+'_context']=dict(ids,state=dict(state,**counters,**{key:value>0 for key,value in timers.items()}))
        prepared.append(row)
        trace.append(entry)
    result=compare_effect_scenarios(revision=revision,stacking_model=stacking_model,before=before,after=after,hits=prepared)
    return dict(result,counter_trace=trace,sequence_scope='caller-recorded gain, consumption, reset and observed duration ticks only; rank-specific caps; no inferred timing or automatic actions')
