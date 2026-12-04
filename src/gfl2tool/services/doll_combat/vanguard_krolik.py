"""Krolik / 캐롤릭: reviewed data only; no automatic execution."""

DOLL_ID = 1001
DOLL_NAME_EN = 'Krolik'
DOLL_NAME_KO = '캐롤릭'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {200103: ((100109041, 'hit_damage', 100, 'hit_damage', 1, '반경 3칸 다른 아군 없음'),),
 200106: ((100109031, 'crit', 100, 'crit_rate', 1, '공격 전 이동 3칸 초과'),),
 921001: ((100109083, 'crit', 50, 'crit_rate', 3, '공격 전 이동 칸 수'),
          (100109083, 'crit_mult', 50, 'crit_mult', 3, '공격 전 이동 칸 수'))}

PARTIAL_KEYS = (200103, 200106, 921001)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10010701: ('fixed', 2, '불지옥 베기'), 10010702: ('fixed', 2, '불지옥 베기')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10010701: 5, 10010702: 5}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {10010401: ('linked_literal', 1300, 0, None, 10010411, 0, '킬링 시퀀스'),
 10010402: ('linked_literal', 1300, 0, None, 10010411, 0, '킬링 시퀀스'),
 10010403: ('linked_literal', 1300, 0, None, 10010411, 0, '킬링 시퀀스')}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10010101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 1, 1)),
    10010501: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 1, 1)),
    10010502: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 1, 1)),
    10010701: (('attack_coefficient', 'effective_attack', 1500, 3), ('base_stability_argument', 'none', 2, 4)),
    10010702: (('attack_coefficient', 'effective_attack', 1600, 3), ('base_stability_argument', 'none', 2, 4)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10010101: ((), (), (), ()),
    10010401: (((0, 2, 10010411),), (), ((0, 10010411, True, ()),), ()),
    10010402: (((0, 2, 10010411),), (), ((0, 10010411, True, ()),), ()),
    10010403: (((0, 2, 10010413),), (), ((0, 10010411, True, ()),), ()),
    10010411: ((), ((0, 1, 10010411, 1, (0, 0)),), (), ()),
    10010413: ((), ((0, 1, 10010413, 1, (0, 0)),), (), ()),
    10010501: ((), ((2, 1, 100105015, 1, (0, 0)),), (), ()),
    10010502: ((), ((2, 1, 100105015, 1, (0, 0)),), (), ()),
    10010701: (((0, 2, 100107011),), ((0, 2, 80000003, 1, (0, 0)), (1, 2, 310402, 1, (0, 0)), (6, 1, 910000003, 1, (0, 0))), (), ()),
    10010702: (((0, 2, 100107021),), ((0, 2, 80000003, 1, (0, 0)), (1, 2, 310402, 1, (0, 0)), (6, 1, 910000003, 1, (0, 0))), (), ()),
    100107011: ((), (), ((0, 2, False, ()),), ()),
    100107021: ((), (), ((0, 2, False, ()),), ()),
}


BUFF_CHAIN_BRIDGE_COMMANDS = {10010811: ((0, 2, 100108011, (1, 0)),),
 10010813: ((0, 1, 100808013, (1, 0)),),
 100105011: ((0, 1, 910000020, (1, 0)), (1, 1, 501005, (1, 0))),
 100105021: ((0, 2, 100105022, (1, 0)),)}


BUFF_CHAIN_BRIDGED_FIXED_COMMANDS = {501005: ((1, 5, 2, 501100, 1), (2, 5, 2, 509998, 1), (3, 6, 2, 501005, None))}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10010402: ((0, 7, (2, 1, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {501005: ((0, 17, ('500', '1', '1', '0')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(501005, 0): 'Buff_SecondAp'}
