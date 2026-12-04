"""Explicit nominal base-skill cooldown plan; never infer from raw fields."""
from copy import deepcopy
from .receipts import _shape, _int
from .sentinel_tololo import POTENTIAL_REPLAY, SKILL_RECAST_RULES
from .profile import _rank_catalog

BASIC = 10250101
ATTACK_SKILLS = frozenset(POTENTIAL_REPLAY['skill_gains']) | frozenset(SKILL_RECAST_RULES) | {BASIC}


def validate_cooldown_plan(plan, rank):
    _shape(plan, ('skills', 'tick_on_turn_start'))
    if type(plan['tick_on_turn_start']) is not bool:
        raise ValueError('토로로 턴 경계 쿨타임 감소 명시 필요')
    rows = plan['skills']
    if not isinstance(rows,list) or not 1<=len(rows)<=4:
        raise ValueError('토로로 명시 쿨타임 스킬 1~4개 필요')
    grades,_ = _rank_catalog()
    allowed = ATTACK_SKILLS & {r['skill_id'] for r in grades[1025,rank]}
    result = {}
    for row in rows:
        _shape(row, ('skill_id','initial_remaining','cooldown_on_use'))
        sid = _int(row['skill_id'],1,10**9,'토로로 스킬 ID')
        cd = _int(row['cooldown_on_use'],0,64,'시전 직후 쿨타임')
        remaining = _int(row['initial_remaining'],0,cd,'초기 잔여 쿨타임')
        if sid not in allowed or sid in result or (sid==BASIC and cd!=0) or (sid in SKILL_RECAST_RULES and cd==0):
            raise ValueError('토로로 검토 기본 스킬 및 중복 없는 쿨타임 필요')
        result[sid] = dict(cooldown_on_use=cd,remaining=remaining)
    return result


def start_cooldowns(state, plan, rank):
    state['cooldowns'] = validate_cooldown_plan(plan,rank)
    state['cooldown_tick_on_turn_start'] = plan['tick_on_turn_start']


def tick_cooldowns(state):
    if state.get('cooldown_tick_on_turn_start'):
        for row in state['cooldowns'].values():
            row['remaining'] = max(0,row['remaining']-1)


def cooldown_ready(state, sid):
    if 'cooldowns' not in state:
        return sid not in SKILL_RECAST_RULES and sid != BASIC
    return sid in state['cooldowns'] and state['cooldowns'][sid]['remaining']==0


def advance_cooldowns(previous, state, attack=None):
    if 'cooldowns' not in previous:
        return None
    state['cooldowns'] = deepcopy(previous['cooldowns'])
    state['cooldown_tick_on_turn_start'] = previous['cooldown_tick_on_turn_start']
    if attack is None:
        return None
    sid = attack['skill_id']
    if not cooldown_ready(previous,sid):
        raise ValueError('토로로 등록 쿨타임이 준비되지 않음')
    row = state['cooldowns'][sid]
    reduction = 0
    if sid in SKILL_RECAST_RULES:
        _, amount, threshold, _, _, _ = SKILL_RECAST_RULES[sid]
        reduction = amount if attack['own_buff_count']>=threshold else 0
    row['remaining'] = max(0,row['cooldown_on_use']-reduction)
    return dict(skill_id=sid,cooldown_before=0,cooldown_on_use=row['cooldown_on_use'],nominal_reduction=reduction,cooldown_after=row['remaining'])
