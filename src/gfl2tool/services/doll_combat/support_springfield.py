"""Springfield / 스프링필드: reviewed data only; no automatic execution."""

DOLL_ID = 1047
DOLL_NAME_EN = 'Springfield'
DOLL_NAME_KO = '스프링필드'
DOLL_ROLE = 'support'

KEY_EFFECTS = {204703: ((104709022, 'shield_armor', 100, 'ally_defense_auxiliary', 1, '타리스 존재 시 아군 방어력'),),
 204704: ((104709051, 'accept_heal', 150, 'heal_auxiliary', 1, '대상 체력 80% 미만 치료'),)}

PARTIAL_KEYS = (204703, 204704)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {10470401: ('fixed', 2, '타리스 소환'),
 10470402: ('fixed', 3, '타리스 소환'),
 10470403: ('fixed', 3, '타리스 소환'),
 10470501: ('fixed', 1, '정보 전술'),
 10470502: ('fixed', 1, '정보 전술'),
 10470701: ('fixed', 1, '어디든지 보듬길'),
 10470702: ('fixed', 1, '어디든지 보듬길')}

# Reviewed field17 gain command index (activation/timing not inferred).
SKILL_GAIN_COMMANDS = {10470401: 1, 10470402: 1, 10470403: 1, 10470501: 2, 10470502: 2, 10470701: 3, 10470702: 4}

# Explicit resource-only replacement pairs, independently checked against field17.
# Base and variant both lack direct opcode1. Opcode24 is dispatch, not spawn.
# No summon activation or damage implied.
# (record_id, actual_variant, command_index, nominal_gain)
RESOURCE_ONLY_VARIANT_GAINS = {10470401: (104704, 10470411, 1, 2),
 10470402: (104704, 10470412, 1, 3),
 10470403: (104704, 10470413, 1, 3)}

# RC207: exact direct opcode24 dispatch reference, not a summon model.
DISPATCH_COMMANDS = {sid: (0, 104700) for sid in (10470401, 10470402, 10470403, 10470411, 10470412, 10470413)}

HIT_GUARDS = {}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC158: reviewed partial field17 command receipts (not complete skill execution).
DIRECT_RECEIPTS = {
    10470101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10470501: (('attack_coefficient', 'effective_attack', 1300, 0), ('base_stability_argument', 'none', 4, 1)),
    10470502: (('attack_coefficient', 'effective_attack', 1500, 0), ('base_stability_argument', 'none', 4, 1)),
    10470701: (('heal_nominal', 'effective_attack', 1000, 0), ('stability_recovery', 'none', 3, 1)),
    10470702: (('heal_nominal', 'effective_attack', 1300, 0), ('stability_recovery', 'none', 3, 1)),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10470101: ((), (), (), ()),
    10470401: (((0, 2, 104704011), (1, 2, 104704012)), ((2, 1, 910000003, 1, (0, 0)),), (), ()),
    10470402: (((0, 2, 104704011), (1, 2, 104704022)), ((2, 1, 910000003, 1, (0, 0)),), (), ()),
    10470403: (((0, 2, 104704031), (1, 2, 104704032)), ((2, 1, 910000003, 1, (0, 0)),), (), ()),
    10470501: ((), ((3, 1, 910000003, 1, (0,)), (4, 2, 301201, 1, (0,))), (), ()),
    10470502: ((), ((3, 1, 910000003, 1, (0,)), (4, 2, 320101, 1, (0,))), (), ()),
    10470701: (((0, 1, 10470711),), ((2, 0, 104707011, 1, (0, 0)), (4, 1, 910000003, 1, (0, 0))), (), ()),
    10470702: (((0, 1, 10470712),), ((2, 0, 104707021, 1, (0, 0)), (3, 0, 104707012, 6, (0, 0)), (5, 1, 910000003, 1, (0, 0))), (), ()),
    10470711: ((), ((2, 0, 104707011, 1, (0, 0)),), (), ()),
    10470712: ((), ((2, 0, 104707021, 1, (0, 0)), (3, 0, 104707012, 6, (0, 0))), (), ()),
    104704011: ((), ((0, 2, 320002, 1, (0, 0)),), (), ()),
    104704012: ((), ((0, 2, 104704012, 1, (0, 0)),), (), ()),
    104704022: ((), ((0, 2, 104704012, 1, (0, 0)),), (), ()),
    104704031: ((), (), (), ()),
    104704032: ((), ((0, 2, 104704032, 1, (0, 0)),), (), ()),
}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {1047050111: ((0, 24, (10470501, 2, 1, 1, 1000, 0)),)}

# RC249: pinned Field4 command arguments, not confirmed runtime effects.
REVIEWED_RECORD_FORMULAS = {
    10470701: ('{0}', (), ('2:ReceiverGetHpOverflow',), (), 'raw_opcode5_count_argument', ('linear', 1), True),
}

# Display and CalculateData coefficients; raw record mapping is not inferred.
# (main buff, hidden scalar buff, nominal healing permille, water bonus cap percent)
OVERFLOW_OBSERVATIONS = {10470701: (104707011, 1047070111, 50, 35),
                         10470702: (104707021, 1047070211, 150, 70)}

# Displayed passive rank paths; attack/healing basis is maximum HP, not attack.
TALIS_OBSERVATIONS = {rank: (400 if rank == 6 else 200, 2 if rank == 6 else 1,
                             4 if rank == 6 else 2, rank >= 3) for rank in range(7)}
FALSE_INFO_OBSERVATIONS = {10470501: 10, 10470502: 20}
