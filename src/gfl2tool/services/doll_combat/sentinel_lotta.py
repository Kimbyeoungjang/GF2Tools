"""Lotta / 롯타: reviewed data only; no automatic execution."""

DOLL_ID = 1041
DOLL_NAME_EN = 'Lotta'
DOLL_NAME_KO = '롯타'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {204102: ((104109021, 'hit_damage', 100, 'hit_damage', 1, '대상 빙결계 디버프'),),
 204104: ((104109041, 'aoe_behit_dam', -200, 'received_damage_reduction_auxiliary', 1, '체력 50% 초과 범위 피격'),),
 921041: ((104109081, 'behit_damage', 100, 'target_damage_taken', 1, '공격 전 대상 안정 지수 양수'),)}

PARTIAL_KEYS = (204104,)

START_KEYS = (204101,)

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
    10410101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 1, 1)),
    10410401: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10410402: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10410403: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10410501: (('attack_coefficient', 'effective_attack', 600, 0), ('base_stability_argument', 'none', 1, 1)),
    10410502: (('attack_coefficient', 'effective_attack', 600, 0), ('base_stability_argument', 'none', 1, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10410101: ((), (), (), ()),
    10410401: ((), (), (), ()),
    10410402: ((), (), (), ()),
    10410403: ((), (), (), ()),
    10410501: ((), ((2, 2, 331101, 1, (0,)),), (), ()),
    10410502: ((), ((2, 2, 331102, 1, (0,)),), (), ()),
    10410701: ((), ((1, 2, 201103, 1, (0,)), (2, 2, 910000003, 1, (0,))), (), ()),
    10410702: ((), ((1, 2, 201203, 1, (0,)), (2, 2, 910000003, 1, (0,))), (), ()),
}

# Rank-bound literal callback; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10410801, 10410801, 10410811, 500, (19, 19)),
    (2, 'rank_upgrade', 10410802, 10410802, 10410821, 500, (19, 19)),
    (4, 'rank_upgrade', 10410803, 10410803, 10410831, 500, (19, 19)),
)

# RC199: opt-in predicate projection from observed pre-hit state, not automatic game callbacks.
OBSERVED_KEY_PREDICATES = {921041: (104109081, 'target_stability_positive')}

# RC222: only exact numeric buff commands are replayed; other commands remain unresolved.
PARTIAL_BUFF_CASTS = {10410701: ((1, 201103, 5), (2, 910000003, 5)),
 10410702: ((1, 201203, 5), (2, 910000003, 5))}
PARTIAL_UNRESOLVED_OPCODES = {10410701: (7,), 10410702: (7,)}


BUFF_CHAIN_BRIDGE_COMMANDS = {104104011: ((0, 2, 502000, (1, 0)),), 104104021: ((0, 2, 331101, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None))}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {331101: ((0, 1, ('1', 'pow', '100', '0', '0', '0', '2', '0', '0', 'pow', '', '32', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
