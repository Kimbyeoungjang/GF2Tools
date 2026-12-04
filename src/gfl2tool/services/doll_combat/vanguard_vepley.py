"""Vepley / 베프리: reviewed data only; no automatic execution."""

DOLL_ID = 1015
DOLL_NAME_EN = 'Vepley'
DOLL_NAME_KO = '베프리'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {201505: ((101509041, 'aoe_behit_dam', -200, 'received_damage_reduction_auxiliary', 1, '근처 엄폐물 범위 피격'),),
 921015: ((101509084, 'shield_armor', -150, 'defense_ignore', 1, '기본 방어력 무시'),
          (101509082, 'shield_armor', -150, 'defense_ignore', 1, '대상 이동 디버프 추가 무시'))}

PARTIAL_KEYS = (201505, 921015)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {921015: (101509084, 101509082)}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10150101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 1, 1)),
    10150401: (('attack_coefficient', 'effective_attack', 1000, 0), ('base_stability_argument', 'none', 2, 1)),
    10150402: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 2, 2)),
    10150403: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 2, 2)),
    10150701: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 2, 1)),
    10150702: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10150101: ((), (), (), ()),
    10150401: ((), ((2, 2, 101504011, 1, (0,)), (3, 1, 101504012, 1, (0,)), (4, 2, 261202, 1, (0,))), (), ()),
    10150402: ((), ((0, 2, 101504033, 1, (0,)), (3, 2, 101504031, 1, (0,)), (4, 1, 101504012, 1, (0,)), (5, 2, 261202, 1, (0,))), (), ()),
    10150403: ((), ((0, 2, 101504033, 1, (0,)), (3, 2, 101504031, 1, (0,)), (4, 1, 101504012, 1, (0,)), (5, 2, 261202, 1, (0,))), (), ()),
    10150501: (((0, 2, 101505012),), (), (), ()),
    10150502: (((0, 2, 101505022),), (), (), ()),
    10150701: ((), (), (), ()),
    10150702: ((), (), (), ()),
    101505012: ((), (), (), ()),
    101505022: ((), (), (), ()),
}

# RC223: nominal parent and explicitly observed child commands, not an automatic chain.
DIRECT_RECEIPTS.update({10150501: (('attack_coefficient', 'effective_attack', 1000, 0),), 10150502: (('attack_coefficient', 'effective_attack', 1000, 0),)})
CAST_ATTACK_COMPONENTS = {10150501: ((None, 10150501, 0, 1000, None, None), (0, 101505012, 0, 750, 1, 1)), 10150502: ((None, 10150502, 0, 1000, None, None), (0, 101505022, 0, 750, 1, 1))}


BUFF_CHAIN_BRIDGE_COMMANDS = {501003: ((1, 2, 501100, (1, 0)), (2, 2, 509998, (1, 0))),
 101505021: ((0, 1, 910000020, (1, 0)), (1, 1, 501003, (1, 0))),
 101507011: ((1, 2, 1015070111, (1, 0)),),
 101507021: ((0, 1, 101507022, (1, 0)),),
 1015040311: ((0, 2, 401041, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {501003: ((3, 2, 501003, (-1, -1, 0, -1)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {501003: ((0, 17, ('300', '1', '1', '0')),)}

# RC233: observed removal target list; no inferred selector or quantity.
BUFF_CHAIN_EXTENDED_REMOVALS = {101507011: ((0, 6, ('2', '', '-1', '-1', '9', '2')),)}

# RC234 presentation-backed observation only; raw operands stay in the opaque source catalog.
BUFF_CHAIN_ACTION_HINTS = {(501003, 0): 'Buff_SecondAp'}
