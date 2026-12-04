"""Littara / 리타라: reviewed data only; no automatic execution."""

DOLL_ID = 1038
DOLL_NAME_EN = 'Littara'
DOLL_NAME_KO = '리타라'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {203804: ((103809041, 'crit_resist', -150, 'crit_rate', 1, '방어 디버프 대상 치명 저항 감소'),),
 921038: ((103809082, 'hit_damage', 100, 'hit_damage', 1, '방어 디버프 대상'),
          (103809082, 'cover_resist_ignore', 150, 'cover_ignore_unapplied', 1, '방어 디버프 대상'))}

PARTIAL_KEYS = (203804, 921038)

START_KEYS = (203801,)

KEY_EVENTS = {203802: ('confirmed_three_damage_gain', 1, 'confirmed_occurrence')}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {203804: (('target_defense_debuff', 'is', False, None),), 921038: (('target_defense_debuff', 'is', False, None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10380101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10380401: (('base_stability_argument', 'none', 3, 1),),
    10380402: (('base_stability_argument', 'none', 3, 1),),
    10380403: (('base_stability_argument', 'none', 3, 1),),
    10380501: (('attack_coefficient', 'effective_attack', 700, 0), ('base_stability_argument', 'none', 2, 1)),
    10380502: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10380101: ((), (), (), ()),
    10380401: (((0, 2, 103804011),), (), (), ()),
    10380402: (((0, 2, 103804021),), (), (), ()),
    10380403: (((0, 2, 103804031),), (), (), ()),
    10380501: ((), ((2, 2, 261102, 1, (0,)),), (), ()),
    10380502: ((), ((2, 2, 261102, 1, (0,)),), (), ()),
    10380701: (((0, 2, 103807011),), (), (), ()),
    10380702: (((0, 2, 103807022),), (), (), ()),
    103804011: ((), (), (), ()),
    103804021: ((), (), (), ()),
    103804031: ((), (), (), ()),
    103807011: ((), ((2, 2, 252202, 1, (0,)),), (), ()),
    103807022: ((), ((2, 2, 252202, 1, (0,)),), (), ()),
}

# Rank-bound literal callback; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10380801, 10380801, 103808011, 300, (17,)),
    (3, 'rank_upgrade', 10380802, 10380802, 103808022, 500, (17,)),
    (6, 'rank_upgrade', 10380803, 10380803, 103808031, 500, (17,)),
)

# RC201: reviewed per-hit category or explicit guard projection.
OBSERVED_KEY_PREDICATES = {203804: (103809041, 'target_defense_debuff'), 921038: (103809082, 'target_defense_debuff')}

# RC223: nominal parent and explicitly observed child commands, not an automatic chain.
DIRECT_RECEIPTS.update({10380701: (('attack_coefficient', 'effective_attack', 1000, 0),), 10380702: (('attack_coefficient', 'effective_attack', 1000, 0),)})
CAST_ATTACK_COMPONENTS = {10380701: ((None, 10380701, 0, 1000, None, None), (0, 103807011, 0, 650, 1, 1)), 10380702: ((None, 10380702, 0, 1000, None, None), (0, 103807022, 0, 650, 1, 1))}


BUFF_CHAIN_BRIDGE_COMMANDS = {103804022: ((0, 2, 103804023, (1, 0)),)}

# RC231: raw field30 damage/heal/cooldown observations.
BUFF_CHAIN_TRANSITION_COMMANDS = {103807013: ((0, 8, ('*5', '1', '1', '2')),)}
