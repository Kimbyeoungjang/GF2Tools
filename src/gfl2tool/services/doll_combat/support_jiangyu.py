"""Jiangyu / 강우: reviewed data only; no automatic execution."""

DOLL_ID = 1035
DOLL_NAME_EN = 'Jiangyu'
DOLL_NAME_KO = '강우'
DOLL_ROLE = 'support'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10050701: ('fixed', 2, '질풍신뢰'), 10050702: ('fixed', 2, '질풍신뢰'), 10050703: ('fixed', 2, '질풍신뢰')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10050701: 2, 10050702: 2, 10050703: 2}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10050401: (('attack_coefficient', 'effective_attack', 1300, 1), ('base_stability_argument', 'none', 4, 2)),
    10050402: (('attack_coefficient', 'effective_attack', 1300, 1), ('base_stability_argument', 'none', 4, 2)),
    10050501: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 5, 1)),
    10050502: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 5, 1)),
    10050701: (('attack_coefficient', 'effective_attack', 1100, 0), ('base_stability_argument', 'none', 3, 1)),
    10050702: (('attack_coefficient', 'effective_attack', 1400, 0), ('base_stability_argument', 'none', 3, 1)),
    10050703: (('attack_coefficient', 'effective_attack', 1400, 0), ('base_stability_argument', 'none', 3, 1)),
    10350101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10050401: (((0, 2, 100504012),), ((0, 1, 10050001, 2, (0,)), (4, 1, 910000003, 1, (0,))), (), ()),
    10050402: (((0, 2, 100504022),), ((0, 1, 10050001, 2, (0,)), (4, 1, 910000003, 1, (0,))), (), ()),
    10050501: (((0, 2, 100505013),), (), (), ()),
    10050502: (((0, 2, 100505013),), (), (), ()),
    10050701: ((), ((3, 1, 910000003, 1, (0,)),), (), ()),
    10050702: ((), ((3, 1, 910000003, 1, (0,)),), (), ()),
    10050703: (((0, 1, 100507032), (1, 2, 100507033)), ((3, 1, 910000003, 1, (0,)),), (), ()),
    10350101: ((), (), (), ()),
    100504012: ((), ((0, 2, 351803, 1, (0,)),), (), ()),
    100504022: ((), ((0, 2, 351803, 1, (0,)),), (), ()),
    100505013: ((), (), (), ()),
    100507032: ((), ((3, 1, 910000003, 1, (0,)),), (), ()),
    100507033: ((), (), (), ()),
}

# Work 10: reviewed rank-bound direct buff field26 attack reference.
# Not a support activation, range, count, or resource rule.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10050801, 100508014, 100501011, 450),
    (1, 'rank_upgrade', 10050802, 100508024, 100501013, 450),
    (6, 'rank_upgrade', 10050803, 100508024, 100501013, 450),
)


BUFF_CHAIN_BRIDGE_COMMANDS = {10050001: ((1, 1, 10050003, (1, 0)),),
 100505022: ((0, 1, 201203, (1, 0)),),
 100507011: ((0, 1, 10050001, (1, 0)),),
 100507021: ((1, 2, 102709041, (1, 0)),),
 100507023: ((0, 2, 100507024, (1, 0)),),
 100507031: ((1, 2, 102709041, (1, 0)),),
 100507033: ((1, 2, 102709041, (1, 0)),),
 1005050121: ((0, 2, 100505013, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10050003: ((0, 1, 10050001, (-1, -1, 0, -1)), (1, 1, 10050003, (-1, -1, 0, -1))),
 100505013: ((1, 2, 100505013, (-1, -1, 0, -1)),)}

BUFF_CHAIN_STABILITY_COMMANDS = {10050001: ((0, 2, ('#10050001', '0', '1', '', '0')),),
 100505012: ((0, 2, ('5', '0', '0', '', '0')),),
 100505021: ((0, 2, ('5', '0', '1', '', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {100505013: ((0, 17, ('600', '1', '1', '0')),)}

# RC233: observed removal target list; no inferred selector or quantity.
BUFF_CHAIN_EXTENDED_REMOVALS = {100507021: ((0, 6, ('2', '', '-1', '-1', '9', '1')),),
 100507031: ((0, 6, ('2', '', '-1', '-1', '9', '2')),),
 100507033: ((0, 6, ('2', '', '-1', '-1', '9', '2')),)}
