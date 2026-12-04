"""Groza / 그로자: reviewed data only; no automatic execution."""

DOLL_ID = 1017
DOLL_NAME_EN = 'Groza'
DOLL_NAME_KO = '그로자'
DOLL_ROLE = 'bulwark'

KEY_EFFECTS = {201703: ((101709032, 'accept_heal', 500, 'heal_auxiliary', 1, '체력 30% 미만 수신 치료'),),
 201705: ((101709011, 'aoe_behit_dam', -200, 'received_damage_reduction_auxiliary', 1, '지정 효과 보유 범위 피격'),)}

PARTIAL_KEYS = (201703, 201705)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10170701: ('per_ally', 1, '완벽 엄호'), 10170702: ('per_ally', 1, '완벽 엄호')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10170701: 2, 10170702: 2}
# Caller must confirm these direct grant recipients equal eligible gain recipients.
SKILL_GAIN_RECIPIENT_GRANTS = {10170701: (0, 301300), 10170702: (0, 301300)}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10170101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 4, 1)),
    10170401: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 4, 1)),
    10170402: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 4, 1)),
    10170403: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 4, 1)),
    10170501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 5, 1)),
    10170502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 5, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10170101: ((), (), (), ()),
    10170401: ((), ((2, 2, 253201, 1, (0,)),), (), ()),
    10170402: ((), ((2, 2, 253201, 1, (0,)),), (), ()),
    10170403: ((), ((2, 2, 253202, 1, (0,)),), (), ()),
    10170501: ((), ((2, 2, 253201, 1, (0,)),), (), ()),
    10170502: ((), ((2, 2, 253201, 1, (0,)),), (), ()),
    10170701: (((0, 2, 101707011),), ((0, 2, 301300, 2, (0,)), (1, 2, 202202, 1, (0,))), (), ()),
    10170702: (((0, 2, 101707021),), ((0, 2, 301300, 2, (0,)), (1, 2, 202202, 1, (0,))), (), ()),
    101707011: ((), ((0, 2, 202203, 1, (0,)), (1, 2, 301300, 2, (0,)), (2, 1, 101708018, 2, (0,)), (3, 1, 910000003, 1, (0,))), (), ()),
    101707021: ((), ((0, 2, 202203, 1, (0,)), (1, 2, 301300, 2, (0,)), (2, 1, 910000003, 1, (0,)), (3, 1, 101708018, 2, (0,))), (), ()),
}

# Rank-bound literal callback; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10170801, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (4, 'rank_upgrade', 10170802, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (6, 'rank_upgrade', 10170803, 101708016, 101708016, 800, (22, 22, 22, 22)),
)


BUFF_CHAIN_BRIDGE_COMMANDS = {101705021: ((2, 2, 910000003, (1, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {101705021: ((1, 7, (1, 2, 0)),)}

BUFF_CHAIN_STABILITY_COMMANDS = {101705021: ((0, 4, ('4', '0')),)}
