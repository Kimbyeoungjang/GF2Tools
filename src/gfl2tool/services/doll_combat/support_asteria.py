"""Asteria / 아스테리아: reviewed data only; no automatic execution."""

DOLL_ID = 1080
DOLL_NAME_EN = 'Asteria'
DOLL_NAME_KO = '아스테리아'
DOLL_ROLE = 'support'

KEY_EFFECTS = {208001: ((10800901, 'element_add_physics', 100, 'ally_damage_auxiliary', 1, '아군 턴 외 물리 피해'),),
 208005: ((10800905, 'hit_damage', 50, 'hit_damage', 6, '죄와 벌 서로 다른 적 공격 누적'),),
 208006: ((10800906, 'hit_damage', 800, 'hit_damage', 1, '레일건 저지먼트 패러데우스 대상'),)}

PARTIAL_KEYS = (208001, 208005, 208006)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10800101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10800401: (('attack_coefficient', 'effective_attack', 2400, 3), ('base_stability_argument', 'none', 5, 4)),
    10800402: (('attack_coefficient', 'effective_attack', 3000, 4), ('base_stability_argument', 'none', 5, 5)),
    10800403: (('base_stability_argument', 'none', 5, 5),),
    10800701: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10800702: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10800101: ((), (), (), ()),
    10800401: ((), ((0, 2, 10800401, 1, (0, 0)), (1, 2, 10800411, 1, (0, 0)), (2, 2, 252203, 1, (0, 0))), (), ()),
    10800402: ((), ((0, 2, 10800402, 1, (0, 0)), (1, 2, 10800412, 1, (0, 0)), (2, 2, 10800432, 1, (0, 0)), (3, 2, 252203, 1, (0, 0))), (), ()),
    10800403: ((), ((0, 2, 10800402, 1, (0, 0)), (1, 2, 10800432, 1, (0, 0)), (2, 2, 10800412, 1, (0, 0)), (3, 2, 252303, 1, (0, 0))), (), ()),
    10800501: (((0, 2, 10800511),), (), ((0, 10800501, True, (0,)),), ()),
    10800502: (((0, 2, 10800511),), (), ((0, 10800501, True, (0,)),), ()),
    10800511: ((), ((0, 2, 10800511, 1, (0, 0)),), (), ()),
    10800701: (((0, 2, 10800711),), ((2, 2, 253202, 1, (0, 0)), (3, 1, 10800701, 1, (0, 0))), (), ()),
    10800702: (((0, 2, 10800711),), ((2, 2, 253202, 1, (0, 0)), (3, 1, 10800701, 1, (0, 0)), (4, 0, 401041, 1, (0, 0))), (), ()),
    10800711: ((), ((0, 1, 10800701, 2, (0, 0)),), (), ()),
    10800811: ((), ((0, 2, 10800811, 1, (0, 0)),), (), ()),
}

# RC221: opcode13 raw operand, not an inferred activation or skill call.
OPCODE13_CASTS = {10800501: (0, 10800501), 10800502: (0, 10800501)}

# RC225: reviewed extra-slot direct command operands; not activation rules.
EXTRA_SLOT_EFFECTS = {
    10800811: ((0, 5, 10800811),),
}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10800721: ((1, 5, 2, 108007212, 1),),
 10800890: ((0, 5, 2, 10800891, 1),),
 10800892: ((0, 5, 1, 10800893, 1),),
 108004134: ((0, 5, 2, 108004135, 1),),
 108005211: ((0, 5, 2, 10800501, 1),),
 108005212: ((0, 5, 2, 10800521, 1),),
 108005221: ((0, 5, 2, 10800501, 1), (1, 5, 2, 10800502, 1), (2, 5, 2, 10800702, 1)),
 108007211: ((0, 5, 2, 10800501, 1),),
 108007213: ((0, 5, 1, 10800721, 1),),
 108007221: ((0, 5, 2, 10800501, 1), (1, 5, 2, 10800702, 1)),
 108008211: ((0, 5, 2, 10800801, 1),),
 108008213: ((0, 5, 2, 108008215, 1), (1, 5, 2, 108008214, 1)),
 108008221: ((0, 5, 2, 10800802, 1),),
 108008223: ((0, 5, 2, 108008225, 1), (1, 5, 2, 108008224, 1)),
 108008231: ((0, 5, 2, 10800803, 1),),
 108008233: ((0, 5, 2, 108008235, 1), (1, 5, 2, 108008234, 1), (2, 5, 2, 108008236, 1)),
 108008236: ((0, 6, 2, 108018021, None),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {108005211: ((2, 24, (10800501, 2, 1, 1, 1000, 0)),),
 108005221: ((4, 24, (10800501, 2, 1, 1, 1000, 0)),),
 108007211: ((2, 24, (10800501, 2, 1, 1, 1000, 0)),),
 108007221: ((3, 24, (10800501, 2, 1, 1, 1000, 0)),),
 108008212: ((0, 7, (1, 2, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {10800721: ((0, 17, ('600', '1', '1', '', '0')),),
 108005211: ((1, 49, ('2', '10800501|10800811')),),
 108005221: ((3, 49, ('2', '10800501|10800811')),),
 108007211: ((1, 49, ('2', '10800501|10800811')),),
 108007221: ((2, 49, ('2', '10800501|10800811')),)}

# RC245: explicit nominal attribute formulas, not active damage modifiers.
# expression, token, unit, basis, role, numerator, denominator, cap, source buffs, contextual rank restriction
REVIEWED_ATTRIBUTE_FORMULAS = {10800702: ('{0}*3*0.1',
            '1:crit_mult,0',
            'raw_critical_damage_permille',
            'initial_raw_critical_damage_permille',
            'source',
            3,
            10,
            None,
            (108005012, 108005013),
            None)}

# RC249: pinned Field4 command arguments, not confirmed runtime effects.
REVIEWED_RECORD_FORMULAS = {
    10800422: ('{0}*1*100', (), ('2:Dynamicpostdamage',), (), 'raw_opcode1_fixed_effect_base', ('linear', 100), True),
}
