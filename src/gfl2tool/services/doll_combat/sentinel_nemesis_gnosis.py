"""Nemesis: Gnosis / 네메시스·연광: reviewed data only; no automatic execution."""

DOLL_ID = 1075
DOLL_NAME_EN = 'Nemesis: Gnosis'
DOLL_NAME_KO = '네메시스·연광'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = (207501,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {10750401: ('spend_all', 1400, 100, 1, 107504011, 107504012, '운명 순환'),
 10750402: ('spend_all', 2000, 100, 1, 107504021, 107504012, '운명 순환')}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10750101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10750501: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10750502: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10750701: (('base_stability_argument', 'none', 2, 1),),
    10750702: (('base_stability_argument', 'none', 2, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10750101: ((), (), (), ()),
    10750401: (((0, 2, 107504011), (1, 1, 107504012)), ((0, 1, 107504011, 1, (0, 0)),), (), ()),
    10750402: (((0, 2, 107504021), (1, 1, 107504022)), ((0, 1, 107504011, 1, (0, 0)),), (), ()),
    10750501: ((), ((2, 1, 502000, 1, (0, 0)), (3, 1, 301502, 1, (0, 0))), (), ()),
    10750502: ((), ((2, 1, 502000, 1, (0, 0)), (3, 1, 301502, 1, (0, 0))), (), ()),
    10750701: ((), (), (), ()),
    10750702: ((), (), (), ()),
    107504011: ((), (), (), ()),
    107504012: ((), (), (), ()),
    107504021: ((), (), (), ()),
    107504022: ((), (), (), ()),
}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10750000: ((0, 5, 1, 10750001, 1),),
 10750002: ((0, 5, 1, 10750003, 1),),
 10750004: ((0, 5, 1, 10750005, 1),),
 10750007: ((0, 5, 1, 107500071, 1),),
 10750008: ((0, 5, 1, 107500081, 1),),
 107504020: ((0, 5, 1, 107504021, 1),),
 107505013: ((0, 5, 1, 10750501, 1),),
 107505023: ((0, 5, 1, 10750502, 1),),
 107507011: ((0, 5, 1, 1075080122, 1),),
 107507014: ((0, 5, 1, 1075070141, 1),),
 107507021: ((0, 5, 1, 1075080222, 1),),
 107507024: ((0, 5, 1, 1075070241, 1),),
 1075070141: ((0, 5, 1, 1075070142, 1),),
 1075070241: ((0, 5, 1, 1075070242, 1),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {107505031: ((0, 1, 107504033, (1, 0, 1)),),
 107505032: ((0, 1, 107504033, (1, 0, 1)),),
 107505035: ((0, 1, 107504030, (1, 0, 1)), (1, 1, 107504033, (1, 0, 1))),
 107505036: ((0, 1, 107504033, (1, 0, 1)), (1, 1, 107504030, (1, 0, 1))),
 107505037: ((0, 1, 107504033, (1, 0, 1)), (1, 1, 107504030, (1, 0, 1)))}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {107504033: ((0, 1, 107504033, (-1, -1, 0, -1, 1)),), 1075080122: ((0, 1, 1075080122, (99, -1, 0, -1, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {107504010: ((0, 7, (-6, 1, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {107507013: ((0, 3, ('1', 'max_hp', '150', '0', '0', 'pow', '')),), 107507023: ((0, 3, ('1', 'max_hp', '300', '0', '0', 'pow', '')),)}
