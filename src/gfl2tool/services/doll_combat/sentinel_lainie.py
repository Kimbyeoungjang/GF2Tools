"""Lainie / 레이니: reviewed data only; no automatic execution."""

DOLL_ID = 1058
DOLL_NAME_EN = 'Lainie'
DOLL_NAME_KO = '레이니'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {205806: ((10580906, 'crit_mult', 50, 'crit_mult', 1, '대상 방어력 0 이하'),)}

PARTIAL_KEYS = ()

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {205804: (10580904, '*2', (10580401, 10580402, 10580403), 'reset', 0, True)}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10580101: (('base_stability_argument', 'none', 2, 1),),
    10580501: (('base_stability_argument', 'none', 5, 1),),
    10580502: (('base_stability_argument', 'none', 5, 1),),
    10580503: (('base_stability_argument', 'none', 5, 1),),
    10580701: (('base_stability_argument', 'none', 3, 1),),
}

# Confirmed summon gain, full-turn upkeep; shortfall debit requires observation.
SUMMON_REPLAY = {10580401: (0, 3), 10580402: (3, 2), 10580403: (3, 2)}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10580101: ((), (), (), ()),
    10580401: ((), (), (), ()),
    10580402: ((), (), (), ()),
    10580403: ((), (), (), ()),
    10580501: ((), ((2, 2, 10580501, 1, (0,)),), (), ()),
    10580502: ((), ((2, 2, 10580501, 1, (0,)),), (), ()),
    10580503: ((), ((2, 2, 10580501, 1, (0,)),), (), ()),
    10580701: (((0, 1, 105807013), (1, 2, 105807015)), (), (), ()),
    105807013: ((), (), (), ()),
    105807015: ((), (), (), ()),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {10580423: ((0, 2, 105804232, (1, 0)),),
 10580491: ((0, 2, 10580401, (581, 0)),),
 10580492: ((0, 2, 10580401, (582, 0)),),
 10580493: ((0, 2, 10580401, (583, 0)),),
 10580494: ((0, 2, 10580401, (584, 0)),),
 10580495: ((0, 2, 10580401, (585, 0)),),
 10580496: ((0, 2, 10580401, (586, 0)),),
 10580497: ((0, 2, 10580401, (587, 0)),),
 10580801: ((0, 2, 105808012, (1, 0)),),
 10580802: ((0, 2, 105808022, (1, 0)),),
 10580813: ((0, 2, 10580811, (3, 0)),),
 105804231: ((0, 2, 10580423, (1, 0)),),
 105805014: ((0, 2, 105805015, (1, 0)),),
 105805015: ((0, 2, 105805016, (1, 0)),),
 105805024: ((0, 2, 105805025, (1, 0)),),
 105805025: ((0, 2, 105805026, (1, 0)),),
 105805321: ((0, 2, 10580802, (1, 0)),),
 105805322: ((0, 2, 105805323, (1, 0)),),
 105808013: ((0, 2, 10580801, (1, 0)),),
 105808021: ((0, 2, 10580802, (1, 0)),),
 105808111: ((0, 2, 10580811, (1, 0)),),
 105808122: ((0, 2, 10580811, (2, 0)),),
 105818011: ((0, 2, 105818012, (1, 0)),),
 105818013: ((0, 2, 105818014, (1, 0)),),
 105818015: ((0, 2, 105818016, (1, 0)),),
 105818017: ((0, 2, 105818018, (1, 0)),),
 105818031: ((0, 2, 105818033, (1, 0)),),
 105818032: ((0, 2, 105818034, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {105804232: ((0, 2, 10580423, (-1, -1, 0, -1)), (1, 2, 105804232, (-1, -1, 0, -1)))}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10580431: ((0, 7, (-3, 2, 0)),),
 10580432: ((0, 7, (-2, 2, 0)),),
 10580442: ((0, 7, (3, 2, 0)),),
 105808011: ((0, 24, (10580801, 2, 1, 1, 1000, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {10580421: ((0, 11, ('581', '4')),
            (1, 11, ('582', '4')),
            (2, 11, ('583', '4')),
            (3, 11, ('584', '4')),
            (4, 11, ('585', '4')),
            (5, 11, ('586', '4')),
            (6, 11, ('587', '4'))),
 10580422: ((0, 11, ('581', '4')),
            (1, 11, ('582', '4')),
            (2, 11, ('583', '4')),
            (3, 11, ('584', '4')),
            (4, 11, ('585', '4')),
            (5, 11, ('586', '4')),
            (6, 11, ('587', '4')))}

# RC246: preserve the raw fractional permille (no inferred rounding).
REVIEWED_ATTRIBUTE_FORMULAS = {
    10580821: ('({0}/12)>300?300:({0}/12)', '1:max_hp,0', 'raw_critical_rate_permille', 'initial_max_hp', 'actor', 1, 12, 300, (10580821,), (0,1,2)),
    10580822: ('({0}/6)>600?600:({0}/6)', '1:max_hp,0', 'raw_critical_rate_permille', 'initial_max_hp', 'actor', 1, 6, 600, (10580822,), (3,4,5,6)),
}

# RC247: reviewed raw fixed-effect-base expressions; no final damage or activation.
# The actor may be Persona; count-holder identity remains caller-selected.
REVIEWED_COMPOUND_FORMULAS = {}
for _fid, _base, _area in ((10580101,8,False),(105801011,8,False),
    (10580501,14,False),(10580503,16,False),(10580701,12,False),
    (105807011,12,False),(105805011,14,True),(105805031,16,True)):
    _counts = ('2:1:10580811','2:1:105805013','2:1:105809099') if _area else ('2:1:10580811','2:1:105809099')
    _expr = (f'({{0}}*({_base}+{{4}}*1.5-({{3}}-1)*2)*0.1d+{{1}}*{{2}}*0.1d)*1000' if _area else
             f'({{0}}*({_base}+{{3}}*1.5)*0.1d+{{1}}*{{2}}*0.1d)*1000')
    REVIEWED_COMPOUND_FORMULAS[_fid] = (_expr, ('1:pow,1','1:max_hp,0'), _counts,
        'raw_fixed_effect_base_milli', ('current_attack','initial_max_hp'), ('actor','actor'),
        (4,4,6) if _area else (4,6), None, 'source', ('lainie',_base,_area))

# RC248: separate accumulation commands; do not combine 10% and 15% implicitly.
REVIEWED_RECORD_FORMULAS = {
    105809091: ('{0}*0.1', (), ('1:Dynamicmakepostdamage',), (), 'raw_record_increment', ('fraction',1,10), True),
    105809092: ('{0}*0.15', (), ('1:Dynamicmakepostdamage',), (), 'raw_record_increment', ('fraction',3,20), True),
}

# RC255: exact opcode34 command identities, not inferred activation rules.
NAMED_RECORD_GAINS = {
    105809093: ('DmgCount', 105809091),
    105809094: ('DmgCount', 105809092),
    105809095: ('DmgCountLene', 105809091),
    105809096: ('DmgCountLene', 105809092),
}
NAMED_RECORD_RESET = (105809091, 'DmgCountLene', 105809090, 1000)

# RC256: opcode22 uses a rank selector, not a literal opcode10 model ID.
PERSONA_MODEL = 10580401
PERSONA_CASTS = (10580401, 10580402, 10580402, 10580402, 10580403, 10580403, 10580403)
PERSONA_BASIC_SKILL = 105801011
DIRECT_COMPOUND_SKILLS = {10580101: 10580101, 10580501: 10580501, 10580502: 10580501,
                          10580503: 10580503, 10580701: 10580701}


# RC257: BattleMirageData field20, selector 581+rank, confirmed source pairs.
PERSONA_ATTACK_PAIRS = tuple({
    10580101:105801011, 10580111:105801111,
    (10580501 if rank<2 else 10580502 if rank<6 else 10580503):
        (105805011 if rank<2 else 105805021 if rank<6 else 105805031),
    (10580511 if rank<2 else 10580512 if rank<6 else 10580513):
        (105805111 if rank<2 else 105805121 if rank<6 else 105805131),
    10580701:105807011, 10580711:105807111,
} for rank in range(7))
PERSONA_ATTACK_FORMULAS = {
    105801011:105801011, 105801111:105801011,
    105805011:105805011, 105805021:105805011, 105805031:105805031,
    105805111:105805011, 105805121:105805011, 105805131:105805031,
    105807011:105807011, 105807111:105807011,
}


def observed_named_release(revision, rank, observation, *, persona=False):
    """Exact opcode1 raw operand; matched reset is required by replay."""
    from fractions import Fraction
    from ..combat_formula_research import _number
    from ..combat_key_effects import REVISION
    from .receipts import _shape, _int
    _int(rank, 0, 6, '돌파')
    _shape(observation, ('formula_id', 'operands', 'confirmed'))
    _shape(observation['operands'], ('2:DmgCountLene',))
    if revision != REVISION or observation['confirmed'] is not True or observation['formula_id'] != 105809090 or type(observation['formula_id']) is not int:
        raise ValueError('레이니 누적 피해 수식 명시 관측 필요')
    before = Fraction(_number(observation['operands']['2:DmgCountLene'], '누적 피해'))
    if before < 0:
        raise ValueError('음수 누적 피해 금지')
    return dict(formula_id=105809090, exact_raw_milli=str(before*1000), exact_nominal_component=str(before),
                record_name='DmgCountLene', stat_subject='persona' if persona else 'owner',
                inheritance_confirmed=False, damage_scoring=False)


def observed_compound_component(revision, rank, skill_id, observation, *, persona=False):
    """Exact raw fixed-effect base; never a final damage estimate."""
    from fractions import Fraction
    from .receipts import _shape
    from .raw_formula_operands import calculate_formula_operands
    if skill_id == NAMED_RECORD_RESET[0]:
        return observed_named_release(revision, rank, observation, persona=persona)
    _shape(observation, ('formula_id', 'operands', 'confirmed')
           + (('damage_context',) if isinstance(observation, dict) and 'damage_context' in observation else ()))
    formula = DIRECT_COMPOUND_SKILLS.get(skill_id)
    if persona:
        from .receipts import _int
        _int(rank, 0, 6, '돌파')
        formula = PERSONA_ATTACK_FORMULAS.get(skill_id) if skill_id in PERSONA_ATTACK_PAIRS[rank].values() else None
    if formula is None or type(observation['formula_id']) is not int or observation['formula_id'] != formula:
        raise ValueError('레이니 공격 명령과 원본 수식 불일치')
    result = calculate_formula_operands(revision=revision, doll_id=DOLL_ID, rank=rank,
                formula_id=formula, operands=observation['operands'], confirmed=observation['confirmed'])
    exact = Fraction(result.get('exact_raw_fraction', result['raw_result']))
    result = dict(formula_id=formula, exact_raw_milli=str(exact), exact_nominal_component=str(exact / 1000),
                  stat_subject='persona' if persona else 'owner', inheritance_confirmed=False, damage_scoring=False)
    if persona:
        result.update(mirage_selector=581+rank, parent_skill_id=next(k for k,v in PERSONA_ATTACK_PAIRS[rank].items() if v==skill_id),
                      activation_confirmed=False)
    if 'damage_context' in observation:
        from .compound_damage_research import compare_compound_damage
        result['research_damage'] = compare_compound_damage(observation['operands']['1:pow,1'], exact/1000,
                                                             observation['damage_context'],
                                                             hp_component=Fraction(str(observation['operands']['1:max_hp,0']))
                                                             * observation['operands']['2:1:10580811']/10)
    return result


def persona_research_event(event):
    return (event.get('event') in ('lainie_hit_observed', 'mirage_observed', 'alva_counter_observed', 'makiatto_ambush_observed') or
            event.get('root_type') == 'reviewed_persona_spawn' or 'persona_observation' in event or 'alva_ally_ice_observation' in event
            or 'makiatto_direct_effects' in event)
