"""Dushevnaya / 드셰브니: reviewed data only; no automatic execution."""

DOLL_ID = 1023
DOLL_NAME_EN = 'Dushevnaya'
DOLL_NAME_KO = '드셰브니'
DOLL_ROLE = 'support'

KEY_EFFECTS = {921023: ((1023090832, 'shield_armor', -300, 'defense_ignore', 1, '변환된 단일 빙결 타격'),
          (1023090833, 'element_add_ice', 300, 'hit_damage', 1, '변환된 단일 빙결 타격'))}

PARTIAL_KEYS = (921023,)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10230401: ('fixed', 2, '예언의 서'), 10230402: ('fixed', 2, '예언의 서'), 10230403: ('fixed', 2, '예언의 서')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10230401: 2, 10230402: 2, 10230403: 2}

HIT_GUARDS = {921023: (('element', 'not_in', (None, 'ice'), None), ('damage_kind', 'not_in', (None, 'single'), None))}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10230101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10230501: (('attack_coefficient', 'effective_attack', 1100, 0), ('base_stability_argument', 'none', 2, 1)),
    10230502: (('attack_coefficient', 'effective_attack', 1100, 0), ('base_stability_argument', 'none', 2, 1)),
    10230701: (('attack_coefficient', 'effective_attack', 500, 0), ('base_stability_argument', 'none', 2, 1)),
    10230702: (('attack_coefficient', 'effective_attack', 700, 0), ('base_stability_argument', 'none', 2, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10230101: ((), (), (), ()),
    10230401: ((), ((0, 1, 10230401, 1, (0,)), (1, 2, 102304011, 1, (0,)), (3, 1, 102304025, 1, (0,))), (), ()),
    10230402: ((), ((0, 1, 10230401, 1, (0,)), (1, 2, 102304021, 1, (0,)), (3, 1, 102304025, 1, (0,)), (5, 2, 203202, 1, (0,)), (6, 1, 203203, 1, (0,))), (), ()),
    10230403: ((), ((0, 1, 10230403, 1, (0,)), (1, 2, 102304031, 2, (0,)), (3, 1, 102304035, 1, (0,)), (4, 2, 203202, 1, (0,)), (6, 1, 203203, 1, (0,))), (), ()),
    10230501: (((0, 1, 102305011), (1, 1, 102305012)), (), (), ()),
    10230502: (((0, 1, 102305021), (1, 1, 102305022)), (), (), ()),
    10230701: (((0, 2, 102307011), (1, 1, 102307012)), (), (), ()),
    10230702: (((0, 2, 102307021), (1, 1, 102307022)), (), (), ()),
    102305011: ((), ((0, 1, 102305011, 1, (0,)),), (), ()),
    102305012: ((), ((0, 1, 102305011, 1, (0,)),), (), ()),
    102305021: ((), ((0, 1, 102305011, 1, (0,)),), (), ()),
    102305022: ((), ((0, 1, 102305011, 1, (0,)),), (), ()),
    102307011: ((), (), (), ()),
    102307012: ((), ((2, 2, 330201, 1, (0,)),), (), ()),
    102307021: ((), (), (), ()),
    102307022: ((), ((2, 2, 330201, 1, (0,)),), (), ()),
}

# RC184: reviewed field26 direct attack component, explicit ally-hit observation only.
# Static conditions resemble reviewed ally-linked callbacks; actual activation is not inferred.
OBSERVED_SINGLE_CALLBACKS = (
    (0, 'rank_skill', 10230401, 10230401, 102304011, 800),
    (1, 'rank_skill', 10230402, 10230401, 102304011, 800),
    (5, 'rank_skill', 10230403, 10230403, 102304031, 800),
)


BUFF_CHAIN_BRIDGE_COMMANDS = {102304037: ((0, 2, 102304038, (1, 0)),),
 102305013: ((0, 1, 10230501, (1, 0)), (1, 1, 102305021, (1, 0))),
 102305023: ((0, 1, 10230501, (1, 0)), (1, 1, 102305022, (2, 0)), (2, 1, 10230501, (1, 0))),
 102307011: ((0, 1, 10230701, (1, 0)),),
 102307013: ((0, 1, 102307016, (1, 0)),),
 102307014: ((1, 2, 102307015, (1, 0)),),
 102307016: ((0, 1, 910000020, (1, 0)), (1, 1, 102307014, (1, 0)))}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10230501: ((0, 1, 10230501, (-1, -1, 0, -1)),),
 10230701: ((0, 1, 10230701, (-1, -1, 0, -1)),),
 102305021: ((0, 1, 102305021, (-1, -1, 0, -1)),),
 102305022: ((0, 1, 102305022, (-1, -1, 0, -1)),),
 102307014: ((2, 2, 102307014, (-1, -1, 0, -1)),),
 102307016: ((2, 1, 102307016, (-1, -1, 0, -1)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {102307014: ((0, 17, ('0', '1', '1', '0')),)}
