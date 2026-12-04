"""Lind / 린드: reviewed data only; no automatic execution."""

DOLL_ID = 1059
DOLL_NAME_EN = 'Lind'
DOLL_NAME_KO = '린드'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {205904: ((105909041, 'hit_damage', 300, 'hit_damage', 1, '과격 붕해 1기 명중'),)}

PARTIAL_KEYS = (205904,)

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
    10590101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10590501: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10590502: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10590101: ((), (), (), ()),
    10590401: ((), ((0, 2, 10590401, 1, (0,)), (2, 1, 105904011, 1, (0,)), (3, 1, 910000020, 1, (0,))), (), ()),
    10590402: ((), ((0, 2, 10590402, 1, (0,)), (2, 1, 105904011, 1, (0,)), (3, 1, 910000020, 1, (0,))), (), ()),
    10590403: ((), ((0, 2, 10590402, 1, (0,)), (2, 1, 105904011, 1, (0,)), (3, 1, 910000020, 1, (0,)), (4, 1, 105904021, 1, (0,)), (5, 1, 10590403, 1, (0,)), (6, 1, 105904031, 1, (0,))), (), ()),
    10590501: ((), (), (), ()),
    10590502: ((), ((2, 2, 10590502, 2, (0,)),), (), ()),
    10590701: (((0, 1, 105907012),), (), (), ()),
    10590702: (((0, 1, 105907022),), (), (), ()),
    105907012: ((), (), (), ()),
    105907022: ((), (), (), ()),
}

# Rank-bound literal callback; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10590801, 105908011, 105908012, 800, (21,)),
    (3, 'rank_upgrade', 10590803, 105908031, 105908032, 1200, (21,)),
)

# RC222: only exact numeric buff commands are replayed; other commands remain unresolved.
PARTIAL_BUFF_CASTS = {10590401: ((0, 10590401, 5), (2, 105904011, 5), (3, 910000020, 5)),
 10590402: ((0, 10590402, 5), (2, 105904011, 5), (3, 910000020, 5)),
 10590403: ((0, 10590402, 5),
            (2, 105904011, 5),
            (3, 910000020, 5),
            (4, 105904021, 5),
            (5, 10590403, 5),
            (6, 105904031, 5))}
PARTIAL_UNRESOLVED_OPCODES = {10590401: (37,), 10590402: (37,), 10590403: (37,)}

# RC223: formula operands kept distinct from actual stack and stability loss.
CAST_ATTACK_COMPONENTS = {
    10590701: ((None,10590701,0,(10590701,1000,(('2:1:10590908',650),)),1,(105907012,2,(('2:1:10590908',2),))),
               (0,105907012,0,(105907011,1000,(('2:1:105908014',50),('2:1:105908024',50),('2:1:10590908',650))),1,(105907012,2,(('2:1:10590908',2),)))),
    10590702: ((None,10590702,0,(10590702,1200,(('2:1:10590908',650),)),1,(105907021,3,(('2:1:10590908',2),))),
               (0,105907022,0,(105907022,1200,(('2:1:105908014',100),('2:1:105908024',100),('2:1:10590908',650))),1,(105907021,3,(('2:1:10590908',2),)))),
}

# RC226: fixed field30 grant/full-removal references; activation remains observed.
BUFF_CHAIN_COMMANDS = {105909037: ((0, 5, 2, 105909034, 1),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {105904011: ((1, 2, 105904012, (1, 0)),),
 105904013: ((0, 2, 1059040131, (1, 0)),),
 105904014: ((0, 2, 105904011, (1, 0)), (1, 2, 910000020, (1, 0))),
 105904021: ((0, 2, 105904022, (1, 0)),),
 105904022: ((0, 2, 105904023, (1, 0)),),
 105907012: ((0, 1, 105907011, (1, 0)),),
 105907021: ((0, 1, 1059070211, (1, 0)),),
 1059040230: ((0, 2, 1059040231, (1, 0)),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {105905012: ((0, 1, 1059050121, ('#105905012', 0)),), 105905022: ((0, 1, 1059050221, ('#105905012', 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {105904011: ((2, 2, 105904011, (-1, -1, 0, -1)),),
 105904022: ((1, 2, 105904022, (-1, -1, 0, -1)),),
 105904023: ((0, 2, 105904023, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {105905013: ((0, 7, (2, 1, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {105904011: ((0, 17, ('0', '1', '1', '0')),), 105905011: ((0, 19, ('2', '2302', '0', '1', '0')),)}
