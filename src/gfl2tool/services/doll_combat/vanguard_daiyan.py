"""Daiyan / 대연: reviewed data only; no automatic execution."""

DOLL_ID = 1032
DOLL_NAME_EN = 'Daiyan'
DOLL_NAME_KO = '대연'
DOLL_ROLE = 'vanguard'

KEY_EFFECTS = {921032: ((103209082, 'shield_armor', -100, 'defense_ignore', 6, '영구 지정 스택'),)}

PARTIAL_KEYS = (921032,)

START_KEYS = (203202,)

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

# Displayed ordinary/permanent stack rules; other effects remain external.
STACK_MECHANICS = {
    'ordinary_cap': 10,
    'ultimate': {10320401: 3, 10320402: 6, 10320403: 6},
    'gain_skill': {10320701: 3, 10320702: 6},
    'passive_thresholds': ((0, 4, 200), (4, 6, 400)),
    'death_gain_skill': 10320403,
    'source_buffs': (10320981, 10320991, 10320992, 103204012, 10320801),
}

# Raw affine formula terms; caller confirms referenced buff counts.
AFFINE_RECEIPTS = {
    10320101: (('attack_coefficient', 10320101, 103209094, 800, 1500), ('base_stability_argument', 10320111, 103209094, 1, 4)),
    10320401: (('attack_coefficient', 10320401, 103209094, 1900, 1500), ('base_stability_argument', 10320411, 103209094, 2, 4)),
    10320402: (('attack_coefficient', 10320401, 103209094, 1900, 1500), ('base_stability_argument', 10320411, 103209094, 2, 4)),
    10320403: (('attack_coefficient', 10320401, 103209094, 1900, 1500), ('base_stability_argument', 10320411, 103209094, 2, 4)),
    10320501: (('attack_coefficient', 10320501, 103209094, 1500, 1500), ('base_stability_argument', 10320511, 103209094, 2, 4)),
    10320502: (('attack_coefficient', 10320501, 103209094, 1500, 1500), ('base_stability_argument', 10320511, 103209094, 2, 4)),
}

# BattleSkillData field17 opcode2 is a formula reference, not a literal.
AFFINE_STABILITY_COMMANDS = {sid: 1 for sid in AFFINE_RECEIPTS}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10320101: ((), (), (), ()),
    10320401: ((), (), (), ()),
    10320402: ((), (), (), ()),
    10320403: ((), (), (), ()),
    10320501: ((), (), (), ()),
    10320502: ((), (), (), ()),
    10320701: ((), ((1, 1, 502000, 1, (0,)), (2, 1, 910000020, 1, (0,)), (3, 1, 10320791, 1, (0,))), (), ()),
    10320702: ((), ((1, 1, 502000, 1, (0,)), (2, 1, 910000020, 1, (0,)), (3, 1, 10320791, 1, (0,))), (), ()),
}


def displayed_stack_bonus_permille(rank, ordinary, permanent):
    """Displayed threshold replacement, not additive across thresholds."""
    bonus = 0
    for min_rank, threshold, amount in STACK_MECHANICS['passive_thresholds']:
        if rank >= min_rank and ordinary + permanent >= threshold:
            bonus = amount
    return bonus

# RC226: fixed field30 grant/full-removal references; activation remains observed.
BUFF_CHAIN_COMMANDS = {103204011: ((1, 6, 1, 10320981, None),), 1032040114: ((0, 6, 1, 1032040113, None),)}


BUFF_CHAIN_BRIDGE_COMMANDS = {1032050111: ((1, 2, 1032051121, (1, 0)),), 1032050112: ((0, 2, 1032050113, (1, 0)),)}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {1032040115: ((0, 1, 1032040113, ('#10320983', 0, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {1032050113: ((1, 2, 1032050113, (-1, -1, 0, -1)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {103204011: ((2, 24, (103209, 1, 2, 1, 1000, 0)),),
 1032040311: ((0, 24, (103209, 1, 2, 1, 1000, 1)),),
 1032050113: ((0, 24, (103209, 2, 1, 1, 1000, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {103204011: ((0, 8, ('*2', '1', '#10320985', '1', '0')),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {}

# RC233: observed removal target list; no inferred selector or quantity.
BUFF_CHAIN_EXTENDED_REMOVALS = {1032050111: ((0, 6, ('2', '', '-1', '-1', '9', '1')),)}
