"""Sakura / 사쿠라: reviewed data only; no automatic execution."""

DOLL_ID = 1068
DOLL_NAME_EN = 'Sakura'
DOLL_NAME_KO = '사쿠라'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {921068: ((1068090821, 'crit_mult', 150, 'crit_mult', 5, '영구 누적 지정 효과'),
          (1068090821, 'hit_damage', 150, 'hit_damage', 5, '영구 누적 지정 효과'))}

PARTIAL_KEYS = (921068,)

START_KEYS = ()

KEY_EVENTS = {921068: ('confirmed_three_passive_procs_gain', 1, 'per_turn')}

TURN_LIMITS = {921068: 4}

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
    10680101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10680401: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 2, 1)),
    10680402: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 2, 1)),
    10680403: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 2, 1)),
    10680701: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10680702: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10680101: ((), (), (), ()),
    10680401: ((), (), (), ()),
    10680402: ((), (), (), ()),
    10680403: ((), (), (), ()),
    10680501: (((0, 2, 106805011),), (), ((0, 10680501, True, ()),), ()),
    10680502: (((0, 2, 106805021),), (), ((0, 10680501, True, ()),), ()),
    10680701: ((), (), (), ()),
    10680702: ((), (), (), ()),
    106805011: ((), (), (), ()),
    106805021: ((), (), (), ()),
}

# RC221: opcode13 raw operand, not an inferred activation or skill call.
OPCODE13_CASTS = {10680501: (0, 10680501), 10680502: (0, 10680501)}

# Explicit child damage, independent of opcode13 semantics.
CHILD_ATTACK_CASTS = {10680501: (0,106805011,0,600,1,1), 10680502: (0,106805021,0,750,1,1)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {106804011: ((0, 5, 2, 1068000013, 1), (1, 5, 2, 106804016, 1)),
 106804012: ((0, 6, 2, 10680001, None), (1, 6, 2, 10680002, None)),
 106804013: ((0, 5, 2, 10684001, 1),),
 106804014: ((0, 6, 2, 10680001, None), (1, 6, 2, 10680002, None)),
 106804021: ((0, 5, 2, 1068000016, 1), (1, 5, 2, 106804025, 1)),
 106804022: ((0, 6, 2, 10680001, None), (1, 6, 2, 10680002, None)),
 106804023: ((0, 5, 2, 1068000016, 1), (1, 5, 2, 106804025, 1)),
 106804024: ((0, 5, 2, 1068000016, 1), (1, 5, 2, 106804025, 1)),
 106804033: ((0, 5, 2, 10684003, 1),),
 106807011: ((0, 5, 2, 106807012, 1),),
 106807012: ((0, 5, 2, 106807013, 1),),
 1068000013: ((0, 6, 2, 1068000013, None),),
 1068000016: ((0, 6, 2, 1068000016, None),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {106805012: ((0, 2, 502000, (1, 0)),),
 106807021: ((0, 2, 106807022, (1, 0)),),
 1068050121: ((0, 2, 10680500, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)), 106807022: ((0, 5, 2, 106807023, 1),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10684001: ((0, 24, (10680000, 2, 1, 1, 1000, 0)),),
 10684003: ((0, 24, (10680000, 2, 1, 1, 1000, 0)),),
 106804011: ((2, 24, (10680000, 2, 1, 3, 1000, 0)),),
 106804013: ((1, 7, (2, 1, 1)),),
 106804021: ((2, 24, (10680000, 2, 1, 3, 1000, 0)),),
 106804023: ((2, 24, (10680000, 2, 1, 3, 1000, 0)),),
 106804024: ((2, 24, (10680000, 2, 1, 3, 1000, 0)),),
 106804033: ((1, 7, (2, 1, 1)),),
 106807014: ((0, 24, (10680000, 2, 1, 1, 1000, 0)), (1, 24, (10680000, 2, 1, 1, 1000, 0))),
 106807024: ((0, 24, (10680000, 2, 1, 1, 1000, 0)),
             (1, 24, (10680000, 2, 1, 1, 1000, 0)),
             (2, 24, (10680000, 2, 1, 1, 1000, 0)))}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),),
 106804012: ((2, 6, ('2', '10680003', '-1', '-1', '0', '-1', '0')),),
 106804014: ((2, 6, ('2', '10680003', '-1', '-1', '0', '-1', '0')),),
 106804022: ((2, 6, ('2', '10680003', '-1', '-1', '0', '-1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
