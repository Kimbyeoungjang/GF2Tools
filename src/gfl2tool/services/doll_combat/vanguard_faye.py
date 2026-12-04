"""Faye / 페이: reviewed data only; no automatic execution."""

DOLL_ID = 1043
DOLL_NAME_EN = 'Faye'
DOLL_NAME_KO = '페이'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {204302: ((10430932, 'hit_damage', 200, 'hit_damage', 1, '회전파쇄격 1기 명중'),),
 921043: ((104309082, 'shield_armor', -500, 'defense_ignore', 1, '지정 효과 대상 공격'),
          (104309085, 'pow', 150, 'attack_buff', 1, '지정 효과 대상 공격'))}

PARTIAL_KEYS = (204302, 921043)

START_KEYS = (204303,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10430701: ('fixed', 2, '섬광 찢기'), 10430702: ('fixed', 2, '섬광 찢기')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10430701: 1, 10430702: 1}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10430101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10430401: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 3, 1)),
    10430402: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 3, 1)),
    10430403: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 3, 1)),
    10430501: (('attack_coefficient', 'effective_attack', 800, 3), ('base_stability_argument', 'none', 2, 4)),
    10430502: (('attack_coefficient', 'effective_attack', 1000, 3), ('base_stability_argument', 'none', 2, 4)),
    10430701: (('attack_coefficient', 'effective_attack', 1200, 2), ('base_stability_argument', 'none', 4, 3)),
    10430702: (('attack_coefficient', 'effective_attack', 1400, 2), ('base_stability_argument', 'none', 4, 3)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10430101: ((), (), (), ()),
    10430401: ((), (), (), ()),
    10430402: ((), ((2, 1, 10430402, 1, (0,)),), (), ()),
    10430403: ((), ((2, 1, 10430402, 1, (0,)),), (), ()),
    10430501: (((0, 2, 10430511),), ((0, 2, 10430501, 1, (0,)), (1, 2, 10430501, ('formula', 10430501), (0,)), (5, 2, 300601, 1, (0,))), (), ()),
    10430502: (((0, 2, 10430522),), ((0, 2, 10430501, 1, (0,)), (1, 2, 10430501, ('formula', 10430501), (0,)), (5, 2, 300602, 1, (0,))), (), ()),
    10430511: ((), ((0, 1, 10430511, 1, (0,)), (1, 1, 10430521, 1, (0,)), (2, 1, 910000020, 1, (0,))), (), ()),
    10430522: ((), ((0, 1, 10430512, 1, (0,)), (1, 1, 10430521, 1, (0,)), (2, 1, 910000020, 1, (0,))), (), ()),
    10430701: ((), ((0, 2, 10430501, 2, (0,)),), (), ()),
    10430702: ((), ((0, 2, 10430501, 2, (0,)),), (), ()),
}

# Literal formula arithmetic over confirmed source arguments, not automatic acquisition.
BUFF_QUANTITY_FORMULAS = {10430501: (0, (1,), ('potential,1',))}


BUFF_CHAIN_BRIDGE_COMMANDS = {10430812: ((0, 2, 10430822, (1, 0)),), 10430822: ((0, 2, 10430501, (2, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10430451: ((0, 2, 10430501, (6, 0, 0, -1)),)}
