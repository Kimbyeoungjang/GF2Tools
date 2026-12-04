"""Sharkry / 샤크리: reviewed data only; no automatic execution."""

DOLL_ID = 1022
DOLL_NAME_EN = 'Sharkry'
DOLL_NAME_KO = '샤크리'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = (202201,)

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
    10220101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10220501: (('attack_coefficient', 'effective_attack', 1400, 3), ('base_stability_argument', 'none', 3, 4)),
    10220502: (('attack_coefficient', 'effective_attack', 1400, 3), ('base_stability_argument', 'none', 3, 4)),
    10220701: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
    10220702: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10220101: ((), (), (), ()),
    10220401: ((), ((1, 1, 502000, 1, (0,)), (2, 1, 1022040123, 1, (0,))), (), ()),
    10220402: ((), ((1, 1, 502000, 1, (0,)), (2, 1, 1022040123, 1, (0,)), (3, 2, 205101, 1, (0,))), (), ()),
    10220403: ((), ((1, 1, 502000, 1, (0,)), (2, 1, 1022040123, 1, (0,)), (3, 2, 205101, 1, (0,))), (), ()),
    10220501: ((), ((0, 2, 910000019, 1, (0,)), (1, 2, 310401, 1, (0,))), (), ()),
    10220502: ((), ((0, 2, 910000019, 1, (0,)), (1, 2, 310402, 1, (0,))), (), ()),
    10220701: ((), (), (), ()),
    10220702: ((), (), (), ()),
}

# Fixed key Thermal Feedback; not the 130% non-support child skills.
# (rank, status, typed buff, typed skill, raw pow, base cap, required key, excluded expansion)
STATUS_CALLBACKS = ((0, 'overburn', 10220904, 10220904, 800, 3, 202202, 921022),)

# Pinned BattleSkillData field17, command index and raw operand (not runtime loss).
STATUS_CALLBACK_STATE_OPERANDS = {10220904: (((1, 2),), ())}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10220401: ((1, 502000, 5), (2, 1022040123, 5)), 10220402: ((1, 502000, 5), (2, 1022040123, 5), (3, 205101, 5)), 10220403: ((1, 502000, 5), (2, 1022040123, 5), (3, 205101, 5))}

# RC219: observed opcode24 actor dispatch, not summon creation.
DISPATCH_COMMANDS = {sid: (0, 1022) for sid in (10220401, 10220402, 10220403)}


BUFF_CHAIN_BRIDGE_COMMANDS = {102205012: ((0, 1, 1022050121, (1, 0)),),
 102205022: ((0, 1, 1022050121, (1, 0)),),
 102207012: ((0, 2, 310901, (2, 0)),),
 102207013: ((0, 2, 102207014, (1, 0)),),
 102207017: ((0, 1, 102207015, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {310901: ((0, 2, 310901, (1, 0, 0, -1, 0)),), 1022050121: ((0, 1, 1022050121, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {102207011: ((0, 24, (1022, 1, 1, 1, 1000, 0)),), 102207021: ((0, 24, (1022, 1, 1, 1, 1000, 0)),)}
