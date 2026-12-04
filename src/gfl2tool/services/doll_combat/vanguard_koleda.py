"""Koleda / 콜레다: reviewed data only; no automatic execution."""

DOLL_ID = 1079
DOLL_NAME_EN = 'Koleda'
DOLL_NAME_KO = '콜레다'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {207906: ((107909063, 'pow', 40, 'summon_attack_auxiliary', 5, '지정 상태의 소환물 공격력 누적'),)}

PARTIAL_KEYS = (207906,)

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
    10790101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10790501: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
    10790502: (('base_stability_argument', 'none', 3, 1),),
    10790503: (('base_stability_argument', 'none', 3, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10790101: ((), (), (), ()),
    10790401: ((), (), (), ()),
    10790402: ((), (), (), ()),
    10790411: ((), (), (), ()),
    10790412: ((), (), (), ()),
    10790501: ((), (), (), ()),
    10790502: ((), (), (), ()),
    10790503: ((), (), (), ()),
    10790701: (((0, 2, 107907011),), (), (), ()),
    10790702: (((0, 2, 107907011),), (), (), ()),
    107907011: ((), (), (), ()),
}

# RC222: raw model selector arithmetic, no inferred input states or automatic spawn.
MODEL_FORMULA_CASTS = {10790401: (0, 10790401), 10790402: (0, 10790401)}
MODEL_FORMULA_INPUTS = (("2:1:107902000", 10790200), ("2:1:107902001", 10790201),
                        ("2:1:107902002", 10790202), ("2:1:107902003", 10790203),
                        ("2:1:107902004", 10790204), ("2:1:107902005", 10790205),
                        ("2:1:107902006", 10790206))
# All seven raw models exist and have no direct field2 attack references.
MODEL_FORMULA_MODELS = (10790200, 10790201, 10790202, 10790203, 10790204, 10790205, 10790206)

# RC223: distinguish the two parent dispatches from the child dispatch.
MULTI_DISPATCH_CASTS = {
    10790701: ((None,10790701,0,10790501),(None,10790701,1,10790701),(0,107907011,0,10790701)),
    10790702: ((None,10790702,0,10790501),(None,10790702,1,10790701),(0,107907011,0,10790701)),
}

# RC225: reviewed extra-slot direct command operands; not activation rules.
EXTRA_SLOT_EFFECTS = {
    10790411: ((0, 3, 500),),
    10790412: ((0, 3, 1000),),
}

# RC226: fixed field30 grant/full-removal references; activation remains observed.
BUFF_CHAIN_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)),
 107904011: ((0, 5, 2, 502000, 1), (1, 5, 2, 107904012, 1), (2, 6, 2, 107904013, None)),
 107904021: ((0, 5, 2, 502000, 1), (1, 5, 2, 107904022, 1), (2, 6, 2, 107904013, None))}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {107901011: ((0, 24, (107908193, 2, 1, 1, 1000, 0)),),
 107901012: ((0, 24, (107908096, 2, 1, 1, 1000, 0)),),
 107901013: ((0, 24, (107908095, 2, 1, 1, 1000, 0)),),
 107901022: ((0, 24, (107908093, 2, 1, 1, 1000, 0)),),
 107901023: ((0, 24, (107908093, 2, 1, 1, 1000, 0)),),
 107905011: ((0, 24, (10790501, 2, 1, 1, 1000, 0)),),
 107905012: ((0, 7, (1, 2, 1)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
