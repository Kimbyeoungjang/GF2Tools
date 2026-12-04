"""Qiuhua / 추화: reviewed data only; no automatic execution."""

DOLL_ID = 1048
DOLL_NAME_EN = 'Qiuhua'
DOLL_NAME_KO = '추화'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {921048: ((104809086, 'shield_armor', -150, 'defense_ignore', 1, '지정 공격 피해'),)}

PARTIAL_KEYS = (921048,)

START_KEYS = (204801,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}


SKILL_TERMS = {10480401: ('spend_all', 900, 50, None, 10480401, 0, '육즙 가두기'),
 10480402: ('spend_all', 900, 50, None, 10480401, 0, '육즙 가두기'),
 10480403: ('spend_all', 900, 50, None, 10480401, 0, '육즙 가두기')}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# Confirmed post-cast outcomes; not automatic trigger detection.
SKILL_OUTCOMES = {10480701: ('confirmed', 0, ((10480401, 10480402, 10480403),), 'reduce', 1, 1048070111, '하늘 높이 비상'),
 10480702: ('confirmed', 0, ((10480401, 10480402, 10480403),), 'reduce', 1, 1048070211, '하늘 높이 비상')}

# Confirmed buff field30 cooldown commands; not trigger inference.
SKILL_OUTCOME_COMMANDS = {10480701: (1048070111, (1,)), 10480702: (1048070211, (1,))}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10480101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 4, 1)),
    10480401: (('base_stability_argument', 'none', 3, 2),),
    10480402: (('base_stability_argument', 'none', 3, 2),),
    10480403: (('base_stability_argument', 'none', 3, 2),),
    10480501: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 4, 1)),
    10480502: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 4, 1)),
    10480701: (('attack_coefficient', 'effective_attack', 300, 1), ('base_stability_argument', 'none', 2, 2)),
    10480702: (('base_stability_argument', 'none', 2, 2),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10480101: ((), (), (), ()),
    10480401: ((), (), (), ()),
    10480402: ((), (), (), ()),
    10480403: ((), (), (), ()),
    10480501: ((), (), (), ()),
    10480502: ((), ((2, 1, 501006, 1, (0,)),), (), ()),
    10480701: ((), (), ((0, 3, False, ()),), ()),
    10480702: ((), (), ((0, 3, False, ()),), ()),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {1048040314: ((0, 2, 1048040315, (1, 0)),),
 1048050113: ((0, 2, 1048050114, (1, 0)),),
 1048050117: ((0, 2, 1048050118, (1, 0)),),
 1048050211: ((0, 2, 1048050212, (1, 0)),),
 1048050213: ((0, 2, 1048050214, (1, 0)),),
 1048050215: ((0, 2, 1048050216, (1, 0)),),
 1048070111: ((0, 2, 502000, (1, 0)),),
 1048070211: ((0, 2, 502000, (1, 0)), (2, 2, 214201, (1, 0)), (3, 2, 212201, (1, 0)))}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None))}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {104808033: ((0, 1, 104808034, ('#104808034', 0)),), 104808043: ((0, 1, 104808044, ('#104808044', 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {1048040114: ((0, 7, (-6, 2, 0)),), 1048040212: ((0, 7, (-6, 2, 0)),), 1048040312: ((0, 7, (-6, 2, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {1048070111: ((1, 8, ('*2', '1', '1', '2')),), 1048070211: ((1, 8, ('*2', '1', '1', '2')),), 1048070212: ((0, 1, ('1', 'pow', '500', '2', '0', '0', '2', '0', '0', 'pow', '', '32', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
