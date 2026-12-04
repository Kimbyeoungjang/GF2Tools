"""Colphne: Doppelgänger / 콜펜·도플갱어: reviewed data only; no automatic execution."""

DOLL_ID = 1084
DOLL_NAME_EN = 'Colphne: Doppelgänger'
DOLL_NAME_KO = '콜펜·도플갱어'
DOLL_ROLE = 'support'

KEY_EFFECTS = {208406: ((108409061, 'behit_damage', -150, 'received_damage_reduction_auxiliary', 1, '탁류 타일 피격'),)}

PARTIAL_KEYS = (208406,)

START_KEYS = (208401,)

KEY_EVENTS = {208403: ('confirmed_ally_death_gain', 1, 'per_turn')}

TURN_LIMITS = {208403: 3}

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
    10840101: (('attack_coefficient', 'effective_attack', 800, 0), ('base_stability_argument', 'none', 2, 1)),
    10840401: (('cleanse_limit', 'none', 2, 0),),
    10840402: (('cleanse_limit', 'none', 3, 0),),
    10840701: (('base_stability_argument', 'none', 3, 1),),
    10840702: (('base_stability_argument', 'none', 3, 1),),
}

# RC159: exact parent/one-hop skill and buff references; not an execution graph.
SKILL_REFERENCE_NODES = {
    10840101: ((), (), (), ()),
    10840401: ((), ((4, 2, 10840401, 1, (0, 0)), (5, 2, 10840402, 1, (0, 0)), (6, 2, 10840403, 1, (0, 0)), (7, 2, 10840404, 1, (0, 0)), (8, 1, 108404011, 1, (0, 0))), (), ()),
    10840402: ((), ((4, 2, 10840411, 1, (0, 0)), (5, 2, 10840412, 1, (0, 0)), (6, 2, 10840413, 1, (0, 0)), (7, 2, 10840414, 1, (0, 0)), (8, 1, 108404011, 1, (0, 0))), (), ()),
    10840501: (((0, 2, 108405011), (1, 2, 108405012)), ((0, 2, 10840010, 1, (0, 0)),), (), ()),
    10840502: (((0, 2, 108405021), (1, 2, 108405012)), ((0, 2, 10840011, 1, (0, 0)),), (), ()),
    10840503: (((0, 2, 108405021), (1, 2, 108405012)), ((0, 2, 10840011, 1, (0, 0)),), (), ()),
    10840701: ((), ((2, 1, 108407011, 1, (0, 0)),), (), ()),
    10840702: ((), ((2, 1, 108407011, 1, (0, 0)),), (), ()),
    108405011: ((), ((0, 2, 10840000, 1, (0, 0)),), (), ()),
    108405012: ((), ((0, 1, 108405011, 1, (0, 0)), (1, 1, 910000020, 1, (0, 0))), (), ()),
    108405021: ((), ((0, 2, 10840001, 1, (0, 0)),), (), ()),
}

# RC219: partial parent buff commands; child execution and targeting require observation.
PARTIAL_BUFF_CASTS = {10840501: ((0, 10840010, 5),), 10840502: ((0, 10840011, 5),), 10840503: ((0, 10840011, 5),)}


# Literal field30 references reachable from rank auxiliary field8; activation is observed.
BUFF_CHAIN_COMMANDS = {10840511: ((0, 5, 1, 10840800, 10),),
 10840512: ((0, 5, 1, 10840800, 5),),
 10840711: ((1, 5, 1, 910000003, 1), (3, 6, 1, 108407011, None)),
 10840712: ((0, 5, 2, 108408098, 1),),
 10840715: ((0, 5, 2, 108408098, 1),),
 108404111: ((1, 5, 1, 910000003, 1), (2, 5, 1, 108404112, 1)),
 108408211: ((0, 6, 2, 1084082121, None), (1, 6, 2, 1084082131, None), (2, 5, 0, 1084082111, 1)),
 108408212: ((0, 6, 2, 1084082111, None), (1, 6, 2, 1084082131, None), (2, 5, 0, 1084082121, 1)),
 108408213: ((0, 6, 2, 1084082111, None), (1, 6, 2, 1084082121, None), (2, 5, 0, 1084082131, 1)),
 108408311: ((0, 6, 2, 1084083121, None), (1, 6, 2, 1084083131, None)),
 108408312: ((0, 6, 2, 1084083131, None), (1, 5, 2, 1084083121, 1)),
 108408313: ((0, 6, 2, 1084083121, None), (1, 5, 2, 1084083131, 1)),
 108408511: ((1, 5, 1, 910000003, 1), (2, 5, 1, 108408512, 1)),
 108408521: ((1, 5, 1, 910000003, 1), (2, 5, 1, 108408522, 1))}

# RC229: exact reference-operand grant observations; no expression evaluation.
BUFF_CHAIN_REFERENCE_COMMANDS = {10840711: ((2, 1, 108407110, ('#1084070111', 0, 0)),)}

# RC229: exact-target removal with explicitly observed remaining stacks.
BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS = {108404111: ((3, 1, 10840800, (5, 0, 0, -1, 0)),), 108407112: ((0, 1, 10840800, (10, 0, 0, 0, 0)),)}

# RC230: exact field30 gauge/dispatch operands; observations only.
BUFF_CHAIN_EFFECT_COMMANDS = {10840711: ((0, 7, ('#1084070111', 1, 1)),),
 108404111: ((0, 7, (1, 1, 1)),),
 108408511: ((0, 7, (1, 1, 1)),),
 108408521: ((0, 7, (1, 1, 1)),)}

# RC245: explicit nominal attribute formulas, not active damage modifiers.
# expression, token, unit, basis, role, numerator, denominator, cap, source buffs, contextual rank restriction
REVIEWED_ATTRIBUTE_FORMULAS = {10840401: ('{0}*0.05>100.0?100.0:{0}*0.05',
            '1:pow,0',
            'flat_attack',
            'initial_attack',
            'source',
            5,
            100,
            100,
            (10840401,),
            None),
 10840402: ('{0}*0.15>300.00?300.00:{0}*0.15',
            '1:pow,0',
            'flat_attack',
            'initial_attack',
            'source',
            15,
            100,
            300,
            (10840411,),
            None)}

# RC246: holder is not necessarily the formula-owning doll.
REVIEWED_ATTRIBUTE_FORMULAS[10840403] = ('{0}*0.15>150.00?150.00:{0}*0.15', '1:shield_armor,0', 'flat_defense', 'initial_defense', 'holder', 15, 100, 150, (10840415,), None)

# RC258: target HP threshold and observed marker counts; no automatic target classification.
REVIEWED_COMPOUND_FORMULAS = {
    108407011: ('{2}>0?((1.0*{1}/{0})>=0.35?1000.0*({3}+{4}):6000.0*({3}+{4})):1000.0*({3}+{4})',
                ('2:max_hp,1','2:hp,1'), ('1:1:10840059','1:1:10840050','1:1:10840051'), 'coefficient_permille',
                ('current_max_hp','current_hp'), ('target','target'), (999,999,999), (0,1,2), 'source', ('collapse',35,1000,6000)),
    108407021: ('{2}>0?((1.0*{1}/{0})>=0.5?1600.0*({3}+{4}):7000.0*({3}+{4})):1600.0*({3}+{4})',
                ('2:max_hp,1','2:hp,1'), ('1:1:10840059','1:1:10840050','1:1:10840051'), 'coefficient_permille',
                ('current_max_hp','current_hp'), ('target','target'), (999,999,999), (3,4,5,6), 'source', ('collapse',50,1600,7000)),
    1084070111: ('{1}>=3?0:(({0}+{1})>3?(3-{1}):{0})', (), ('2:1:108407011','2:1:108407110'), 'raw_count',
                 (), (), (999,999), None, 'source', ('remaining_count_cap',3)),
}
MIRAGE_RANK_REFERENCES = tuple(((10840801,(108408011,)),) if rank < 2 else
                               ((10840802,(108408021,)),) if rank < 5 else
                               ((10840803,(108408031,)),) for rank in range(7))
