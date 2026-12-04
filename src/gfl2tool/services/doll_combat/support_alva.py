"""Alva / 앨바: reviewed data only; no automatic execution."""

DOLL_ID = 1065
DOLL_NAME_EN = 'Alva'
DOLL_NAME_KO = '앨바'
DOLL_ROLE = 'support'

KEY_EFFECTS = {206504: ((106509041, 'pow', 30, 'attack_buff', 6, '지정 효과 소비 누적 스택'),),
 921065: ((106509083, 'shield_effect_rate', 800, 'shield_auxiliary', 1, '자신의 보호막 부여 강화'),
          (1065080827, 'shield_armor', -150, 'ally_defense_ignore_auxiliary', 1, '지정 아군 빙결 피해'))}

PARTIAL_KEYS = (206504, 921065)

START_KEYS = ()

KEY_EVENTS = {206502: ('confirmed_battle_start_gain', 3, 'once_per_replay')}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {10650401: ('spend_all', 0, 300, 1, 106504011, 106504012, '설역의 레퀴엠'),
 10650402: ('spend_all', 0, 400, 1, 106504021, 106504012, '설역의 레퀴엠'),
 10650701: ('spend_all', 0, 150, 1, 106507011, 106507012, '서리의 메아리'),
 10650702: ('spend_all', 0, 200, 1, 106507021, 106507012, '서리의 메아리'),
 10650703: ('spend_all', 0, 200, 1, 106507021, 106507012, '서리의 메아리')}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10650101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10650501: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 2, 2)),
    10650502: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 2, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10650101: ((), (), (), ()),
    10650401: ((), (), (), ()),
    10650402: ((), (), (), ()),
    10650501: ((), ((0, 1, 10650501, 1, (0,)),), (), ()),
    10650502: ((), ((0, 1, 10650502, 1, (0,)),), (), ()),
    10650701: (((0, 2, 106507011),), (), (), ()),
    10650702: (((0, 2, 106507021),), (), (), ()),
    10650703: (((0, 2, 106507031),), (), (), ()),
    106507011: ((), (), (), ()),
    106507021: ((), (), (), ()),
    106507031: ((), (), (), ()),
}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {106507112: ((0, 5, 2, 106507113, 1),),
 106507113: ((1, 5, 1, 106507114, 1),),
 106507115: ((1, 5, 2, 106507117, 1),
             (2, 6, 2, 106507117, None),
             (3, 5, 2, 106507116, 1),
             (4, 6, 2, 106507116, None),
             (5, 5, 2, 106507215, 1),
             (6, 5, 2, 106507217, 1)),
 106507122: ((0, 5, 2, 106507113, 1),),
 106507215: ((0, 5, 2, 10520403, 1), (1, 5, 2, 106507216, 1)),
 106507216: ((0, 6, 2, 106507216, None),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {106507112: ((1, 2, 10650811, (3, 0, 0, 0, 0)),),
 106507113: ((2, 1, 106507113, (1, 0, 0, 0, 0)),),
 106507122: ((3, 2, 10650811, (3, 0, 0, 0, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {106504111: ((0, 7, (1, 2, 1)),),
 106504112: ((0, 7, ('#106504111', 1, 0)),),
 106507111: ((0, 7, ('#106507111', 1, 0)),),
 106507122: ((1, 24, (10650501, 2, 1, 1, 1000, 0)), (2, 7, (6, 2, 1)))}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {106507113: ((0, 17, ('0', '1', '1', '0')),),
 106507115: ((0, 34, ('2', 'PowCount', '#106507210', '0')),),
 106507117: ((0, 34, ('1', 'HpChange', '#106507211', '0')), (1, 34, ('1', 'HpNew', '#106507212', '0')))}

# RC245: explicit nominal attribute formulas, not active damage modifiers.
# expression, token, unit, basis, role, numerator, denominator, cap, source buffs, contextual rank restriction
REVIEWED_ATTRIBUTE_FORMULAS = {10650801: ('{0}*2000',
            '1:pow,0',
            'raw_shield_cap_scaled',
            'initial_attack',
            'source',
            2000,
            1,
            None,
            (10650801, 10650802),
            None),
 10650803: ('{0}*3000',
            '1:pow,0',
            'raw_shield_cap_scaled',
            'initial_attack',
            'source',
            3000,
            1,
            None,
            (10650803,),
            (6,))}

# RC246: explicit special-shield operand and key count; no stack rounding.
REVIEWED_SHIELD_FORMULAS = {
    10650821: ('{0}/(1000-500*{1})', (10650821,10650823)),
    10650822: ('{0}/(1000-500*{1})', (10650822,10650833)),
}

# RC249: pinned Field4 command arguments, not confirmed runtime effects.
REVIEWED_RECORD_FORMULAS = {
    106505015: ('{0}*200', (), ('1:Dynamicmakepostdamage',), (), 'raw_opcode106_fixed_effect_base', ('linear', 200), True),
    106505025: ('{0}*300', (), ('1:Dynamicmakepostdamage',), (), 'raw_opcode106_fixed_effect_base', ('linear', 300), True),
    106504122: ('{0}*200', (), ('1:Dynamicmakepostdamage',), (), 'raw_opcode106_fixed_effect_base', ('linear', 200), True),
}

# GunGradeData field4 + BattleBuffData field47/30/21, display-reviewed.
# (shield buff, damage command buff, critical command buff, damage/crit permille)
SHIELD_EFFECT_BY_RANK = tuple(
    (10650801, 106508211, None, 15, 0) if rank < 3 else
    (10650802, 106508211, 106508221, 15, 10) if rank < 6 else
    (10650803, 106508231, 106508331, 30, 20)
    for rank in range(7))


def compare_shield_effect_stacks(rank, formula_id, raw_count, proof, observation):
    """Compare explicit stack observations against rounding hypotheses, not rules."""
    from fractions import Fraction
    from math import ceil, floor
    from .receipts import _int, _shape
    _int(rank, 0, 6, '돌파')
    _shape(observation, ('observed_stacks', 'command_buff_id', 'activation_observed'))
    shield, damage, crit, damage_rate, crit_rate = SHIELD_EFFECT_BY_RANK[rank]
    command, rate = (damage, damage_rate) if formula_id == 10650821 else (crit, crit_rate)
    if (formula_id not in REVIEWED_SHIELD_FORMULAS or command is None or proof is None
            or observation['activation_observed'] is not True
            or type(observation['command_buff_id']) is not int or observation['command_buff_id'] != command
            or any(r['buff_id'] != shield for r in proof['instances'])):
        raise ValueError('현재 돌파의 특수 보호막 및 효과 스택 관측 필요')
    observed = _int(observation['observed_stacks'], 0, 1000000, '관측 효과 스택')
    raw = Fraction(raw_count)
    if not proof['instances'] and observed:
        raise ValueError('특수 보호막 없는 효과 스택 관측 불일치')
    return dict(shield_buff_id=shield, command_buff_id=command, observed_stacks=observed,
                exact_raw_count=str(raw), floor_candidate=floor(raw), ceil_candidate=ceil(raw),
                matches_floor=observed == floor(raw), matches_ceil=observed == ceil(raw),
                exact_observed_minus_raw=str(observed-raw), nominal_observed_bonus_permille=observed*rate,
                raw_bonus_per_stack_permille=rate, rounding_confirmed=False, damage_scoring=False)


# Display-reviewed conversion rates, distinct from raw opcode106 milli values.
# (minimum rank, maximum rank, raw callback, per-mille rate)
SHIELD_DAMAGE_CONVERSIONS = {
    106504122: (4, 6, 106504121, 200),
    106505015: (0, 3, 106505014, 200),
    106505025: (4, 6, 106505024, 300),
}


def compare_damage_shield(rank, buff_id, formula_id, initial_attack, before, after, offered, applied):
    """Compare observed special-shield growth against two reference candidates."""
    from fractions import Fraction
    from ..combat_formula_research import _number
    from .receipts import _int
    _int(rank, 0, 6, '돌파')
    if type(formula_id) is not int or formula_id not in SHIELD_DAMAGE_CONVERSIONS:
        raise ValueError('검토된 앨바 피해 보호막 수식 필요')
    low, high, callback, rate = SHIELD_DAMAGE_CONVERSIONS[formula_id]
    if not low <= rank <= high or buff_id != SHIELD_EFFECT_BY_RANK[rank][0]:
        raise ValueError('현재 돌파의 앨바 보호막 및 명령 필요')
    attack, old, new, offered, applied = (Fraction(_number(v, '보호막 비교')) for v in
                                        (initial_attack, before, after, offered, applied))
    if attack <= 0 or min(old, new, offered, applied) < 0 or applied > offered:
        raise ValueError('유효한 보호막 및 피해 관측 필요')
    cap = attack * (3 if rank == 6 else 2)
    remaining = max(Fraction(0), cap-old)
    delta = new-old
    candidates = {}
    for basis, value in (('offered', offered), ('applied', applied)):
        nominal = value * rate / 1000
        limited = min(nominal, remaining)
        candidates[basis] = dict(exact_damage=str(value), exact_raw_return=str(value*rate),
                                 exact_uncapped_gain=str(nominal), exact_capped_gain=str(limited),
                                 exact_observed_minus_capped=str(delta-limited), exact_match=delta==limited)
    return dict(formula_id=formula_id, callback_buff_id=callback, shield_buff_id=buff_id,
                exact_initial_attack=str(attack), exact_cap=str(cap), exact_observed_delta=str(delta),
                exact_remaining_capacity=str(remaining), observed_above_cap=new>cap, candidates=candidates,
                distinguishable=candidates['offered']['exact_capped_gain']!=candidates['applied']['exact_capped_gain'],
                conversion_order_confirmed=False, damage_scoring=False)

# Explicit command observations; opcode116 and opcode101 are not interchangeable.
SHIELD_ENHANCEMENT_COMMANDS = {106508014: (116, 300), 106508024: (116, 500), 106509083: (101, 800)}
COUNTER_EVENT = 'alva_counter_observed'
COUNTER_SKILL = 106505111
COUNTER_CALLBACK = 106505013


def enhancement_rates(observation):
    """Require explicit command evidence, never infer activation from rank or key."""
    from .receipts import _shape
    _shape(observation, ('command_buff_ids', 'activation_observed'))
    ids = observation['command_buff_ids']
    if (observation['activation_observed'] is not True or type(ids) is not list or not 1 <= len(ids) <= 2
            or any(type(i) is not int or i not in SHIELD_ENHANCEMENT_COMMANDS for i in ids)
            or len(set(ids)) != len(ids) or {106508014, 106508024} <= set(ids)):
        raise ValueError('앨바 보호막 강화 명령의 독립 활성 관측 필요')
    return [SHIELD_ENHANCEMENT_COMMANDS[i][1] for i in ids]


def compare_shield_enhancements(comparison, observation):
    """Compare two explicit stacking hypotheses, with the nominal cap applied last."""
    from fractions import Fraction
    rates = enhancement_rates(observation)
    additive = 1 + Fraction(sum(rates), 1000)
    multiplicative = Fraction(1)
    for rate in rates:
        multiplicative *= 1 + Fraction(rate, 1000)
    remaining = Fraction(comparison['exact_remaining_capacity'])
    actual = Fraction(comparison['exact_observed_delta'])
    rows = {}
    for basis, source in comparison['candidates'].items():
        nominal = Fraction(source['exact_uncapped_gain'])
        for name, factor in (('additive', additive), ('multiplicative', multiplicative)):
            uncapped = nominal * factor
            capped = min(remaining, uncapped)
            rows[basis+'_'+name] = dict(exact_factor=str(factor), exact_uncapped_gain=str(uncapped),
                                        exact_capped_gain=str(capped), exact_error=str(actual-capped),
                                        exact_match=actual==capped)
    return dict(command_buff_ids=list(observation['command_buff_ids']), rates_permille=rates,
                candidates=rows, distinguishable=len({r['exact_capped_gain'] for r in rows.values()})>1,
                stacking_confirmed=False, activation_confirmed_by_engine=False, damage_scoring=False)


def observed_counter(event, rank, turn, prior, *, shield_instances=None):
    """Display-reviewed pre-enemy-action counter, without automatic activation."""
    from decimal import Decimal, localcontext
    from .receipts import _shape, _int
    from ..combat_formula_research import _number
    from .observed_attack_damage import observed_attack_damage
    from .followup_state import state_fields
    _shape(event, ('event', 'occurrence', 'unit_id', 'target_id', 'skill_id', 'buff_id',
                   'enemy_action_id', 'distance', 'effective_attack', 'activation_observed', 'before_enemy_attack')
           + tuple(k for k in ('damage_context', 'ice_effect_observation') if k in event) + state_fields(event, summon=True))
    _int(rank, 0, 6, '돌파')
    expected = 10650501 if rank < 4 else 10650502
    if (event['event'] != COUNTER_EVENT or type(event['skill_id']) is not int or event['skill_id'] != COUNTER_SKILL
            or type(event['buff_id']) is not int or event['buff_id'] != expected
            or event['activation_observed'] is not True or event['before_enemy_attack'] is not True):
        raise ValueError('현재 돌파 앨바 반격 활성 및 적 공격 전 관측 필요')
    distance = _int(event['distance'], 0, 8, '반격 관측 거리')
    action = _int(event['enemy_action_id'], 1, 10**12, '적 행동 관측 ID')
    used = [r for r in prior if r.get('alva_counter') and r['unit_id']==event['unit_id'] and r['turn']==turn]
    if len(used)>=3 or any(r['enemy_action_id']==action for r in used):
        raise ValueError('앨바 반격 턴당 상한 또는 동일 적 행동 중복')
    attack = _number(event['effective_attack'], '관측 공격력')
    if attack < 0:
        raise ValueError('관측 공격력 범위 오류')
    with localcontext() as ctx:
        ctx.prec = 256
        component = attack * Decimal('0.6')
    result = dict(alva_counter=True, occurrence=event['occurrence'], turn=turn, unit_id=event['unit_id'],
                  target_id=event['target_id'], skill_id=COUNTER_SKILL, buff_id=expected, callback_buff_id=COUNTER_CALLBACK,
                  enemy_action_id=action, distance=distance, used_this_turn=len(used)+1, turn_limit=3,
                  raw_pow=600, nominal_attack_component=component, effective_attack=attack, nominal_stability_damage=4,
                  stability_arguments=[dict(command_index=1, raw_value=4)], element='ice', conversion_formula_id=106505015 if rank<4 else 106505025,
                  runtime_activation_confirmed=False, damage_scoring=False)
    if 'ice_effect_observation' in event:
        if 'damage_context' not in event:
            raise ValueError('앨바 효과 적용 전 피해 입력 필요')
        projection = project_counter_ice_effects(result, rank, event['damage_context'],
                                                 event['ice_effect_observation'], shield_instances)
        result['ice_effect_projection'] = projection
        result['research_damage'] = projection['after']
    elif 'damage_context' in event:
        result['research_damage'] = observed_attack_damage(result, attack, event['damage_context'])
    return result


# Reviewed Field21 operands: not inferred from positive aggregate enemy shields.
ICE_SHIELD_TARGET_COMMAND = 106505012
ICE_VULNERABILITY_COMMANDS = {106507212: 200, 106507216: 200, 106507232: 400}


def project_counter_ice_effects(receipt, rank, context, observation, shield_instances):
    """Opt-in pre-effect research inputs, with a snapshot of actual own shields.

    Explicit command activation is required. Observed stacks are not replaced
    by a rounding hypothesis, and ordinary shield amounts never count.
    """
    from decimal import Decimal, localcontext
    from .receipts import _shape
    from ..combat_formula_research import _number
    from .observed_attack_damage import observed_attack_damage
    _shape(observation, ('confirmed_pre_effect_inputs', 'target_shield_type_observed',
                         'target_command_buff_id', 'self_crit_command_buff_id', 'vulnerability_command_buff_id')
           + (('shield_stacks',) if 'shield_stacks' in observation else ()))
    target = observation['target_shield_type_observed']
    command = observation['target_command_buff_id']
    critical = observation['self_crit_command_buff_id']
    vulnerability = observation['vulnerability_command_buff_id']
    if (observation['confirmed_pre_effect_inputs'] is not True or type(target) is not bool
            or (command is not None and (type(command) is not int or command != ICE_SHIELD_TARGET_COMMAND or not target))
            or (critical is not None and (type(critical) is not int or critical != (106505014 if rank < 4 else 106505024)))
            or (vulnerability is not None and (type(vulnerability) is not int or vulnerability not in ICE_VULNERABILITY_COMMANDS))):
        raise ValueError('앨바 빙결 효과 활성 명령 및 중복 없는 입력 확인 필요')
    damage_rate = (200 if command is not None else 0) + ICE_VULNERABILITY_COMMANDS.get(vulnerability, 0)
    crit_rate = 200 if critical is not None else 0
    crit_damage = 0
    stack_proof = None
    if 'shield_stacks' in observation:
        stack_proof = observed_shield_stack_proof(rank, receipt['unit_id'], observation['shield_stacks'], shield_instances)
        damage_rate += stack_proof['damage_stacks']['nominal_observed_bonus_permille']
        if stack_proof['crit_stacks'] is not None:
            crit_damage = stack_proof['crit_stacks']['nominal_observed_bonus_permille']
    attack = receipt['effective_attack']
    before = observed_attack_damage(receipt, attack, context)
    with localcontext() as ctx:
        ctx.prec = 256
        projected = dict(context,
            damage_bonus_percent=_number(context['damage_bonus_percent'], '피해 증감') + Decimal(damage_rate)/10,
            crit_rate_percent=_number(context['crit_rate_percent'], '치명률') + Decimal(crit_rate)/10,
            crit_damage_percent=_number(context['crit_damage_percent'], '치명피해') + Decimal(crit_damage)/10)
        after = observed_attack_damage(receipt, attack, projected)
    return dict(before=before, after=after, projected_context=projected, damage_bonus_permille=damage_rate,
                crit_rate_bonus_permille=crit_rate, crit_damage_bonus_permille=crit_damage,
                target_shield_type_observed=target, target_command_buff_id=command,
                self_crit_command_buff_id=critical, vulnerability_command_buff_id=vulnerability,
                shield_stack_proof=stack_proof, activation_confirmed_by_engine=False,
                stacking_confirmed=False, damage_scoring=False)


def compare_counter_stability(receipt):
    """Compare a literal four-point command with the observed gauge, not HP."""
    change, = receipt['observed_changes']
    before, after = change['before'], change['after']
    raw = receipt['nominal_receipt']['raw_value']
    nominal = min(raw, before['current'])
    observed = before['current'] - after['current']
    return dict(raw_stability_damage=raw, nominal_clamped_damage=nominal,
                observed_stability_damage=observed, observed_minus_nominal=observed-nominal,
                exact_match=observed==nominal, observed_broken_before=before['broken'],
                observed_broken_after=after['broken'], nominal_after=max(0,before['current']-raw),
                break_rule_confirmed=False, damage_scoring=False)


ALLY_ICE_FIELD = 'alva_ally_ice_observation'


def observed_shield_stack_proof(rank, provider_id, spec, shield_instances):
    """Bind the shield amount to its actual recipient and source separately."""
    from fractions import Fraction
    from .receipts import _int, _shape
    _shape(spec, ('key_count', 'damage_stacks', 'crit_stacks', 'confirmed_mapping'))
    if shield_instances is None or spec['confirmed_mapping'] is not True:
        raise ValueError('수신자의 개별 보호막 원장 연결 필요')
    key = _int(spec['key_count'], 0, 1, '도약키 참조 카운트')
    shield, damage, crit, _, _ = SHIELD_EFFECT_BY_RANK[rank]
    selected = [dict(r) for r in shield_instances.values() if r['buff_id'] in {v[0] for v in SHIELD_EFFECT_BY_RANK}]
    if any(r['source_id'] != provider_id or r['buff_id'] != shield for r in selected) or len(selected) > 1:
        raise ValueError('제공자의 현재 돌파 단일 혹한 보호막 관측 필요')
    total = sum((Fraction(r['amount']) for r in selected), Fraction(0))
    raw = total / (1000-500*key)
    proof = dict(instances=selected)
    stacks = compare_shield_effect_stacks(rank, 10650821, raw, proof,
                dict(observed_stacks=spec['damage_stacks'], command_buff_id=damage, activation_observed=True))
    crit_stacks = None
    if crit is not None:
        crit_stacks = compare_shield_effect_stacks(rank, 10650822, raw, proof,
                    dict(observed_stacks=spec['crit_stacks'], command_buff_id=crit, activation_observed=True))
    elif spec['crit_stacks'] is not None:
        raise ValueError('현재 돌파에 없는 혹한 보호막 치명피해 효과')
    return dict(instances=selected, exact_shield=str(total), key_count=key,
                       damage_stacks=stacks, crit_stacks=crit_stacks)


def observed_ally_ice_effects(observation, hit, roster, allies, shield_instances):
    """One explicit live Alva provider, one observed allied ice component."""
    from .receipts import _int, _shape
    _shape(observation, ('provider_id', 'provider_buff_id', 'confirmed_pre_effect_inputs',
                         'target_shield_type_observed', 'target_command_buff_id', 'vulnerability_command_buff_id')
           + (('shield_stacks',) if 'shield_stacks' in observation else ()))
    provider = _int(observation['provider_id'], 1, 1000000, '앨바 제공자')
    recipient = hit['attacker_id']
    if (provider == recipient or provider not in roster or roster[provider]['doll_id'] != 1065
            or any(u not in allies or not allies[u]['hp'] for u in (provider, recipient))
            or hit['element'] != 'ice' or observation['confirmed_pre_effect_inputs'] is not True):
        raise ValueError('생존 앨바와 별도 생존 아군의 빙결 타격 및 중복 없는 입력 필요')
    rank = roster[provider]['rank']
    parent = 10650501 if rank < 4 else 10650502
    target = observation['target_shield_type_observed']
    command = observation['target_command_buff_id']
    vulnerability = observation['vulnerability_command_buff_id']
    if (type(observation['provider_buff_id']) is not int or observation['provider_buff_id'] != parent
            or type(target) is not bool
            or (command is not None and (type(command) is not int or command != ICE_SHIELD_TARGET_COMMAND or not target))
            or (vulnerability is not None and (type(vulnerability) is not int or vulnerability not in ICE_VULNERABILITY_COMMANDS))):
        raise ValueError('현재 돌파의 앨바 빙결 효과 명령 관측 필요')
    rate = (200 if command is not None else 0) + ICE_VULNERABILITY_COMMANDS.get(vulnerability, 0)
    critical = 0
    proof = None
    if 'shield_stacks' in observation:
        proof = observed_shield_stack_proof(rank, provider, observation['shield_stacks'], shield_instances)
        rate += proof['damage_stacks']['nominal_observed_bonus_permille']
        if proof['crit_stacks'] is not None:
            critical = proof['crit_stacks']['nominal_observed_bonus_permille']
    return dict(provider_id=provider, provider_rank=rank, provider_buff_id=parent, recipient_id=recipient,
                target_id=hit['target_id'], target_shield_type_observed=target, target_command_buff_id=command,
                vulnerability_command_buff_id=vulnerability, shield_stack_proof=proof,
                damage_bonus_permille=rate, crit_damage_bonus_permille=critical, crit_rate_bonus_permille=0,
                activation_confirmed_by_engine=False, stacking_confirmed=False, damage_scoring=False)


def ally_ice_overlap_ids(proof):
    """Conservative exclusion of equivalent buff families already projected."""
    ids = set()
    if proof['target_command_buff_id'] is not None:
        ids.update((10650501, 10650502, 106505011, ICE_SHIELD_TARGET_COMMAND))
    if proof['vulnerability_command_buff_id'] is not None:
        ids.update(ICE_VULNERABILITY_COMMANDS)
    if proof['shield_stack_proof'] is not None:
        ids.update((10650801, 10650802, 10650803, 10650821, 10650822, 10650823, 10650833,
                    106508211, 106508221, 106508231, 106508331))
    return ids


def compare_ally_ice_observation(projection, receipt):
    """Compare each reachable critical branch without inventing the first roll."""
    from .compound_damage_research import compare_observation
    if 'conditional_critical_branches' not in projection:
        result = compare_observation(projection['after'], receipt)
        result['before_effect_comparison'] = compare_observation(projection['before'], receipt)
        return result
    branches = projection['conditional_critical_branches']
    sides = {}
    for side, branch in branches.items():
        p = branch['first_critical_probability']
        comparisons = []
        for first_critical, probability, key in ((False, 1-p, 'if_first_normal'), (True, p, 'if_first_critical')):
            if probability == 0:
                continue
            result = compare_observation(branch[key], receipt)
            second_probability = branch[key+'_probability']
            result.update(first_critical=first_critical, first_branch_probability=probability,
                          second_critical_probability=second_probability,
                          possible_second_outcomes=[flag for flag, chance in ((False, 1-second_probability), (True, second_probability)) if chance > 0])
            comparisons.append(result)
        sides[side] = comparisons
    return dict(hit_occurrence=receipt['trigger_hit'], unit_id=receipt['unit_id'], target_id=receipt['target_id'],
                observed_damage_offered=receipt['observed_damage_offered'], conditional_critical=True,
                first_critical_observed=None, branch_comparisons=sides['after'],
                before_effect_branch_comparisons=sides['before'], model=projection['after'], damage_scoring=False)

# Explicit observed ultimate comparisons, not an automatic cast.
ULTIMATE_OBSERVATIONS = True
