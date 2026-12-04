"""Cheyanne / 샤이엔: reviewed data only; no automatic execution."""

DOLL_ID = 1070
DOLL_NAME_EN = 'Cheyanne'
DOLL_NAME_KO = '샤이엔'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {207005: ((10700915, 'hit_damage', 100, 'hit_damage', 1, '지정 효과 대상 공격'),)}

PARTIAL_KEYS = (207005,)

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
    10700101: (('base_stability_argument', 'none', 2, 1),),
    10700401: (('attack_coefficient', 'effective_attack', 2000, 2), ('base_stability_argument', 'none', 5, 3)),
    10700402: (('attack_coefficient', 'effective_attack', 2800, 2), ('base_stability_argument', 'none', 5, 3)),
    10700403: (('base_stability_argument', 'none', 5, 3),),
    10700701: (('base_stability_argument', 'none', 3, 2),),
    10700702: (('base_stability_argument', 'none', 3, 2),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10700101: ((), (), (), ()),
    10700401: (((0, 1, 10700411), (1, 1, 10700421)), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700402: (((0, 1, 10700412), (1, 1, 10700422)), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700403: (((0, 1, 10700413), (1, 1, 10700423)), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700411: ((), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700412: ((), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700413: ((), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700421: ((), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700422: ((), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700423: ((), ((0, 2, 10700801, 100, (0, 0)), (1, 1, 10700401, ('formula', 10700401), (0, 0))), (), ()),
    10700501: ((), ((4, 2, 10700501, 1, (0, 0)), (5, 2, 10700531, 1, (0, 0))), (), ()),
    10700502: ((), ((4, 2, 10700501, 1, (0, 0)), (5, 2, 10700531, 1, (0, 0))), (), ()),
    10700701: ((), ((0, 2, 10700701, 1, (0, 0)),), (), ()),
    10700702: ((), ((0, 2, 10700702, 1, (0, 0)),), (), ()),
}

# Literal formula arithmetic over confirmed source arguments, not automatic acquisition.
BUFF_QUANTITY_FORMULAS = {10700401: (0, (1, 1), ('1:1:10700701', '1:1:10700702'))}

# RC222: only exact numeric buff commands are replayed; other commands remain unresolved.
PARTIAL_BUFF_CASTS = {10700501: ((0, 107005001, 6),
            (1, 107005002, 6),
            (2, 107005003, 6),
            (3, 10700501, 6),
            (4, 10700501, 5),
            (5, 10700531, 5)),
 10700502: ((0, 107005002, 6),
            (1, 107005001, 6),
            (2, 107005003, 6),
            (3, 10700501, 6),
            (4, 10700501, 5),
            (5, 10700531, 5))}
PARTIAL_UNRESOLVED_OPCODES = {10700501: (19,), 10700502: (19,)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10700551: ((0, 5, 2, 10700561, 1),),
 10700561: ((0, 6, 2, 10700511, None),
            (1, 6, 2, 10700551, None),
            (2, 6, 2, 10700561, None),
            (3, 6, 2, 10700512, None)),
 107004321: ((0, 5, 2, 10700432, 1),),
 107004331: ((0, 5, 1, 10700433, 1),),
 107005221: ((0, 5, 2, 10700522, 1),),
 107008013: ((0, 5, 2, 107008014, 1),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {10700511: ((0, 12, ('10700501', '1')),), 10700512: ((0, 12, ('10700501', '2')),)}

# RC245: explicit nominal attribute formulas, not active damage modifiers.
# expression, token, unit, basis, role, numerator, denominator, cap, source buffs, contextual rank restriction
REVIEWED_ATTRIBUTE_FORMULAS = {10700501: ('{0}*3*0.1d',
            '2:max_hp,0',
            'fixed_max_hp_raw',
            'initial_max_hp',
            'recipient',
            3,
            10,
            None,
            (10700501,),
            None)}
