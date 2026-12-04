"""Soppo / 소프: reviewed data only; no automatic execution."""

DOLL_ID = 1076
DOLL_NAME_EN = 'Soppo'
DOLL_NAME_KO = '소프'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {207604: ((1076090411, 'behit_damage', -100, 'received_damage_reduction_auxiliary', 1, '위상 타일 피격'),),
 207605: ((1076090511, 'element_add_ice', 100, 'hit_damage', 1, '보호막 보유 빙결·연소 타격'),)}

PARTIAL_KEYS = (207604,)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10760101: ('fixed', 1, '사냥 추격'), 10760111: ('fixed', 1, '사냥 추격')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10760101: 3, 10760111: 3}

HIT_GUARDS = {207605: (('element', 'not_in', (None, 'ice', 'fire'), None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10760101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10760111: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10760401: (('base_stability_argument', 'none', 5, 1),),
    10760402: (('base_stability_argument', 'none', 5, 1),),
    10760501: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10760502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10760511: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10760512: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10760101: ((), ((2, 1, 10760111, 2, (0, 0)),), (), ()),
    10760111: ((), ((2, 1, 10760111, 2, (0, 0)),), (), ()),
    10760401: ((), ((2, 1, 107608011, 1, (0, 0)),), (), ()),
    10760402: ((), ((2, 1, 107608011, 1, (0, 0)),), (), ()),
    10760501: (((0, 2, 107605012),), (), (), ()),
    10760502: (((0, 2, 107605012),), (), (), ()),
    10760511: (((0, 2, 107605112),), (), (), ()),
    10760512: (((0, 2, 107605112),), (), (), ()),
    10760701: (((0, 2, 107607011), (1, 2, 107607032)), (), ((0, 10760701, True, (0,)),), ()),
    10760702: (((0, 2, 107607011), (1, 2, 107607032)), (), ((0, 10760701, True, (0,)),), ()),
    10760703: (((0, 2, 107607021), (1, 2, 107607031)), (), ((0, 10760701, True, (0,)),), ()),
    10760711: (((0, 2, 107607111),), (), ((0, 10760701, True, (0,)),), ()),
    10760712: (((0, 2, 107607121),), (), ((0, 10760701, True, (0,)),), ()),
    10760713: (((0, 2, 107607131),), (), ((0, 10760701, True, (0,)),), ()),
    107605012: ((), (), (), ()),
    107605112: ((), (), (), ()),
    107607011: ((), ((0, 2, 107607011, 1, (0, 0)), (1, 2, 107607013, 1, (0, 0))), (), ()),
    107607021: ((), ((0, 2, 107607021, 1, (0, 0)), (1, 2, 107607022, 1, (0, 0)), (2, 2, 107607023, 1, (0, 0))), (), ()),
    107607031: ((), ((0, 2, 1076070311, 1, (0, 0)), (1, 2, 1076070312, 1, (0, 0)), (2, 1, 107608012, 1, (0, 0)), (3, 2, 1076070313, 1, (0, 0))), (), ()),
    107607032: ((), ((0, 2, 1076070321, 1, (0, 0)), (1, 1, 107608012, 1, (0, 0)), (2, 2, 1076070323, 1, (0, 0))), (), ()),
    107607111: ((), (), (), ()),
    107607121: ((), (), (), ()),
    107607131: ((), (), (), ()),
}

# RC200: reviewed shield/element predicate, not an automatic game trigger.
OBSERVED_KEY_PREDICATES = {207605: (1076090511, 'self_shield_ice_fire')}

# RC224: extra-slot nominal attack; formula inputs are explicit raw values.
EXTRA_SLOT_ATTACKS = {10760511: (0, 800, 1, 3), 10760512: (0, 1300, 1, 3)}

# RC225: reviewed extra-slot direct command operands; not activation rules.
EXTRA_SLOT_EFFECTS = {
    10760701: ((0, 13, 10760701),),
    10760711: ((0, 13, 10760701),),
    10760702: ((0, 13, 10760701),),
    10760712: ((0, 13, 10760701),),
    10760703: ((0, 13, 10760701),),
    10760713: ((0, 13, 10760701),),
}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)),
 503000: ((1, 5, 2, 509998, 1), (2, 6, 2, 503000, None)),
 10760801: ((0, 6, 2, 10760801, None),),
 10760802: ((0, 6, 2, 10760802, None),),
 10760803: ((0, 6, 2, 10760803, None),),
 10760804: ((0, 6, 2, 10760804, None),),
 107604015: ((0, 6, 2, 10760111, None),),
 107605211: ((0, 5, 1, 503000, 1), (1, 5, 2, 10760111, 2)),
 107605212: ((0, 5, 2, 502000, 1),),
 107607214: ((0, 5, 2, 10760111, 1),),
 107607215: ((0, 5, 1, 503000, 1),),
 107608112: ((0, 5, 2, 10760801, 1),),
 107608212: ((0, 5, 2, 10760802, 1),),
 107608312: ((0, 5, 2, 10760803, 1),),
 107608412: ((0, 5, 2, 10760804, 1),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_FIXED_COMMANDS = {1076040141: ((0, 6, 2, 1076040141, None),)}
BUFF_CHAIN_REFERENCE_COMMANDS = {107604014: ((0, 2, 1076040141, ('#107604014', 0, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {107604013: ((0, 7, (2, 1, 1)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),), 503000: ((0, 17, ('-1', '1', '1', '0', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain', (503000, 0): 'Buff_SecondAp'}
