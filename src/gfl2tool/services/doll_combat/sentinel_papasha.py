"""Papasha / 파파샤: reviewed data only; no automatic execution."""

DOLL_ID = 1040
DOLL_NAME_EN = 'Papasha'
DOLL_NAME_KO = '파파샤'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {204002: ((104018012, 'hit_damage', 200, 'hit_damage', 1, '시티 가디언 지정 상태'),),
 204003: ((104018022, 'pow', 100, 'summon_attack_auxiliary', 1, '시티 가디언 공격력'),),
 921040: ((104009084, 'hit_damage', 500, 'summon_damage_auxiliary', 1, '시티 가디언 피해'),
          (104009085, 'hit_damage', 300, 'ally_summon_damage_auxiliary', 1, '시티 가디언 존재 시 아군 소환물 피해'))}

PARTIAL_KEYS = (204002, 204003, 921040)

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
    10400101: (('attack_coefficient', 'effective_attack', 600, 0), ('base_stability_argument', 'none', 3, 1)),
    10400401: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
    10400402: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
    10400403: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 3, 1)),
    10400501: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10400502: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10400101: ((), (), (), ()),
    10400401: (((0, 2, 10400411),), (), (), ()),
    10400402: (((0, 2, 10400412),), (), (), ()),
    10400403: (((0, 2, 10400413),), (), (), ()),
    10400411: ((), ((0, 2, 10400401, 1, (0,)),), (), ()),
    10400412: ((), ((0, 2, 10400402, 1, (0,)),), (), ()),
    10400413: ((), ((0, 2, 10400443, 1, (0,)), (1, 2, 10401445, 1, (0,)), (2, 2, 10400403, 1, (0,))), (), ()),
    10400501: ((), (), (), ()),
    10400502: ((), (), (), ()),
    10400701: (((0, 2, 10400731), (1, 2, 10400741)), ((0, 2, 10400701, 1, (0,)),), (), ()),
    10400702: (((0, 2, 10400731), (1, 2, 10400741)), ((0, 2, 10400701, 1, (0,)),), (), ()),
    10400731: ((), (), (), ()),
    10400741: ((), ((2, 2, 10400741, 1, (0,)),), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10400701: ((0, 10400701, 5),), 10400702: ((0, 10400701, 5),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {10400721: ((0, 2, 10400731, (1, 0)),),
 10400751: ((0, 2, 10400761, (1, 0)),),
 10400823: ((0, 2, 10400803, (3, 0)),),
 10400833: ((0, 2, 10400803, (1, 0)),),
 10400843: ((0, 2, 10400863, (1, 0)),),
 10400873: ((0, 2, 10400883, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10400803: ((0, 2, 10400803, (-1, -1, 0, -1)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {10400421: ((0, 19, ('2', '1040401', '0', '#10400421', '1')),), 10400422: ((0, 19, ('2', '1040402', '0', '#10400422', '1')),)}
