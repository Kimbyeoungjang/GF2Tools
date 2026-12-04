"""Sabrina / 사브리나: reviewed data only; no automatic execution."""

DOLL_ID = 1029
DOLL_NAME_EN = 'Sabrina'
DOLL_NAME_KO = '사브리나'
DOLL_ROLE = 'bulwark'

KEY_EFFECTS = {202901: ((102909021, 'shield_armor', 200, 'defense_auxiliary', 1, '피격 방어력 강화'),),
 202903: ((102909011, 'shield_armor', 300, 'defense_auxiliary', 1, '탁류계 타일'),),
 921029: ((102909085, 'behit_damage', -50, 'received_damage_reduction_auxiliary', 6, '지정 공격 누적 지속 스택'),)}

PARTIAL_KEYS = (202901, 202903, 921029)

START_KEYS = (202902,)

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
    10290101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 4, 1)),
    10290501: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10290502: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10290101: ((), (), (), ()),
    10290401: ((), ((0, 1, 102904011, 1, (0,)), (1, 2, 301300, 2, (0,))), (), ()),
    10290402: ((), ((0, 1, 102904021, 1, (0,)), (1, 2, 301300, 2, (0,))), (), ()),
    10290403: ((), ((0, 1, 102904031, 1, (0,)), (1, 2, 301300, 2, (0,)), (2, 1, 502000, 1, (0,)), (3, 1, 910000020, 1, (0,)), (4, 1, 102904035, 1, (0,))), (), ()),
    10290501: (((0, 2, 102905012), (1, 2, 102905011)), ((2, 2, 253202, 1, (0,)), (3, 1, 102905014, 1, (0,))), (), ()),
    10290502: (((0, 2, 102905012), (1, 2, 102905011)), ((2, 2, 253202, 1, (0,)), (3, 1, 102905024, 1, (0,))), (), ()),
    10290701: (((0, 2, 102907014), (1, 2, 102907012), (2, 2, 102907011)), (), (), ()),
    10290702: (((0, 2, 102907024), (1, 2, 102907012), (2, 2, 102907011)), (), (), ()),
    102905011: ((), (), (), ()),
    102905012: ((), ((0, 2, 102905011, 1, (0,)), (2, 1, 102905013, 1, (0,))), (), ()),
    102907011: ((), (), (), ()),
    102907012: ((), ((0, 2, 102905011, 1, (0,)), (2, 1, 102905013, 1, (0,))), (), ()),
    102907014: ((), ((2, 2, 253202, 1, (0,)),), (), ()),
    102907024: ((), ((2, 2, 253202, 1, (0,)),), (), ()),
}

# Rank-bound literal callback; trigger semantics not inferred.
OBSERVED_TYPED_CALLBACKS = (
    (0, 'rank_upgrade', 10290401, 102904011, 102904012, 800, (22, 22, 22, 22)),
    (4, 'rank_upgrade', 10290402, 102904021, 102904022, 800, (22, 22, 22, 22)),
    (5, 'rank_upgrade', 10290403, 102904031, 102904022, 800, (22, 22, 22, 22)),
)

# RC218: parent field17 contains only audited direct buff grants.
# No implied recipient, timing, child activation or complete damage.
DIRECT_GRANT_CASTS = {10290401: ((0, 102904011), (1, 301300)), 10290402: ((0, 102904021), (1, 301300)), 10290403: ((0, 102904031), (1, 301300), (2, 502000), (3, 910000020), (4, 102904035))}

# RC223: nominal parent and explicitly observed child commands, not an automatic chain.
DIRECT_RECEIPTS.update({10290701: (('attack_coefficient', 'effective_attack', 1000, 0),), 10290702: (('attack_coefficient', 'effective_attack', 1000, 0),)})
CAST_ATTACK_COMPONENTS = {10290701: ((None, 10290701, 0, 1000, None, None), (0, 102907014, 0, 700, 1, 2), (1, 102907012, 1, 200, None, None)), 10290702: ((None, 10290702, 0, 1000, None, None), (0, 102907024, 0, 800, 1, 2), (1, 102907012, 1, 200, None, None))}
