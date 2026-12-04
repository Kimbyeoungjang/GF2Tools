"""Welrod / 웰로드: reviewed data only; no automatic execution."""

DOLL_ID = 1063
DOLL_NAME_EN = 'Welrod'
DOLL_NAME_KO = '웰로드'
DOLL_ROLE = 'bulwark'

KEY_EFFECTS = {206304: ((106709041, 'element_add_poison', 200, 'hit_damage', 1, '보스 대상 산성 타격'),),
 206305: ((10630905, 'release_heal', 300, 'heal_auxiliary', 1, '치료 증가'),),
 206306: ((10630906, 'fixed_dam_resist', 150, 'fixed_resist_auxiliary', 1, '받는 고정 피해 감소'),)}

PARTIAL_KEYS = (206304, 206305, 206306)

START_KEYS = (206301,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10630501: ('fixed', 4, '연합 조사'), 10630502: ('fixed', 4, '연합 조사')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10630501: 3, 10630502: 3}

HIT_GUARDS = {206304: (('element', 'not_in', (None, 'acid'), None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10630101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10630401: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 5, 1)),
    10630402: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 5, 1)),
    10630403: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 5, 1)),
    10630501: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 5, 2)),
    10630502: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 5, 2)),
    10630701: (('base_stability_argument', 'none', 5, 1),),
    10630702: (('base_stability_argument', 'none', 5, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10630101: ((), (), (), ()),
    10630401: (((0, 2, 106304011),), ((2, 2, 10630402, 1, (0, 0)),), (), ()),
    10630402: (((0, 2, 106304011),), ((2, 2, 106304021, 1, (0, 0)),), (), ()),
    10630403: (((0, 2, 106304011),), ((2, 2, 106304021, 1, (0, 0)),), (), ()),
    10630501: ((), ((0, 1, 10630501, 1, (0, 0)), (4, 1, 301300, 2, (0, 0))), (), ()),
    10630502: ((), ((0, 1, 10630502, 1, (0, 0)), (4, 1, 301300, 2, (0, 0))), (), ()),
    10630701: (((0, 2, 106307011),), (), (), ()),
    10630702: (((0, 2, 106307011),), (), (), ()),
    106304011: ((), (), (), ()),
    106307011: ((), (), (), ()),
}

# RC226: fixed field30 grant/full-removal references; activation remains observed.
BUFF_CHAIN_COMMANDS = {301300: ((0, 5, 2, 3013001, 1),),
 502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)),
 10630413: ((0, 5, 2, 106304131, 1),),
 10630414: ((1, 5, 1, 502000, 1),),
 10630712: ((0, 5, 2, 106307121, 1),),
 10630713: ((0, 5, 1, 10630702, 1),),
 10630714: ((0, 5, 1, 10630702, 3),),
 106304031: ((0, 5, 1, 1063040311, 1),),
 106304032: ((0, 5, 1, 1063040321, 1),),
 106305021: ((1, 5, 2, 1063050111, 1), (2, 5, 2, 301300, 2)),
 1063040321: ((0, 5, 1, 1063040322, 1),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_FIXED_COMMANDS = {106307111: ((0, 6, 2, 106307111, None),)}
BUFF_CHAIN_REFERENCE_COMMANDS = {10630711: ((0, 2, 106307111, ('#10630711', 0, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {3013001: ((0, 2, 301300, (1, 0, 0, -1, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10630414: ((0, 24, (10630401, 1, 1, 1, 1000, 0)),),
 1063040411: ((0, 24, (106304022, 2, 1, 1, 1000, 0)),),
 1063040412: ((0, 24, (106304025, 2, 1, 1, 1000, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {106305021: ((0, 3, ('1', 'pow', '1000', '0', '0', 'pow', '')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}

# RC247: observed HP and coefficient arithmetic. A fractional growth result
# must not be silently converted into the hidden integer buff count.
REVIEWED_COMPOUND_FORMULAS = {
    10630711: ('({0}-{1})>0?(({0}-{1})*100/{1}*1.0):0.0', ('1:max_hp,1','1:max_hp,0'), (),
        'raw_max_hp_growth_percent', ('current_max_hp','initial_max_hp'), ('actor','actor'), (), None, 'actor', ('hp_growth',)),
    10630701: ('{0}>=60?1600:(1000+{0}*10)', (), ('2:1:106307111',),
        'coefficient_permille', (), (), (9999,), (0,1,2,3), 'actor', ('welrod_coefficient',1000,10,1600)),
    10630702: ('{0}>=100?2700:(1200+{0}*15)', (), ('2:1:106307111',),
        'coefficient_permille', (), (), (9999,), (4,5,6), 'actor', ('welrod_coefficient',1200,15,2700)),
    10630907: ('({0}/{1})*1.0>=({2}/{3})*1.0?1.0:0.0', ('1:hp,1','1:max_hp,1','2:hp,1','2:max_hp,1'), (),
        'raw_hp_ratio_predicate', ('current_hp','current_max_hp','current_hp','current_max_hp'),
        ('actor','actor','target','target'), (), None, 'actor', ('hp_compare',)),
}

# RC248: Field4 references are explicit observed raw record values, never HP loss.
# expression, ordered field3, field4, field7, unit, mode, command occurrence known
REVIEWED_RECORD_FORMULAS = {
    10630402: ('{0}*150+{1}*250', ('1:max_hp,1',), ('1:Currenthurtrecord',), (), 'raw_fixed_effect_base_milli', ('linear',150,250), True),
    106304021: ('{0}*300+{1}*500', ('1:max_hp,1',), ('1:Currenthurtrecord',), (), 'raw_fixed_effect_base_milli', ('linear',300,500), True),
    10630905: ('{0}*(-1000)/1000', (), ('1:Currenthurtrecord',), (), 'raw_record_delta', ('linear',-1), True),
    106307012: ('({0}*100/{1})>60?60:({0}*100/{1})', (), ('1:Currenthurtrecord','1:Maxhurtrecord'), (), 'raw_record_ratio', ('ratio',100,60), False),
    106307022: ('({0}*200/{1})>60?60:({0}*200/{1})', (), ('1:Currenthurtrecord','1:Maxhurtrecord'), (), 'raw_record_ratio', ('ratio',200,60), False),
    106307121: ('{1}>4?(-1*{0}*0.5)*1.0:(-1*({1}*0.1*{0}))*1.0', (), ('1:Currenthurtrecord',), ('2:1:10630702',), 'raw_record_delta', ('record_reduction',), True),
    106308014: ('{0}*300', (), ('1:Currenthurtrecord',), (), 'raw_fixed_effect_base_milli', ('linear',300), True),
    1063080151: ('({0}*0.2*1.0)*1000', (), ('1:Currenthurtrecord',), (), 'raw_fixed_effect_base_milli', ('linear',200), True),
}

# RC264: opcode122 operands. Current tokens are evaluated at an explicit frame;
# the display says battle start, not a general live-cap refresh rule.
REVIEWED_COMPOUND_FORMULAS.update({
    106308011: ('700+{0}*200', (), ('2:1:10630903',), 'raw_absorption_permille',
        (), (), (1,), None, 'actor', ('linear_count',700,200)),
    106308012: ('{0}*750+{1}*1250>{2}*8000?{2}*8000:{0}*750+{1}*1250',
        ('1:pow,1','1:max_hp,1','1:max_hp,0'), (), 'raw_record_cap_milli',
        ('current_attack','current_max_hp','initial_max_hp'), ('actor','actor','actor'), (), (0,1), 'actor', ('welrod_record_cap',750,1250)),
    106308022: ('{0}*1500+{1}*2500>{2}*8000?{2}*8000:{0}*1500+{1}*2500',
        ('1:pow,1','1:max_hp,1','1:max_hp,0'), (), 'raw_record_cap_milli',
        ('current_attack','current_max_hp','initial_max_hp'), ('actor','actor','actor'), (), (2,3,4,5,6), 'actor', ('welrod_record_cap',1500,2500)),
})


def compare_absorption(rank, before, amount, observation, event=None):
    """Compare a manually observed pre-absorption hit, not HP loss.

    The capped gain is a research hypothesis. Cap is from explicitly observed
    battle-start stats; no later stat changes or inferred absorption are used.
    """
    from fractions import Fraction
    from ..combat_formula_research import _number
    from ..combat_key_effects import REVISION
    from .raw_formula_operands import calculate_formula_operands
    from .receipts import _shape
    _shape(observation, ('start_attack','start_max_hp','initial_max_hp','key_count',
                         'damage_before_absorption','confirmed_start_and_hit') +
           (('shield_order_comparison',) if isinstance(observation, dict) and 'shield_order_comparison' in observation else ()))
    if observation['confirmed_start_and_hit'] is not True:
        raise ValueError('전투 시작 능력치 및 흡수 직전 피해 관측 확인 필요')
    fid = 106308012 if rank < 2 else 106308022
    operands = dict(zip(('1:pow,1','1:max_hp,1','1:max_hp,0'),
                        (observation['start_attack'],observation['start_max_hp'],observation['initial_max_hp'])))
    cap = Fraction(calculate_formula_operands(revision=REVISION,doll_id=DOLL_ID,rank=rank,
        formula_id=fid,operands=operands,confirmed=True)['exact_raw_fraction']) / 1000
    rate = Fraction(calculate_formula_operands(revision=REVISION,doll_id=DOLL_ID,rank=rank,
        formula_id=106308011,operands={'2:1:10630903':observation['key_count']},confirmed=True)['exact_raw_fraction']) / 1000
    damage = Fraction(_number(observation['damage_before_absorption'],'흡수 직전 관측 피해'))
    if damage < 0 or any(Fraction(_number(v,'시작 능력치')) <= 0 for v in operands.values()):
        raise ValueError('양수 시작 능력치 및 음이 아닌 피해 필요')
    uncapped = damage * rate
    remaining = max(Fraction(0), cap-Fraction(before))
    gain = min(uncapped, remaining)
    result = dict(cap_formula_id=fid, rate_formula_id=106308011, exact_cap=str(cap), exact_rate=str(rate),
                exact_uncapped_gain=str(uncapped), exact_remaining_capacity=str(remaining),
                exact_nominal_gain=str(gain), exact_observed_gain=str(Fraction(amount)),
                exact_observed_minus_nominal=str(Fraction(amount)-gain), exact_match=Fraction(amount)==gain,
                cap_already_exceeded=Fraction(before)>cap, exact_nominal_unabsorbed=str(damage-gain),
                activation_confirmed=False, runtime_binding_confirmed=False, damage_scoring=False)
    if 'shield_order_comparison' in observation:
        result['shield_order_comparison'] = compare_shield_order(
            rate, remaining, amount, damage, observation['shield_order_comparison'], event)
    return result


def compare_shield_order(rate, capacity, observed_gain, observed_absorption_input, spec, event):
    """Two ordinary shield hypotheses; no bypass/other mitigation inferred."""
    from fractions import Fraction
    from ..combat_formula_research import _number
    from .receipts import _shape
    _shape(spec, ('damage_before_both', 'confirmed_no_other_mitigation'))
    if spec['confirmed_no_other_mitigation'] is not True or event is None:
        raise ValueError('보호막 및 흡수 전 피해와 추가 보정 없음의 관측 확인 필요')
    offered = Fraction(_number(spec['damage_before_both'], '보호막 및 흡수 전 피해'))
    hp = Fraction(event['before']['hp'])
    shield = Fraction(event['before']['shield'])
    observed = dict(record_gain=Fraction(observed_gain), absorption_input=Fraction(observed_absorption_input),
                    shield_loss=Fraction(event['observed_shield_consumed']), hp_loss=Fraction(event['observed_hp_lost']))
    if offered < 0 or observed['absorption_input'] > offered or observed['shield_loss'] + observed['hp_loss'] > offered:
        raise ValueError('보호막 및 흡수 전 피해 관측 범위 오류')
    candidates = {}
    for name in ('shield_first', 'absorption_first'):
        if name == 'shield_first':
            shield_loss = min(shield, offered)
            absorption_input = offered - shield_loss
            gain = min(capacity, absorption_input * rate)
        else:
            absorption_input = offered
            gain = min(capacity, offered * rate)
            shield_loss = min(shield, offered - gain)
        hp_offered = offered - gain - shield_loss
        hp_loss = min(hp, hp_offered)
        prediction = dict(record_gain=gain, absorption_input=absorption_input,
                          shield_loss=shield_loss, hp_loss=hp_loss)
        errors = {key: observed[key] - value for key, value in prediction.items()}
        candidates[name] = dict(exact_prediction={k: str(v) for k,v in prediction.items()},
                                exact_observed_minus_prediction={k: str(v) for k,v in errors.items()},
                                exact_unapplied_hp=str(hp_offered-hp_loss), exact_match=not any(errors.values()))
    return dict(exact_damage_before_both=str(offered), exact_observed={k: str(v) for k,v in observed.items()},
                candidates=candidates, distinguishable=candidates['shield_first']['exact_prediction'] !=
                candidates['absorption_first']['exact_prediction'], order_confirmed=False, damage_scoring=False)


def compare_action_end_record(before, amount, observation, event):
    """Displayed 10% record consumption; actual fixed damage remains observed."""
    from fractions import Fraction
    from ..combat_formula_research import _number
    from .receipts import _shape
    _shape(observation, ('damage_before_hp_shield_cap', 'confirmed_action_end_self_damage'))
    if observation['confirmed_action_end_self_damage'] is not True:
        raise ValueError('행동 종료 자체 고정 피해 관측 확인 필요')
    offered = Fraction(_number(observation['damage_before_hp_shield_cap'], '자체 피해 관측'))
    applied = Fraction(event['observed_hp_lost']) + Fraction(event['observed_shield_consumed'])
    if offered < applied or offered < 0:
        raise ValueError('상한 전 자체 피해와 실제 적용 피해 불일치')
    expected = Fraction(before) / 10
    consumed = Fraction(amount)
    return dict(source_opcode=122, exact_nominal_consumption=str(expected),
                exact_observed_consumption=str(consumed), exact_consumption_error=str(consumed-expected),
                exact_observed_offered=str(offered), exact_damage_error=str(offered-expected),
                exact_applied_damage=str(applied), exact_unapplied_damage=str(offered-applied),
                consumption_match=consumed==expected, offered_damage_match=offered==expected,
                activation_confirmed=False, damage_scoring=False, runtime_binding_confirmed=False)
