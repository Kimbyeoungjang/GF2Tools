"""Cecilia / 세실리아: reviewed data only; no automatic execution."""

DOLL_ID = 1082
DOLL_NAME_EN = 'Cecilia'
DOLL_NAME_KO = '세실리아'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {208205: ((1082090511, 'element_add_fire', 150, 'hit_damage', 1, '지정 효과 보유 턴 외 연소 피해'),)}

PARTIAL_KEYS = (208205,)

START_KEYS = (208201,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {208205: (('element', 'not_in', (None, 'fire'), None), ('out_of_turn', 'is', False, None))}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10820101: (('base_stability_argument', 'none', 3, 1),),
    10820111: (('base_stability_argument', 'none', 3, 1),),
    10820121: (('base_stability_argument', 'none', 3, 1),),
    10820131: (('base_stability_argument', 'none', 3, 1),),
    10820141: (('base_stability_argument', 'none', 3, 1),),
    10820401: (('base_stability_argument', 'none', 5, 1),),
    10820402: (('base_stability_argument', 'none', 5, 1),),
    10820403: (('base_stability_argument', 'none', 5, 1),),
}

# Raw affine formula terms; caller confirms referenced buff counts.
AFFINE_RECEIPTS = {
    10820111: (('attack_coefficient', 10820111, 1082081252, 700, 300),),
    10820121: (('attack_coefficient', 10820121, 1082081252, 1000, 300),),
    10820401: (('attack_coefficient', 10820401, 108204111, 1300, 250),),
    10820402: (('attack_coefficient', 10820402, 108204111, 1600, 500),),
    10820403: (('attack_coefficient', 10820402, 108204111, 1600, 500),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10820101: ((), (), (), ()),
    10820111: (((0, 2, 108201111),), ((2, 2, 310402, 1, (0, 0)), (3, 2, 10820111, 1, (0, 0))), (), ()),
    10820121: ((), ((2, 2, 310402, 1, (0, 0)), (3, 1, 10820121, 1, (0, 0))), (), ()),
    10820131: (((0, 2, 108201111),), ((2, 2, 310402, 1, (0, 0)), (3, 2, 10820131, 1, (0, 0))), (), ()),
    10820141: (((0, 2, 108201411),), ((2, 2, 310402, 1, (0, 0)), (3, 1, 10820141, 1, (0, 0))), (), ()),
    10820401: ((), ((2, 1, 502000, 1, (0, 0)),), (), ()),
    10820402: ((), ((2, 1, 502000, 1, (0, 0)),), (), ()),
    10820403: ((), ((2, 1, 502000, 1, (0, 0)),), (), ()),
    10820501: (((0, 2, 108205011),), ((0, 1, 10820501, 1, (0, 0)), (1, 1, 502000, 1, (0, 0)), (2, 2, 10820712, 1, (0, 0))), (), ()),
    10820502: (((0, 2, 108205011),), ((0, 1, 10820511, 1, (0, 0)), (1, 1, 502000, 1, (0, 0)), (2, 2, 10820712, 1, (0, 0))), (), ()),
    10820701: (((0, 2, 108205011),), ((0, 1, 10820701, 1, (0, 0)), (1, 1, 502000, 1, (0, 0)), (2, 2, 10820702, 1, (0, 0))), (), ()),
    10820702: (((0, 2, 108205011),), ((0, 1, 10820711, 1, (0, 0)), (1, 1, 502000, 1, (0, 0)), (2, 2, 10820702, 1, (0, 0))), (), ()),
    108201111: ((), (), (), ()),
    108201411: ((), (), (), ()),
    108205011: ((), ((0, 2, 302402, 1, (0, 0)),), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10820501: ((0, 10820501, 5), (1, 502000, 5), (2, 10820712, 5)), 10820502: ((0, 10820511, 5), (1, 502000, 5), (2, 10820712, 5)), 10820701: ((0, 10820701, 5), (1, 502000, 5), (2, 10820702, 5)), 10820702: ((0, 10820711, 5), (1, 502000, 5), (2, 10820702, 5))}

# RC224: extra-slot nominal attack; formula inputs are explicit raw values.
EXTRA_SLOT_ATTACKS = {10820111: (0, (10820111, 700, ((300, ('2:1:1082081252',)),)), 1, 3),
 10820121: (0, (10820121, 1000, ((300, ('2:1:1082081252',)),)), 1, 3)}

# RC225: reviewed extra-slot direct command operands; not activation rules.
EXTRA_SLOT_EFFECTS = {
    10820131: ((2, 5, 310402), (3, 5, 10820131)),
    10820141: ((2, 5, 310402), (3, 5, 10820141)),
}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10820411: ((0, 5, 2, 108204111, 1),),
 10820413: ((0, 5, 2, 215202, 1),),
 10820414: ((0, 5, 2, 108204141, 2),),
 10820415: ((0, 5, 2, 108204151, 1),),
 108204111: ((0, 6, 2, 108204111, None),),
 108204141: ((0, 5, 2, 1082041411, 1),),
 108208125: ((0, 5, 2, 1082081251, 1),),
 108208126: ((0, 5, 2, 1082081252, 1),),
 108208311: ((0, 5, 2, 1082083111, 1),),
 108208314: ((0, 5, 2, 1082083141, 1),),
 1082083141: ((0, 6, 2, 1082083141, None),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10820416: ((0, 2, 108204141, (1, 0, 0, -1, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {108208312: ((0, 7, ('#108208312', 2, 1)),)}
