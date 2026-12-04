"""Vector / 벡터: reviewed data only; no automatic execution."""

DOLL_ID = 1044
DOLL_NAME_EN = 'Vector'
DOLL_NAME_KO = '벡터'
DOLL_ROLE = 'support'

KEY_EFFECTS = {204405: ((104409051, 'behit_damage', -200, 'received_damage_reduction_auxiliary', 1, '연소 타일 피격'),)}

PARTIAL_KEYS = (204405,)

START_KEYS = (204402,)

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {921044: (104409081, '*2', (10440401, 10440402, 10440403), 'reduce', 1, False)}

SKILL_GAINS = {10440501: ('fixed', 2, '멜트다운 로스트'),
 10440502: ('fixed', 4, '멜트다운 로스트'),
 10440701: ('fixed', 2, '흉조 실현'),
 10440702: ('fixed', 4, '흉조 실현')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10440501: 2, 10440502: 3, 10440701: 3, 10440702: 4}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# Direct and fixed-damage components are separate; fixed damage is nominal.
FIXED_SPLASH = {10440501: (1200, 500, True, 10440501),
                10440502: (1500, 800, False, 10440502)}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10440101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10440401: (('attack_coefficient', 'effective_attack', 600, 0), ('base_stability_argument', 'none', 1, 1)),
    10440402: (('attack_coefficient', 'effective_attack', 600, 0), ('base_stability_argument', 'none', 1, 1)),
    10440403: (('attack_coefficient', 'effective_attack', 600, 0), ('base_stability_argument', 'none', 1, 1)),
    10440501: (('base_stability_argument', 'none', 3, 1),),
    10440502: (('base_stability_argument', 'none', 3, 2),),
    10440701: (('attack_coefficient', 'effective_attack', 1000, 1), ('base_stability_argument', 'none', 3, 2)),
    10440702: (('attack_coefficient', 'effective_attack', 1300, 1), ('base_stability_argument', 'none', 3, 2)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10440101: ((), (), (), ()),
    10440401: (((0, 2, 104404011), (1, 2, 104404013), (2, 2, 104404014)), (), (), ()),
    10440402: (((0, 2, 104404011), (1, 2, 104404023), (2, 2, 104404014)), (), (), ()),
    10440403: (((0, 2, 104404011), (1, 2, 104404033), (2, 2, 104404034)), (), (), ()),
    10440501: (((0, 1, 104405011), (1, 2, 104405012)), ((3, 1, 104408001, 2, (0,)),), (), ()),
    10440502: (((0, 2, 104405022),), ((0, 2, 10440500, 1, (0,)), (4, 1, 104408001, 4, (0,))), (), ()),
    10440701: ((), ((0, 2, 10440701, 1, (0,)), (4, 1, 104408001, 2, (0,))), (), ()),
    10440702: ((), ((0, 2, 10440702, 1, (0,)), (3, 2, 302001, 1, (0,)), (5, 1, 104408001, 4, (0,))), (), ()),
    104404011: ((), (), (), ()),
    104404013: ((), ((0, 2, 10440401, 1, (0,)),), (), ()),
    104404014: ((), ((0, 1, 910000020, 1, (0,)), (1, 1, 502000, 1, (0,))), (), ()),
    104404023: ((), ((0, 2, 10440402, 1, (0,)), (1, 2, 310202, 1, (0,))), (), ()),
    104404033: ((), ((0, 2, 10440403, 1, (0,)), (2, 2, 310202, 1, (0,))), (), ()),
    104404034: ((), ((0, 1, 910000020, 1, (0,)), (1, 1, 502000, 1, (0,)), (2, 1, 104404032, 1, (0,))), (), ()),
    104405011: ((), ((0, 2, 104405001, 1, (0,)), (4, 1, 104408001, 2, (0,))), (), ()),
    104405012: ((), ((0, 2, 10440501, 1, (0,)),), (), ()),
    104405022: ((), ((0, 2, 10440502, 1, (0,)),), (), ()),
}

# Explicit hit kind to actual raw stability source; no inferred activation or amount.
DEDICATED_STABILITY_SOURCES = {'vector_fixed_splash': {10440501: 10440501, 10440502: 10440502}}
