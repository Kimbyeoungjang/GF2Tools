"""Ksenia / 크세니아: reviewed data only; no automatic execution."""

DOLL_ID = 1036
DOLL_NAME_EN = 'Ksenia'
DOLL_NAME_KO = '크세니아'
DOLL_ROLE = 'support'

KEY_EFFECTS = {203603: ((103609022, 'life_steal', 100, 'life_steal_auxiliary', 1, '연소 피해 이후 회복'),)}

PARTIAL_KEYS = (203603,)

START_KEYS = ()

KEY_EVENTS = {203606: ('confirmed_action_end_gain', 1, 'confirmed_occurrence')}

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
    10360101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10360401: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 5, 1)),
    10360402: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 5, 1)),
    10360403: (('attack_coefficient', 'effective_attack', 1600, 1), ('base_stability_argument', 'none', 5, 2)),
    10360501: (('attack_coefficient', 'effective_attack', 750, 0), ('base_stability_argument', 'none', 2, 1)),
    10360502: (('attack_coefficient', 'effective_attack', 750, 0), ('base_stability_argument', 'none', 2, 1)),
    10360701: (('heal_nominal', 'effective_attack', 1300, 0),),
    10360702: (('heal_nominal', 'effective_attack', 1300, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10360101: ((), (), (), ()),
    10360401: ((), (), (), ()),
    10360402: ((), (), (), ()),
    10360403: ((), ((0, 2, 103604034, 1, (0,)),), (), ()),
    10360501: (((0, 2, 103605011), (1, 1, 103605012)), ((2, 2, 310901, 2, (0, 0)),), (), ()),
    10360502: (((0, 2, 103605021), (1, 1, 103605022)), ((2, 2, 310901, 2, (0, 0)), (3, 2, 310401, 1, (0, 0))), (), ()),
    10360701: ((), ((2, 2, 310301, 1, (0,)), (3, 2, 10360701, 1, (0,)), (4, 2, 103607012, 1, (0,))), (), ()),
    10360702: ((), ((0, 2, 103607021, 1, (0,)), (2, 2, 103607023, 1, (0,)), (4, 2, 310301, 1, (0,)), (5, 2, 10360702, 1, (0,)), (6, 2, 103607024, 1, (0,))), (), ()),
    103605011: ((), ((2, 1, 103605011, 1, (0, 0)),), (), ()),
    103605012: ((), ((2, 2, 310901, 2, (0, 0)),), (), ()),
    103605021: ((), ((2, 1, 103605011, 1, (0, 0)),), (), ()),
    103605022: ((), ((2, 2, 310901, 2, (0, 0)), (3, 2, 310401, 1, (0, 0))), (), ()),
}

# Work 10: reviewed rank-bound direct buff field26 attack reference.
# Not a support activation, range, count, or resource rule.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_upgrade', 10360801, 103608012, 103608011, 800),
    (2, 'rank_upgrade', 10360802, 103608022, 103608021, 800),
    (4, 'rank_upgrade', 10360803, 103608032, 103608031, 800),
)


BUFF_CHAIN_BRIDGE_COMMANDS = {103604011: ((0, 1, 310301, (1, 0)), (1, 1, 310202, (1, 0))),
 103604021: ((0, 1, 310301, (1, 0)), (1, 1, 310202, (1, 0))),
 103604022: ((0, 1, 103604023, (1, 0)),),
 103604031: ((0, 1, 310301, (1, 0)), (1, 1, 310202, (1, 0))),
 103604032: ((0, 1, 103604033, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {310301: ((0, 6, 2, 310301, None),)}
