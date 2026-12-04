"""Zhaohui / 조휘: reviewed data only; no automatic execution."""

DOLL_ID = 1050
DOLL_NAME_EN = 'Zhaohui'
DOLL_NAME_KO = '조휘'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {205001: ((105009011, 'hit_damage', 100, 'hit_damage', 1, '대상 탁류계 디버프'),),
 921050: ((105009085, 'element_add_water', 450, 'hit_damage', 1, '안정 붕괴 대상 탁류 피해'),)}

PARTIAL_KEYS = (205001, 921050)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10500501: ('per_enemy', 1, '무영 사슬'), 10500502: ('per_enemy', 1, '무영 사슬')}

HIT_GUARDS = {205001: (('target_water_debuff', 'is', False, None),), 921050: (('element', 'not_in', (None, 'water'), None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10500101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10500401: (('attack_coefficient', 'effective_attack', 1600, 1), ('base_stability_argument', 'none', 2, 2)),
    10500402: (('attack_coefficient', 'effective_attack', 1600, 1), ('base_stability_argument', 'none', 4, 2)),
    10500403: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 4, 2)),
    10500501: (('attack_coefficient', 'effective_attack', 1100, 0), ('base_stability_argument', 'none', 3, 1)),
    10500502: (('attack_coefficient', 'effective_attack', 1100, 0), ('base_stability_argument', 'none', 3, 1)),
    10500701: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 1, 1)),
    10500702: (('attack_coefficient', 'effective_attack', 1100, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10500101: ((), (), (), ()),
    10500401: ((), ((3, 2, 301202, 1, (0,)),), ((0, 3, False, ()),), ()),
    10500402: (((0, 2, 105004032),), ((3, 1, 1050040111, 1, (0,)), (4, 2, 301202, 1, (0,)), (5, 2, 1050040211, 1, (0,))), ((0, 3, False, ()),), ()),
    10500403: (((0, 2, 105004032), (1, 2, 105004034)), ((3, 1, 1050040111, 1, (0,)), (4, 2, 301202, 1, (0,)), (5, 2, 1050040211, 1, (0,))), ((0, 3, False, ()),), ()),
    10500501: ((), ((2, 1, 105005011, 1, (0,)),), (), ()),
    10500502: ((), ((2, 2, 401041, 1, (0,)), (3, 1, 105005022, 1, (0,))), (), ()),
    10500701: (((0, 2, 105007011),), ((2, 1, 1050070111, 1, (0,)),), (), ()),
    10500702: (((0, 2, 105007012),), ((2, 1, 1050070111, 1, (0,)),), (), ()),
    10500811: ((), (), ((0, 3, False, ()),), ()),
    10500812: ((), (), ((0, 3, False, ()),), ()),
    105004032: ((), (), (), ()),
    105004034: ((), ((0, 1, 105004034, 1, (0,)),), (), ()),
    105007011: ((), (), (), ()),
    105007012: ((), (), (), ()),
}

# RC184: reviewed field26 direct attack component, explicit ally-hit observation only.
# Static conditions resemble reviewed ally-linked callbacks; actual activation is not inferred.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10500801, 105008012, 105008012, 800),
    (1, 'rank_upgrade', 10500802, 105008022, 105008022, 800),
    (5, 'rank_upgrade', 10500803, 105008036, 105008032, 800),
)

# RC199: opt-in predicate projection from observed pre-hit state, not automatic game callbacks.
OBSERVED_KEY_PREDICATES = {921050: (105009085, 'target_broken_water')}

# RC201: reviewed per-hit category or explicit guard projection.
OBSERVED_KEY_PREDICATES.update({205001: (105009011, 'target_water_debuff')})

# RC225: reviewed extra-slot direct command operands; not activation rules.
EXTRA_SLOT_EFFECTS = {
    10500811: ((0, 13, 3),),
    10500812: ((0, 13, 3),),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {105004031: ((0, 1, 105004033, (1, 0)),),
 105005013: ((0, 2, 105005014, (1, 0)),),
 105005014: ((0, 2, 401041, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {105004031: ((1, 1, 105004031, (-1, -1, 0, -1)),), 105005014: ((1, 2, 105005014, (-1, -1, 0, -1)),)}
