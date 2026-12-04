"""Leva / 리바: reviewed data only; no automatic execution."""

DOLL_ID = 1056
DOLL_NAME_EN = 'Leva'
DOLL_NAME_KO = '리바'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {205602: ((105609022, 'hit_damage', 70, 'hit_damage', 1, '대상 안정 붕괴'),)}

PARTIAL_KEYS = ()

START_KEYS = ()

KEY_EVENTS = {205601: ('confirmed_battle_start_gain', 1, 'once_per_replay')}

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
    10560101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10560401: (('attack_coefficient', 'effective_attack', 600, 1), ('base_stability_argument', 'none', 1, 2)),
    10560402: (('attack_coefficient', 'effective_attack', 600, 1), ('base_stability_argument', 'none', 1, 2)),
    10560403: (('attack_coefficient', 'effective_attack', 900, 2), ('base_stability_argument', 'none', 1, 3)),
    10560501: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 2, 1)),
    10560502: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 2, 1)),
    10560701: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 1, 1)),
    10560702: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 1, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10560011: ((), (), (), ()),
    10560012: ((), (), (), ()),
    10560101: ((), (), (), ()),
    10560401: (((0, 2, 105604011),), ((0, 1, 10561001, 1, (0,)),), (), ()),
    10560402: (((0, 2, 105604011),), ((0, 1, 10561001, 1, (0,)),), (), ()),
    10560403: (((0, 2, 105604011),), ((1, 1, 10561002, 1, (0,)),), (), ()),
    10560501: (((0, 2, 105605011),), ((2, 2, 351799, 1, (0,)),), (), ()),
    10560502: (((0, 2, 105605011),), ((2, 2, 351799, 1, (0,)), (3, 2, 350502, 1, (0,))), (), ()),
    10560701: ((), (), (), ()),
    10560702: ((), (), (), ()),
    105604011: ((), (), (), ()),
    105605011: ((), (), (), ()),
}

# Negative Charge application, unmodified cap only; expansion excluded.
STATUS_CALLBACKS = (
    (0, 'negative_charge', 105608012, 105601011, 600, 2, None, 921056),
    (1, 'negative_charge', 105608021, 105601012, 600, 3, None, 921056),
)

# Pinned BattleSkillData field17, opcode2 and opcode7 operands.
STATUS_CALLBACK_STATE_OPERANDS = {105601011: (((1, 1),), ((2, 1),)), 105601012: (((1, 1),), ((2, 1),))}

# RC199: opt-in predicate projection from observed pre-hit state, not automatic game callbacks.
OBSERVED_KEY_PREDICATES = {205602: (105609022, 'target_broken')}

# RC224: extra-slot nominal attack; formula inputs are explicit raw values.
EXTRA_SLOT_ATTACKS = {10560011: (0, (10560011, 0, ((1, ('2:1:10560001',)),)), 1, (105600111, 0, ((1, ('2:1:10560001',)),))),
 10560012: (0, (10560012, 0, ((1, ('2:1:10560001',)),)), 1, (105600121, 0, ((1, ('2:1:10560001',)),)))}


BUFF_CHAIN_BRIDGE_COMMANDS = {10560001: ((0, 2, 10560002, (1, 0)),),
 10560003: ((3, 2, 105600031, (1, 0)),),
 10560004: ((3, 2, 105600041, (1, 0)),),
 10560005: ((3, 2, 105600051, (1, 0)),),
 10560006: ((3, 2, 105600061, (1, 0)),),
 105608015: ((0, 2, 1056080151, (1, 0)), (1, 2, 1056080152, (1, 0)), (2, 2, 1056080153, (2, 0))),
 105608121: ((0, 2, 1056080151, (1, 0)), (1, 2, 1056081211, (1, 0)), (2, 2, 1056080153, (2, 0))),
 105608122: ((0, 2, 1056081221, (1, 0)),),
 105608123: ((0, 2, 10560001, (1, 0)),),
 105608131: ((0, 2, 1056080151, (1, 0)), (1, 2, 1056081211, (1, 0)), (2, 2, 1056080153, (2, 0))),
 1056050211: ((0, 2, 1056050212, (1, 0)),),
 1056070111: ((0, 1, 1056070112, (1, 0)),),
 1056070113: ((0, 1, 1056070114, (1, 0)),),
 1056070211: ((0, 2, 1056070212, (1, 0)),),
 1056070212: ((0, 2, 10560001, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10560003: ((0, 2, 105600041, (-1, -1, 0, -1)),
            (1, 2, 105600051, (-1, -1, 0, -1)),
            (2, 2, 105600061, (-1, -1, 0, -1))),
 10560004: ((0, 2, 105600031, (-1, -1, 0, -1)),
            (1, 2, 105600051, (-1, -1, 0, -1)),
            (2, 2, 105600061, (-1, -1, 0, -1))),
 10560005: ((0, 2, 105600031, (-1, -1, 0, -1)),
            (1, 2, 105600041, (-1, -1, 0, -1)),
            (2, 2, 105600061, (-1, -1, 0, -1))),
 10560006: ((0, 2, 105600031, (-1, -1, 0, -1)),
            (1, 2, 105600041, (-1, -1, 0, -1)),
            (2, 2, 105600051, (-1, -1, 0, -1))),
 10560007: ((0, 2, 105600031, (-1, -1, 0, -1)),
            (1, 2, 105600041, (-1, -1, 0, -1)),
            (2, 2, 105600051, (-1, -1, 0, -1)),
            (3, 2, 105600061, (-1, -1, 0, -1))),
 1056080153: ((0, 2, 10540899, (1, 0, 0, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {1056080152: ((0, 17, ('0', '1', '1', '10560011')),), 1056081211: ((0, 17, ('0', '1', '1', '10560012')),)}

# RC249: pinned Field4 command arguments, not confirmed runtime effects.
REVIEWED_RECORD_FORMULAS = {
    10561001: ('{0}*50', (), ('3:Dynamicmakeoverflowdamage',), (), 'raw_opcode1_pow_argument', ('linear', 50), True),
    10561002: ('{0}*80', (), ('3:Dynamicmakeoverflowdamage',), (), 'raw_opcode1_pow_argument', ('linear', 80), True),
}
