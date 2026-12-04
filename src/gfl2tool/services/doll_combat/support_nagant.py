"""Nagant / 나강: reviewed data only; no automatic execution."""

DOLL_ID = 1026
DOLL_NAME_EN = 'Nagant'
DOLL_NAME_KO = '나강'
DOLL_ROLE = 'support'

KEY_EFFECTS = {202603: ((102609031, 'behit_damage', -100, 'received_damage_reduction_auxiliary', 1, '디버프 보유 적의 공격'),),
 202605: ((102609041, 'crit', 100, 'crit_rate', 1, '대상 방어 디버프'),
          (102609041, 'crit_mult', 100, 'crit_mult', 1, '대상 방어 디버프'))}

PARTIAL_KEYS = (202603, 202605)

START_KEYS = (202601,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {202605: (('target_defense_debuff', 'is', False, None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {10260702: ('target_defense_debuff', 1, 0, 0, 102607021, '정의의 사도'),
 10260703: ('target_defense_debuff', 1, 0, 0, 102607031, '정의의 사도')}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10260101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10260401: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 4, 1)),
    10260402: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 4, 1)),
    10260403: (('attack_coefficient', 'effective_attack', 1600, 0), ('base_stability_argument', 'none', 4, 1)),
    10260501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 4, 1)),
    10260701: (('attack_coefficient', 'effective_attack', 700, 0), ('base_stability_argument', 'none', 3, 1)),
    10260702: (('attack_coefficient', 'effective_attack', 700, 0), ('base_stability_argument', 'none', 3, 1)),
    10260703: (('attack_coefficient', 'effective_attack', 700, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10260101: ((), (), (), ()),
    10260401: ((), (), (), ()),
    10260402: ((), (), (), ()),
    10260403: ((), (), (), ()),
    10260501: ((), (), (), ()),
    10260701: (((0, 2, 102607011), (1, 1, 102607012)), (), (), ()),
    10260702: (((0, 2, 102607021), (1, 1, 102607022)), (), (), ()),
    10260703: (((0, 2, 102607031), (1, 1, 102607032)), (), (), ()),
    102607011: ((), ((2, 2, 340901, 1, (0,)),), (), ()),
    102607012: ((), (), (), ()),
    102607021: ((), ((2, 2, 340901, 1, (0,)),), (), ()),
    102607022: ((), (), (), ()),
    102607031: ((), ((2, 2, 340901, 1, (0,)),), (), ()),
    102607032: ((), (), (), ()),
}

# Rank-bound literal callback; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10260801, 102608014, 102608014, 500, (13,)),
    (5, 'rank_upgrade', 10260802, 102608024, 102608024, 800, (13,)),
    (6, 'rank_upgrade', 10260803, 102608034, 102608034, 800, (13,)),
)

# RC201: reviewed per-hit category or explicit guard projection.
OBSERVED_KEY_PREDICATES = {202605: (102609041, 'target_defense_debuff')}


BUFF_CHAIN_BRIDGE_COMMANDS = {10260501: ((0, 2, 340901, (1, 0)),),
 102604011: ((0, 2, 261102, (1, 0)), (1, 1, 102604012, (1, 0))),
 102604021: ((0, 2, 10260402, (1, 0)),),
 102607023: ((0, 2, 102607021, (1, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {102607021: ((0, 8, ('*5', '1', '1', '2')),)}
