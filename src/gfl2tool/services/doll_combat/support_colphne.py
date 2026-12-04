"""Colphne / 콜펜: reviewed data only; no automatic execution."""

DOLL_ID = 1009
DOLL_NAME_EN = 'Colphne'
DOLL_NAME_KO = '콜펜'
DOLL_ROLE = 'support'

KEY_EFFECTS = {200904: ((100909021, 'pow', 100, 'attack_buff', 1, '자신 체력 80% 초과'),),
 200906: ((100909041, 'accept_heal', 200, 'heal_auxiliary', 1, '체력 50% 미만 대상 액티브 치료'),)}

PARTIAL_KEYS = (200904, 200906)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10090501: ('fixed', 1, '긴급 구호'), 10090502: ('fixed', 1, '긴급 구호')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10090501: 3, 10090502: 3}

HIT_GUARDS = {200904: (('hp_permille', 'le', 800, 1000),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10090101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10090401: (('heal_nominal', 'effective_attack', 1400, 1), ('stability_recovery', 'none', 4, 0), ('cleanse_limit', 'none', 2, 2)),
    10090402: (('heal_nominal', 'effective_attack', 1500, 1), ('stability_recovery', 'none', 4, 0), ('cleanse_limit', 'none', 2, 2)),
    10090403: (('heal_nominal', 'effective_attack', 1500, 1), ('stability_recovery', 'none', 5, 0), ('cleanse_limit', 'none', 2, 2)),
    10090501: (('heal_nominal', 'effective_attack', 1000, 0),),
    10090502: (('heal_nominal', 'effective_attack', 1000, 0),),
    10090701: (('base_stability_argument', 'none', 4, 1),),
    10090702: (('base_stability_argument', 'none', 4, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10090101: ((), (), (), ()),
    10090401: ((), (), (), ()),
    10090402: ((), (), (), ()),
    10090403: ((), (), (), ()),
    10090501: ((), ((1, 2, 301801, 1, (0,)), (2, 2, 301701, 1, (0,)), (4, 1, 910000003, 1, (0,))), (), ()),
    10090502: ((), ((1, 2, 301801, 1, (0,)), (2, 2, 301701, 1, (0,)), (4, 1, 910000003, 1, (0,))), (), ()),
    10090701: ((), (), (), ()),
    10090702: ((), ((2, 1, 100907021, 1, (0,)),), (), ()),
}

# Work 10: reviewed rank-bound direct buff field26 attack reference.
# Not a support activation, range, count, or resource rule.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10090801, 100908016, 100908012, 800),
    (3, 'rank_upgrade', 10090802, 100908016, 100908012, 800),
    (5, 'rank_upgrade', 10090803, 100908016, 100908012, 800),
)

# RC199: opt-in predicate projection from observed pre-hit state, not automatic game callbacks.
OBSERVED_KEY_PREDICATES = {200904: (100909021, 'self_hp_above_80')}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {100905021: ((0, 19, ('2', '102', '1', '1', '0')),), 100905022: ((0, 19, ('2', '103', '1', '1', '0')),)}
