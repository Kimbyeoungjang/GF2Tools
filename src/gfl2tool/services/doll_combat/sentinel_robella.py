"""Robella / 로벨라: reviewed data only; no automatic execution."""

DOLL_ID = 1057
DOLL_NAME_EN = 'Robella'
DOLL_NAME_KO = '로벨라'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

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
    10570101: (('base_stability_argument', 'none', 2, 1),),
    10570401: (('base_stability_argument', 'none', 3, 1),),
    10570402: (('base_stability_argument', 'none', 3, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10570101: (((0, 1, 10570111),), (), (), ()),
    10570111: ((), (), (), ()),
    10570401: ((), (), (), ()),
    10570402: ((), (), (), ()),
    10570501: (((0, 1, 10570511),), ((0, 2, 10570501, 1, (0,)),), (), ()),
    10570502: (((0, 1, 10570512),), ((0, 2, 10570501, 1, (0,)),), (), ()),
    10570511: ((), ((0, 2, 10570511, 1, (0,)),), (), ()),
    10570512: ((), ((0, 2, 10570511, 1, (0,)),), (), ()),
    10570701: ((), ((0, 1, 10570701, 1, (0,)),), (), ()),
    10570702: ((), ((0, 1, 10570702, 1, (0,)),), (), ()),
    10570703: ((), ((0, 1, 10570703, 1, (0,)),), (), ()),
}

# RC218: parent field17 contains only audited direct buff grants.
# No implied recipient, timing, child activation or complete damage.
DIRECT_GRANT_CASTS = {10570701: ((0, 10570701),), 10570702: ((0, 10570702),), 10570703: ((0, 10570703),)}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10570501: ((0, 10570501, 5),), 10570502: ((0, 10570501, 5),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {1057050111: ((0, 2, 10570521, (1, 0)),),
 1057050112: ((0, 2, 10570531, (2, 0)),),
 1057050113: ((0, 2, 10570521, (1, 0)),),
 1057050114: ((0, 2, 10570531, (1, 0)),),
 1057050132: ((0, 1, 1057050133, (1, 0)),),
 1057050231: ((0, 1, 1057050233, (1, 0)),),
 1057050233: ((1, 1, 1057050234, (1, 0)),),
 1057070111: ((0, 1, 330703, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {330703: ((0, 5, 1, 3307031, 1),), 3307031: ((0, 5, 2, 330202, 1), (1, 6, 1, 3307031, None))}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {10570521: ((0, 2, 10570531, ('#10570521', 0)),), 10570531: ((0, 2, 10570521, ('#10570531', 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10570521: ((1, 2, 10570521, (-1, -1, 0, -1)),),
 10570531: ((1, 2, 10570531, (-1, -1, 0, -1)),),
 1057050131: ((0, 2, 10570501, (-1, -1, 0, -1)), (1, 2, 10570511, (-1, -1, 0, -1))),
 1057050233: ((2, 1, 1057050233, (1, 0, 0, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {1057050233: ((0, 17, ('0', '1', '1', '0')),)}
