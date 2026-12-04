"""Lewis / 루이스: reviewed data only; no automatic execution."""

DOLL_ID = 1062
DOLL_NAME_EN = 'Lewis'
DOLL_NAME_KO = '루이스'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {206204: ((106209041, 'hit_damage', 150, 'hit_damage', 1, '지정 효과 보유자 공격'),),
 921062: ((106209086, 'crit_mult', 60, 'crit_mult', 8, '3급 양철 호위대 소비 스택'),
          (106209086, 'element_add_fire', 60, 'hit_damage', 8, '3급 양철 호위대 소비 스택'))}

PARTIAL_KEYS = (206204, 921062)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {921062: ('element_add_fire', 'fire')}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10620101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10620401: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 5, 2)),
    10620402: (('base_stability_argument', 'none', 5, 2),),
    10620403: (('base_stability_argument', 'none', 5, 2),),
    10620501: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10620502: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 2, 1)),
    10620701: (('base_stability_argument', 'none', 3, 1),),
    10620702: (('base_stability_argument', 'none', 3, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10620101: ((), (), (), ()),
    10620401: ((), ((0, 1, 10620401, 1, (0,)),), (), ()),
    10620402: (((0, 1, 10620412),), ((0, 1, 10620401, 1, (0, 0)),), (), ()),
    10620403: (((0, 1, 10620413),), ((0, 1, 10620403, 1, (0, 0)),), (), ()),
    10620412: ((), ((0, 1, 10620401, 1, (0, 0)),), (), ()),
    10620413: ((), ((0, 1, 10620403, 1, (0, 0)),), (), ()),
    10620501: ((), ((2, 2, 310402, 1, (0,)),), (), ()),
    10620502: ((), ((2, 2, 310402, 1, (0, 0)),), (), ()),
    10620701: ((), ((2, 1, 10620701, 2, (0, 0)),), (), ()),
    10620702: ((), ((2, 1, 10620702, 2, (0, 0)),), (), ()),
}

# Selected rank-bound literal callback family; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_auxiliary', 106208011, 10620801, 10620811, 1100, (22, 22, 22, 22)),
    (1, 'rank_auxiliary', 106208021, 10620802, 10620812, 1300, (22, 22, 22, 22)),
    (6, 'rank_auxiliary', 106208031, 10621803, 10621813, 1400, (22, 22, 22, 22)),
)


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10620422: ((0, 5, 2, 205202, 1),),
 106208211: ((0, 5, 2, 106208212, 1),),
 106208213: ((0, 5, 2, 106208214, 1),),
 106208215: ((0, 5, 2, 106208216, 1),),
 106208221: ((0, 5, 2, 106208222, 1),),
 106208223: ((0, 5, 2, 106208224, 1),),
 106208225: ((0, 5, 2, 106208226, 1),),
 106208233: ((0, 5, 2, 106208234, 1),),
 106208235: ((0, 5, 2, 106208236, 1),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {10620512: ((0, 1, 106205121, ('#10620512', 0, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {106208212: ((0, 2, 106208212, (1, 0, 0, 0, 0)),),
 106208214: ((0, 2, 106208214, (1, 0, 0, 0, 0)),),
 106208216: ((0, 2, 106208216, (1, 0, 0, 0, 0)),),
 106208222: ((0, 2, 106208222, (1, 0, 0, 0, 0)),),
 106208224: ((0, 2, 106208224, (1, 0, 0, 0, 0)),),
 106208226: ((0, 2, 106208226, (1, 0, 0, 0, 0)),),
 106208234: ((0, 2, 106208234, (1, 0, 0, 0, 0)),),
 106208236: ((0, 2, 106208236, (1, 0, 0, 0, 0)),)}
