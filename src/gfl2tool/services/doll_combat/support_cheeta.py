"""Cheeta / 치타: reviewed data only; no automatic execution."""

DOLL_ID = 1024
DOLL_NAME_EN = 'Cheeta'
DOLL_NAME_KO = '치타'
DOLL_ROLE = 'support'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = (202401,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {921024: (10240908, '*2', (10240401, 10240402, 10240403), 'reduce', 2, False)}

SKILL_GAINS = {10240401: ('per_ally', 1, '깜짝 상자'), 10240402: ('per_ally', 1, '깜짝 상자'), 10240403: ('per_ally', 2, '깜짝 상자')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10240401: 2, 10240402: 3, 10240403: 3}
# Caller must confirm these direct grant recipients equal eligible gain recipients.
SKILL_GAIN_RECIPIENT_GRANTS = {10240401: (0, 310203), 10240402: (0, 310203), 10240403: (0, 310203)}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10240101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10240501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 4, 1)),
    10240502: (('attack_coefficient', 'effective_attack', 1400, 0), ('base_stability_argument', 'none', 4, 1)),
    10240701: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10240702: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10240101: ((), (), (), ()),
    10240401: (((0, 2, 102404011),), ((0, 2, 310203, 1, (0,)), (3, 2, 102404011, 1, (0,))), (), ()),
    10240402: (((0, 2, 102404021),), ((0, 2, 310203, 1, (0,)), (2, 1, 10240401, 2, (0,))), (), ()),
    10240403: (((0, 2, 102404031),), ((0, 2, 310203, 1, (0,)), (2, 1, 10240401, 2, (0,))), (), ()),
    10240501: ((), (), (), ()),
    10240502: ((), (), (), ()),
    10240701: ((), (), (), ()),
    10240702: ((), (), (), ()),
    102404011: ((), ((0, 2, 310202, 1, (0,)),), (), ()),
    102404021: ((), ((0, 2, 310202, 1, (0,)),), (), ()),
    102404031: ((), ((0, 2, 310202, 1, (0,)),), (), ()),
}

# Work 10: reviewed rank-bound direct buff field26 attack reference.
# Not a support activation, range, count, or resource rule.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_skill', 10240401, 102404011, 102404012, 800),
    (1, 'rank_skill', 10240402, 102404011, 102404012, 800),
    (6, 'rank_skill', 10240403, 102404011, 102404012, 800),
)


BUFF_CHAIN_BRIDGE_COMMANDS = {102405011: ((0, 1, 102405012, (1, 0)),), 102407011: ((0, 2, 302001, (1, 0)),)}
