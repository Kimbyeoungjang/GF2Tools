"""Ullrid / 울리드: reviewed data only; no automatic execution."""

DOLL_ID = 1037
DOLL_NAME_EN = 'Ullrid'
DOLL_NAME_KO = '울리드'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {203702: ((103709051, 'shield_armor', -300, 'defense_ignore', 1, '대상 반경 3칸 내 다른 적 없음'),),
 203704: ((103709061, 'crit', 200, 'crit_rate', 1, '반경 3칸 아군 없음 소환물 제외'),),
 203705: ((103709031, 'hit_damage', 150, 'hit_damage', 1, '자신 최대 체력'),),
 921037: ((103709084, 'hit_damage', 300, 'hit_damage', 1, '연환참 후 미처치 추가 타격'),)}

PARTIAL_KEYS = (203704, 203705, 921037)

START_KEYS = (203703,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {92103701: (103709095, '*2', (10370401, 10370402, 10370403), 'reduce', 1, False)}

SKILL_GAINS = {}

HIT_GUARDS = {203705: (('hp_permille', 'ne', 1000, 1000),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10370101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10370401: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 2, 2)),
    10370402: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 2, 2)),
    10370403: (('attack_coefficient', 'effective_attack', 1800, 1), ('base_stability_argument', 'none', 2, 2)),
    10370501: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 1, 1)),
    10370502: (('attack_coefficient', 'effective_attack', 1200, 0), ('base_stability_argument', 'none', 1, 1)),
    10370701: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 1, 1)),
    10370702: (('attack_coefficient', 'effective_attack', 900, 0), ('base_stability_argument', 'none', 1, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10370101: (((0, 2, 10372005),), (), (), ()),
    10370401: (((0, 2, 103704010), (1, 2, 10372004)), (), ((0, 3, False, (0,)),), ()),
    10370402: (((0, 2, 103704020), (1, 2, 10372004)), (), ((0, 3, False, (0,)),), ()),
    10370403: (((0, 2, 103704020), (1, 2, 10372004)), (), ((0, 3, False, (0,)),), ()),
    10370501: (((0, 2, 10372005),), ((2, 1, 910000020, 1, (0, 0)), (3, 1, 501006, 1, (0, 0))), (), ()),
    10370502: (((0, 2, 10372005),), ((2, 1, 910000020, 1, (0, 0)), (3, 1, 501006, 1, (0, 0))), (), ()),
    10370701: (((0, 2, 10372003),), ((2, 1, 10370701, 1, (0, 0)), (3, 1, 910000020, 1, (0, 0))), (), ()),
    10370702: (((0, 2, 10372003),), ((2, 2, 103707023, 1, (0, 0)), (3, 1, 103707021, 1, (0, 0)), (4, 1, 910000020, 1, (0, 0))), (), ()),
    10372003: ((), (), (), ()),
    10372004: ((), (), (), ()),
    10372005: ((), (), (), ()),
    103704010: ((), (), (), ()),
    103704020: ((), (), (), ()),
}

# RC199: opt-in predicate projection from observed pre-hit state, not automatic game callbacks.
OBSERVED_KEY_PREDICATES = {203705: (103709031, 'self_hp_full')}


BUFF_CHAIN_BRIDGE_COMMANDS = {10370400: ((0, 2, 103704001, (1, 0)),),
 10370403: ((0, 2, 103704031, (1, 0)),),
 10370502: ((0, 2, 10370501, (1, 0)), (1, 2, 253202, (1, 0))),
 103704012: ((0, 1, 103704013, (1, 0)),),
 103704022: ((0, 1, 103704013, (1, 0)),),
 103704031: ((0, 2, 103704039, (1, 0)),),
 103704032: ((0, 1, 103704033, (1, 0)),),
 103704035: ((0, 1, 103704037, (1, 0)),),
 103704037: ((0, 1, 103704038, (1, 0)),),
 103705011: ((0, 2, 10370501, (1, 0)),),
 103705021: ((0, 1, 103705022, (1, 0)),),
 103707024: ((0, 1, 103707025, (1, 0)),),
 103707027: ((0, 2, 103707028, (1, 0)),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {10370401: ((0, 1, 103704011, ('#10370401', 0)),), 10370402: ((0, 1, 103704021, ('#10370402', 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {103704013: ((1, 1, 103704013, (-1, -1, 0, -1)),),
 103704033: ((1, 1, 103704033, (-1, -1, 0, -1)),),
 103704037: ((1, 1, 103704037, (-1, -1, 0, -1)),),
 103707026: ((0, 2, 103707023, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {103704013: ((0, 24, (10370401, 1, 1, 2, 1000, 2)),), 103704033: ((0, 24, (10370401, 1, 1, 1, 1000, 2)),)}
