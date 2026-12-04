"""Voymastina / 보이마스티나: reviewed data only; no automatic execution."""

DOLL_ID = 1066
DOLL_NAME_EN = 'Voymastina'
DOLL_NAME_KO = '보이마스티나'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {206603: ((10660903, 'hit_damage', 300, 'hit_damage', 1, '보스 이외 유닛 타격'),),
 206604: ((106609043, 'hit_damage', 200, 'hit_damage', 1, '천공의 늑대 무리 또는 패시브 1기 명중'),),
 206606: ((106609062, 'hit_damage', 150, 'hit_damage', 1, '피격 후 준비된 지정 결전기'),)}

PARTIAL_KEYS = (206603, 206604)

START_KEYS = ()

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
    10660101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 3, 1)),
    10660401: (('base_stability_argument', 'none', 5, 1),),
    10660402: (('base_stability_argument', 'none', 5, 1),),
    10660403: (('base_stability_argument', 'none', 5, 2),),
    10660501: (('base_stability_argument', 'none', 3, 1),),
    10660502: (('base_stability_argument', 'none', 5, 1),),
    10660503: (('base_stability_argument', 'none', 5, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10660101: ((), (), (), ()),
    10660401: ((), ((2, 1, 10660401, 1, (0,)),), (), ()),
    10660402: ((), ((2, 1, 10660401, 1, (0,)),), (), ()),
    10660403: ((), ((0, 2, 252202, 1, (0,)), (3, 1, 10660401, 1, (0,))), (), ()),
    10660501: ((), (), (), ()),
    10660502: ((), (), (), ()),
    10660503: ((), (), (), ()),
    10660701: (((0, 2, 10660731),), ((0, 2, 10660701, 1, (0,)), (1, 2, 106607111, 1, (0,))), (), ()),
    10660702: (((0, 2, 10660731),), ((0, 2, 10660702, 1, (0,)), (1, 2, 106607111, 1, (0,))), (), ()),
    10660731: ((), ((0, 2, 10660731, 1, (0,)),), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10660701: ((0, 10660701, 5), (1, 106607111, 5)), 10660702: ((0, 10660702, 5), (1, 106607111, 5))}


BUFF_CHAIN_BRIDGE_COMMANDS = {106604231: ((0, 2, 10660423, (1, 0)),),
 106604232: ((0, 2, 252202, (1, 0)),),
 106604321: ((0, 2, 10660432, (1, 0)),),
 106604322: ((0, 2, 106604323, (1, 0)),),
 106604324: ((0, 2, 106604325, (1, 0)),),
 106605231: ((0, 2, 10660523, (1, 0)),),
 106607411: ((0, 2, 106607211, (1, 0)),),
 106607991: ((0, 2, 10660799, (6, 0)),),
 106608021: ((1, 2, 106608022, (1, 0)),),
 106608120: ((0, 2, 10660812, (1, 0)),),
 106608121: ((0, 2, 106608122, (1, 0)),),
 106608123: ((0, 2, 106608124, (1, 0)),),
 106608125: ((0, 2, 106608126, (1, 0)),),
 106608127: ((0, 2, 106608128, (1, 0)),),
 106608129: ((0, 2, 10660812, (1, 0)),),
 106608221: ((0, 2, 106608222, (1, 0)),),
 106608222: ((0, 2, 10660822, (1, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {106607412: ((0, 2, 106607211, (-1, -1, 0, -1)),),
 106608021: ((0, 2, 106608022, (-1, -1, 0, -1)),),
 106608222: ((1, 2, 106608222, (-1, -1, 0, -1)), (2, 2, 106608221, (-1, -1, 0, -1)))}
