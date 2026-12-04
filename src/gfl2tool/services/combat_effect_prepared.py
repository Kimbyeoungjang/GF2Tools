"""Reviewed displayed effects with explicitly observed preparation states.

Preparation tiers refer to the active buff, not the event which created it.
The caller supplies resolved damage element and pre-hit state. No random
buffs, summon actions, healing or ally propagation are simulated.
"""

STATE_FIELDS = {
    'self_electric_buff': ('자신이 전도계 버프 보유', None, None),
    'target_ice_tile': ('대상이 빙결계 타일 위', None, None),
    'target_electric_tile': ('대상이 전도계 타일 위', None, None),
    'target_water_effect': ('대상이 탁류계 효과 보유', None, None),
    'remolding_spent_this_skill': ('해당 스킬이 리몰딩 지수 소비', None, None),
    'multi_target_ready': ('다중 대상 공격 후 다음 액티브 강화 적용 중', None, None),
    'single_active_ready': ('지정 효과 획득 후 단일 액티브 강화 적용 중', None, None),
    'specified_grant_ready': ('지정 효과 누적 부여 후 다음 액티브 강화 적용 중', None, None),
    'ally_grant_ready': ('아군 버프 부여 후 다음 액티브 강화 적용 중', None, None),
    'heal_ready_tier': ('치료 후 강화 상태 (0 없음, 1 기본, 2 체력 조건 강화)', 0, 2),
    'debuff_ready_tier': ('디버프 부여 후 강화 상태 (0 없음, 1 기본, 2 방어 디버프 강화)', 0, 2),
    'ally_grant_tier': ('아군 버프 부여 후 강화 상태 (0 없음, 1 기본, 2 공격 버프 강화)', 0, 2),
    'ally_heal_buff_active': ('아군 버프 부여 후 치료 강화 적용 중', None, None),
    'created_tile_bonus_active': ('빙결·연소 타일 생성 후 속성 강화 적용 중', None, None),
    'normal_crit_stacks': ('일반공격 치명피해 강화 현재 누적 스택', 0, 5),
    'acid_special_crit_active': ('지정 스킬 치명피해 강화 발동 확인', None, None),
    'missed_active_acid_active': ('피해 없는 액티브 이후 산성 강화 적용 중', None, None),
    'extra_active_acid_stacks': ('추가 액티브 산성 강화 현재 스택', 0, 3),
    'same_turn_damage_stacks': ('같은 턴 공격 후 다음 스킬 피해 강화 현재 스택', 0, 4),
    'phase_weapon_stacks': ('위상 피해 누적 현재 스택', 0, 6),
    'physical_odd_turn': ('현재 전체턴이 홀수 (확인된 턴 번호)', None, None),
    'remaining_move_tiles': ('공격 전 남은 이동력 (칸)', 0, 9999),
    'extra_move_ready': ('행동 시작 추가 이동력 피해 강화 적용 중', None, None),
    'fixed_grant_proc': ('지정 효과 부여 고정 피해 발동 확인', None, None),
    'electric_aura_active': ('전도 오라가 해당 공격자에게 적용 중', None, None),
    'electric_special_active': ('지정 전도 강화 버프 적용 중', None, None),
    'ice_self_group4_active': ('자신 지정 버프 그룹 4 보유', None, None),
    'ice_ally_bonus_tier': ('빙결 아군 공격 강화 적용 상태 (0 없음, 1 기본, 2 강화)', 0, 2),
    'mirror_water_bonus_active': ('미러 바인딩 탁류 강화가 공격자에게 적용 중', None, None),
    'mirror_crit_bonus_active': ('아군 대상 액티브 사용 후 치명피해 강화 적용 중', None, None),
    'random_single_bonus_active': ('무작위 단일 피해 버프 적용 중', None, None),
    'random_area_bonus_active': ('무작위 범위 피해 버프 적용 중', None, None),
    'random_potential_bonus_applies': ('무작위 리몰딩 피해 버프가 해당 타격에 적용됨', None, None),
    'random_cd_bonus_applies': ('무작위 기초 피해 버프가 해당 타격에 적용됨', None, None),
    'emergency_recovery_triggered': ('응급 회복 발동 확인 (해당 치료에서 최대 체력 및 턴당 조건 충족)', None, None),
    'phase_full_bonus_active': ('위상 누적 완료 후 전도 강화 발동 확인', None, None),
}


def prepared_rules():
    rules, scales = {}, {}
    for rank in range(1, 7):
        k = rank - 1
        n = 100 + 20*k
        small = 50 + 10*k
        active = (('active_skill', True),)
        rules[5100520+rank] = (('hit_damage',small,(('self_buff',True),)),
                              ('hit_damage',small,(('self_electric_buff',True),)))
        for base, field in ((5102320,'target_ice_tile'),(5105620,'target_electric_tile')):
            rules[base+rank] = (('target_damage_taken',n,((field,True),)),)
        rules[5104820+rank] = (('hit_damage',n,(('target_fire_debuff',True),)),)
        rules[5104220+rank] = (('hit_damage',n,(('target_buff_351700',True),)),)
        rules[5104720+rank] = (('target_damage_taken',n,(('active_attack',True),('target_water_effect',True))),
                              ('target_heal_received',n,(('active_heal',True),('target_water_effect',True))))
        sid = 5105730+rank
        rules[sid] = (('hit_damage',150+30*k,(('element','ice'),)),('outround_dam',70+10*k,(('out_of_turn',True),)))
        scales[sid,1] = ('out_of_turn_stacks',2)
        rules[5108130+rank] = (('hit_damage',200+50*k,(('element','ice'),)),
                              ('defense_ignore',50,(('remolding_spent_this_skill',False),('target_ice_tile',True))))
        for base, field, value in ((5110260,'multi_target_ready',n),(5110230,'specified_grant_ready',(100,120,150,180,200,200)[k]),
                                   (5110400,'ally_grant_ready',n)):
            rules[base+rank] = (('hit_damage',value,active+((field,True),)),)
        rules[5110370+rank] = (('hit_damage',n,active+(('damage_kind','single'),('single_active_ready',True))),)
        # The raw buffs store the entire strengthened value, not an increment.
        for base, field, first, total in ((5110460,'heal_ready_tier',(50,50,50,50,50,100)[k],(100,110,120,130,140,200)[k]),
                                          (5110490,'debuff_ready_tier',(50,50,50,100,100,100)[k],(100,110,120,180,190,200)[k])):
            rules[base+rank] = tuple(('hit_damage',amount,active+((field,tier),)) for tier,amount in ((1,first),(2,total)))
        rules[5103620+rank] = tuple((channel,amount,((flag,True),('ally_grant_tier',tier)))
                                      for channel,flag in (('hit_damage','active_skill'),('release_heal','active_heal'))
                                      for tier,amount in ((1,50+20*k),(2,100+20*k)))
        rules[5103920+rank] = (('shield_effect_rate',small,()),('release_heal',small,(('ally_heal_buff_active',True),)))
        rules[5107630+rank] = (('aoe_dam',200+40*k,(('damage_kind','area'),)),
                              ('hit_damage',n,(('element','ice'),('created_tile_bonus_active',True))),
                              ('hit_damage',n,(('element','fire'),('created_tile_bonus_active',True))))
        rules[5106120+rank] = (('own_summon_damage',n,()),('own_summon_heal',n,()))
        rules[5106420+rank] = (('own_summon_damage',small,()),('own_summon_water_damage',small,()))
        # Each mutually exclusive total exists as a separate source buff.
        rules[5105330+rank] = tuple(('crit_mult',150+(20+10*k)*count,(('normal_attack',True),('normal_crit_stacks',count))) for count in range(6))
        rules[5107530+rank] = (('hit_damage',200+40*k,(('element','acid'),)),('crit_mult',100,(('acid_special_crit_active',True),)))
        sid = 5107830+rank
        rules[sid] = (('hit_damage',200+40*k,(('element','acid'),('missed_active_acid_active',True))),
                      ('hit_damage',50+30*k,(('element','acid'),)),('hit_damage',40,()))
        scales[sid,1] = ('extra_active_acid_stacks',3)
        scales[sid,2] = ('same_turn_damage_stacks',4)
        for base, step, cap in ((5100530,(20,30,40,60,60,100)[k],(6,4,4,3,3,2)[k]),
                                (5103530,(20,20,40,60,60,100)[k],(6,6,4,3,3,2)[k])):
            sid = base+rank
            rules[sid] = (('hit_damage',(100,150,150,150,200,200)[k],(('nonphysical_element',True),)),
                          ('hit_damage',step,(('nonphysical_element',True),)),
                          ('hit_damage',50,(('element','electric'),('phase_full_bonus_active',True))))
            scales[sid,1] = ('phase_weapon_stacks',cap)
        rules[5108030+rank] = tuple((channel,amount*(2 if odd else 1),(('element','physical'),('physical_odd_turn',odd)))
                                  for channel,amount in (('hit_damage',150+20*k),('defense_ignore',50+20*k)) for odd in (False,True))
        rules[5103820+rank] = tuple(('target_damage_taken',50+20*k+50*debuff,(('active_attack',True),('remaining_move_tiles_min',4),
                                   ('target_debuff_count_min',1) if debuff else ('target_debuff_count_max',0))) for debuff in (False,True))
        rules[5110520+rank] = (('hit_damage',n,(('extra_move_ready',True),)),)
        rules[5101330+rank] = (('fixed_damage_atk',(90,120,150,180,210,250)[k],(('fixed_grant_proc',True),)),)
        # Explicit received aura states: never infer propagation from ownership.
        rules[5104230+rank] = (('hit_damage',100,(('element','electric'),('electric_aura_active',True))),
                              ('hit_damage',200+40*k,(('element','electric'),('electric_special_active',True))),
                              ('own_summon_electric_damage',200+40*k,(('electric_special_active',True),)))
        rules[5102330+rank] = (('hit_damage',n,(('ice_self_group4_active',True),)),
                              ('hit_damage',small,(('element','ice'),('ice_ally_bonus_tier',1))),
                              ('hit_damage',n,(('element','ice'),('ice_ally_bonus_tier',2))))
        rules[5108430+rank] = (('hit_damage',n,(('element','water'),('mirror_water_bonus_active',True))),
                              ('crit_mult',small,(('mirror_crit_bonus_active',True),)),
                              ('own_summon_crit_mult',small,(('mirror_crit_bonus_active',True),)))
        rules[5110210+rank] = (('hit_damage',small,(('damage_kind','single'),('random_single_bonus_active',True))),
                              ('aoe_dam',small,(('damage_kind','area'),('random_area_bonus_active',True))),
                              ('hit_damage',small,(('random_potential_bonus_applies',True),)),
                              ('hit_damage',small,(('random_cd_bonus_applies',True),)))
    # Explicit placeholder: no initial buffs and description identifies empty skill.
    rules[10000] = ()
    rules[1005] = (('stability_recovery_points',2,(('active_heal',True),('emergency_recovery_triggered',True))),)
    return rules, scales
