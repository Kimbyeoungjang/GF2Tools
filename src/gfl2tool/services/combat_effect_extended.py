"""Reviewed 1216453 hit-state extensions.

Only the equipped doll's own hit is modeled. No ally aura propagation,
extra actions, summon hits or stack transitions are simulated. Counts are
explicit pre-hit state, not inferred from the number of hits in a group.
"""

# (label, lower, upper); None bounds denote a required explicit boolean.
STATE_FIELDS = {
    'target_hp_permille': ('대상 체력 (1000 = 100%)', 0, 1000),
    'nearest_other_enemy_distance': ('대상 주변 다른 적 최소 거리 (없음 = 9999)', 0, 9999),
    'target_distance': ('대상까지 거리', 0, 9999),
    'moved_tiles': ('이번 공격 전 누적 이동 칸', 0, 9999),
    'target_element_debuff': ('대상 위상 디버프 보유', None, None),
    'target_defense_debuff': ('대상 방어 디버프 보유', None, None),
    'target_cover_protected': ('대상 엄폐 보호 중', None, None),
    'target_near_cover': ('대상 근처 엄폐물 존재', None, None),
    'active_or_normal_attack': ('액티브 또는 일반 공격', None, None),
    'self_acid_tile': ('자신이 산성 타일 위', None, None),
    'target_water_tile': ('대상이 탁류 타일 위', None, None),
    'self_buff': ('자신이 버프 보유', None, None),
    'self_fire_buff': ('자신이 연소계 버프 보유', None, None),
    'self_water_buff': ('자신이 탁류계 버프 보유', None, None),
    'fire_damage_stacks': ('연소 피해 누적 효과 스택', 0, 5),
    'target_debuff_count': ('공격 전 대상 디버프 개수', 0, 9999),
    'out_of_turn_stacks': ('턴 외 피해 누적 효과 스택', 0, 2),
    'received_buff_effect_active': ('버프 획득 후 피해 증가 효과 유지 중', None, None),
    'ally_skill_crit_effect_active': ('아군 스킬 사용 후 치명 피해 증가 효과 유지 중', None, None),
}


def extended_rules():
    rules, scales = {}, {}
    for stage in range(1, 7):
        n = 80 + 20*stage
        rules[5100030+stage] = (('hit_damage', 120+30*stage, (('nearest_other_enemy_distance_min', (5,5,4,4,4,3)[stage-1]),)),)
        rules[5103320+stage] = (('target_damage_taken', n, (('target_element_debuff', True),)),)
        rules[5103330+stage] = tuple(('hit_damage', n*(2 if e=='electric' else 1), (('element', e),)) for e in ('fire','electric','ice','acid','water'))
        rules[5103720+stage] = (('hit_damage',n,(('target_cover_protected',False),)),)
        rules[5104320+stage] = (('hit_damage',n,(('target_defense_debuff',True),)),)
        rules[5104330+stage] = (('hit_damage',n,(('element','physical'),)), ('hit_damage',n,(('target_distance_max',3),)))
        rules[5106220+stage] = (('hit_damage',n,(('element','fire'),('active_or_normal_attack',True))),)
        rules[5107020+stage] = (('hit_damage',n,(('target_distance_min',8),)),)
        rules[5107120+stage] = (('target_damage_taken',n,(('self_acid_tile',True),)),)
        rules[5107720+stage] = (('hit_damage',n,(('target_water_tile',True),)),)
        rules[5110070+stage] = (('hit_damage',n,(('moved_tiles_min',(7,7,7,6,5,4)[stage-1]),)),)
        rules[5110140+stage] = (('hit_damage',(100,120,150,150,180,200)[stage-1],(('target_hp_permille_min',(901,701,501,301,301,301)[stage-1]),)),)
        rules[5106920+stage] = (('hit_damage',40+10*stage,(('self_buff',True),)),('hit_damage',40+10*stage,(('self_fire_buff',True),)))
        rules[5107920+stage] = (('hit_damage',n,(('self_water_buff',True),)),)
        rules[5107220+stage] = (('hit_damage',50+20*stage,()),)
        rules[5104830+stage] = (('hit_damage',90+10*stage,(('element','fire'),)),('hit_damage',10+10*stage,(('element','fire'),)))
        scales[(5104830+stage,1)] = ('fire_damage_stacks',5)
        rules[5105930+stage] = (('hit_damage',(30,40,50,70,80,90)[stage-1],()),('hit_damage',100,(('element','acid'),)))
        scales[(5105930+stage,0)] = ('target_debuff_count',6 if stage<=3 else 5)
        rules[5106830+stage] = (('hit_damage',120+30*stage,(('element','fire'),)),('hit_damage',60+10*stage,(('out_of_turn',True),)))
        scales[(5106830+stage,1)] = ('out_of_turn_stacks',2)
        rules[5110430+stage] = (('hit_damage',n,(('received_buff_effect_active',True),)),)
        rules[5106530+stage] = (('crit_mult',n,(('element','ice'),)),('hit_damage',n,(('element','ice'),('shielded',True))))
        rules[5107330+stage] = (('hit_damage',n,(('electric_or_melee',True),)),('crit_mult',n,(('electric_or_melee',True),)))
        rules[5106630+stage] = (('hit_damage',n,(('element','physical'),)),('defense_ignore',150+50*stage,(('element','physical'),)))
        rules[5104930+stage] = (('hit_damage',220+30*stage,(('element','acid'),)),('crit_mult',30+20*stage,(('ally_skill_crit_effect_active',True),)))
    rules[1002] = (('hit_damage',100,(('target_near_cover',False),('damage_kind','single'))),('hit_damage',100,(('target_near_cover',True),('damage_kind','area'))))
    rules[1003] = (('target_damage_taken',150,(('target_element_debuff',True),)),)
    return rules, scales


def predicate_state_key(key):
    if key == 'electric_or_melee':
        return None
    if key.endswith(('_min','_max')):
        return key[:-4]
    return key
