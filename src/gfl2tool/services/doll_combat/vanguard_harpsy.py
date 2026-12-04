"""Harpsy / 하프시: reviewed data only; no automatic execution."""

DOLL_ID = 1049
DOLL_NAME_EN = 'Harpsy'
DOLL_NAME_KO = '하프시'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {204905: ((104909051, 'crit', 200, 'crit_rate', 1, '광역 증폭 후 획득한 전체턴 효과'),)}

PARTIAL_KEYS = (204905,)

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
    10490101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10490401: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 3, 1)),
    10490402: (('base_stability_argument', 'none', 3, 1),),
    10490403: (('base_stability_argument', 'none', 3, 1),),
    10490701: (('attack_coefficient', 'effective_attack', 900, 1), ('base_stability_argument', 'none', 2, 2)),
    10490702: (('attack_coefficient', 'effective_attack', 1200, 1), ('base_stability_argument', 'none', 2, 2)),
    10490703: (('attack_coefficient', 'effective_attack', 1200, 1), ('base_stability_argument', 'none', 2, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10490101: ((), (), (), ()),
    10490401: ((), (), (), ()),
    10490402: ((), (), (), ()),
    10490403: (((0, 1, 104904031),), (), (), ()),
    10490501: ((), ((0, 2, 10490501, 1, (0, 0)),), (), ()),
    10490502: ((), ((0, 2, 10490501, 1, (0, 0)),), (), ()),
    10490701: ((), (), (), ()),
    10490702: ((), (), (), ()),
    10490703: ((), (), (), ()),
    104904031: ((), (), (), ()),
}

# RC218: parent field17 contains only audited direct buff grants.
# No implied recipient, timing, child activation or complete damage.
DIRECT_GRANT_CASTS = {10490501: ((0, 10490501),), 10490502: ((0, 10490501),)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {502000: ((1, 5, 2, 509997, 1), (2, 6, 2, 502000, None)),
 104904111: ((0, 6, 2, 104904117, None), (1, 6, 2, 10490411, None), (2, 5, 2, 104904117, 1)),
 104904112: ((0, 5, 2, 104904113, 1),),
 104904113: ((0, 5, 2, 104904114, 1),),
 104904115: ((0, 5, 2, 104904116, 3),),
 104904131: ((0, 5, 2, 104904132, 1),),
 104905111: ((0, 5, 2, 104905112, 1),),
 104905112: ((1, 6, 2, 104905112, None),),
 104905113: ((0, 5, 2, 502000, 1), (1, 5, 2, 10490511, 1))}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {104904121: ((0, 2, 104904116, ('#104904121', 0, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {104904116: ((0, 2, 104904116, (1, 0, 0, 0, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {104904121: ((1, 7, ('#104904122', 2, 0)),), 104905112: ((0, 7, (3, 2, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {502000: ((0, 17, ('0', '1', '1', '0')),), 104905116: ((0, 40, ('10490501', '0', '', '1', '2')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(502000, 0): 'Buff_MoveAgain'}
