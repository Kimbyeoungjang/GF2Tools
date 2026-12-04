"""Centaureissi / 센타우레이시: reviewed data only; no automatic execution."""

DOLL_ID = 1028
DOLL_NAME_EN = 'Centaureissi'
DOLL_NAME_KO = '센타우레이시'
DOLL_ROLE = 'support'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = (202801,)

KEY_EVENTS = {921028: ('confirmed_fire_support_gain', 1, 'per_turn')}

TURN_LIMITS = {921028: 1}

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
    10280101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10280401: (('heal_nominal', 'effective_attack', 1000, 0), ('cleanse_limit', 'none', 2, 1)),
    10280402: (('heal_nominal', 'effective_attack', 1000, 0), ('cleanse_limit', 'none', 3, 1)),
    10280403: (('heal_nominal', 'effective_attack', 1000, 0), ('cleanse_limit', 'none', 3, 1)),
    10280501: (('base_stability_argument', 'none', 6, 1),),
    10280502: (('base_stability_argument', 'none', 6, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10280101: ((), (), (), ()),
    10280401: (((0, 2, 102804012),), ((4, 2, 310301, 1, (0,)),), (), ()),
    10280402: (((0, 2, 102804012),), ((6, 2, 310301, 1, (0,)),), (), ()),
    10280403: (((0, 2, 102804032),), ((6, 2, 310301, 1, (0,)),), (), ()),
    10280501: ((), (), (), ()),
    10280502: ((), (), (), ()),
    10280701: (((0, 2, 102807012),), (), (), ()),
    10280702: (((0, 2, 102807012), (1, 1, 102807022)), (), (), ()),
    102804012: ((), (), (), ()),
    102804032: ((), (), (), ()),
    102807012: ((), (), (), ()),
    102807022: ((), (), (), ()),
}

# Work 10: reviewed rank-bound direct buff field26 attack reference.
# Not a support activation, range, count, or resource rule.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10280801, 102808011, 102808011, 800),
    (1, 'rank_upgrade', 10280802, 102808011, 102808011, 800),
    (2, 'rank_upgrade', 10280803, 102808011, 102808011, 800),
)

# RC223: parent heal, no inferred recipients or child activation.
DIRECT_RECEIPTS.update({10280701: (('heal_nominal', 'effective_attack', 1500, 0),), 10280702: (('heal_nominal', 'effective_attack', 1500, 0),)})


BUFF_CHAIN_BRIDGE_COMMANDS = {311001: ((0, 2, 310301, (1, 0)),),
 102805011: ((0, 1, 1028050111, (1, 0)),),
 102805012: ((0, 1, 1028050121, (1, 0)),),
 102805013: ((0, 1, 310301, (1, 0)),),
 102805021: ((0, 1, 311001, (1, 0)), (1, 1, 311002, (1, 0))),
 102807021: ((0, 1, 102807022, (1, 0)),),
 102807022: ((0, 2, 102807023, (1, 0)),),
 102807121: ((0, 1, 102807122, (1, 0)),),
 102807122: ((0, 2, 102807123, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {310301: ((0, 6, 2, 310301, None),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {311001: ((1, 2, 311001, (-1, -1, 0, -1)),),
 102807022: ((1, 2, 102807022, (-1, -1, 0, -1)),),
 102807122: ((1, 2, 102807122, (-1, -1, 0, -1)),)}
