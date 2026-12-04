"""Explicit, bounded character receipts; no game event inference or target selection."""
from decimal import Decimal, localcontext
from ..combat_replay_limits import replay_event_limit
from ..combat_formula_research import _number
from ..combat_scenarios import _hit, _panel, _EFFECTS


def _shape(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError('고유 이벤트 입력 항목 오류')


def _int(value, lo, hi, label):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f'{label}: {lo}~{hi} 정수 필요')
    return value


def _bool(value):
    if type(value) is not bool:
        raise ValueError('명시적 발동 확인 필요')
    return value


def _events(events, *, _prefix_count=0, _last=0):
    if not isinstance(events, list) or _prefix_count + len(events) > replay_event_limit():
        raise ValueError(f'이벤트 0~{replay_event_limit()}개 필요')
    last = _last
    for row in events:
        if not isinstance(row, dict):
            raise ValueError('이벤트 형식 오류')
        last = _int(row.get('occurrence'), last+1, 1000000, '고유 이벤트 번호')
        yield row


def potential_replay(module, allowed, state, rank, *, _previous=None):
    _shape(state, ('initial_points', 'initial_stacks', 'events'))
    rule = module.POTENTIAL_REPLAY
    # The source start instruction adds six; do not extrapolate to modified caps.
    cap = 6
    points = _int(state['initial_points'], 0, cap, '기본 지수')
    stacks = _int(state['initial_stacks'], 0, rule['stack_cap'], '확인된 스택')
    rows = []
    start_seen = False
    pending = False
    if _previous is not None:
        points, stacks = _previous['points'], _previous['stacks']
        pending = _previous['extra_action_pending']
        rows = list(_previous['events'])
    for event in _events(state['events'], _prefix_count=len(rows),
                         _last=rows[-1]['occurrence'] if rows else 0):
        kind = event.get('event')
        before = points
        gain = buffs = consumed = 0
        bonus = None
        element = None
        granted = False
        coefficient = None
        if kind == 'confirmed_battle_start':
            _shape(event, ('event', 'occurrence'))
            if rows or start_seen:
                raise ValueError('전투 시작은 첫 이벤트 1회만 가능')
            start_seen = True
            gain = rule['start_gain']
        elif kind == 'confirmed_action_start':
            _shape(event, ('event', 'occurrence', 'extra_action'))
            extra = _bool(event['extra_action'])
            if extra != pending:
                raise ValueError('확인된 추가 행동과 대기 상태 불일치')
            pending = False
            buffs = points // rule['buff_divisor']
        elif kind == 'confirmed_ally_water_damage':
            _shape(event, ('event', 'occurrence'))
            stacks = min(rule['stack_cap'], stacks+1)
        elif kind == 'confirmed_attack_end':
            _shape(event, ('event', 'occurrence', 'skill_id', 'own_buff_count', 'weakness_hit', 'target_killed', 'other_confirmed_gain'))
            if pending:
                raise ValueError('추가 행동 시작 확인 전에 다음 공격 종료 불가')
            sid = event['skill_id']
            if type(sid) is not int or sid not in allowed:
                raise ValueError('현재 돌파의 기본 스킬 필요')
            count = _int(event['own_buff_count'], 0, 64, '공격 시 확인된 버프 수')
            weakness = _bool(event['weakness_hit'])
            killed = _bool(event['target_killed'])
            gain = _int(event['other_confirmed_gain'], 0, 64, '이미 계산된 스킬 효과를 제외한 별도 확인 획득량')
            if sid in module.SKILL_RECAST_RULES:
                coefficient = 1800
                element = 'water'
                _, _, threshold, bonus_permille, _, _ = module.SKILL_RECAST_RULES[sid]
                bonus = bonus_permille//10 if count >= threshold else 0
                gain += int(sid == 10250403 and killed)
            elif sid == 10250101 and module.DOLL_ID == 1025:
                coefficient = 800
                element = 'physical'
            elif sid in rule['skill_gains']:
                coefficient = 1300
                mode, amount, upgraded = rule['skill_gains'][sid]
                if mode == 'weakness':
                    gain += amount if weakness else 0
                    element = 'water'
                else:
                    gain += amount if count >= 2 else 0
                    gain += int(upgraded and count >= 3)
                    bonus = 20 if count >= 2 else 0
                    element = 'water' if upgraded and count >= 3 else 'physical'
        else:
            raise ValueError('검토되지 않은 토로로 이벤트')
        overflow = max(0, points+gain-cap)
        points = min(cap, points+gain)
        if kind == 'confirmed_attack_end' and points == cap:
            consumed, points, pending, granted = points, 0, True, True
        rate = Decimal(rule['crit_per_stack_permille'][rank]*stacks)/10
        rows.append(dict(event=kind, occurrence=event['occurrence'], points_before=before, points_after=points,
                         nominal_gain=gain, overflow=overflow, consumed=consumed, extra_action_granted=granted,
                         random_buff_count=buffs, stacks=stacks, displayed_crit_rate_pp=rate,
                         displayed_crit_damage_pp=rate, skill_displayed_damage_bonus_percent=bonus,
                         skill_displayed_element=element,
                         raw_coefficient=coefficient))
    return dict(points=points, point_cap=cap, stacks=stacks, extra_action_pending=pending,
                passive_skill_id=rule['passive_by_rank'][rank], events=rows,
                limitations='base cap only; no leap keys, actual random buffs, stack consumption, attack bonus snapshot or automatic action execution')


def support_replay(module, allowed, state, rank, *, _previous=None):
    _shape(state, ('events',))
    rule = module.SUPPORT_REPLAY
    turn = 0
    used = 0
    limit = rule['base_limit']
    extra_seen = False
    rows = []
    point_gain = 0
    if _previous is not None:
        turn, used, limit = (_previous[k] for k in ('turn', 'used', 'limit'))
        extra_seen = limit > rule['base_limit']
        rows = list(_previous['events'])
        point_gain = _previous['nominal_point_gain']
    for event in _events(state['events'], _prefix_count=len(rows),
                         _last=rows[-1]['occurrence'] if rows else 0):
        kind = event.get('event')
        if kind == 'confirmed_turn_start':
            _shape(event, ('event', 'occurrence', 'turn'))
            turn = _int(event['turn'], turn+1, 1000000, '확인된 턴 번호')
            used, limit, extra_seen = 0, rule['base_limit'], False
        elif not turn:
            raise ValueError('먼저 확인된 턴 시작 필요')
        elif kind == 'confirmed_ultimate':
            _shape(event, ('event', 'occurrence', 'skill_id', 'full_potential'))
            sid = event['skill_id']
            if type(sid) is not int or sid not in allowed or sid not in rule['ultimate_ids']:
                raise ValueError('현재 돌파의 추격 제압 필요')
            if _bool(event['full_potential']):
                if extra_seen:
                    raise ValueError('복수 추가 횟수 중첩 미검증')
                limit += rule['full_ultimate_extra']
                extra_seen = True
        elif kind == 'confirmed_support_attack':
            _shape(event, ('event', 'occurrence', 'ally_single_damage', 'in_range'))
            if not _bool(event['ally_single_damage']) or not _bool(event['in_range']):
                raise ValueError('아군 단일 피해 및 사거리 확인 필요')
            if used >= limit:
                raise ValueError('확인된 지원 공격 횟수 초과')
            used += 1
        else:
            raise ValueError('검토되지 않은 경구 이벤트')
        support = kind == 'confirmed_support_attack'
        point_gain += rule['point_gain'] if support else 0
        rows.append(dict(event=kind, occurrence=event['occurrence'], turn=turn, used=used, limit=limit,
                         remaining=limit-used, attack_skill_id=rule['attack_skill_id'] if support else None,
                         raw_coefficient=rule['coefficient'] if support else 0,
                         nominal_stability_damage=rule['stability'] if support else 0,
                         nominal_point_gain=rule['point_gain'] if support else 0))
    return dict(passive_skill_id=rule['passive_by_rank'][rank], turn=turn, used=used, limit=limit,
                events=rows, nominal_point_gain=point_gain,
                limitations='base support receipts only; no leap-key conversion, support amplification damage, target debuff, actual hit resolution or automatic trigger')


def fixed_splash(module, allowed, state, rank):
    _shape(state, ('skill_id', 'panel', 'main_hit', 'burn_debuff_confirmed', 'fixed_target_ids', 'effective_attack_at_fixed_event'))
    sid = state['skill_id']
    if type(sid) is not int or sid not in allowed or sid not in module.FIXED_SPLASH:
        raise ValueError('현재 돌파의 검토된 멜트다운 로스트 필요')
    direct, fixed, conditional, source = module.FIXED_SPLASH[sid]
    burn = _bool(state['burn_debuff_confirmed'])
    targets = state['fixed_target_ids']
    if not isinstance(targets, list) or len(targets)>63 or any(type(t) is not int or not 1<=t<=1000000 for t in targets) or len(set(targets))!=len(targets):
        raise ValueError('확인된 고정 피해 대상 ID 0~63개 필요 (중복 금지)')
    if conditional and not burn and targets:
        raise ValueError('연소계 디버프 조건 없는 고정 피해 대상')
    hit = state['main_hit']
    _shape(hit, ('target_defense','weakness_count','cover_multiplier','effects'))
    _shape(hit['effects'], _EFFECTS)
    if _number(hit['effects']['fixed_damage'], '기타 고정 피해') != 0:
        raise ValueError('고정 피해 중복 입력 금지')
    with localcontext() as ctx:
        ctx.prec = 256
        attack = _number(state['effective_attack_at_fixed_event'], '고정 피해 시점 공격력')
        if not 0 <= attack <= 1000000000:
            raise ValueError('고정 피해 시점 공격력 범위 오류')
        direct_hit = _hit(_panel(state['panel']), dict(skill_multiplier=Decimal(direct)/1000,
                          **{k:hit[k] for k in ('target_defense','weakness_count','cover_multiplier')}), hit['effects'])
        nominal = attack * Decimal(fixed)/1000
        return dict(skill_id=sid, source_buff_id=source, direct_hit=direct_hit, fixed_coefficient=Decimal(fixed)/1000,
                    fixed_targets=[dict(target_id=t, nominal_fixed_damage=nominal) for t in targets],
                    nominal_fixed_total=nominal*len(targets),
                    limitations='fixed nominal amounts only; actual rounding, fixed-damage modifiers and target selection not certified; no combined expected total')
