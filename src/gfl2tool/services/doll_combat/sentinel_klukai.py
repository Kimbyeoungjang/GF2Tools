"""Klukai / 클루카이: reviewed data only; no automatic execution."""

DOLL_ID = 1052
DOLL_NAME_EN = 'Klukai'
DOLL_NAME_KO = '클루카이'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {205202: ((105209021, 'hit_damage', 300, 'hit_damage', 1, '페이탈 드리프트 1기 명중'),),
 205203: ((105209031, 'hit_damage', 150, 'hit_damage', 1, '지정 효과의 안정 붕괴 대상 타격'),)}

PARTIAL_KEYS = (205202, 205203)

START_KEYS = ()

KEY_EVENTS = {205201: ('confirmed_single_enemy_turn_start_gain', 2, 'confirmed_occurrence')}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {10520501: (800, 600, 0, 105205012, 0, 0, '정밀 폭진'),
                    10520502: (1000, 600, 50, 105205022, 10520502, 340600, '정밀 폭진')}

# Confirmed post-cast outcomes; not automatic trigger detection.
SKILL_OUTCOMES = {10520501: ('kill', 2, ((10520401, 10520402, 10520403),), 'reduce', 1, 105205014, '정밀 폭진'),
 10520502: ('kill', 2, ((10520401, 10520402, 10520403),), 'reduce', 1, 105205014, '정밀 폭진')}

# Rank-list variants only; narrowed-path key variants require separate selection proof.
SKILL_RECAST_ELIGIBILITY = {
    10520401: (105204011, 'kills', 2, 0, 0, False),
    10520402: (105204021, 'hits_or_boss', 2, 100, 500, False),
    10520403: (105204031, 'hits_or_boss', 2, 100, 500, True),
}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10520101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10520501: (('base_stability_argument', 'none', 3, 1),),
    10520502: (('base_stability_argument', 'none', 3, 1),),
    10520701: (('attack_coefficient', 'effective_attack', 900, 1), ('base_stability_argument', 'none', 1, 2)),
    10520702: (('attack_coefficient', 'effective_attack', 900, 1), ('base_stability_argument', 'none', 1, 2)),
    10520703: (('attack_coefficient', 'effective_attack', 1100, 1), ('base_stability_argument', 'none', 1, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10520101: ((), (), (), ()),
    10520401: (((0, 2, 105204011),), (), ((0, 1, False, (0,)),), ()),
    10520402: (((0, 2, 105204021),), (), ((0, 1, False, ()),), ()),
    10520403: (((0, 2, 105204031),), (), ((0, 1, False, ()),), ()),
    10520501: (((0, 2, 105205012),), (), (), ()),
    10520502: (((0, 2, 105205022),), (), (), ()),
    10520701: ((), ((0, 2, 340701, 1, (0,)),), (), ()),
    10520702: ((), ((0, 2, 340702, 1, (0,)),), (), ()),
    10520703: ((), (), (), ()),
    105204011: ((), (), (), ()),
    105204021: ((), ((0, 2, 252202, 1, (0,)),), (), ()),
    105204031: ((), ((0, 2, 252202, 1, (0,)), (4, 2, 10520403, 1, (0,))), (), ()),
    105205012: ((), (), (), ()),
    105205022: ((), (), (), ()),
}

# Explicit hit kind to actual raw stability source; no inferred activation or amount.
DEDICATED_STABILITY_SOURCES = {'klukai_recast_hit': {105204011: 105204011, 105204021: 105204021, 105204031: 105204031}, 'klukai_recast_hit_if_available': {105204011: 105204011, 105204021: 105204021, 105204031: 105204031}}


BUFF_CHAIN_BRIDGE_COMMANDS = {504010: ((1, 2, 5040101, (1, 0)), (2, 2, 509998, (1, 0)), (3, 1, 504011, (1, 0))),
 10520400: ((0, 1, 105204001, (1, 0)),),
 105204002: ((0, 1, 105204003, (1, 0)),),
 105204011: ((0, 1, 501006, (1, 0)),),
 105204012: ((0, 1, 105204013, (1, 0)),),
 105204013: ((0, 1, 504010, (1, 0)),),
 105204021: ((0, 1, 10520402, (1, 0)),),
 105204022: ((0, 1, 504010, (1, 0)),),
 105204023: ((0, 1, 10520402, (5, 0)),),
 105205011: ((0, 1, 10520501, (1, 0)),),
 105205012: ((0, 1, 105205014, (1, 0)),),
 105205014: ((2, 1, 10520800, (2, 0)),),
 105207011: ((0, 1, 105207012, (1, 0)),),
 105207021: ((0, 1, 105207022, (1, 0)),),
 105207032: ((0, 2, 105207033, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {501006: ((1, 5, 2, 501100, 1), (2, 5, 2, 509998, 1), (3, 6, 2, 501006, None)),
 5040101: ((0, 6, 2, 5040101, None),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {504010: ((4, 2, 504010, (-1, -1, 0, -1)),),
 105204001: ((0, 1, 105204001, (-1, -1, 0, -1)),),
 105204013: ((1, 1, 105204013, (-1, -1, 0, -1)),),
 105205014: ((3, 1, 105205014, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {340700: ((0, 24, (340600, 2, 1, 1, 1000, 0)),),
 105205014: ((1, 7, (2, 1, 0)),),
 105207031: ((0, 24, (340700, 2, 1, 1, 1000, 0)),),
 105208002: ((0, 24, (340600, 2, 1, 1, 1000, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {504010: ((5, 8, ('*2', '1', '99', '1')),), 105204003: ((0, 8, ('*2', '3', '6', '1')),), 105205014: ((0, 8, ('*2', '1', '1', '1')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {501006: ((0, 17, ('600', '1', '1', '0')),), 504010: ((0, 17, ('600', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(501006, 0): 'Buff_SecondAp'}
