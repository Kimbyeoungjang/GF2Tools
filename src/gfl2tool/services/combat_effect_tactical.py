"""Revision 1216453 reviewed tactical conditions; explicit pre-hit state.

Numerical displayed effects only. No automatic resource gains, healing,
status propagation, target count inference or game-runtime execution.
"""

STATE_FIELDS = {
    'target_electric_debuff': ('대상 전도계 디버프 보유', None, None),
    'target_acid_debuff': ('대상 산성계 디버프 보유', None, None),
    'target_ice_debuff': ('대상 빙결계 디버프 보유', None, None),
    'target_buff': ('대상 버프 보유', None, None),
    'target_large': ('대형 목표', None, None),
    'movement_spent': ('공격 전 소비한 이동력', 0, 9999),
    'target_negative_charge': ('대상 음전하 보유', None, None),
    'target_acid_tile': ('대상이 산성 타일 위', None, None),
    'ballistic_hit': ('탄종 피해 발생 타격', None, None),
    'missed_active_crit_ready': ('피해 없는 액티브 이후 치명 피해 강화 적용 중', None, None),
    'next_turn_fire_active': ('이전 턴 연소 횟수 충족 강화 적용 중', None, None),
    'ally_same_penetration_effect': ('다른 아군이 동일 방어 무시 효과 보유', None, None),
    'active_attack_targets': ('해당 액티브 공격의 확인된 명중 대상 수', 0, 9999),
    'kill_damage_stacks': ('처치 피해 증가 현재 스택', 0, 2),
    'acid_debuff_attack_stacks': ('산성 디버프 공격 피해 증가 현재 스택', 0, 2),
    'electric_debuff_attack_stacks': ('전도 디버프 공격 피해 증가 현재 스택', 0, 2),
    'remolding_spent_stacks': ('리몰딩 지수 소비로 획득한 현재 효과 스택', 0, 5),
}


def tactical_rules():
    rules, scales = {}, {}
    for stage in range(1, 7):
        k = stage - 1
        n = 100 + 20*k
        small = 50 + 10*k
        p = (('active_attack', True), ('element', 'physical'))
        for base, field in ((5101320,'target_electric_debuff'), (5104420,'target_fire_debuff')):
            rules[base+stage] = (('hit_damage',small,(('target_debuff_count_min',1),)),
                                 ('hit_damage',small,((field,True),)))
        # The first modifier is stored on the target, not the attacker.
        rules[5103520+stage] = (('target_damage_taken',100,(('target_buff',False),)),
                                ('hit_damage',small,(('out_of_turn',True),)))
        rules[5104020+stage] = (('hit_damage',n,(('target_large',True),('damage_kind','single'))),)
        sid = 5104530+stage
        rules[sid] = (('hit_damage',small,()),('element_add_electric',150+20*k,(('target_negative_charge',True),('element','electric'))))
        scales[sid,0] = ('movement_spent',2)
        rules[5105030+stage] = (('hit_damage',n,(('hit_weakness_count_min',1),)),('crit_mult',n,(('target_water_debuff',True),)))
        for base, predicate in ((5105420,p),(5105520,(('ultimate_hit',True),)),
                                (5105720,(('out_of_turn',True),('element','ice'))),
                                (5105920,(('target_acid_debuff',True),)),
                                (5106020,(('ultimate_hit',True),('element','acid'))),
                                (5106720,(('target_ice_debuff',True),)),
                                (5107420,(('normal_attack',True),)),
                                (5108020,(('ballistic_hit',True),)),
                                (5108220,(('shielded',True),)),
                                (5105220,(('active_attack',True),('active_attack_targets_min',2)))):
            rules[base+stage] = (('hit_damage',n,predicate),)
        rules[5106030+stage] = (('hit_damage',150+30*k,(('element','acid'),)),('crit_mult',150+30*k,(('missed_active_crit_ready',True),)))
        rules[5106230+stage] = (('hit_damage',150+30*k,(('element','fire'),)),('hit_damage',100+10*k,(('element','fire'),('next_turn_fire_active',True))))
        rules[5106330+stage] = (('hit_damage',200+50*k,()),('max_hp_bonus',150+50*k,()),('hit_damage',100,(('target_acid_debuff',True),)))
        rules[5106620+stage] = (('defense_ignore',200+20*k,p),)
        rules[5105830+stage] = (('defense_ignore',200+40*k,p),('defense_ignore',150+20*k,p+(('ally_same_penetration_effect',True),)))
        rules[5106730+stage] = (('hit_damage',250+50*k,(('normal_attack',True),)),('self_defense_bonus',150+50*k,()))
        rules[5107820+stage] = (('target_damage_taken',n,(('target_acid_tile',True),)),)
        rules[5108230+stage] = (('hit_damage',200+40*k,(('shielded',True),)),('crit_mult',150,(('shielded',True),)))
        rules[5108330+stage] = (('aoe_dam',200+50*k,(('damage_kind','area'),)),)
        # The target's received-healing modifier is separate from hit damage.
        hp = (('target_hp_permille_max',499+100*k),)
        rules[5110550+stage] = (('target_damage_taken',n,hp),('target_heal_received',n,hp+(('active_heal',True),)))
        for base, field in ((5105020,'kill_damage_stacks'),(5105120,'acid_debuff_attack_stacks'),(5104520,'electric_debuff_attack_stacks')):
            sid = base+stage
            rules[sid] = (('hit_damage',small,()),)
            scales[sid,0] = (field,2)
        sid = 5104120+stage
        rules[sid] = (('hit_damage',(20,30,40,50,100,100)[k],()),)
        scales[sid,0] = ('remolding_spent_stacks',(5,4,4,4,2,2)[k])
    return rules, scales
