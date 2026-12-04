"""Revision 1216453 additional explicit own-hit rules.

Inputs are the state at the relevant hit, after any pre-hit effects. No
automatic event scheduling, allies' attacks, summons, or chance resolution.
"""

STATE_FIELDS = {
    'nearby_allies_5': ('반경 5칸 내 아군 수 (자신 제외)', 0, 9999),
    'self_stability': ('자신의 현재 안정 지수', 0, 9999),
    'self_stability_full': ('자신의 안정 지수 최대 상태', None, None),
    'target_stability_permille': ('대상 안정 지수 (1000 = 최대, 0 = 노출)', 0, 1000),
    'active_skill': ('액티브 스킬 타격', None, None),
    'active_attack': ('액티브 공격', None, None),
    'normal_attack': ('일반 공격', None, None),
    'support_attack': ('지원 공격', None, None),
    'ultimate_hit': ('결전기 효과 적용 타격', None, None),
    'resonance_ready': ('공명강 다음 액티브 피해 증가 준비', None, None),
    'patrol_stacks': ('궤적 순찰 현재 효과 스택', 0, 8),
    'acid_damage_stacks': ('악어의 눈물 현재 효과 스택', 0, 5),
    'elimination_ready': ('말살 예술 다음 액티브 공격 증가 준비', None, None),
    'target_fire_debuff': ('대상 연소계 디버프 보유', None, None),
    'target_overheat': ('대상 과열 발화 보유', None, None),
    'summon_count_stacks': ('별무리의 순장 현재 소환 누적 스택', 0, 3),
    'own_summon_present': ('필드에 자신의 해당 소환물 존재', None, None),
    'ultimate_stacks': ('결전 추진 현재 적용 스택 (초기 효과 포함)', 0, 4),
    'phase_amplification_active': ('위상 증폭으로 받은 속성 피해 버프 적용 중', None, None),
    'hit_weakness_count': ('현재 타격 약점 수', 0, 2),
}


def stateful_rules():
    rules, scales = {}, {}
    for stage in range(1,7):
        k = stage-1
        n = 100+20*k
        rules[5100060+stage] = (('hit_damage',150+30*k,(('moved_tiles_max',0),)),)
        sid=5100040+stage
        cap=3 if stage<6 else 2
        rules[sid] = tuple((c,(50,60,70,80,90,150)[k],()) for c in ('hit_damage','release_heal'))
        for i in range(2): scales[sid,i]=('nearby_allies_5',cap)
        rules[5110200+stage] = (('hit_damage',(100,150,200,200,200,200)[k],(('active_skill',True),('resonance_ready',True))),
                                ('aoe_dam',(100,100,100,150,200,200)[k],(('active_skill',True),('resonance_ready',True),('damage_kind','area'))))
        sid=5110380+stage
        rules[sid] = (('hit_damage',40 if stage==1 else 50,(('active_skill',True),)),)
        scales[sid,0]=('patrol_stacks',(5,5,6,7,8,8)[k])
        sid=5105230+stage
        rules[sid] = (('aoe_dam',150+20*k,(('damage_kind','area'),)),('hit_damage',20+4*k,()))
        scales[sid,1]=('acid_damage_stacks',5)
        rules[5107730+stage] = (('hit_damage',n,()),('hit_damage',n,(('target_water_tile',True),)),('crit_mult',n,(('target_water_tile',True),)))
        rules[5103430+stage] = (('element_add_ice',n,(('element','ice'),)),('hit_damage',n,(('active_attack',True),('elimination_ready',True))))
        rules[5100050+stage] = (('target_damage_taken',150+30*k,(('target_full_or_lower_hp',True),)),)
        rules[5100070+stage] = (('hit_damage',150+30*k,(('target_stability_extreme',True),)),)
        rules[5104430+stage] = (('hit_damage',n,(('target_fire_debuff',True),)),('hit_damage',n,(('target_fire_debuff',True),('element','fire'))),
                                ('hit_damage',50,(('target_overheat',True),('support_attack',True),('damage_kind','single'))))
        rules[5107230+stage] = (('hit_damage',200+40*k,(('element','water'),)),('crit_mult',150+30*k,(('normal_attack',True),)))
        rules[5110470+stage] = (('hit_damage',(200,250,300,350,400,400)[k],(('self_stability_min',(11,11,11,11,9,7)[k]),)),)
        rules[5110560+stage] = tuple((c,(200,250,300,350,400,400)[k],(('self_stability_full',True),)) for c in ('hit_damage','release_heal'))
        sid=5107130+stage
        rules[sid] = (('hit_damage',100,(('element','acid'),)),('hit_damage',50+20*k,(('element','acid'),)))
        scales[sid,1]=('summon_count_stacks',3)
    rules[1001] = tuple((c,50,(('ultimate_hit',True),)) for c in ('hit_damage','release_heal','shield_effect_rate'))
    for i in range(3): scales[1001,i]=('ultimate_stacks',4)
    rules[1020] = (('hit_damage',200,(('own_summon_present',True),)),)
    rules[1004] = (('hit_damage',100,(('phase_amplification_active',True),('nonphysical_element',True))),
                   ('target_damage_taken',100,(('active_skill',True),('hit_weakness_count_min',2))))
    return rules, scales
