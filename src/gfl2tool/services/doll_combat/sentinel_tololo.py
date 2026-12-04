"""Tololo / 토로로: reviewed data only; no automatic execution."""

DOLL_ID = 1025
DOLL_NAME_EN = 'Tololo'
DOLL_NAME_KO = '토로로'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {202506: ((102509021, 'cover_resist_ignore', 100, 'cover_ignore_unapplied', 1, '자신 체력 및 안정 지수 최대'),)}

PARTIAL_KEYS = (202506,)

START_KEYS = ()

KEY_EVENTS = {921025: ('confirmed_active_skill_gain', 2, 'confirmed_occurrence')}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {10250401: ('own_buff_count', 2, 3, 150, 102504012, '소멸의 성휘'),
 10250402: ('own_buff_count', 3, 3, 300, 102504022, '소멸의 성휘'),
 10250403: ('own_buff_count', 3, 3, 300, 102504022, '소멸의 성휘')}

SKILL_COMPONENTS = {}

# Confirmed post-cast outcomes; not automatic trigger detection.
SKILL_OUTCOMES = {10250403: ('kill', 1, (), 'reduce', 0, 102504033, '소멸의 성휘')}

# Displayed base passive only; leap-key summons and runtime trigger priority excluded.
POTENTIAL_REPLAY = {
    'passive_by_rank': (10250801, 10250801, 10250801, 10250801, 10250802, 10250803, 10250803),
    'crit_per_stack_permille': (30, 30, 30, 30, 30, 50, 50),
    'stack_cap': 8, 'start_gain': 6, 'buff_divisor': 2,
    'extra_action_buff': 503000,
    'skill_gains': {10250501: ('weakness', 2, False), 10250502: ('weakness', 2, False),
                    10250701: ('buff_count', 2, False), 10250702: ('buff_count', 2, True)},
}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10250101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10250401: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 4, 2)),
    10250402: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 4, 2)),
    10250403: (('attack_coefficient', 'effective_attack', 1800, 2), ('base_stability_argument', 'none', 4, 3)),
    10250501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10250502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10250701: (('attack_coefficient', 'effective_attack', 1300, 1), ('base_stability_argument', 'none', 3, 2)),
    10250702: (('attack_coefficient', 'effective_attack', 1300, 1), ('base_stability_argument', 'none', 3, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10250101: ((), (), (), ()),
    10250401: ((), ((0, 1, 102504011, 1, (0,)),), (), ()),
    10250402: ((), ((0, 1, 102504021, 1, (0,)),), (), ()),
    10250403: ((), ((0, 1, 102504021, 1, (0,)), (1, 1, 102504033, 1, (0,))), (), ()),
    10250501: ((), (), (), ()),
    10250502: ((), (), (), ()),
    10250701: ((), ((0, 1, 102507011, 1, (0,)),), (), ()),
    10250702: (((0, 1, 102507021),), ((0, 1, 102507011, 1, (0,)),), (), ()),
    102507021: ((), ((0, 1, 102507022, 1, (0,)),), (), ()),
}

# Explicit hit kind to actual raw stability source; no inferred activation or amount.
DEDICATED_STABILITY_SOURCES = {'tololo_attack': {10250101: 10250101, 10250401: 10250401, 10250402: 10250402, 10250403: 10250403, 10250501: 10250501, 10250502: 10250502, 10250701: 10250701, 10250702: 10250702}}


BUFF_CHAIN_BRIDGE_COMMANDS = {102505011: ((0, 1, 102505012, (1, 0)),),
 102505012: ((1, 1, 910000003, (1, 0)),),
 102505021: ((0, 1, 102505012, (1, 0)), (1, 1, 102505022, (1, 0)))}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {102505012: ((0, 7, (2, 1, 0)),)}
