"""OTs-14 / OTs-14: reviewed data only; no automatic execution."""

DOLL_ID = 1074
DOLL_NAME_EN = 'OTs-14'
DOLL_NAME_KO = 'OTs-14'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {207403: ((107409031, 'hit_damage', 200, 'hit_damage', 1, '액티브 1기 명중'),),
 207405: ((107409052, 'behit_damage', -200, 'received_damage_reduction_auxiliary', 1, '지정 상태 피격'),)}

PARTIAL_KEYS = (207405,)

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
    10740101: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 2, 1)),
    10740111: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 2, 1)),
    10740112: (('attack_coefficient', 'effective_attack', 2000, 0), ('base_stability_argument', 'none', 2, 1)),
    10740113: (('base_stability_argument', 'none', 2, 1),),
    10740501: (('base_stability_argument', 'none', 3, 1),),
    10740502: (('base_stability_argument', 'none', 3, 1),),
    10740503: (('base_stability_argument', 'none', 3, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10740101: ((), (), (), ()),
    10740111: (((0, 3, 107401111),), (), (), ()),
    10740112: (((0, 3, 107401121),), (), (), ()),
    10740113: (((0, 3, 107401131),), (), (), ()),
    10740401: (((0, 2, 107404011),), ((0, 2, 10740401, 1, (0, 0)),), (), ()),
    10740402: (((0, 2, 107404021),), ((0, 2, 10740402, 1, (0, 0)),), (), ()),
    10740403: (((0, 2, 107404031),), ((0, 2, 10740403, 1, (0, 0)),), (), ()),
    10740501: ((), (), (), ()),
    10740502: ((), (), (), ()),
    10740503: (((0, 3, 107405032), (1, 3, 107405033), (2, 3, 107405034), (3, 3, 107405035), (4, 3, 107405036), (5, 3, 1074050351)), (), (), ()),
    10740701: (((0, 1, 107407011),), ((1, 2, 10740711, 1, (0, 0)),), (), ()),
    10740702: (((0, 1, 107407021),), ((1, 2, 10740712, 1, (0, 0)),), (), ()),
    107401111: ((), (), (), ()),
    107401121: ((), (), (), ()),
    107401131: ((), (), (), ()),
    107404011: ((), ((0, 2, 253302, 1, (0, 0)),), (), ()),
    107404021: ((), ((0, 2, 253302, 1, (0, 0)),), (), ()),
    107404031: ((), ((0, 2, 253302, 1, (0, 0)),), (), ()),
    107405032: ((), (), (), ()),
    107405033: ((), (), (), ()),
    107405034: ((), (), (), ()),
    107405035: ((), (), (), ()),
    107405036: ((), (), (), ()),
    107407011: ((), ((1, 2, 10740701, 1, (0, 0)),), (), ()),
    107407021: ((), ((1, 2, 10740702, 1, (0, 0)),), (), ()),
    1074050351: ((), (), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10740401: ((0, 10740401, 5),), 10740402: ((0, 10740402, 5),), 10740403: ((0, 10740403, 5),), 10740701: ((0, 10740701, 6), (1, 10740711, 5)), 10740702: ((0, 10740702, 6), (1, 10740712, 5))}

# RC224: extra-slot nominal attack; formula inputs are explicit raw values.
EXTRA_SLOT_ATTACKS = {10740111: (0, 1500, 1, 2),
 10740112: (0, 2000, 1, 2),
 10740113: (0, (10740113, 2000, ((500, ('2:1:107404133',)),)), 1, 2)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)),
 107404111: ((0, 5, 2, 502000, 1),),
 107404121: ((0, 5, 2, 502000, 1),),
 107404131: ((0, 5, 2, 502000, 1),),
 107404132: ((0, 5, 2, 107404133, 1),),
 107405113: ((0, 5, 2, 10740501, 1),),
 107407111: ((0, 5, 2, 502000, 1), (1, 5, 2, 107407114, 1)),
 107407114: ((0, 5, 2, 107407115, 1),),
 107408094: ((0, 5, 2, 107408093, 1),),
 107408111: ((0, 5, 2, 107408112, 1),),
 107408121: ((0, 5, 2, 107408122, 1),),
 107408311: ((0, 5, 2, 107408312, 1),),
 107408411: ((0, 5, 2, 107408412, 1),),
 107408421: ((0, 5, 2, 107408422, 1),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {107405111: ((0, 2, 107405112, ('#107405111', 0, 0)),),
 107408122: ((0, 2, 107408124, ('#107408123', 0, 0)),),
 107408511: ((0, 2, 107408512, ('#107408511', 0, 0)),),
 107408521: ((0, 2, 107408522, ('#107408511', 0, 0)),)}

BUFF_CHAIN_STABILITY_COMMANDS = {107408321: ((0, 4, ('1', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),), 107408212: ((0, 38, ('5', '13')),), 107408222: ((0, 38, ('5', '13')),)}

# RC233: observed removal target list; no inferred selector or quantity.
BUFF_CHAIN_EXTENDED_REMOVALS = {107408223: ((0, 6, ('2', '', '-1', '-1', '10', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
