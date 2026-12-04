"""Loreley / 로렐라이: reviewed data only; no automatic execution."""

DOLL_ID = 1069
DOLL_NAME_EN = 'Loreley'
DOLL_NAME_KO = '로렐라이'
DOLL_ROLE = 'support'

KEY_EFFECTS = {206903: ((106909031, 'element_add_fire', 70, 'ally_damage_auxiliary', 1, '지정 효과 존재 시 아군 연소 피해'),)}

PARTIAL_KEYS = (206903,)

START_KEYS = ()

KEY_EVENTS = {206901: ('confirmed_battle_start_gain', 1, 'once_per_replay')}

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
    10690101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10690401: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 2, 1)),
    10690402: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 2, 1)),
    10690403: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 2, 1)),
    10690501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10690502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10690701: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 1, 1)),
    10690702: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 1, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10690101: ((), (), (), ()),
    10690401: (((0, 2, 106904011), (1, 2, 106904013), (2, 2, 106904016)), (), (), ()),
    10690402: (((0, 2, 106904021), (1, 2, 106904013), (2, 2, 106904026)), (), (), ()),
    10690403: (((0, 2, 106904031), (1, 2, 106904013), (2, 2, 106904032), (3, 2, 106904026)), (), (), ()),
    10690501: (((0, 1, 106905011),), (), (), ()),
    10690502: (((0, 1, 106905021),), (), (), ()),
    10690701: (((0, 2, 106907011), (1, 1, 106907012)), (), (), ()),
    10690702: (((0, 2, 106907021), (1, 1, 106907022)), (), (), ()),
    106904011: ((), (), (), ()),
    106904013: ((), (), (), ()),
    106904016: ((), (), (), ()),
    106904021: ((), (), (), ()),
    106904026: ((), (), (), ()),
    106904031: ((), (), (), ()),
    106904032: ((), ((0, 2, 10698002, 1, (0, 0)),), (), ()),
    106905011: ((), ((2, 1, 301502, 1, (0, 0)),), (), ()),
    106905021: ((), ((2, 1, 301502, 1, (0, 0)),), (), ()),
    106907011: ((), (), (), ()),
    106907012: ((), (), (), ()),
    106907021: ((), (), (), ()),
    106907022: ((), (), (), ()),
}

# Selected rank-bound literal callback family; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_auxiliary', 106904015, 106908012, 106908012, 400, (17,)),
    (1, 'rank_auxiliary', 106904025, 106908022, 106908012, 400, (17, 28)),
    (3, 'rank_auxiliary', 106904035, 106908032, 106908032, 800, (17, 28)),
)


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {106904035: ((0, 5, 2, 1069040351, 1),),
 106905022: ((0, 5, 2, 106905023, 1),),
 106905024: ((0, 5, 2, 106905025, 1),),
 1069040141: ((0, 6, 2, 10694001, None),
              (1, 6, 2, 106940011, None),
              (2, 6, 2, 106940012, None),
              (3, 6, 2, 10694002, None),
              (4, 6, 2, 106940021, None)),
 1069080121: ((0, 5, 2, 106908012, 1),),
 1069080221: ((0, 5, 2, 106908022, 1),),
 1069080321: ((0, 5, 2, 106908032, 1),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {106907023: ((0, 2, 106907024, ('#106907023', 0, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {106904014: ((0, 24, (10694000, 2, 1, 1, 1000, 0)),), 106908041: ((0, 24, (311300, 2, 1, 1, 1000, 0)),)}
