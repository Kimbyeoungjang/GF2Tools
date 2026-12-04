"""Nemesis / 네메시스: reviewed data only; no automatic execution."""

DOLL_ID = 1008
DOLL_NAME_EN = 'Nemesis'
DOLL_NAME_KO = '네메시스'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {200803: ((4008014, 'aoe_behit_dam', -200, 'received_damage_reduction_auxiliary', 1, '지정 효과 및 엄폐물 범위 피격'),)}

PARTIAL_KEYS = (200803,)

START_KEYS = ()

KEY_EVENTS = {200805: ('confirmed_marked_enemy_kill_gain', 1, 'confirmed_occurrence')}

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
    10080101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10080401: (('attack_coefficient', 'effective_attack', 1700, 0), ('base_stability_argument', 'none', 4, 1)),
    10080402: (('base_stability_argument', 'none', 4, 1),),
    10080403: (('base_stability_argument', 'none', 4, 1),),
    10080501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10080502: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10080701: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
    10080702: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10080101: ((), (), (), ()),
    10080401: ((), (), (), ()),
    10080402: ((), (), (), ()),
    10080403: ((), (), (), ()),
    10080501: ((), (), (), ()),
    10080502: ((), (), (), ()),
    10080701: ((), (), (), ()),
    10080702: ((), (), (), ()),
}

# Work 10: reviewed rank-bound direct buff field26 attack reference.
# Not a support activation, range, count, or resource rule.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10080801, 100808011, 100801011, 800),
    (1, 'rank_upgrade', 10080802, 100808011, 100801011, 800),
    (4, 'rank_upgrade', 10080803, 100808011, 100801011, 800),
)


BUFF_CHAIN_BRIDGE_COMMANDS = {100804011: ((0, 1, 100804013, (1, 0)),),
 100804031: ((0, 2, 10080403, (1, 0)),),
 100805011: ((0, 1, 10080501, (1, 0)),),
 100805012: ((1, 1, 910000003, (1, 0)),),
 100805013: ((0, 1, 10080502, (1, 0)),),
 100807011: ((0, 2, 252201, (1, 0)),),
 100807021: ((0, 1, 100807022, (1, 0)),),
 100807022: ((1, 1, 910000003, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {100807022: ((2, 1, 100807022, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {100805012: ((0, 7, (2, 1, 0)),), 100807022: ((0, 7, (1, 1, 0)),)}
