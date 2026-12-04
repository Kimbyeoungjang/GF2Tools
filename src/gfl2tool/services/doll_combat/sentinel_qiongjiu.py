"""Qiongjiu / 경구: reviewed data only; no automatic execution."""

DOLL_ID = 1027
DOLL_NAME_EN = 'Qiongjiu'
DOLL_NAME_KO = '경구'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = (202701,)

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

# Base support-attack receipts; leap-key conversion, recipient buffs excluded.
SUPPORT_REPLAY = {
    'passive_by_rank': (10270801, 10270801, 10270801, 10270802, 10270802, 10270802, 10270803),
    'attack_skill_id': 102701011, 'coefficient': 900, 'stability': 2,
    'base_limit': 3, 'full_ultimate_extra': 1,
    'ultimate_ids': (10270401, 10270402, 10270403),
    'point_gain': 1, 'source_buff_id': 102708013,
}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10270101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10270501: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
    10270502: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10270101: ((), (), (), ()),
    10270401: ((), ((0, 1, 10270503, 3, (0,)),), (), ()),
    10270402: ((), ((0, 1, 10270503, 3, (0,)), (1, 1, 10270402, 1, (0,))), (), ()),
    10270403: ((), ((0, 1, 10270503, 3, (0,)), (1, 1, 10270402, 1, (0,))), (), ()),
    10270501: ((), ((2, 1, 10270501, 1, (0,)),), (), ()),
    10270502: ((), ((2, 1, 10270501, 1, (0,)),), (), ()),
    10270701: ((), (), (), ()),
    10270702: ((), (), (), ()),
}

# Explicit hit kind to actual raw stability source; no inferred activation or amount.
DEDICATED_STABILITY_SOURCES = {'qiongjiu_support': {102701011: 102701011}, 'qiongjiu_support_if_available': {102701011: 102701011}}


BUFF_CHAIN_BRIDGE_COMMANDS = {10270403: ((0, 1, 102704030, (1, 0)), (1, 2, 102704030, (1, 0))),
 10270500: ((0, 2, 102705001, (1, 0)),),
 10270502: ((0, 1, 102705021, (1, 0)),),
 102705020: ((0, 2, 10270502, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10270502: ((1, 1, 10270502, (1, 0, 0, 0)),), 102704030: ((0, 2, 102704030, (-1, -1, 0, -1)),)}
