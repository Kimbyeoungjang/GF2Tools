"""Peri / 페리: reviewed data only; no automatic execution."""

DOLL_ID = 1053
DOLL_NAME_EN = 'Peri'
DOLL_NAME_KO = '페리'
DOLL_ROLE = 'bulwark'

KEY_EFFECTS = {205302: ((105309021, 'shield_armor', 50, 'defense_auxiliary', 6, '지정 효과 스택'),),
 205306: ((105309061, 'hit_damage', 100, 'hit_damage', 1, '대상 연소계 디버프'),),
 921053: ((105309082,
           'behit_damage',
           -50,
           'ally_received_damage_reduction_auxiliary',
           6,
           '지정 스택에 따른 다른 아군 피해 감소'),)}

PARTIAL_KEYS = (205302, 921053)

START_KEYS = (205301,)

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
    10530101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10530501: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 4, 1)),
    10530502: (('base_stability_argument', 'none', 4, 1),),
    10530701: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10530702: (('base_stability_argument', 'none', 2, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10530101: (((0, 1, 10530111),), (), (), ()),
    10530111: ((), (), (), ()),
    10530401: ((), ((0, 1, 10530801, 6, (0,)), (1, 1, 10530411, 1, (0,)), (2, 1, 10530421, 1, (0,))), (), ()),
    10530402: ((), ((0, 1, 10530801, 6, (0,)), (1, 1, 10530411, 1, (0,)), (2, 1, 10530422, 1, (0,)), (3, 1, 105304222, 1, (0,))), (), ()),
    10530403: ((), ((0, 1, 10530801, 6, (0,)), (1, 1, 10530412, 1, (0,)), (2, 1, 10530423, 1, (0,)), (3, 1, 105304232, 1, (0,))), (), ()),
    10530501: ((), (), (), ()),
    10530502: ((), (), (), ()),
    10530701: ((), ((2, 2, 310402, 1, (0,)),), (), ()),
    10530702: ((), ((2, 2, 310402, 1, (0,)),), (), ()),
}

# Shield base and cap, separate displayed grant modifier.
SHIELD_RECEIPTS = {
    10530401: (10530411, 'effective_max_hp', 500, None, 0, 0, 'self'),
    10530402: (10530411, 'effective_max_hp', 500, None, 0, 0, 'self'),
    10530403: (10530412, 'effective_max_hp', 500, None, 0, 0, 'self'),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {10530511: ((0, 1, 105305111, (1, 0)), (2, 1, 105305011, (1, 0)), (4, 1, 10530801, (2, 0))),
 10530512: ((0, 1, 105305121, (1, 0)), (2, 1, 105305021, (1, 0)), (4, 1, 10530801, (2, 0))),
 10530711: ((0, 1, 105307111, (1, 0)), (2, 1, 105307011, (1, 0)), (4, 1, 10530801, (3, 0))),
 10530712: ((0, 1, 105307121, (1, 0)), (2, 1, 105307021, (1, 0)), (4, 1, 10530801, (3, 0)))}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10530511: ((1, 1, 105305111, (-1, -1, 0, -1)), (3, 1, 105305011, (-1, -1, 0, -1))),
 10530512: ((1, 1, 105305121, (-1, -1, 0, -1)), (3, 1, 105305021, (-1, -1, 0, -1))),
 10530711: ((1, 1, 105307111, (-1, -1, 0, -1)), (3, 1, 105307011, (-1, -1, 0, -1))),
 10530712: ((1, 1, 105307121, (-1, -1, 0, -1)), (3, 1, 105307021, (-1, -1, 0, -1)))}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {105305111: ((0, 34, ('1', 'HpChange', '#105305011', '0')),),
 105305121: ((0, 34, ('1', 'HpChange', '#105305021', '0')),),
 105307111: ((0, 34, ('1', 'HpChange', '#105307011', '0')),),
 105307121: ((0, 34, ('1', 'HpChange', '#105307021', '0')),)}

# RC233: observed removal target list; no inferred selector or quantity.
BUFF_CHAIN_EXTENDED_REMOVALS = {10530512: ((5, 6, ('2', '', '-1', '-1', '9', '1')),),
 10530801: ((0, 6, ('2', '10530801', '#10530801', '0', '0', '0')),)}
