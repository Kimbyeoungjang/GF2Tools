"""Liushih / 류시: reviewed data only; no automatic execution."""

DOLL_ID = 1072
DOLL_NAME_EN = 'Liushih'
DOLL_NAME_KO = '류시'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

START_KEYS = ()

KEY_EVENTS = {207206: ('confirmed_ally_attack_gain', 1, 'per_source_whole_turn')}

TURN_LIMITS = {}

COOLDOWN_RULES = {921072: (107209082, '*5', (10720701, 10720702), 'reset', 0, True)}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10720101: (('base_stability_argument', 'none', 2, 1),),
    10720401: (('attack_coefficient', 'effective_attack', 900, 1), ('base_stability_argument', 'none', 2, 2)),
    10720402: (('attack_coefficient', 'effective_attack', 1200, 1), ('base_stability_argument', 'none', 2, 2)),
    10720501: (('attack_coefficient', 'effective_attack', 900, 1), ('base_stability_argument', 'none', 2, 2)),
    10720502: (('attack_coefficient', 'effective_attack', 1200, 1), ('base_stability_argument', 'none', 2, 2)),
    10720503: (('attack_coefficient', 'effective_attack', 1200, 1), ('base_stability_argument', 'none', 2, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10720101: ((), (), (), ()),
    10720401: ((), (), (), ()),
    10720402: ((), (), (), ()),
    10720501: ((), (), (), ()),
    10720502: ((), (), (), ()),
    10720503: ((), (), (), ()),
    10720701: ((), (), ((0, 1, False, (0,)),), ()),
    10720702: (((0, 2, 107207021),), (), ((0, 1, False, (0,)),), ()),
    107207021: ((), (), (), ()),
}

# RC221: opcode13 raw operand, not an inferred activation or skill call.
OPCODE13_CASTS = {10720701: (0, 1), 10720702: (0, 1)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)),
 503000: ((1, 5, 2, 509998, 1), (2, 6, 2, 503000, None)),
 107204111: ((0, 5, 2, 10720401, 1),),
 107204112: ((0, 6, 2, 10721811, None),),
 107204121: ((0, 5, 2, 10720402, 1),),
 107205112: ((0, 6, 2, 503000, None), (1, 5, 2, 503000, 1)),
 107207112: ((0, 5, 2, 502000, 1),),
 107207113: ((0, 6, 2, 10720401, None), (1, 6, 2, 10720402, None), (2, 6, 2, 10721811, None)),
 107207123: ((0, 6, 2, 10721811, None),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {107205111: ((0, 2, 10720501, ('#10720501', 0, 0)),),
 107205114: ((0, 2, 10720511, ('#10720501', 0, 0)),),
 107205121: ((0, 2, 10720502, ('#10720501', 0, 0)),),
 107205124: ((0, 2, 10720512, ('#10720501', 0, 0)),),
 107205131: ((0, 2, 10720502, ('#10720503', 0, 0)),),
 107205134: ((0, 2, 10720512, ('#10720503', 0, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {107205113: ((0, 7, (-6, 2, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),), 503000: ((0, 17, ('-1', '1', '1', '0', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain', (503000, 0): 'Buff_SecondAp'}

# RC238 Korean display candidate, not an execution of #10720101.
# (basic skill, base percent, initial attack interval, coefficient pp, cap pp)
BASIC_COEFFICIENT_RULE = (10720101, 90, 60, 5, 50)
# (coefficient pp per stack, crit pp per stack, reachable ranks)
SINGLE_COEFFICIENT_RULES = {
    10720501: (10, 0, (0, 1, 2)),
    10720502: (20, 0, (3, 4, 5, 6)),
    10720511: (10, 5, (0, 1, 2)),
    10720512: (20, 5, (3, 4, 5, 6)),
}

# RC244: current passive -> observed initial Pegasus spawn, not automatic.
# rank: (passive root, introducing rank, callback skill, model)
PEGASUS_PASSIVE_SPAWN = {
    r: (10720801, 0, 107208011, 10721) if r == 0 else
       (10720802, 1, 107208021, 10722) if r < 5 else
       (10720803, 5, 107208021, 10722)
    for r in range(7)
}
