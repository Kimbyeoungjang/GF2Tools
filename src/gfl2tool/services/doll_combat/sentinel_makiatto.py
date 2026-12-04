"""Makiatto / 마키아토: reviewed data only; no automatic execution."""

DOLL_ID = 1034
DOLL_NAME_EN = 'Makiatto'
DOLL_NAME_KO = '마키아토'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {203406: ((103409061, 'pow', 100, 'attack_buff', 1, '전투 시작 후 최초 체력 감소 전'),),
 921034: ((103409086, 'crit_mult', 300, 'crit_mult', 1, '매복 치명 피해'),)}

PARTIAL_KEYS = (921034,)

START_KEYS = (203402,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10340701: ('fixed', 4, '프로의 수단'), 10340702: ('fixed', 4, '프로의 수단')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10340701: 2, 10340702: 2}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# (first coefficient, second coefficient, first crit damage, conditional second crit rate/damage, source buff)
SKILL_CRITICAL_CHAINS = {
    10340501: (1600, 0, 300, 0, 0, 103405012),
    10340502: (1000, 1000, 0, 1000, 800, 1034050221),
}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10340101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10340501: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 1, 1)),
    10340502: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 1, 1)),
    10340701: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 2, 1)),
    10340702: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10340101: ((), (), (), ()),
    10340401: ((), ((0, 1, 103404001, 1, (0,)), (1, 1, 10340401, 1, (0,)), (2, 2, 103404003, 1, (0,))), (), ()),
    10340402: ((), ((0, 2, 103404002, 1, (0,)), (1, 1, 10340402, 1, (0,)), (2, 2, 103404004, 1, (0,))), (), ()),
    10340403: ((), ((0, 1, 103404002, 1, (0,)), (1, 1, 10340403, 1, (0,)), (2, 1, 103404031, 1, (0,)), (3, 1, 103404032, 1, (0,)), (4, 2, 103404004, 1, (0,))), (), ()),
    10340501: ((), (), (), ()),
    10340502: (((0, 3, 103405021),), (), (), ()),
    10340701: ((), ((3, 1, 10340701, 2, (0,)), (4, 1, 910000003, 1, (0,))), (), ()),
    10340702: ((), ((3, 1, 10340702, 2, (0,)),), (), ()),
    103405021: ((), (), (), ()),
}

# Explicit hit kind to actual raw stability source; no inferred activation or amount.
DEDICATED_STABILITY_SOURCES = {'makiatto_first_hit': {10340501: 10340501, 10340502: 10340502}, 'makiatto_second_hit': {10340502: 103405021}}

# RC218: parent field17 contains only audited direct buff grants.
# No implied recipient, timing, child activation or complete damage.
DIRECT_GRANT_CASTS = {10340401: ((0, 103404001), (1, 10340401), (2, 103404003)), 10340402: ((0, 103404002), (1, 10340402), (2, 103404004)), 10340403: ((0, 103404002), (1, 10340403), (2, 103404031), (3, 103404032), (4, 103404004))}


BUFF_CHAIN_BRIDGE_COMMANDS = {330803: ((0, 1, 3308031, (1, 0)),),
 3308031: ((0, 2, 330202, (1, 0)),),
 103405011: ((0, 1, 103405012, (1, 0)),),
 103405013: ((0, 1, 1034050131, (1, 0)),),
 103405022: ((0, 1, 1034050221, (1, 0)),),
 1034040111: ((0, 1, 103404011, (2, 0)),),
 1034040112: ((0, 2, 330703, (1, 0)), (1, 2, 103404005, (1, 0))),
 1034040113: ((0, 2, 330803, (1, 0)), (1, 2, 103404005, (1, 0))),
 1034040221: ((0, 1, 103404011, (3, 0)),),
 1034040321: ((0, 1, 103404011, (4, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {330703: ((0, 5, 1, 3307031, 1),), 3307031: ((0, 5, 2, 330202, 1), (1, 6, 1, 3307031, None))}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {3308031: ((1, 1, 3308031, (-1, -1, 0, -1)),), 103404011: ((0, 1, 103404011, (-1, -1, 0, -1)),)}


AMBUSH_EVENT = 'makiatto_ambush_observed'
AMBUSH_SKILL = 103404011
AMBUSH_BY_RANK = ((10340401,2),)*2 + ((10340402,3),)*4 + ((10340403,4),)


AMBUSH_EFFECT_FIELD = 'makiatto_ambush_effects'
AMBUSH_REPLACEMENT_FIELD = 'makiatto_replacement_observation'
AMBUSH_EFFECT_IDS = frozenset((103404033, 103409084, 103409086))
AMBUSH_REPLACEMENT = 103404014


def ambush_effects(spec, rank, prior, event, turn, key_ids, active_ids):
    """Explicit pre-hit effects and optional post-hit stack observation."""
    from .receipts import _int, _shape
    _shape(spec, ('confirmed_pre_effect_inputs', 'damage_stacks', 'critical_observed',
                  'stacks_after', 'previous_stack_hit', 'key_crit_buff_id', 'boss_mark_buff_id')
           + tuple(k for k in ('passive_observed','imprint_observed','high_ground_observed','passive_target_buff_id','ice_mark_buff_id') if isinstance(spec,dict) and k in spec))
    if spec['confirmed_pre_effect_inputs'] is not True or active_ids & AMBUSH_EFFECT_IDS:
        raise ValueError('매복 효과 적용 전 입력 및 중복 없음 확인 필요')
    stacks = _int(spec['damage_stacks'], 0, 4, '매복 피해 스택')
    critical = spec['critical_observed']
    if critical is not None and type(critical) is not bool:
        raise ValueError('매복 치명 관측은 참/거짓 또는 null 필요')
    after = spec['stacks_after']
    previous = spec['previous_stack_hit']
    if rank != 6 and (stacks or after is not None or previous is not None):
        raise ValueError('6돌 매복 피해 스택 필요')
    if previous is not None:
        previous = _int(previous, 1, event['occurrence']-1, '직전 매복 스택 타격')
        candidates = [r for r in prior if r.get('makiatto_ambush') and r['unit_id']==event['unit_id'] and r['turn']==turn]
        if (not candidates or candidates[-1]['occurrence'] != previous
                or candidates[-1].get('makiatto_effect_proof', {}).get('observed_stacks_after') != stacks):
            raise ValueError('직전 동일 턴 매복 스택 관측 불일치')
    expected = None
    if after is not None:
        after = _int(after, 0, 4, '매복 후 피해 스택')
        if critical is None:
            raise ValueError('스택 변화의 치명 여부 관측 필요')
        expected = min(4, stacks + int(critical))
    for field, buff_id in (('key_crit_buff_id', 103409086), ('boss_mark_buff_id', 103409084)):
        value = spec[field]
        if value is not None and (type(value) is not int or value != buff_id or 921034 not in key_ids):
            raise ValueError('매복 도약키 장착 및 명시적 효과 명령 확인 필요')
    passive, imprint, high = (spec.get(k, False) for k in ('passive_observed','imprint_observed','high_ground_observed'))
    if any(type(v) is not bool for v in (passive, imprint, high)):
        raise ValueError('매복 패시브·각인·고지대 참/거짓 관측 필요')
    if (imprint and not {921034,92103401} <= set(key_ids)) or (high and not imprint):
        raise ValueError('매복 각인 장착 및 고지대 관측 필요')
    target_effect = passive_target_effect(rank,'ice',spec['passive_target_buff_id']) if 'passive_target_buff_id' in spec else None
    mark = ice_mark_effect(spec['ice_mark_buff_id'],'ice',key_ids) if 'ice_mark_buff_id' in spec else None
    if mark is not None and (target_effect is not None or event.get('damage_context',{}).get('weakness_count') != 0):
        raise ValueError('매복 빙결 표식의 이동 디버프 중첩 또는 약점 비교 미지원')
    if (active_ids & DIRECT_EFFECT_IDS or (target_effect is not None and active_ids & PASSIVE_TARGET_IDS)
            or (mark is not None and active_ids & ICE_MARK_IDS)):
        raise ValueError('매복 효과 중복 버프 비교 미지원')
    return dict(damage_stacks=stacks, critical_observed=critical, observed_stacks_after=after,
                nominal_stacks_after=expected, observed_minus_nominal=None if expected is None else after-expected,
                previous_stack_hit=previous, key_crit_buff_id=spec['key_crit_buff_id'],
                boss_mark_buff_id=spec['boss_mark_buff_id'],
                passive_observed=passive, imprint_observed=imprint, high_ground_observed=high,
                passive_target_effect=target_effect, ice_mark_effect=mark,
                attack_bonus_permille=300*imprint, defense_ignore_permille=300*imprint,
                crit_rate_bonus_permille=400*passive,
                damage_bonus_permille=stacks*75 + (150 if spec['boss_mark_buff_id'] is not None else 0)
                    +800*high+(target_effect['damage_bonus_permille'] if target_effect else 0)+(mark['damage_bonus_permille'] if mark else 0),
                crit_damage_bonus_permille=300*(spec['key_crit_buff_id'] is not None)+300*high-100*passive,
                runtime_activation_confirmed=False, damage_scoring=False)


def observed_ambush(event, rank, turn, prior, *, ally_ice_proof=None, key_ids=(), active_ids=frozenset()):
    """Observed pre-enemy active attack, not an automatic combat trigger."""
    from decimal import Decimal, localcontext
    from ..combat_formula_research import _number
    from .receipts import _int, _shape
    from .followup_state import state_fields
    from .observed_attack_damage import observed_attack_damage
    from .support_alva import ALLY_ICE_FIELD
    _shape(event, ('event','occurrence','unit_id','target_id','buff_id','skill_id','enemy_action_id',
                   'distance','effective_attack','activation_observed','before_enemy_active_attack','shield_effect_observed')
           + tuple(k for k in ('damage_context',ALLY_ICE_FIELD,AMBUSH_EFFECT_FIELD,AMBUSH_REPLACEMENT_FIELD) if k in event) + state_fields(event,summon=True))
    buff, limit = AMBUSH_BY_RANK[_int(rank,0,6,'돌파')]
    replacement = event.get(AMBUSH_REPLACEMENT_FIELD)
    skill, raw, stability = AMBUSH_SKILL, 900, 2
    if AMBUSH_REPLACEMENT_FIELD in event:
        _shape(replacement, ('source_skill_id', 'callback_buff_id', 'observed'))
        if (type(replacement['source_skill_id']) is not int or replacement['source_skill_id'] != 103404013
                or type(replacement['callback_buff_id']) is not int or replacement['callback_buff_id'] != 103404015
                or replacement['observed'] is not True
                or any(k in event for k in ('damage_context', ALLY_ICE_FIELD, AMBUSH_EFFECT_FIELD))):
            raise ValueError('매복 치환 경로 명시 관측 및 명목 성분 전용 입력 필요')
        skill, raw, stability = AMBUSH_REPLACEMENT, 2400, 4
    if (event['event'] != AMBUSH_EVENT or type(event['buff_id']) is not int or event['buff_id'] != buff
            or type(event['skill_id']) is not int or event['skill_id'] != skill
            or any(event[k] is not True for k in ('activation_observed','before_enemy_active_attack','shield_effect_observed'))):
        raise ValueError('현재 돌파 매복 활성 및 보호막 효과·적 액티브 공격 전 관측 필요')
    distance = _int(event['distance'],0,9,'매복 거리')
    action = _int(event['enemy_action_id'],1,10**12,'적 행동 ID')
    used = [r for r in prior if r.get('makiatto_ambush') and r['unit_id']==event['unit_id'] and r['turn']==turn]
    if len(used)>=limit or any(r['enemy_action_id']==action for r in used):
        raise ValueError('매복 턴당 상한 또는 동일 적 행동 중복')
    attack = _number(event['effective_attack'],'관측 공격력')
    if attack < 0:
        raise ValueError('관측 공격력 범위 오류')
    with localcontext() as ctx:
        ctx.prec = 256
        nominal = attack * Decimal(raw) / 1000
    result = dict(makiatto_ambush=True, occurrence=event['occurrence'], turn=turn, unit_id=event['unit_id'],
                  target_id=event['target_id'], buff_id=buff, skill_id=skill, enemy_action_id=action,
                  distance=distance, used_this_turn=len(used)+1, turn_limit=limit, raw_pow=raw,
                  effective_attack=attack, nominal_attack_component=nominal, nominal_stability_damage=stability,
                  stability_arguments=[dict(command_index=1,raw_value=stability)], element='ice' if replacement is None else None,
                  runtime_activation_confirmed=False, damage_scoring=False)
    if replacement is not None:
        result['makiatto_replacement_reference'] = dict(source_skill_id=103404013, callback_buff_id=103404015,
                                                        raw_skill_id=skill, shared_counter_buff_id=103404011)
    if AMBUSH_EFFECT_FIELD in event:
        if 'damage_context' not in event:
            raise ValueError('매복 효과 비교의 적용 전 피해 조건 필요')
        result['makiatto_effect_proof'] = ambush_effects(event[AMBUSH_EFFECT_FIELD], rank, prior, event, turn, key_ids, active_ids)
    if ALLY_ICE_FIELD in event and (ally_ice_proof is None or 'damage_context' not in event):
        raise ValueError('매복 앨바 효과의 관측 및 적용 전 피해 조건 필요')
    if 'damage_context' in event:
        context = event['damage_context']
        before = observed_attack_damage(result,attack,context)
        result['research_damage'] = before
        if 'makiatto_effect_proof' in result:
            proof = result['makiatto_effect_proof']
            with localcontext() as ctx:
                ctx.prec = 256
                projected_attack = attack * (1+Decimal(proof['attack_bonus_permille'])/1000)
                context = dict(context,
                    target_defense=_number(context['target_defense'],'방어력')*(1-Decimal(proof['defense_ignore_permille'])/1000),
                    crit_rate_percent=_number(context['crit_rate_percent'],'치명률')+Decimal(proof['crit_rate_bonus_permille'])/10,
                    damage_bonus_percent=_number(context['damage_bonus_percent'],'피해 증감')+Decimal(proof['damage_bonus_permille'])/10,
                    crit_damage_percent=_number(context['crit_damage_percent'],'치명피해')+Decimal(proof['crit_damage_bonus_permille'])/10)
                after = observed_attack_damage(result, projected_attack, context)
            result['makiatto_effect_projection'] = dict(before=before, after=after, projected_context=context, projected_attack=projected_attack)
            before = after
            result['research_damage'] = after
        if ally_ice_proof is not None:
            projected_attack = result.get('makiatto_effect_projection',{}).get('projected_attack',attack)
            with localcontext() as ctx:
                ctx.prec = 256
                projected = dict(context,
                    target_defense=_number(context['target_defense'],'방어력')*(1000-ally_ice_proof.get('leap_defense',{}).get('defense_ignore_permille',0))/1000,
                    damage_bonus_percent=_number(context['damage_bonus_percent'],'피해 증감')+Decimal(ally_ice_proof['damage_bonus_permille'])/10,
                    crit_damage_percent=_number(context['crit_damage_percent'],'치명피해')+Decimal(ally_ice_proof['crit_damage_bonus_permille'])/10)
                after = observed_attack_damage(result,projected_attack,projected)
            result['alva_ally_ice_projection'] = dict(ally_ice_proof,before=before,after=after,projected_context=projected)
            result['research_damage'] = after
    return result


DIRECT_EFFECT_FIELD = 'makiatto_direct_effects'
DIRECT_EFFECT_IDS = frozenset((103404033, 1034040331, 1034050131, 1034080132, 1034009090,
                               1034090911, 1034090921, 103409084, 103409082))
PASSIVE_TARGET_IDS = frozenset((1034080111, 1034080121, 1034080141, 1034080151,
                               1034080211, 1034080221, 1034080311, 1034080321, 1034080331))
PASSIVE_TARGET_GROUPS = ((330101, 330102), (330201, 330202))


def passive_target_effect(rank, element, buff_id):
    """Display-matched target condition; raw stability sentinel is not a formula."""
    from .receipts import _int
    rank = _int(rank, 0, 6, '돌파')
    if type(buff_id) is not int or element not in ('physical', 'ice') or not any(buff_id in g for g in PASSIVE_TARGET_GROUPS):
        raise ValueError('검토된 빙결 이동 디버프 단일 관측 필요')
    frozen = buff_id in PASSIVE_TARGET_GROUPS[1]
    upgraded = rank >= 5 and element == 'ice'
    ice_bonus = rank >= 3 and element == 'ice'
    ignore = 10 if upgraded or (frozen and ice_bonus) else 6 if frozen or ice_bonus else 4
    bonus = 300 if frozen or upgraded else 200
    return dict(target_buff_id=buff_id, passive_skill_id=10340803 if rank>=5 else 10340802 if rank>=3 else 10340801,
                displayed_stability_ignore=ignore, damage_bonus_permille=bonus,
                stability_formula_confirmed=False, damage_scoring=False)


def compare_chain_stack(proof, receipt):
    """Compare actual positive HP/shield loss with a per-hit stack observation."""
    after = proof['observed_chain_stacks_after']
    positive = receipt['observed_hp_lost'] + receipt['observed_shield_consumed'] > 0
    nominal = min(3, proof['chain_attack_stacks']+1) if positive else None
    return dict(hit_occurrence=receipt['trigger_hit'], observed_before=proof['chain_attack_stacks'],
                observed_after=after, positive_hp_or_shield_loss=positive, nominal_after=nominal,
                observed_minus_nominal=None if nominal is None else after-nominal,
                automatic_rule_confirmed=False, damage_scoring=False)


def direct_effects(spec, rank, hit, key_ids, prior, occurrence, turn):
    """Observed pre-hit scalars; imprint and terrain are never inferred."""
    from .receipts import _int, _shape
    _shape(spec, ('confirmed_pre_effect_inputs', 'damage_stacks', 'previous_stack_hit',
                  'chain_attack_stacks', 'passive_observed', 'imprint_observed',
                  'high_ground_observed', 'boss_mark_buff_id')
           + tuple(k for k in ('passive_target_buff_id', 'chain_stacks_after', 'ice_mark_buff_id') if isinstance(spec, dict) and k in spec))
    if spec['confirmed_pre_effect_inputs'] is not True:
        raise ValueError('마키아토 직접 피해 효과 적용 전 입력 확인 필요')
    rank = _int(rank, 0, 6, '돌파')
    _shape(hit['selection'], ('rank', 'skill_id'))
    if _int(hit['selection']['rank'], 0, 6, '공격 돌파') != rank:
        raise ValueError('마키아토 직접 효과 돌파 불일치')
    sid = _int(hit['selection']['skill_id'], 1, 10**10, '직접 공격 스킬')
    chain = sid in SKILL_CRITICAL_CHAINS
    if (not chain and sid not in (10340101, 10340701, 10340702)) or hit['element'] != ('ice' if chain else 'physical') or hit['attack_type'] != 'single':
        raise ValueError('마키아토 검토 직접 공격 속성 및 스킬 필요')
    stacks = _int(spec['damage_stacks'], 0, 4, '매복 피해 스택')
    attack_stacks = _int(spec['chain_attack_stacks'], 0, 3, '한파 공격력 스택')
    previous = spec['previous_stack_hit']
    if (rank != 6 and (stacks or previous is not None)) or (attack_stacks and not chain):
        raise ValueError('6돌 피해 스택 및 한파 공격력 스택 범위 오류')
    if previous is not None:
        previous = _int(previous, 1, occurrence-1, '직전 매복 스택 타격')
        candidates = [r for r in prior if r.get('makiatto_ambush') and r['unit_id']==hit['attacker_id'] and r['turn']==turn]
        if (not candidates or candidates[-1]['occurrence'] != previous
                or candidates[-1].get('makiatto_effect_proof', {}).get('observed_stacks_after') != stacks):
            raise ValueError('직전 동일 턴 매복 스택 관측 불일치')
    passive, imprint, high = (spec[k] for k in ('passive_observed', 'imprint_observed', 'high_ground_observed'))
    if any(type(v) is not bool for v in (passive, imprint, high)):
        raise ValueError('패시브·각인·고지대 활성 참/거짓 관측 필요')
    if (imprint and not {921034, 92103401} <= set(key_ids)) or (high and not imprint):
        raise ValueError('각인 장착 및 고지대 관측 필요')
    boss = spec['boss_mark_buff_id']
    if boss is not None and (type(boss) is not int or boss != 103409084 or 921034 not in key_ids):
        raise ValueError('도약키 장착 및 보스 표식 명령 관측 필요')
    target_effect = passive_target_effect(rank, hit['element'], spec['passive_target_buff_id']) if 'passive_target_buff_id' in spec else None
    mark = None
    if 'ice_mark_buff_id' in spec:
        mark = ice_mark_effect(spec['ice_mark_buff_id'], hit['element'], key_ids)
        if target_effect is not None or hit.get('weakness_count') != 0:
            raise ValueError('빙결 표식의 이동 디버프 중첩 또는 약점 배율 변경 비교 미지원')
    if 'chain_stacks_after' in spec and not chain:
        raise ValueError('한파 타격 후 스택 관측만 지원')
    after = _int(spec['chain_stacks_after'], 0, 3, '한파 타격 후 스택') if 'chain_stacks_after' in spec else None
    return dict(damage_stacks=stacks, previous_stack_hit=previous, chain_attack_stacks=attack_stacks,
                passive_target_effect=target_effect, ice_mark_effect=mark, observed_chain_stacks_after=after,
                passive_observed=passive, imprint_observed=imprint, high_ground_observed=high,
                boss_mark_buff_id=boss, attack_bonus_permille=attack_stacks*100+300*imprint,
                defense_ignore_permille=300*imprint, crit_rate_bonus_permille=400*passive,
                crit_damage_bonus_permille=300*high-100*passive,
                damage_bonus_permille=75*stacks+800*high+150*(boss is not None)+(target_effect['damage_bonus_permille'] if target_effect else 0)+(mark['damage_bonus_permille'] if mark else 0),
                runtime_activation_confirmed=False, damage_scoring=False)


# Display and CalculateData 330703/330803 agree on initial attack basis.
SHIELD_RECEIPTS = {
    10340401: (330712, 'initial_attack', 650, 600, 0, 0, 'self'),
    10340402: (330812, 'initial_attack', 800, 800, 0, 0, 'self'),
    10340403: (330812, 'initial_attack', 800, 800, 0, 0, 'self'),
}

# Independent observations: not a resource scheduler or optimizer input.
RESOURCE_OBSERVATIONS = True


def resource_observations(module, allowed, state, rank):
    """Compare isolated gauge gains, binding them to explicit cast/turn evidence.

    Before/after readings are local to each gain, not an assertion that no other
    gauge events occurred between readings. Refund display and raw command are
    separate hypotheses; neither silently replaces the observed reading.
    """
    from .receipts import _int, _shape, _events
    _shape(state, ('key_ids', 'point_cap', 'events'))
    cap = _int(state['point_cap'], 1, 1000, '관측 지수 상한')
    keys = state['key_ids']
    if (not isinstance(keys, list) or any(type(k) is not int or k not in (203401, 203403, 921034) for k in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError('검토된 처치/도약키 ID만 입력 필요')
    turn = 0
    casts = {}
    latest_shield = None
    latest_cast = None
    end_counts = {}
    used_actions = set()
    used_kills = set()
    refunded_turns = set()
    rows = []
    chain_ids = set(SKILL_CRITICAL_CHAINS) & allowed
    if 203401 in keys:
        chain_ids = {sid+10 for sid in chain_ids}
    shield_ids = set(SHIELD_RECEIPTS) & allowed
    pro_ids = {sid+(10 if 203403 in keys else 0) for sid in allowed & {10340701,10340702}}
    used_pro = set()
    for e in _events(state['events']):
        kind, n = e.get('event'), e['occurrence']
        common = ('event', 'occurrence')
        if kind == 'turn_start':
            _shape(e, common + ('turn',))
            turn = _int(e['turn'], turn+1, turn+1, '연속 관측 턴')
            continue
        if not turn:
            raise ValueError('턴 시작 관측 필요')
        if kind == 'cast':
            _shape(e, common + ('skill_id', 'spent_points'))
            sid = _int(e['skill_id'], 1, 10**10, '시전 스킬')
            if sid not in chain_ids | shield_ids:
                raise ValueError('현재 돌파의 한파 또는 보호막 시전 필요')
            casts[n] = dict(turn=turn, skill_id=sid, spent_points=_int(e['spent_points'], 0, cap, '실제 소비 지수'))
            latest_cast = n
            if sid in shield_ids:
                latest_shield = n
            continue
        if kind == 'pro_hit':
            _shape(e, common + ('skill_id',))
            sid = _int(e['skill_id'], 1, 10**10, '치환 공격')
            if sid not in pro_ids:
                raise ValueError('현재 돌파 및 고유키에 맞는 프로의 수단 필요')
            casts[n] = dict(turn=turn, skill_id=sid)
            latest_cast = n
            continue
        if kind not in ('action_end_gain', 'kill_gain', 'leap_refund', 'pro_gain'):
            raise ValueError('검토되지 않은 마키아토 지수 관측')
        extras = {'action_end_gain': ('action_id',), 'kill_gain': ('kill_observed',), 'leap_refund': (), 'pro_gain': ()}[kind]
        _shape(e, common + ('cast_occurrence', 'points_before', 'points_after', 'isolated_gain_observed') + extras)
        if e['isolated_gain_observed'] is not True:
            raise ValueError('다른 지수 변화와 분리된 관측 필요')
        ref = _int(e['cast_occurrence'], 1, n-1, '원인 시전')
        cast = casts.get(ref)
        if cast is None:
            raise ValueError('이전 원인 시전 관측 필요')
        before = _int(e['points_before'], 0, cap, '이전 지수')
        after = _int(e['points_after'], before, cap, '이후 지수')
        raw = None
        sources = []
        if kind == 'action_end_gain':
            action = _int(e['action_id'], 1, 10**12, '행동 ID')
            count = end_counts.get(ref, 0)
            if rank != 6 or ref != latest_shield or cast['skill_id'] != 10340403 or count >= 2 or action in used_actions:
                raise ValueError('6돌 보호막 이후 미사용 행동 종료 2회 이내 필요')
            used_actions.add(action)
            end_counts[ref] = count+1
            nominal, raw, source = 2, 2, 103404031
        elif kind == 'kill_gain':
            if (203401 not in keys or cast['skill_id'] not in chain_ids or cast['turn'] != turn
                    or ref != latest_cast or ref in used_kills or e['kill_observed'] is not True):
                raise ValueError('고유키 장착 및 동일 턴 미사용 한파 처치 관측 필요')
            used_kills.add(ref)
            nominal, raw, source = 1, 1, 103405111
        elif kind == 'pro_gain':
            if (cast['skill_id'] not in pro_ids or cast['turn'] != turn or ref != latest_cast or ref in used_pro):
                raise ValueError('동일 턴 미사용 프로의 수단 공격 필요')
            used_pro.add(ref)
            nominal, raw, source = 4, 4, cast['skill_id']
        else:
            if (921034 not in keys or cast['skill_id'] not in shield_ids or cast['turn'] != turn
                    or ref != latest_cast or turn in refunded_turns):
                raise ValueError('도약키 장착 및 동일 턴 보호막 시전 반환 1회 필요')
            sources = [i for i, c in casts.items() if i < ref and c['turn'] == turn and c['skill_id'] in chain_ids]
            nominal = sum(casts[i]['spent_points'] for i in sources)
            raw, source = 2, 103409088
            refunded_turns.add(turn)
        expected = min(cap, before+nominal)
        raw_after = min(cap, before+raw)
        rows.append(dict(event=kind, occurrence=n, turn=turn, cast_occurrence=ref,
                         source_buff_id=None if kind=='pro_gain' else source, refund_cast_occurrences=sources,
                         **({'source_skill_id':source} if kind=='pro_gain' else {}),
                         observed_before=before, observed_after=after, observed_gain=after-before,
                         display_nominal_gain=nominal, display_capped_after=expected,
                         observed_minus_display=after-expected, raw_command_gain=raw,
                         raw_command_capped_after=raw_after, observed_minus_raw=after-raw_after,
                         hypotheses_distinguishable=expected != raw_after,
                         raw_command_equivalence_confirmed=False,
                         runtime_activation_confirmed=False, damage_scoring=False))
    return dict(observations=rows, point_cap=cap, automatic_resource_mutation=False, damage_scoring=False)


ICE_MARK_IDS = frozenset((103409053, 103409055))


def ice_mark_effect(buff_id, element, key_ids):
    """Display-reviewed mark; weak-point formula replacement is not assumed."""
    if type(buff_id) is not int or buff_id != 103409051 or element != 'ice' or 203405 not in key_ids:
        raise ValueError('고유키 203405 장착 및 빙결 표식 관측 필요')
    return dict(target_buff_id=buff_id, damage_bonus_permille=200,
                displayed_weakness_increase_permille=300, weakness_formula_confirmed=False,
                automatic_target_selection=False, damage_scoring=False)


DEFENSIVE_OBSERVATIONS = True


def defensive_observations(module, allowed, state, rank):
    """Local, isolated stack observations and start-of-turn HP threshold.

    No damage rounding, mitigation ordering or automatic buff mutation.
    """
    from fractions import Fraction
    from ..combat_formula_research import _number
    from .receipts import _int, _shape, _events
    _shape(state, ('events',))
    rank = _int(rank,0,6,'돌파')
    buff = 10340701 if rank<4 else 10340702
    rows=[]
    for event in _events(state['events']):
        kind=event.get('event')
        if kind=='turn_start':
            _shape(event,('event','occurrence','hp','max_hp','range_buff_observed','movement_buff_observed'))
            hp, maximum = (Fraction(_number(event[k],k)) for k in ('hp','max_hp'))
            if maximum<=0 or not 0<=hp<=maximum:
                raise ValueError('턴 시작 체력 범위 오류')
            if any(type(event[k]) is not bool for k in ('range_buff_observed','movement_buff_observed')):
                raise ValueError('턴 시작 버프 참/거짓 관측 필요')
            expected=hp*5>maximum*4
            rows.append(dict(event=kind,occurrence=event['occurrence'],nominal_active=expected,
                range_buff_id=1034080131,movement_buff_id=1034080133,nominal_range_bonus=int(expected),
                nominal_movement_bonus=int(expected),observed_range=event['range_buff_observed'],
                observed_movement=event['movement_buff_observed'],matches=all(event[k]==expected for k in ('range_buff_observed','movement_buff_observed'))))
        elif kind in ('cast','damage'):
            _shape(event,('event','occurrence','buff_id','stacks_before','stacks_after','isolated_observed')+
                (('skill_id',) if kind=='cast' else ('attack_type','positive_damage_observed')))
            if type(event['buff_id']) is not int or event['buff_id']!=buff or event['isolated_observed'] is not True:
                raise ValueError('돌파별 범위 피해 감소 및 독립 관측 필요')
            before=_int(event['stacks_before'],0,3,'이전 스택')
            after=_int(event['stacks_after'],0,3,'이후 스택')
            if kind=='cast':
                if type(event['skill_id']) is not int or event['skill_id']!=buff or buff not in allowed:
                    raise ValueError('현재 돌파 프로의 수단 시전 필요')
                expected=min(3,before+2)
                reduction=None
            else:
                if event['attack_type'] not in ('single','area') or type(event['positive_damage_observed']) is not bool:
                    raise ValueError('범위/단일 피해 및 양수 피해 관측 필요')
                aoe=event['attack_type']=='area'
                expected=None if aoe and not event['positive_damage_observed'] else max(0,before-1) if aoe else before
                reduction=250*(before if rank>=4 else int(before>0)) if aoe else 0
            rows.append(dict(event=kind,occurrence=event['occurrence'],buff_id=buff,observed_before=before,
                observed_after=after,nominal_after=expected,observed_minus_nominal=None if expected is None else after-expected,
                nominal_pre_hit_reduction_permille=reduction))
        else:
            raise ValueError('검토된 방어 관측 종류 필요')
    return dict(observations=rows,automatic_buff_mutation=False,damage_scoring=False)

# RC276: explicitly observed imprint and key mechanics only.
IMPRINT_OBSERVATIONS = True
KEY_OBSERVATIONS = True

PRO_OBSERVATIONS = True

ICE_OBSERVATIONS = True

SEQUENCE_OBSERVATIONS = True
