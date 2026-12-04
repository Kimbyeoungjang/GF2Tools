"""Reviewed revision 1216453 own-hit effects with explicit pre-hit states.

Only the displayed channels listed here are included, not automatic ally
propagation, dispels, healing, summons or runtime buff application.
"""

STATE_FIELDS = {
    'support_ready_stacks': ('적세 지원 공격 준비 스택', 0, 4),
    'ultimate_shield_ready': ('치밀한 방호 결전기 보호막 강화 적용 중', None, None),
    'post_normal_acid_active': ('다중 꿈 공간 일반 공격 후 산성 강화 적용 중', None, None),
    'fire_special_buff_active': ('달과 불이 남긴 노래 지정 버프 조건 충족', None, None),
    'morale_buff_active': ('공격력 15% 버프 (201202) 적용 중', None, None),
    'missed_active_attack_buff': ('개선 서약 피해 미발생 후 공격력 버프 적용 중', None, None),
    'target_buff_351700': ('대상 지정 버프 그룹 351700 보유', None, None),
    'target_stability_broken': ('대상 안정 붕괴 상태', None, None),
    'remolding_spotlight_ready': ('스포트라이트 다음 액티브 피해 강화 적용 중', None, None),
    'virtue_water_active': ('미덕 예찬 탁류 피해 버프 적용 중', None, None),
    'support_crit_stacks': ('영광의 인도 치명률 준비 스택', 0, 3),
    'ally_buff_grant_stacks': ('반짝이는 불꽃 아군 버프 부여 누적 수', 0, 9999),
    'active_heal_ready': ('교묘한 서포트 다음 액티브 치료 강화 적용 중', None, None),
    'active_heal': ('액티브 치료', None, None),
    'heavy_mesh_active': ('묵직한 교합 피해 강화가 현재 공격자에게 적용 중', None, None),
    'target_water_debuff': ('대상 탁류계 디버프 보유', None, None),
    'water_special_hit': ('금기의 지배자 추가 탁류 강화 발동 확인', None, None),
    'lonely_star_damage_active': ('고독한 별의 마음 물리 피해 강화 적용 중', None, None),
    'lonely_star_penetration_active': ('고독한 별의 마음 방어력 무시 적용 확인', None, None),
    'defense_2171011_active': ('재앙 버프 2171011 방어 무시 적용 확인', None, None),
    'defense_2181011_active': ('재앙 버프 2181011 방어 무시 적용 확인', None, None),
    'fixed_damage_triggered': ('이번 타격당 별도 고정 피해 발동 확인 (연구 가정)', None, None),
    'target_movement_debuff': ('대상 이동 디버프 보유', None, None),
    'defensive_support_active': ('방어 지원으로 받은 범위 피해 감소 버프 적용 중', None, None),
}


def advanced_rules():
    rules, scales, divisors = {}, {}, {}
    for stage in range(1, 7):
        k = stage - 1
        n = 100 + 20*k
        sid = 5100020 + stage
        rules[sid] = (('defense_ignore', 50+10*k, ()),)
        scales[sid,0] = ('moved_tiles', 5)
        sid = 5110530 + stage
        rules[sid] = (('hit_damage', (50,75,100,100,100,100)[k], ()),
                      ('crit_mult', (100,100,100,100,150,200)[k], (('target_cover_protected',False),)))
        scales[sid,0] = ('moved_tiles', 2)
        divisors[sid,0] = (3,3,3,2,2,1)[k]
        # Stacks are charges, not a multiplier: one charge is used per qualifying support attack.
        rules[5110440+stage] = (('hit_damage', (100,100,150,200,200,200)[k], ()),
                               ('outround_dam', (100,150,150,150,200,200)[k], (('support_attack',True),('support_ready_stacks_min',1))))
        rules[5105530+stage] = (('hit_damage',150+50*k,(('ultimate_hit',True),)),
                               ('hit_damage',100,(('element','water'),('virtue_water_active',True))))
        rules[5105130+stage] = (('hit_damage',100,(('element','acid'),)),
                               ('hit_damage',150+40*k,(('element','acid'),('post_normal_acid_active',True))))
        rules[5106930+stage] = (('hit_damage',50,(('element','fire'),)),
                               ('hit_damage',200+50*k,(('element','fire'),('fire_special_buff_active',True))),
                               ('attack_buff',150,(('morale_buff_active',True),)))
        rules[5107430+stage] = (('hit_damage',200+40*k,(('active_attack',True),)),
                               ('attack_buff',n,(('missed_active_attack_buff',True),)))
        rules[5105630+stage] = (('hit_damage',n,(('element','electric'),('target_buff_351700',True))),
                               ('hit_damage',150+30*k,(('element','electric'),('target_stability_broken',True))))
        rules[5110310+stage] = (('hit_damage',n,(('active_skill',True),('damage_kind','single'),('remolding_spotlight_ready',True))),)
        rules[5103930+stage] = (('hit_damage',n,(('element','ice'),)),('shield_effect_rate',n,()),
                               ('shield_effect_rate',n,(('ultimate_shield_ready',True),)))
        # Maximum HP is not an attack-panel channel. It is reported, not added to attack.
        rules[5104730+stage] = (('hit_damage',50,(('element','water'),)),('max_hp_bonus',150+50*k,()),
                               ('attack_buff',150,(('morale_buff_active',True),)))
        sid = 5104030+stage
        rules[sid] = (('crit_rate',100,(('active_attack',True),)),)
        scales[sid,0] = ('support_crit_stacks',3)
        sid = 5105430+stage
        p = (('active_attack',True),('element','physical'))
        rules[sid] = (('defense_ignore',100,p),('defense_ignore',40,p))
        scales[sid,1] = ('ally_buff_grant_stacks',5+k)
        rules[5110150+stage] = (('release_heal',n,(('active_heal',True),('active_heal_ready',True))),)
        # Explicitly observed temporary modifiers, rather than guessed event masks.
        rules[5106430+stage] = (('hit_damage',n,(('element','water'),('target_water_debuff',True))),
                               ('hit_damage',n,(('element','water'),('target_water_debuff',True),('water_special_hit',True))),
                               ('field_summon_damage',100,()))
        rules[5106130+stage] = (('hit_damage',100,(('target_defense_debuff',True),('heavy_mesh_active',True))),
                               ('own_summon_damage',150+30*k,()),('own_summon_heal',150+30*k,()))
        rules[5107030+stage] = (('hit_damage',200+40*k,(('element','physical'),('lonely_star_damage_active',True))),
                               ('defense_ignore',(100,140,180,220,260,300)[k],(('lonely_star_penetration_active',True),)))
        rules[5107930+stage] = (('hit_damage',200+50*k,(('element','water'),)),
                               ('defense_ignore',200,(('defense_2171011_active',True),)),
                               ('defense_ignore',200,(('defense_2181011_active',True),)))
        rules[5105820+stage] = (('own_summon_damage',n,()),)
        # The fixed-damage event is caller-confirmed, not inferred from the
        # hit count or target HP. One independently rounded proc per group hit.
        rules[5103730+stage] = (('crit_mult',200,(('target_hp_lower',True),)),
                               ('fixed_damage_atk',n,(('fixed_damage_triggered',True),)))
        rules[5110160+stage] = (('hit_damage',(100,100,150,150,200,200)[k],(('target_movement_debuff',True),)),
                               ('fixed_damage_atk',(100,150,150,200,200,200)[k],(('fixed_damage_triggered',True),)))
    rules[1006] = (('aoe_behit_damage',-200,(('defensive_support_active',True),)),)
    return rules, scales, divisors
