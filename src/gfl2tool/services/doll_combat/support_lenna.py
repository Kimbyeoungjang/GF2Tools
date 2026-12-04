"""Lenna / 레나: reviewed data only; no automatic execution."""

DOLL_ID = 1013
DOLL_NAME_EN = 'Lenna'
DOLL_NAME_KO = '레나'
DOLL_ROLE = 'support'

KEY_EFFECTS = {201301: ((101309012, 'shield_armor', -150, 'defense_ignore', 1, '지정 효과 보유 및 상태 면역 대상'),),
 921013: ((101309089, 'pow', 50, 'attack_buff', 6, '직전 전체턴 소비 지수 기반 스택'),)}

PARTIAL_KEYS = (201301, 921013)

START_KEYS = ()

KEY_EVENTS = {201305: ('confirmed_electric_debuff_enemy_death_gain', 1, 'confirmed_occurrence')}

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
    10130101: (('base_stability_argument', 'none', 2, 1),),
    10130401: (('base_stability_argument', 'none', 2, 1),),
    10130402: (('base_stability_argument', 'none', 2, 1),),
    10130403: (('base_stability_argument', 'none', 2, 1),),
    10130501: (('base_stability_argument', 'none', 2, 1),),
    10130502: (('base_stability_argument', 'none', 2, 1),),
    10130701: (('attack_coefficient', 'effective_attack', 300, 1), ('base_stability_argument', 'none', 3, 2)),
    10130702: (('attack_coefficient', 'effective_attack', 300, 1), ('base_stability_argument', 'none', 3, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10130101: ((), (), (), ()),
    10130401: (((0, 2, 101304012),), ((2, 2, 350801, 1, (0,)),), (), ()),
    10130402: (((0, 2, 101304022),), ((2, 2, 350801, 1, (0,)),), (), ()),
    10130403: (((0, 2, 101304032),), ((2, 2, 350801, 1, (0,)),), (), ()),
    10130501: ((), (), (), ()),
    10130502: ((), (), (), ()),
    10130701: ((), (), ((0, 3, False, ()),), ()),
    10130702: ((), (), ((0, 3, False, ()),), ()),
    101304012: ((), ((0, 1, 101304011, 1, (0,)), (1, 1, 10130401, 1, (0,))), (), ()),
    101304022: ((), ((0, 1, 101304021, 1, (0,)), (1, 1, 10130402, 1, (0,))), (), ()),
    101304032: ((), ((0, 1, 101304033, 1, (0,)), (1, 1, 101304031, 1, (0,)), (2, 1, 10130402, 1, (0,))), (), ()),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {101304013: ((0, 2, 101304015, (1, 0)),),
 101304016: ((0, 1, 101304017, (1, 0)), (1, 1, 101305012, (1, 0)), (2, 1, 101304037, (1, 0))),
 101304017: ((0, 1, 101304013, (1, 0)),),
 101304023: ((0, 2, 101304015, (1, 0)),),
 101304037: ((1, 1, 101304023, (1, 0)),),
 101305011: ((0, 1, 101305012, (1, 0)), (1, 1, 101305013, (1, 0))),
 101305021: ((0, 1, 101305012, (1, 0)), (1, 1, 101305023, (1, 0)), (2, 1, 101305025, (1, 0))),
 101305022: ((0, 1, 101305024, (1, 0)),),
 101305026: ((0, 1, 101305024, (1, 0)),),
 101307010: ((0, 1, 502000, (1, 0)), (1, 1, 910000020, (1, 0)), (2, 1, 101305012, (1, 0))),
 101307011: ((0, 2, 262201, (1, 0)),),
 101307019: ((0, 1, 101307018, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None))}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {101304017: ((1, 1, 101304017, (-1, -1, 0, -1)),),
 101304037: ((0, 1, 101304037, (-1, -1, 0, -1)),),
 101305012: ((1, 1, 101305012, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {101305012: ((0, 7, (-3, 1, 0)),), 101305025: ((0, 7, (3, 1, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
