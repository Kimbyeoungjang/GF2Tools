"""RC235 display-matched chain scalar subset. Only observed active recipients.

The sixth field is the reviewed property list, in the legacy scalar format.
Stack modes apply only to the explicitly reviewed IDs, not arbitrary opcode101.
No reference resolver, automatic buff activation or recipient propagation.
"""

CHAIN_SCALARS = {
    205202: ('피해 상승II', 1, 5, 1, 2, ((0, 'outgoing_damage_percent', 200, 10),)),
    212201: ('안정 공세II', 1, 12, 1, 1, ((0, 'outgoing_stability_points', 2, 1),)),
    214201: ('위상 강화II', 1, 14, 1, 1, ((0, 'outgoing_fire_percent', 200, 10), (1, 'outgoing_electric_percent', 200, 10), (2, 'outgoing_ice_percent', 200, 10), (3, 'outgoing_acid_percent', 200, 10), (4, 'outgoing_water_percent', 200, 10))),
    215202: ('유리화II', 1, 15, 1, 2, ((0, 'incoming_single_damage_percent', 200, 10),)),
    220203: ('치명피해 상승II', 1, 20, 1, 3, ((0, 'critical_damage_pp', 200, 10),)),
    252201: ('방어 감소II', 1, 52, 1, 1, ((0, 'defense_percent', -300, 10),)),
    262201: ('불안정II', 1, 62, 1, 1, ((0, 'incoming_stability_points', -2, -1),)),
    352002: ('전도 강화II', 1, 0, 1, 2, ((0, 'outgoing_electric_percent', 200, 10),)),
    10560002: ('초전도 레일', 1, 0, 1, 1, ((0, 'attack_percent', 100, 10),)),
    10580423: ('유대의 힘', 1, 0, 1, 18446744073709551615, ((0, 'attack_percent', 150, 10),)),
    10660812: ('추적자', 1, 0, 1, 1, ((0, 'critical_damage_pp', 300, 10), (1, 'outgoing_damage_percent', 450, 10))),
    106507216: ('성에', 1, 0, 1, 18446744073709551615, ((0, 'incoming_ice_percent', -200, -10),)),
    1051090811: ('격전 모드', 1, 0, 1, 18446744073709551615, ((0, 'attack_percent', 300, 10), (1, 'defense_percent', 300, 10))),
    1051090821: ('격전 모드', 1, 0, 1, 18446744073709551615, ((0, 'attack_percent', 300, 10), (1, 'defense_percent', 300, 10))),
    1051090861: ('격전 모드', 1, 0, 1, 18446744073709551615, ((0, 'attack_percent', 300, 10), (1, 'defense_percent', 300, 10))),
    10800801: ('죄와 벌', 1, 0, 1, 18446744073709551615, ((0, 'attack_percent', 500, 10), (1, 'critical_rate_pp', 300, 10), (2, 'critical_damage_pp', 300, 10))),
    10400803: ('단결의 힘', 3, 0, 1, 18446744073709551615, ((0, 'outgoing_single_damage_percent', 100, 10),)),
    # The frost-drive unit value is from the explicit per-stack display, NOT
    # an evaluation of the raw #1067070323 token. See the offline audit.
    1067070323: ('프로스트 드라이브', 3, 0, 1, 2, ((0, 'outgoing_ice_percent', 200, 10),)),
    1071070312: ('“깜찍이”', 99, 0, 1, 18446744073709551615, ((0, 'attack_percent', 30, 10),)),
    1075080122: ('정신 집중', 6, 0, 1, 18446744073709551615, ((0, 'critical_damage_pp', 50, 10),)),
    1083080151: ('에이전트 링크', 5, 0, 1, 18446744073709551615, ((0, 'outgoing_damage_percent', 60, 10),)),
}

PER_STACK_IDS = frozenset((10400803, 1067070323, 1071070312, 1075080122, 1083080151))
DISPLAY_REFERENCE_IDS = frozenset((1067070323,))
