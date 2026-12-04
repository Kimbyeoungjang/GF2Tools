"""Basti / 바스티: reviewed data only; no automatic execution."""

DOLL_ID = 1071
DOLL_NAME_EN = 'Basti'
DOLL_NAME_KO = '바스티'
DOLL_ROLE = 'support'

KEY_EFFECTS = {207102: ((107109021, 'element_add_poison', 70, 'ally_damage_auxiliary', 1, '지정 아군 타일 존재 산성 피해'),),
 921071: ((107109084, 'pow', 100, 'attack_buff', 3, '아군 산성 타일 레벨 및 산성 타격'),)}

PARTIAL_KEYS = (207102, 921071)

START_KEYS = (207101,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {921071: (('element', 'not_in', (None, 'acid'), None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10710101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10710401: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 2, 1)),
    10710402: (('base_stability_argument', 'none', 2, 1),),
    10710403: (('base_stability_argument', 'none', 2, 1),),
    10710501: (('heal_nominal', 'effective_attack', 1000, 2), ('stability_recovery', 'none', 5, 4), ('cleanse_limit', 'none', 2, 3)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10710101: ((), (), (), ()),
    10710401: (((0, 2, 107104012),), ((2, 2, 10710401, 1, (0, 0)), (3, 1, 107104011, 1, (0, 0))), (), ()),
    10710402: (((0, 2, 107104012), (1, 2, 107104021)), ((2, 2, 10710401, 1, (0, 0)), (3, 1, 107104011, 1, (0, 0)), (4, 2, 10590502, 2, (0, 0))), (), ()),
    10710403: (((0, 2, 107104012), (1, 2, 107104032)), ((2, 2, 10710403, 3, (0, 0)), (3, 1, 107104031, 1, (0, 0)), (4, 2, 10590502, 2, (0, 0))), (), ()),
    10710501: ((), ((5, 2, 301702, 1, (0, 0)), (6, 1, 501000, 1, (0, 0))), ((1, 1, False, (1,)),), ()),
    10710701: (((0, 2, 107107013),), (), (), ()),
    10710702: (((0, 2, 107107023),), (), (), ()),
    10710703: (((0, 2, 107107033),), (), (), ()),
    107104012: ((), (), (), ()),
    107104021: ((), (), (), ()),
    107104032: ((), (), (), ()),
    107107013: ((), (), (), ()),
    107107023: ((), (), (), ()),
    107107033: ((), (), (), ()),
}

# Selected rank-bound literal callback family; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10710401, 107104011, 107104011, 1000, (36,)),
    (4, 'rank_upgrade', 10710402, 107104011, 107104011, 1000, (36,)),
    (5, 'rank_upgrade', 10710403, 107104031, 107104031, 2000, (36,)),
)

# RC221: direct literal summon command index and model.
DIRECT_SUMMON_CASTS = {10710701: (0, 10711), 10710702: (0, 10712), 10710703: (0, 10713)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10710823: ((2, 5, 1, 1071080121, 1),),
 107104033: ((0, 5, 1, 1071040331, 1),),
 107107011: ((0, 5, 1, 107107015, 1),),
 107107014: ((0, 5, 1, 1071070141, 2),),
 107107015: ((1, 5, 2, 1071070151, 1), (2, 6, 2, 107107015, None)),
 107107024: ((0, 5, 1, 1071070241, 3),),
 107108012: ((2, 5, 1, 1071080121, 1),),
 1071070311: ((0, 5, 2, 1071070312, 1),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {1071070313: ((0, 2, 1071070312, ('#1071070313', 0, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {1071070141: ((0, 1, 1071070141, (1, 0, 0, 1, 0)),), 1071070241: ((0, 1, 1071070241, (1, 0, 0, 1, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {10710823: ((0, 3, ('1', 'pow', '800', '0', '0', 'pow', '')),), 107108012: ((0, 3, ('1', 'pow', '800', '0', '0', 'pow', '')),)}

BUFF_CHAIN_STABILITY_COMMANDS = {10710823: ((1, 4, ('1', '0')),), 107108012: ((1, 4, ('1', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {107107015: ((0, 17, ('0', '1', '1', '0')),)}
