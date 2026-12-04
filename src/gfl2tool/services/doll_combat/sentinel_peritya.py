"""Peritya / 페리티아: reviewed data only; no automatic execution."""

DOLL_ID = 1021
DOLL_NAME_EN = 'Peritya'
DOLL_NAME_KO = '페리티아'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {921021: ((102109082, 'hit_damage', 50, 'hit_damage', 5, '산성 타격의 적용 디버프 스택'),)}

PARTIAL_KEYS = (921021,)

START_KEYS = (202105,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {921021: (('element', 'not_in', (None, 'acid'), None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {10210701: ('per_enemy', 1, 0, 0, 10210701, '영역 제압'), 10210702: ('per_enemy', 1, 0, 0, 10210702, '영역 제압')}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10210101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10210401: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10210402: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10210403: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10210501: (('attack_coefficient', 'effective_attack', 850, 0), ('base_stability_argument', 'none', 1, 1)),
    10210502: (('attack_coefficient', 'effective_attack', 850, 0), ('base_stability_argument', 'none', 1, 1)),
    10210701: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 3, 1)),
    10210702: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10210101: ((), (), (), ()),
    10210401: (((0, 2, 102109082),), (), (), ()),
    10210402: (((0, 2, 102109082),), (), (), ()),
    10210403: (((0, 2, 102109082),), (), (), ()),
    10210501: ((), (), (), ()),
    10210502: ((), (), (), ()),
    10210701: (((0, 2, 102107012), (1, 2, 102107011)), ((3, 1, 910000004, 1, (0,)),), (), ()),
    10210702: (((0, 2, 102107022), (1, 2, 102107021)), ((3, 1, 910000004, 1, (0,)),), (), ()),
    102107011: ((), (), (), ()),
    102107012: ((), ((3, 1, 910000004, 1, (0,)),), (), ()),
    102107021: ((), (), (), ()),
    102107022: ((), ((3, 1, 910000004, 1, (0,)),), (), ()),
    102109082: ((), (), (), ()),
}

# Work 05: original grade field4 passive references and buff field26 callbacks.
# These are observed-reference selectors only; not a support trigger or cap rule.
OBSERVED_CALLBACK_REFERENCES = {
    0: (0, 10210801, 102108014, 102108011),
    1: (0, 10210801, 102108014, 102108011),
    2: (0, 10210801, 102108014, 102108011),
    3: (0, 10210801, 102108014, 102108011),
    4: (0, 10210801, 102108014, 102108011),
    5: (5, 10210802, 102108014, 102108011),
    6: (6, 10210803, 102108036, 102108031),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {102104011: ((0, 1, 10210401, (1, 0)),), 102104021: ((0, 1, 10210402, (1, 0)),)}
