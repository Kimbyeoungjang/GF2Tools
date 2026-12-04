"""Florence / 플로렌스: reviewed data only; no automatic execution."""

DOLL_ID = 1064
DOLL_NAME_EN = 'Florence'
DOLL_NAME_KO = '플로렌스'
DOLL_ROLE = 'support'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = (206401,)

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
    10640101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10640401: (('attack_coefficient', 'effective_attack', 800, 2), ('base_stability_argument', 'none', 3, 3)),
    10640402: (('attack_coefficient', 'effective_attack', 800, 2), ('base_stability_argument', 'none', 3, 3)),
    10640403: (('attack_coefficient', 'effective_attack', 1000, 2), ('base_stability_argument', 'none', 3, 3)),
    10640501: (('heal_nominal', 'effective_attack', 1200, 1), ('cleanse_limit', 'none', 2, 0)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10640101: ((), (), (), ()),
    10640401: ((), ((0, 2, 10640401, 1, (0,)), (1, 2, 401031, 1, (0,))), (), ()),
    10640402: ((), ((0, 2, 10640402, 1, (0,)), (1, 2, 401031, 1, (0,))), (), ()),
    10640403: (((0, 2, 106404031),), ((0, 2, 10640402, 1, (0,)), (1, 2, 401031, 1, (0,))), (), ()),
    10640501: ((), (), (), ()),
    10640701: ((), ((2, 2, 10640701, 1, (0,)),), (), ()),
    10640702: ((), ((2, 2, 10640702, 1, (0,)),), (), ()),
    10640703: (((0, 2, 106407031),), ((4, 2, 10640702, 1, (0,)),), (), ()),
    106404031: ((), ((1, 2, 106404031, 1, (0,)),), (), ()),
    106407031: ((), ((4, 2, 10640702, 1, (0,)),), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10640701: ((2, 10640701, 5),), 10640702: ((2, 10640702, 5),), 10640703: ((4, 10640702, 5),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {106404014: ((1, 1, 910000003, (1, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {106404014: ((0, 7, (6, 1, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {1064070111: ((0, 35, ('hp', '2', 'max_hp', '0', '200')),)}
