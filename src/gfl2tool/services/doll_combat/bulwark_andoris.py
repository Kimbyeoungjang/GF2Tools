"""Andoris / 안도리스: reviewed data only; no automatic execution."""

DOLL_ID = 1042
DOLL_NAME_EN = 'Andoris'
DOLL_NAME_KO = '안도리스'
DOLL_ROLE = 'bulwark'

KEY_EFFECTS = {921042: ((1042090811, 'pow', 500, 'summon_attack_auxiliary', 1, '자동 포탑 지정 대상 공격'),)}

PARTIAL_KEYS = (921042,)

START_KEYS = (204201,)

KEY_EVENTS = {921042: ('confirmed_turret_no_damage_action_end_gain', 2, 'confirmed_occurrence')}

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
    10420101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 4, 1)),
    10420701: (('attack_coefficient', 'effective_attack', 1100, 1), ('base_stability_argument', 'none', 3, 2)),
    10420702: (('attack_coefficient', 'effective_attack', 1100, 1), ('base_stability_argument', 'none', 3, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10420101: ((), (), (), ()),
    10420401: (((0, 2, 104204011),), ((0, 1, 10420401, 1, (0,)), (1, 1, 10420405, 1, (0,)), (2, 2, 301300, 2, (0,)), (3, 2, 351803, 1, (0,)), (4, 1, 10420406, 1, (0,))), (), ()),
    10420402: (((0, 2, 104204221),), ((0, 1, 10420401, 1, (0,)), (1, 1, 10420405, 1, (0,)), (2, 2, 301300, 2, (0,)), (3, 2, 351803, 1, (0,)), (4, 1, 10420406, 1, (0,))), (), ()),
    10420501: (((0, 2, 10420521),), (), (), ()),
    10420502: (((0, 2, 10420521),), (), (), ()),
    10420503: (((0, 2, 10420533),), (), (), ()),
    10420521: ((), ((0, 1, 10420521, 1, (0,)), (1, 1, 910000020, 1, (0,))), (), ()),
    10420533: ((), ((0, 1, 10420533, 1, (0,)), (1, 1, 910000020, 1, (0,))), (), ()),
    10420701: ((), ((0, 2, 10420701, 1, (0,)),), (), ()),
    10420702: ((), ((0, 2, 10420721, 1, (0,)),), (), ()),
    104204011: ((), (), (), ()),
    104204221: ((), (), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10420401: ((0, 10420401, 5), (1, 10420405, 5), (2, 301300, 5), (3, 351803, 5), (4, 10420406, 5)), 10420402: ((0, 10420401, 5), (1, 10420405, 5), (2, 301300, 5), (3, 351803, 5), (4, 10420406, 5))}

# RC221: direct literal summon command index and model.
DIRECT_SUMMON_CASTS = {10420501: (0, 10601), 10420502: (0, 10602), 10420503: (0, 10603)}

# RC226: fixed field30 grant/full-removal references; activation remains observed.
BUFF_CHAIN_COMMANDS = {104208041: ((0, 5, 2, 104208042, 1),
             (1, 5, 2, 104208043, 1),
             (2, 5, 2, 104208044, 1),
             (3, 6, 1, 10420802, None),
             (4, 5, 1, 10420803, 1)),
 104208043: ((2, 6, 2, 104208042, None), (3, 6, 2, 104208043, None)),
 104208044: ((1, 6, 2, 104208044, None),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {10420405: ((0, 1, 10420415, (1, 0)),),
 10420552: ((0, 1, 10420553, (1, 0)),),
 10420711: ((0, 2, 104207011, (1, 0)),),
 10420741: ((0, 2, 104207011, (1, 0)),),
 10420812: ((0, 1, 10420831, (1, 0)), (1, 2, 10420831, (1, 0))),
 10420821: ((0, 1, 10420802, (1, 0)),),
 10420822: ((0, 2, 10420824, (1, 0)),),
 10420825: ((0, 1, 10420832, (1, 0)),),
 104208141: ((0, 2, 104208042, (1, 0)),
             (1, 2, 104208143, (1, 0)),
             (2, 2, 104208144, (1, 0)),
             (4, 1, 10420803, (1, 0)),
             (5, 1, 10420401, (1, 0)),
             (6, 0, 10420405, (1, 0)),
             (7, 0, 10420406, (1, 0)))}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {10420541: ((0, 2, 10420542, ('#10420551', 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10420411: ((0, 2, 10420405, (-1, -1, 0, -1)), (1, 2, 10420406, (-1, -1, 0, -1))),
 10420551: ((0, 1, 10420553, (1, 0, 0, -1)),),
 104208141: ((3, 1, 10420832, (-1, -1, 0, -1)),),
 104208143: ((2, 2, 104208042, (-1, -1, 0, -1)), (3, 2, 104208143, (-1, -1, 0, -1))),
 104208144: ((1, 2, 104208144, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10420511: ((0, 7, (1, 2, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {104208043: ((1, 3, ('2', 'max_hp', '300', '0', '0', 'pow', '')),), 104208143: ((1, 3, ('2', 'max_hp', '600', '0', '0', 'pow', '')),)}

BUFF_CHAIN_STABILITY_COMMANDS = {104208044: ((0, 4, ('5', '0')),), 104208144: ((0, 4, ('99', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {}

# RC233: observed removal target list; no inferred selector or quantity.
BUFF_CHAIN_EXTENDED_REMOVALS = {104208043: ((0, 6, ('2', '', '-1', '-1', '10', '-1', '0')),), 104208143: ((0, 6, ('2', '', '-1', '-1', '10', '-1')),)}

# RC246: initial defense, distinct from base or current defense.
REVIEWED_ATTRIBUTE_FORMULAS = {
    10420823: ('{0}*0.3', '1:shield_armor,0', 'flat_attack', 'initial_defense', 'source', 3, 10, None, (10420822,10420823,10420824), (3,4,5,6)),
}
