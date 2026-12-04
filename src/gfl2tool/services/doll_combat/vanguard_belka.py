"""Belka / 비욜카: reviewed data only; no automatic execution."""

DOLL_ID = 1045
DOLL_NAME_EN = 'Belka'
DOLL_NAME_KO = '비욜카'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {921045: ((104509083, 'crit_mult', 50, 'crit_mult', 5, '폴짝 다람쥐의 확인된 필드 효과 수'),)}

PARTIAL_KEYS = (921045,)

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
    10450101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 1, 1)),
    10450401: (('base_stability_argument', 'none', 3, 1),),
    10450402: (('base_stability_argument', 'none', 3, 1),),
    10450403: (('base_stability_argument', 'none', 3, 1),),
    10450501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 2, 1)),
    10450502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 4, 1)),
    10450701: (('base_stability_argument', 'none', 2, 1),),
    10450702: (('base_stability_argument', 'none', 2, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10450101: ((), (), (), ()),
    10450401: ((), ((2, 2, 350801, 1, (0,)), (3, 1, 10450401, 1, (0,)), (4, 1, 104504012, 1, (0,))), (), ()),
    10450402: ((), ((2, 2, 350801, 1, (0,)), (3, 1, 10450402, 1, (0,)), (4, 1, 104504012, 1, (0,)), (5, 2, 104504021, 1, (0,)), (6, 1, 104507011, 1, (0,)), (7, 1, 104507012, 1, (0,)), (8, 1, 104504022, 1, (0,))), (), ()),
    10450403: ((), ((2, 2, 350801, 1, (0,)), (3, 1, 10450403, 1, (0,)), (4, 1, 104504031, 1, (0,)), (5, 2, 104504021, 1, (0,)), (6, 1, 104507011, 1, (0,)), (7, 1, 104507012, 1, (0,)), (8, 1, 104504032, 1, (0,))), (), ()),
    10450501: ((), ((2, 1, 104505011, 1, (0,)),), (), ()),
    10450502: ((), ((2, 1, 104505011, 1, (0,)),), (), ()),
    10450701: ((), ((2, 1, 104507011, 1, (0,)), (3, 1, 104507012, 1, (0,)), (4, 1, 104507014, 1, (0,))), (), ()),
    10450702: ((), ((2, 1, 104507011, 1, (0,)), (3, 1, 104507012, 1, (0,)), (4, 1, 104507014, 1, (0,))), (), ()),
    104505012: ((), (), ((0, 3, False, ()),), ()),
}

# RC225: reviewed extra-slot direct command operands; not activation rules.
EXTRA_SLOT_EFFECTS = {
    104505012: ((0, 13, 3),),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {10450502: ((0, 1, 104505021, (1, 0)),),
 104504033: ((0, 1, 1045040331, (1, 0)),),
 104505012: ((0, 1, 1045050121, (1, 0)),),
 104505013: ((0, 1, 1045050121, (5, 0)),),
 104505022: ((0, 1, 1045050221, (1, 0)),),
 104505023: ((0, 1, 1045050221, (5, 0)),),
 104507013: ((0, 1, 104507131, (1, 0)),),
 104507021: ((0, 1, 1045070211, (1, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10450501: ((0, 7, (1, 1, 0)),)}
