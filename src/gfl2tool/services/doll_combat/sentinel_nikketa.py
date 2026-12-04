"""Nikketa / 니키타: reviewed data only; no automatic execution."""

DOLL_ID = 1055
DOLL_NAME_EN = 'Nikketa'
DOLL_NAME_KO = '니키타'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = ()

KEY_EVENTS = {205501: ('confirmed_normal_or_single_skill_gain', 1, 'confirmed_occurrence'),
 921055: ('confirmed_kulich_attack_gain', 1, 'confirmed_occurrence')}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10550701: ('fixed', 2, '모진 질책'), 10550702: ('fixed', 2, '모진 질책')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10550701: 4, 10550702: 3}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10550101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10550401: (('base_stability_argument', 'none', 2, 2),),
    10550402: (('base_stability_argument', 'none', 2, 2),),
    10550403: (('base_stability_argument', 'none', 2, 2),),
    10550501: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10550502: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 5, 1)),
    10550503: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 5, 1)),
    10550701: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10550702: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10550101: ((), (), (), ()),
    10550401: (((0, 1, 105504012), (1, 3, 105504011)), ((0, 1, 105504011, 1, (0, 0)),), (), ()),
    10550402: (((0, 1, 105504022), (1, 3, 105504021)), ((0, 1, 105504011, 1, (0, 0)),), (), ()),
    10550403: (((0, 1, 105504032), (1, 3, 105504031)), ((0, 1, 105504031, 1, (0, 0)),), (), ()),
    10550501: (((0, 2, 105505011), (1, 2, 105505012), (2, 2, 105505013)), (), (), ()),
    10550502: (((0, 2, 105505011), (1, 2, 105505012), (2, 2, 105505013), (3, 2, 105505021)), (), (), ()),
    10550503: (((0, 2, 105505031), (1, 2, 105505012), (2, 2, 105505013), (3, 2, 105505021)), (), (), ()),
    10550701: ((), ((2, 1, 910000020, 1, (0,)), (3, 1, 502000, 1, (0,)), (5, 1, 910000003, 1, (0,))), (), ()),
    10550702: ((), ((2, 1, 503000, 1, (0,)), (4, 1, 910000003, 1, (0,))), (), ()),
    105504011: ((), (), (), ()),
    105504012: ((), ((0, 1, 105504011, 1, (0, 0)),), (), ()),
    105504021: ((), (), (), ()),
    105504022: ((), ((0, 1, 105504011, 1, (0, 0)),), (), ()),
    105504031: ((), (), (), ()),
    105504032: ((), ((0, 1, 105504031, 1, (0, 0)),), (), ()),
    105505011: ((), (), (), ()),
    105505012: ((), (), (), ()),
    105505013: ((), ((1, 1, 910000003, 1, (0,)),), (), ()),
    105505021: ((), (), (), ()),
    105505031: ((), (), (), ()),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {105504021: ((0, 2, 105504025, (1, 0)),), 105504025: ((0, 2, 10550402, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {105504025: ((1, 2, 105504025, (-1, -1, 0, -1)),)}

BUFF_CHAIN_STABILITY_COMMANDS = {10550402: ((0, 2, ('2', '0', '0', '')),)}
