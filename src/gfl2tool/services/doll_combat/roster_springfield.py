"""Explicit, bounded Springfield False Information scoring hypothesis.

The displayed rate is reviewed, but application order, duration clock and
additive damage bucket are research assumptions, not game-confirmed behavior.
"""
from decimal import localcontext

from ..combat_formula_research import _number
from .receipts import _shape
from .support_springfield import FALSE_INFO_OBSERVATIONS

FIELD = 'springfield_false_info'
START = 'springfield_nominal_false_info_start'
FLAGS = ('assume_target_stays_broken', 'assume_apply_after_hit',
         'assume_two_turn_clock', 'assume_additive_bonus_excluded')


def info_skill(rank):
    return 10470501 if rank < 4 else 10470502


def info_rate(rank):
    return FALSE_INFO_OBSERVATIONS[info_skill(rank)]


def validate_flags(cfg):
    _shape(cfg, FLAGS)
    if any(cfg[k] is not True for k in FLAGS):
        raise ValueError('거짓 정보 안정 붕괴/타격 후/2턴/합연산 가설 확인 필요')


def validate_template(row, rank, account):
    validate_flags(row[FIELD])
    if row['doll_id'] != 1047 or not account and row['resource']['key_ids']:
        raise ValueError('거짓 정보 연구는 키 없는 스프링필드 필요')
    candidates = [a for a in row['actions'] if a['candidate']['skill_id'] == info_skill(rank)]
    if not candidates:
        raise ValueError('현재 돌파 정보 전술 후보 필요')
    for action in candidates:
        events = action['events']
        if len(events) != 1 or events[0]['event'] != 'confirmed_hit' or (events[0]['hit']['element'], events[0]['hit']['attack_type'], events[0]['hit']['component_index']) != ('water','single',0):
            raise ValueError('정보 전술의 단일 탁류 직접 타격 1개 필요')


def project(state, hit, turn):
    if not state or not state['expires_before_turn'] > turn or hit['element'] != 'water':
        return hit, None
    effects = dict(hit['other_effects'])
    with localcontext() as ctx:
        ctx.prec = 256
        effects['damage_bonus_percent'] = str(_number(effects['damage_bonus_percent'], '기타 피해') + state['rate'])
    return dict(hit, other_effects=effects), dict(source_unit_id=state['source_unit_id'],
        source_hit_occurrence=state['source_hit_occurrence'], bonus_percent=state['rate'],
        expires_before_turn=state['expires_before_turn'], actual_application_confirmed=False)

# Separate bounded hypothesis: only reviewed Tololo active water hits, no
# counter/retarget/HP changes or other Talis modifiers inferred.
TALIS_FIELD = 'springfield_talis'
TALIS_START = 'springfield_nominal_talis_start'
TALIS_SUPPORT = 'springfield_talis_support_if_available'
TALIS_FLAGS = ('assume_single_living_target', 'assume_turn_clock_and_refresh',
               'assume_static_max_hp_and_provider_crit', 'assume_partial_support_only')
TALIS_INPUTS = TALIS_FLAGS + ('provider_max_hp', 'crit_rate', 'crit_damage', 'weakness_count', 'cover_multiplier', 'eligible_tololo_skill_ids')


MULTI_FIELD = 'ally_water_support'
MULTI_FLAGS = ('assume_declared_single_water_active_triggers_support',)


def ally_water_eligible(cfg, did, rank, event):
    from .skill_sources import direct_skill_category
    if MULTI_FIELD not in cfg or did in (1025, 1047) or event.get('event') != 'confirmed_hit':
        return False
    h = event['hit']
    sel = h['selection']
    return (h['element'] == 'water' and h['attack_type'] == 'single' and h['component_index'] == 0
            and sel['skill_id'] in cfg[MULTI_FIELD]['eligible_skill_ids']
            and set(sel) == {'rank', 'skill_id'} and direct_skill_category(did, rank, sel) in (4, 5))


WATER_FIELD = 'water_projection'
WATER_FLAGS = ('assume_additive_water_scalars_excluded',
               'assume_talis_support_is_out_of_turn',
               'assume_two_turn_stack_refresh')


def talis_fields(cfg):
    return TALIS_INPUTS + tuple(k for k in (WATER_FIELD, MULTI_FIELD) if k in cfg)


def talis_water_project(state, hit, turn, rank, kind):
    """Project only the fixed tracked target and explicitly modeled support hit.

    The source describes the scalars and two-turn debuff; a common additive
    bucket, support classification and refreshing all stacks are hypotheses.
    """
    if WATER_FIELD not in state['config'] or hit['element'] != 'water' or rank < 3:
        return hit, None
    active = turn < state['expiry']
    stacks = state['water_stacks'] if turn < state['water_expiry'] else 0
    area = 10 if active else 0
    outside = 40 if active and kind == TALIS_SUPPORT else 0
    stack_bonus = stacks * 5
    if not (area or outside or stack_bonus):
        return hit, None
    effects = dict(hit['other_effects'])
    with localcontext() as ctx:
        ctx.prec = 256
        effects['damage_bonus_percent'] = str(_number(effects['damage_bonus_percent'], '타리스 제외 피해') + area + outside + stack_bonus)
    return dict(hit, other_effects=effects), dict(source_unit_id=state['source'],
        tracked_area_percent=area, out_of_turn_percent=outside,
        stack_count=stacks, stack_vulnerability_percent=stack_bonus,
        stack_expires_before_turn=state['water_expiry'] if stacks else None,
        actual_application_confirmed=False)


def talis_skill(rank):
    return 10470401 if rank < 2 else 10470402 if rank < 5 else 10470403


def talis_config(cfg):
    from .receipts import _int
    from ..combat_scenarios import _panel
    from .tololo_cooldowns import ATTACK_SKILLS, BASIC
    _shape(cfg, talis_fields(cfg))
    if MULTI_FIELD in cfg:
        from .skill_sources import raw_skill_source
        multi = cfg[MULTI_FIELD]
        _shape(multi, MULTI_FLAGS + ('eligible_skill_ids',))
        ids = multi['eligible_skill_ids']
        if (any(multi[k] is not True for k in MULTI_FLAGS) or not isinstance(ids, list) or len(ids)>32
                or any(type(sid) is not int or not raw_skill_source(sid) or raw_skill_source(sid)['field5'] not in (4,5) for sid in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('다인 타리스 명시 가설 및 중복 없는 액티브 스킬 목록 필요')
    if WATER_FIELD in cfg:
        water = cfg[WATER_FIELD]
        _shape(water, WATER_FLAGS)
        if any(water[k] is not True for k in WATER_FLAGS):
            raise ValueError('타리스 탁류 투영의 명시 가설 필요')
    if any(cfg[k] is not True for k in TALIS_FLAGS):
        raise ValueError('타리스 부분 연구의 명시 가설 필요')
    _panel(dict(attack=cfg['provider_max_hp'],crit_rate=cfg['crit_rate'],crit_damage=cfg['crit_damage']))
    _int(cfg['weakness_count'],0,2,'타리스 약점 수')
    if not 0 < _number(cfg['cover_multiplier'],'타리스 엄폐 배율') <= 1:
        raise ValueError('타리스 엄폐 배율 오류')
    ids = cfg['eligible_tololo_skill_ids']
    if not isinstance(ids,list) or not ids or any(type(sid) is not int or sid not in ATTACK_SKILLS or sid==BASIC for sid in ids) or len(set(ids))!=len(ids):
        raise ValueError('검토된 토로로 액티브 스킬 목록 필요')


def validate_talis_template(row, rank, account):
    talis_config(row[TALIS_FIELD])
    if account or row['doll_id']!=1047 or row['resource']['key_ids']:
        raise ValueError('타리스 연구는 키 없는 합성 스프링필드만 지원')
    casts = [a for a in row['actions'] if a['candidate']['skill_id']==talis_skill(rank)]
    if not casts or any(a['events'] for a in casts):
        raise ValueError('현재 돌파 수호의 길 무타격 소환 후보 필요')

# Explicit partial healing model: one selected Tololo recipient, no incoming
# damage, no Talis healing, no inference of the other callback triggers.
OVERFLOW_FIELD = 'springfield_overflow'
OVERFLOW_START = 'springfield_nominal_overflow_start'
OVERFLOW_FLAGS = ('assume_static_provider_attack_and_recipient_max_hp',
                  'assume_direct_heal_before_grant_excluded',
                  'assume_one_heal_after_each_recipient_attack',
                  'assume_two_turn_reset_and_whole_steps',
                  'assume_additive_bonus_excluded_no_other_heals')
OVERFLOW_INPUTS = OVERFLOW_FLAGS + ('provider_attack', 'recipient_initial_hp', 'recipient_max_hp')


FRIENDSHIP_FIELD = 'friendship_talis_healing'
FRIENDSHIP_FLAGS = ('assume_preserve_missing_hp_on_grant_clamp_on_expiry',
                    'assume_refresh_without_stacking',
                    'assume_summon_grant_before_heal',
                    'assume_active_overflow_counts_external_heals',
                    'assume_live_provider_max_hp')


MULTI_HEALTH_FIELD = 'multi_recipient_health'
MULTI_HEALTH_FLAGS = ('assume_independent_recipient_records', 'assume_talis_heals_triggering_ally',
                      'assume_declared_single_water_attack_heals')
OVERFLOW_SELECT = 'springfield_nominal_overflow_select'


def overflow_fields(cfg):
    return OVERFLOW_INPUTS + tuple(k for k in (FRIENDSHIP_FIELD, MULTI_HEALTH_FIELD) if k in cfg)


def overflow_skill(rank):
    return 10470701 if rank == 0 else 10470702


def overflow_config(cfg):
    from .receipts import _int
    _shape(cfg, overflow_fields(cfg))
    if MULTI_HEALTH_FIELD in cfg:
        m = cfg[MULTI_HEALTH_FIELD]
        _shape(m, MULTI_HEALTH_FLAGS + ('recipient_panels',))
        panels = m['recipient_panels']
        if (FRIENDSHIP_FIELD not in cfg or any(m[k] is not True for k in MULTI_HEALTH_FLAGS)
                or not isinstance(panels,list) or not 1 <= len(panels) <= 64):
            raise ValueError('다인 체력 연구는 우정 및 명시 가설/패널 필요')
        seen = set()
        for panel in panels:
            _shape(panel, ('doll_id','initial_hp','max_hp'))
            did = _int(panel['doll_id'],1,1000000,'아군 인형')
            maximum = _int(panel['max_hp'],1,10**9,'아군 최대 체력')
            _int(panel['initial_hp'],1,maximum,'아군 현재 체력')
            if did == 1047 or did in seen:
                raise ValueError('고유 비제공자 체력 패널 필요')
            seen.add(did)
    if FRIENDSHIP_FIELD in cfg:
        f = cfg[FRIENDSHIP_FIELD]
        _shape(f, FRIENDSHIP_FLAGS + ('provider_initial_hp',))
        if any(f[k] is not True for k in FRIENDSHIP_FLAGS):
            raise ValueError('우정 및 타리스 회복 명시 가설 필요')
        _int(f['provider_initial_hp'], 1, 10**9, '제공자 초기 체력')
    if any(cfg[k] is not True for k in OVERFLOW_FLAGS):
        raise ValueError('넘치는 보살핌 부분 연구의 명시 가설 필요')
    _int(cfg['provider_attack'], 1, 10**9, '고정 회복 공격력')
    maximum = _int(cfg['recipient_max_hp'], 1, 10**9, '수신자 최대 체력')
    _int(cfg['recipient_initial_hp'], 1, maximum, '생존 수신자 초기 체력')


def validate_overflow_template(row, rank, account):
    overflow_config(row[OVERFLOW_FIELD])
    if account or row['doll_id'] != 1047 or row['resource']['key_ids']:
        raise ValueError('넘치는 보살핌 연구는 키 없는 합성 스프링필드 필요')
    if FRIENDSHIP_FIELD in row[OVERFLOW_FIELD]:
        if TALIS_FIELD not in row:
            raise ValueError('우정 연구는 타리스 설정 필요')
        validate_friendship_pair(row[OVERFLOW_FIELD], row[TALIS_FIELD])
    casts = [a for a in row['actions'] if a['candidate']['skill_id'] == overflow_skill(rank)]
    if not casts or any(a['events'] for a in casts):
        raise ValueError('현재 돌파 어디든지 보듬길 무타격 회복 후보 필요')


def overflow_init(cfg, source, recipient, target, rank, talis_cfg=None):
    from fractions import Fraction
    from .support_springfield import OVERFLOW_OBSERVATIONS
    overflow_config(cfg)
    _, _, rate, cap = OVERFLOW_OBSERVATIONS[overflow_skill(rank)]
    state = dict(source=source, recipient=recipient, target=target,
                attack=Fraction(cfg['provider_attack']), maximum=Fraction(cfg['recipient_max_hp']),
                hp=Fraction(cfg['recipient_initial_hp']), rate=rate, cap=cap,
                rank=rank, expiry=0, record=Fraction(0), casts=[], heals=[])
    if FRIENDSHIP_FIELD in cfg:
        validate_friendship_pair(cfg,talis_cfg)
        base = Fraction(talis_cfg['provider_max_hp'])
        state['friendship'] = dict(provider_base=base, provider_maximum=base,
            provider_hp=Fraction(cfg[FRIENDSHIP_FIELD]['provider_initial_hp']),
            recipient_base=state['maximum'], expiry=0, history=[])
    return state


def _overflow_heal(state, offered):
    before = state['hp']
    state['hp'] = min(state['maximum'], before+offered)
    recovered = state['hp']-before
    return dict(exact_hp_before=str(before), exact_hp_after=str(state['hp']),
                exact_offered=str(offered), exact_recovered=str(recovered),
                exact_overflow=str(offered-recovered))


def overflow_grant(state, turn, occurrence):
    from fractions import Fraction
    offered = state['attack'] * Fraction(100 if state['rank']==0 else 130, 100)
    row = _overflow_heal(state, offered)
    state.update(expiry=turn+2, record=Fraction(0))
    state['casts'].append(occurrence)
    return dict(row, expires_before_turn=state['expiry'], exact_record_after='0',
                actual_application_confirmed=False)


def overflow_after_attack(state, turn, occurrence):
    from fractions import Fraction
    if turn >= state['expiry']:
        return None
    offered = state['attack'] * Fraction(state['rate'],1000)
    row = _overflow_heal(state, offered)
    before = state['record']
    state['record'] += Fraction(row['exact_overflow'])
    detail = dict(row, occurrence=occurrence, exact_record_before=str(before),
                  exact_record_after=str(state['record']), actual_application_confirmed=False)
    state['heals'].append(detail)
    return detail


def overflow_bonus(state, turn):
    from fractions import Fraction
    if turn >= state['expiry']:
        return Fraction(0), 0
    continuous = min(state['cap'], state['record']/(state['attack']*Fraction(15,1000)))
    return continuous, int(continuous)


def overflow_project(state, hit, turn, kind):
    if 'multi' in state:
        child = state['multi'].get(hit['attacker_id'])
        if child is None or kind not in ('tololo_attack','confirmed_hit'):
            return hit, None
        return overflow_project(child, hit, turn, 'tololo_attack')
    if kind != 'tololo_attack' or hit['attacker_id'] != state['recipient'] or hit['element'] != 'water':
        return hit, None
    continuous, bonus = overflow_bonus(state,turn)
    if not bonus:
        return hit, None
    effects = dict(hit['other_effects'])
    with localcontext() as ctx:
        ctx.prec = 256
        effects['damage_bonus_percent'] = str(_number(effects['damage_bonus_percent'],'보살핌 제외 피해')+bonus)
    return dict(hit,other_effects=effects), dict(source_unit_id=state['source'],recipient_unit_id=state['recipient'],
        exact_record=str(state['record']), exact_continuous_percent=str(continuous), bonus_percent=bonus,
        expires_before_turn=state['expiry'], actual_application_confirmed=False)


def overflow_summary(state, turn):
    continuous, bonus = overflow_bonus(state,turn)
    return dict(source_unit_id=state['source'], recipient_unit_id=state['recipient'],
                exact_hp=str(state['hp']), exact_max_hp=str(state['maximum']),
                exact_active_record=str(state['record'] if turn<state['expiry'] else 0),
                exact_continuous_percent=str(continuous), bonus_percent=bonus,
                remaining_turns=max(0,state['expiry']-turn), cast_occurrences=state['casts'],
                heals=state['heals'], actual_application_confirmed=False)


def validate_friendship_pair(cfg, talis_cfg):
    from .receipts import _int
    if talis_cfg is None:
        raise ValueError('우정 연구는 타리스 설정 필요')
    base = _int(talis_cfg['provider_max_hp'],1,10**9,'제공자 기본 최대 체력')
    _int(cfg[FRIENDSHIP_FIELD]['provider_initial_hp'],1,base,'제공자 초기 체력')


def _friendship_recipient_heal(state, offered, turn, occurrence, cause):
    from fractions import Fraction
    row = _overflow_heal(state,offered)
    before = state['record'] if turn < state['expiry'] else Fraction(0)
    active = turn < state['expiry']
    if active:
        state['record'] += Fraction(row['exact_overflow'])
    detail = dict(row, occurrence=occurrence, cause=cause,
        exact_record_before=str(before), exact_record_after=str(state['record'] if active else 0),
        overflow_buff_active=active, actual_application_confirmed=False)
    state['friendship']['history'].append(detail)
    return detail


def _friendship_provider_heal(f, offered):
    before = f['provider_hp']
    f['provider_hp'] = min(f['provider_maximum'],before+offered)
    return dict(exact_hp_before=str(before),exact_hp_after=str(f['provider_hp']),
                exact_offered=str(offered),exact_overflow=str(offered-(f['provider_hp']-before)))


def friendship_grant(state, turn, occurrence):
    from fractions import Fraction
    f = state['friendship']
    # Preserve absolute missing HP on first grant; refresh only duration.
    if not f['expiry']:
        state['hp'] += f['recipient_base']
        state['maximum'] = f['recipient_base']*2
        f['provider_hp'] += f['provider_base']
        f['provider_maximum'] = f['provider_base']*2
    f['expiry'] = turn+(3 if state['rank']>=5 else 2)
    offered = state['attack']*Fraction(100 if state['rank']<2 else 120,100)
    provider = _friendship_provider_heal(f,offered)
    recipient = _friendship_recipient_heal(state,offered,turn,occurrence,'summon_heal')
    detail = dict(event='friendship_grant',occurrence=occurrence,expires_before_turn=f['expiry'],
        exact_provider_max_hp=str(f['provider_maximum']),exact_recipient_max_hp=str(state['maximum']),
        provider_heal=provider,recipient_heal=recipient,actual_application_confirmed=False)
    f['history'].append(detail)
    return detail


def friendship_tick(state, turn, occurrence):
    f = state['friendship']
    if not f['expiry'] or turn < f['expiry']:
        return None
    f['expiry']=0
    state['maximum']=f['recipient_base']
    state['hp']=min(state['hp'],state['maximum'])
    f['provider_maximum']=f['provider_base']
    f['provider_hp']=min(f['provider_hp'],f['provider_maximum'])
    provider = _friendship_provider_heal(f,state['attack'])
    recipient = _friendship_recipient_heal(state,state['attack'],turn,occurrence,'friendship_expiry_heal')
    detail = dict(event='friendship_expire',occurrence=occurrence,provider_heal=provider,
        recipient_heal=recipient,actual_application_confirmed=False)
    f['history'].append(detail)
    return detail


def friendship_support_heal(state, rate, turn, occurrence):
    from fractions import Fraction
    return _friendship_recipient_heal(state,state['friendship']['provider_maximum']*Fraction(rate,1000),
                                      turn,occurrence,'talis_support_heal')


def friendship_summary(state, turn):
    f=state['friendship']
    return dict(exact_provider_hp=str(f['provider_hp']),exact_provider_max_hp=str(f['provider_maximum']),
        exact_recipient_hp=str(state['hp']),exact_recipient_max_hp=str(state['maximum']),
        remaining_turns=max(0,f['expiry']-turn),history=f['history'],actual_application_confirmed=False)


CYCLE_FIELD = 'springfield_action_cycle'
CYCLE_END = 'springfield_nominal_action_end'
CYCLE_FLAGS = ('assume_reviewed_gain_after_cast', 'assume_full_gauge_consumed_at_action_end',
               'assume_immediate_extra_normal_cost', 'assume_omit_other_passive_effects')


BASIC = 10470101
BASIC_FLAG = 'assume_basic_zero_gain'
SELF_HEAL_FLAG = 'assume_talis_self_heal_at_cycle_end'

def cycle_skills(rank, cfg):
    return {info_skill(rank), talis_skill(rank), overflow_skill(rank)} | ({BASIC} if cfg.get(BASIC_FLAG) is True else set())

def validate_cycle_flags(cfg):
    fields = CYCLE_FLAGS + tuple(k for k in (BASIC_FLAG, SELF_HEAL_FLAG) if k in cfg)
    _shape(cfg, fields)
    if any(cfg[k] is not True for k in fields):
        raise ValueError('스프링필드 추가 행동 명시 연구 가설 필요')


def validate_cycle_template(row, account):
    validate_cycle_flags(row[CYCLE_FIELD])
    if account or row['doll_id'] != 1047 or row['resource']['key_ids']:
        raise ValueError('추가 행동 연구는 키 없는 합성 스프링필드 필요')
    # With a reset to zero and reviewed gains <= 3, no second extra is possible.
    from .receipts import _int
    _int(row['resource']['point_cap'], 4, 1000, '추가 행동 연구 지수 상한')
    cfg = row[CYCLE_FIELD]
    if cfg.get(SELF_HEAL_FLAG) and FRIENDSHIP_FIELD not in row.get(OVERFLOW_FIELD, {}):
        raise ValueError('타리스 자기 회복 연구는 우정 체력 원장 필요')
    allowed = cycle_skills(row['rank'], cfg)
    for a in row['actions']:
        if a['candidate']['skill_id'] not in allowed:
            raise ValueError('추가 행동 연구는 검토된 스프링필드 지수 획득 스킬만 지원')
        if a['candidate']['skill_id'] == BASIC:
            if len(a['events']) != 1 or a['events'][0]['event'] != 'confirmed_hit' or (a['events'][0]['hit']['element'], a['events'][0]['hit']['attack_type'], a['events'][0]['hit']['component_index']) != ('physical', 'single', 0):
                raise ValueError('스프링필드 일반 공격은 물리 단일 타격 1개 필요')
        if any(e['event'] not in ('confirmed_hit', 'observe_active') for e in a['events']):
            raise ValueError('추가 행동 연구는 별도 지수 수급/연쇄 생략 필요')


def cycle_self_heal(overflow, talis, unit, turn, occurrence):
    from fractions import Fraction
    if not talis or talis['source'] != unit or 'friendship' not in overflow or overflow['source'] != unit:
        raise ValueError('타리스 자기 회복의 동일 제공자 체력 원장 필요')
    if turn >= talis['expiry']:
        return None
    f = overflow['friendship']
    row = _friendship_provider_heal(f, f['provider_maximum'] * Fraction(1, 5))
    detail = dict(row, event='talis_cycle_self_heal', occurrence=occurrence, actual_application_confirmed=False)
    f['history'].append(detail)
    return detail


def multi_health_init(cfg, source, recipient, target, rank, talis_cfg, roster):
    """One independent overflow record per ally, same provider HP clock."""
    overflow_config(cfg)
    if MULTI_FIELD not in talis_cfg:
        raise ValueError('다인 체력은 다인 타리스 설정 필요')
    panels = {p['doll_id']:p for p in cfg[MULTI_HEALTH_FIELD]['recipient_panels']}
    others = {u:m['doll_id'] for u,m in roster.items() if u != source}
    if set(others.values()) != set(panels) or recipient not in others:
        raise ValueError('모든 아군의 명시 체력 패널 필요')
    children = {}
    for u,did in others.items():
        p = panels[did]
        local = {k:v for k,v in cfg.items() if k != MULTI_HEALTH_FIELD}
        local.update(recipient_initial_hp=p['initial_hp'],recipient_max_hp=p['max_hp'])
        children[u] = overflow_init(local,source,u,target,rank,talis_cfg)
    return dict(source=source,target=target,recipient=recipient,multi=children,
                friendship=children[recipient]['friendship'], pending=None, generic_heals=set())


def multi_friendship(state, function, *args):
    results = {u:function(child,*args) for u,child in state['multi'].items()}
    return {u:r for u,r in results.items() if r is not None} or None


def multi_summary(state, turn):
    return dict(recipients={u:overflow_summary(child,turn) for u,child in state['multi'].items()},
                actual_application_confirmed=False)


def multi_friendship_summary(state,turn):
    return dict(recipients={u:friendship_summary(child,turn) for u,child in state['multi'].items()},
                actual_application_confirmed=False)
