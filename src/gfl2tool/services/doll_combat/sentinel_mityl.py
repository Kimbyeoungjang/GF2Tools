"""Mityl / 미틸: reviewed data only; no automatic execution."""

DOLL_ID = 1077
DOLL_NAME_EN = 'Mityl'
DOLL_NAME_KO = '미틸'
DOLL_ROLE = 'sentinel'

KEY_EFFECTS = {}

PARTIAL_KEYS = ()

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
    10770101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10770701: (('attack_coefficient', 'effective_attack', 1300, 1), ('base_stability_argument', 'none', 3, 2)),
    10770702: (('attack_coefficient', 'effective_attack', 1600, 1), ('base_stability_argument', 'none', 3, 2)),
    10770703: (('base_stability_argument', 'none', 3, 2),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10770101: ((), (), (), ()),
    10770401: (((0, 2, 107704011),), ((0, 2, 10770401, 1, (0, 0)), (1, 2, 502000, 1, (0, 0))), (), ()),
    10770402: (((0, 2, 107704021),), ((0, 2, 10770402, 1, (0, 0)), (1, 2, 502000, 1, (0, 0))), (), ()),
    10770501: ((), ((0, 2, 10770500, 1, (0, 0)),), (), ()),
    10770502: ((), ((0, 2, 10770500, 1, (0, 0)),), (), ()),
    10770701: (((0, 2, 107707011),), (), ((0, 10770701, True, (0,)),), ()),
    10770702: (((0, 2, 107707011),), (), ((0, 10770701, True, (0,)),), ()),
    10770703: (((0, 2, 107707011),), (), ((0, 10770701, True, (0,)),), ()),
    107704011: ((), (), (), ()),
    107704021: ((), (), (), ()),
    107707011: ((), (), (), ()),
}

# RC218: parent field17 contains only audited direct buff grants.
# No implied recipient, timing, child activation or complete damage.
DIRECT_GRANT_CASTS = {10770501: ((0, 10770500),), 10770502: ((0, 10770500),)}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10770401: ((0, 10770401, 5), (1, 502000, 5)), 10770402: ((0, 10770402, 5), (1, 502000, 5))}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10770721: ((0, 5, 2, 10770731, 1),),
 10770741: ((0, 5, 2, 10770751, 1),),
 10770803: ((0, 5, 1, 107708032, 1),),
 10770831: ((0, 5, 2, 107708311, 1),),
 10770832: ((0, 5, 2, 107708321, 1),),
 10770833: ((0, 5, 1, 107708032, 1),),
 10770841: ((0, 5, 2, 107708411, 1),),
 10770842: ((0, 5, 2, 107708421, 1),),
 10770851: ((0, 5, 2, 107708511, 1),),
 10770863: ((0, 5, 2, 107708631, 1),),
 10770871: ((0, 5, 0, 10770851, 1),),
 107708311: ((0, 5, 2, 10770802, 1), (1, 6, 2, 10770831, None), (2, 6, 2, 107708311, None)),
 107708321: ((0, 5, 2, 10770802, 1), (1, 6, 2, 10770832, None), (2, 6, 2, 107708321, None)),
 107708411: ((0, 5, 2, 10770803, 1), (1, 6, 2, 10770841, None), (2, 6, 2, 107708411, None)),
 107708421: ((0, 5, 2, 10770803, 1), (1, 6, 2, 10770842, None), (2, 6, 2, 107708421, None)),
 107708511: ((1, 5, 2, 107708512, 1), (2, 6, 2, 107708511, None), (3, 6, 2, 10770851, None)),
 107708631: ((0, 5, 2, 10770833, 1), (1, 6, 2, 10770863, None), (2, 6, 2, 107708631, None)),
 107708951: ((0, 5, 2, 10770895, 1),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {10770895: ((0, 2, 10770895, (1, 0, 0, -1, 0)),)}

BUFF_CHAIN_UNRESOLVED_COMMANDS = {10770861: ((0, 12, ('51030', '2')),), 107708511: ((0, 17, ('0', '1', '1', '')),)}

# RC258: explicit resonance counter, independent of actual mirage activation.
REVIEWED_COMPOUND_FORMULAS = {
    10770800: ('400+200*{0}', (), ('2:1:10770822',), 'coefficient_permille', (), (),
               (999,), None, 'source', ('linear_count',400,200)),
}
MIRAGE_RANK_REFERENCES = tuple(((10770501, (107705013,)),) if rank < 2 else
                              ((10770502, (107705023,)),) for rank in range(7))
