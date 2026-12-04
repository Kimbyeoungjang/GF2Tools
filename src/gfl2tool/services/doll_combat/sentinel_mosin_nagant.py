"""Mosin-Nagant / 모신나강: reviewed data only; no automatic execution."""

DOLL_ID = 1033
DOLL_NAME_EN = 'Mosin-Nagant'
DOLL_NAME_KO = '모신나강'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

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
    10330101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10330401: (('attack_coefficient', 'effective_attack', 1800, 0), ('base_stability_argument', 'none', 4, 1)),
    10330402: (('attack_coefficient', 'effective_attack', 1800, 0), ('base_stability_argument', 'none', 4, 1)),
    10330403: (('attack_coefficient', 'effective_attack', 1800, 0), ('base_stability_argument', 'none', 4, 1)),
    10330501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10330502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10330101: ((), (), (), ()),
    10330401: ((), (), (), ()),
    10330402: ((), (), (), ()),
    10330403: ((), (), (), ()),
    10330501: ((), (), (), ()),
    10330502: ((), (), (), ()),
    10330701: ((), ((0, 1, 103307018, 1, (0,)), (1, 1, 103307011, 1, (0,)), (2, 1, 502000, 1, (0,)), (3, 1, 103307013, 1, (0,)), (4, 1, 103307015, 1, (0,)), (5, 1, 910000020, 1, (0,))), (), ()),
    10330702: ((), ((0, 1, 103307018, 1, (0,)), (1, 1, 103307021, 1, (0,)), (2, 1, 502000, 1, (0,)), (3, 1, 910000020, 1, (0,)), (4, 1, 103307023, 1, (0,)), (5, 1, 103307015, 1, (0,))), (), ()),
}

# RC184: reviewed field26 direct attack component, explicit ally-hit observation only.
# Static conditions resemble reviewed ally-linked callbacks; actual activation is not inferred.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10330801, 10330801, 103308011, 800),
    (4, 'rank_upgrade', 10330802, 10330802, 103308021, 800),
    (6, 'rank_upgrade', 10330803, 10330803, 103308033, 800),
)

# RC218: parent field17 contains only audited direct buff grants.
# No implied recipient, timing, child activation or complete damage.
DIRECT_GRANT_CASTS = {10330701: ((0, 103307018), (1, 103307011), (2, 502000), (3, 103307013), (4, 103307015), (5, 910000020)), 10330702: ((0, 103307018), (1, 103307021), (2, 502000), (3, 910000020), (4, 103307023), (5, 103307015))}


BUFF_CHAIN_BRIDGE_COMMANDS = {103304011: ((0, 2, 103304012, (1, 0)),),
 103304012: ((0, 2, 350501, (1, 0)),),
 103304021: ((0, 1, 103304022, (1, 0)), (1, 1, 103304024, (1, 0))),
 103304022: ((0, 1, 103304023, (1, 0)),),
 103305011: ((0, 2, 350801, (1, 0)),),
 103305021: ((0, 1, 910000103, (1, 0)), (1, 1, 103305023, (1, 0)))}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {350801: ((0, 5, 2, 350501, 1),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {103304012: ((1, 2, 103304012, (-1, -1, 0, -1)),),
 103304023: ((0, 1, 103304022, (-1, -1, 0, -1)),),
 103304031: ((1, 1, 103304024, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {103304031: ((0, 7, ('#10330403', 1, 0)),), 103305023: ((0, 7, (1, 1, 0)),)}
