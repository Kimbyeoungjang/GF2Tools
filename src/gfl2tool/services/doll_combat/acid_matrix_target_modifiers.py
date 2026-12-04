"""Opt-in target modifier hypotheses; never modify observations or special damage."""
from fractions import Fraction

from .acid_stacking_research import _prediction_models
from .acid_target_context import STABILITY_SOURCES, TARGET_RULES
from .receipts import _shape, _int
from ..combat_formula_research import _number


def configure_target_modifiers(value):
    _shape(value, ('defense_mode','assume_base_defense_excludes_strong_acid',
                   'assume_base_and_terms_exclude_toxic_bonus','assume_action_start_snapshot'))
    if (value['defense_mode'] not in ('per_stack_percent','single_percent') or
            any(value[k] is not True for k in value if k.startswith('assume_'))):
        raise ValueError('강산 방어력 및 독성 피해 명시 가설 필요')
    return dict(value)


NOMINAL_DEFENSE_MODES = ('none', 'single_percent', 'per_stack_percent')


def configure_nominal_defense(value, rank):
    """Isolated same-turn defense hypothesis, without toxic effects."""
    _shape(value, ('defense_mode', 'assume_base_defense_excludes_strong_acid',
                   'assume_action_start_snapshot'))
    if (rank < 2 or value['defense_mode'] not in NOMINAL_DEFENSE_MODES or
            value['assume_base_defense_excludes_strong_acid'] is not True or
            value['assume_action_start_snapshot'] is not True):
        raise ValueError('2돌 이상 및 강산 제외 기본 방어력·행동 시작 스냅샷 확인 필요')
    return dict(value)


def configure_center_burst_panel(spec):
    flags = ('assume_center_hit','assume_acid_area','assume_shared_cast_panel',
             'assume_action_start_defense_and_cast_buffs','assume_community_formula',
             'assume_omit_dynamic_key_equipment_and_secondary_effects')
    _shape(spec, ('weakness_count','cover_multiplier','other_effects') + flags)
    if any(spec[k] is not True for k in flags):
        raise ValueError('독성 폭발 패널 공식 명시 가설 필요')
    _int(spec['weakness_count'],0,2,'폭발 약점 수')
    if not 0 <= _number(spec['cover_multiplier'],'폭발 엄폐') <= 1:
        raise ValueError('폭발 엄폐 범위 오류')
    _shape(spec['other_effects'], ('attack_buff_percent','crit_rate_bonus_pp','crit_damage_bonus_pp','damage_bonus_percent','fixed_damage'))
    effects = {k:_number(v,k) for k,v in spec['other_effects'].items()}
    if effects['fixed_damage'] != 0 or effects['damage_bonus_percent'] < -100 or effects['attack_buff_percent'] <= -100:
        raise ValueError('폭발 고정 피해 생략 및 효과 범위 필요')
    return dict(spec)


def configure_roster_acid(cfg, rank):
    """Validate mutually exclusive isolated and boundary-only nominal models."""
    common = ('initial_stacks','assume_hit_grants_before_thresholds',
              'assume_no_other_stack_changes','assume_new_own_grant_one','defense_research')
    if not isinstance(cfg,dict):
        raise ValueError('강산 연구 설정 객체 필요')
    lifecycle = 'lifecycle' in cfg
    _shape(cfg, common + (('lifecycle',) if lifecycle else ('assume_same_turn_no_enemy_actions',)) + (('toxic_lifecycle',) if 'toxic_lifecycle' in cfg else ()))
    if any(cfg[k] is not True for k in cfg if k.startswith('assume_')):
        raise ValueError('강산 격리 가정 필요')
    defense = configure_nominal_defense(cfg['defense_research'],rank)
    stacks = _int(cfg['initial_stacks'],0,15,'초기 강산')
    result = dict(stacks=stacks,defense_mode=defense['defense_mode'])
    if lifecycle:
        c = cfg['lifecycle']
        _shape(c, ('initial_duration','attack_basis','factor_permille',
                   'assume_target_survives','assume_fixed_attack_basis',
                   'assume_tick_then_duration_once_between_turns','assume_refresh_to_two'))
        if any(c[k] is not True for k in c if k.startswith('assume_')):
            raise ValueError('강산 수명 및 고정 공격력 틱 가정 필요')
        duration = _int(c['initial_duration'],0,2,'초기 강산 수명')
        if bool(duration) != bool(stacks):
            raise ValueError('강산 중첩과 초기 수명 불일치')
        result.update(duration=duration,attack_basis=_int(c['attack_basis'],1,10000000,'명시 참조 공격력'),
                      factor_permille=_int(c['factor_permille'],0,10000,'명시 틱 배율'))
    if 'toxic_lifecycle' in cfg:
        toxic = cfg['toxic_lifecycle']
        _shape(toxic, ('initial_duration','assume_drift_primary_grants','assume_tick_then_toxic_grant_then_duration',
                       'assume_single_surviving_target_no_other_toxic_effects') + tuple(k for k in ('cast_research','global_research') if k in toxic))
        global_enabled = 'global_research' in toxic
        if not lifecycle or not 3 <= rank <= 6 or global_enabled != (rank == 6) or any(v is not True for k,v in toxic.items() if k.startswith('assume_')):
            raise ValueError('독성 수명 연구는 3~5돌 또는 명시 6돌 전역 단일 적 가설 필요')
        result['toxic_duration'] = _int(toxic['initial_duration'],0,2,'초기 독성 침투 수명')
        if global_enabled:
            g = toxic['global_research']
            formula = isinstance(g,dict) and 'panel_formula' in g
            flags = ('assume_after_action_grants_once_per_parent_cast',
                     'assume_tick_then_burst_no_duration_step',
                     'assume_no_secondary_callbacks_or_deaths',
                     'assume_single_target_projection_not_full_field')
            _shape(g, flags + (('panel_formula',) if formula else ('forced_damage','assume_center_hit_final_damage')))
            if any(v is not True for k,v in g.items() if k.startswith('assume_')):
                raise ValueError('6돌 전역 발동 단일 적 명시 가설 필요')
            result['global_research'] = (dict(panel_formula=configure_center_burst_panel(g['panel_formula'])) if formula
                else dict(forced_damage=_int(g['forced_damage'],0,10**12,'6돌 폭발 최종 피해')))
        if 'cast_research' in toxic:
            c = toxic['cast_research']
            formula = isinstance(c,dict) and 'panel_formula' in c
            _shape(c, ('assume_rank5_pregrant_from_tracked_acid',
                       'assume_additive_bonus_excluded','assume_posthit_force_retains_toxic_no_callbacks') +
                       (('panel_formula',) if formula else ('forced_damage','assume_center_hit_final_damage')))
            if any(v is not True for k,v in c.items() if k.startswith('assume_')):
                raise ValueError('독성 시전 및 강제 발동 명시 가설 필요')
            if formula:
                spec = configure_center_burst_panel(c['panel_formula'])
                result['toxic_cast_panel_formula'] = dict(spec)
            else:
                result['toxic_cast_forced_damage'] = _int(c['forced_damage'],0,10**12,'독성 강제 발동 최종 피해')
    return result


def strong_acid_reduction_permille(stacks, rank, mode):
    """Shared nominal defense hypothesis, not a confirmed game effect."""
    _, raw, _ = TARGET_RULES[340602][2][0]
    return -raw * (stacks if mode=='per_stack_percent' else int(bool(stacks))) if rank>=2 and mode in ('single_percent','per_stack_percent') else 0


def resolve_target_condition(condition, ref, stacks, toxic, rank, mode, intermediate, zeal_bonus=0, movement_bonus=0, peritya_debuff_count=None, peritya_key_bonus=0, peritya_stability_bonus=0, peritya_ring_bonus=0, peritya_imprint_bonus=0, enemy_buff_defense=None, mechty_basic_bonus=0, mechty_crit_bonus=0, sweet_sleep_bonus=0, guardian_bonus=0, mechty_imprint_bonus=0, excitement_bonus=0, acid_vulnerability=False, terrain_weakness=False, *, include_toxic_bonus=True):
    """Use validated operands and the pre-action state; preserve exact fractions."""
    row = condition['base_prediction']
    operands = {k:Fraction(v) for k,v in row['exact_operands'].items()}
    reduction = strong_acid_reduction_permille(stacks,rank,mode)
    defense = (operands['target_defense'] + (enemy_buff_defense or 0)) * (1-Fraction(reduction,1000))
    bonus = 300 if include_toxic_bonus and mode is not None and rank>=5 and toxic and ref['skill_id'] in STABILITY_SOURCES else 0
    terms = list(row['terms'])
    if bonus:
        terms.append(dict(scalar='behit_damage',raw_permille=bonus))
    if zeal_bonus:
        terms.append(dict(scalar='element_add_poison',raw_permille=zeal_bonus))
    if movement_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=movement_bonus))
    if peritya_debuff_count is not None:
        debuff_bonus = min(peritya_debuff_count,5)*50
        if debuff_bonus:
            terms.append(dict(scalar='hit_damage',raw_permille=debuff_bonus))
    if peritya_key_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=peritya_key_bonus))
    if peritya_ring_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=peritya_ring_bonus))
    if peritya_imprint_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=peritya_imprint_bonus))
    if mechty_basic_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=mechty_basic_bonus))
    if sweet_sleep_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=sweet_sleep_bonus))
    if guardian_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=guardian_bonus))
    if mechty_imprint_bonus:
        terms.append(dict(scalar='hit_damage',raw_permille=mechty_imprint_bonus))
    if excitement_bonus:
        terms.append(dict(scalar='element_add_poison',raw_permille=excitement_bonus))
    rate = min(Fraction(100),operands['crit_rate_percent']+mechty_crit_bonus) if mechty_crit_bonus else operands['crit_rate_percent']
    if terrain_weakness and row['weakness_count']>=2:
        raise ValueError('독장 약점 추가와 기존 약점 개수 불일치')
    predictions = _prediction_models(attack=operands['final_attack'],defense=defense,
        coefficient=operands['coefficient_permille']/1000,weakness=1+Fraction(row['weakness_count']+int(terrain_weakness),10),
        cover=1-Fraction(row['cover_reduction_permille'],1000),base=operands['base_bonus_percent']/100,
        terms=terms,resistance=Fraction(row['exact_resistance_factor'])*(Fraction(5,4) if acid_vulnerability else 1),crit_rate=rate/100,
        crit_damage=operands['crit_damage_percent']/100,compare_intermediate=intermediate)
    result = {k:v for k,v in condition.items() if k!='base_prediction'}
    if mechty_crit_bonus:
        if condition['critical'] is not None:
            raise ValueError('꿈 일반공격 치명률 자동화는 critical=null 입력 필요')
        result['rate'] = rate/100
    if condition['critical'] is None:
        result['outcomes'] = {c:{name:int(model[field]) for name,model in predictions.items()}
            for c,field in ((False,'exact_normal_hit'),(True,'exact_critical_hit'))}
    else:
        field = 'exact_critical_hit' if condition['critical'] else 'exact_normal_hit'
        result['damage'] = {name:int(model[field]) for name,model in predictions.items()}
    result['target_modifier_hypothesis'] = dict(strong_acid_stacks=stacks,toxic_active=toxic,
        defense_mode=mode,defense_reduction_permille=reduction,base_defense=str(operands['target_defense']),
        effective_defense=str(defense),toxic_active_attack_bonus_permille=bonus,
        snapshot='action_start',actual_application_confirmed=False)
    if terrain_weakness:
        result['target_modifier_hypothesis']['terrain_weakness'] = dict(terrain_id=51100,base_count=row['weakness_count'],effective_count=row['weakness_count']+1,actual_application_confirmed=False)
    if acid_vulnerability:
        result['target_modifier_hypothesis']['acid_vulnerability'] = dict(buff_id=341101,factor='5/4',actual_application_confirmed=False)
    if zeal_bonus:
        result['target_modifier_hypothesis']['zeal_acid_bonus_permille'] = zeal_bonus
    if movement_bonus:
        result['target_modifier_hypothesis']['peritya_movement_bonus_permille'] = movement_bonus
    if peritya_debuff_count is not None:
        result['target_modifier_hypothesis'].update(peritya_debuff_count=peritya_debuff_count,
            peritya_debuff_bonus_permille=debuff_bonus)
    if peritya_key_bonus or peritya_stability_bonus:
        result['target_modifier_hypothesis'].update(peritya_key_bonus_permille=peritya_key_bonus,peritya_key_stability_bonus=peritya_stability_bonus)
    if peritya_ring_bonus:
        result['target_modifier_hypothesis']['peritya_ring_bonus_permille'] = peritya_ring_bonus
    if peritya_imprint_bonus:
        result['target_modifier_hypothesis']['peritya_imprint_bonus_permille'] = peritya_imprint_bonus
    if enemy_buff_defense is not None:
        result['target_modifier_hypothesis']['enemy_buff_flat_defense'] = enemy_buff_defense
    if mechty_basic_bonus:
        result['target_modifier_hypothesis']['mechty_basic_bonus_permille'] = mechty_basic_bonus
    if sweet_sleep_bonus:
        result['target_modifier_hypothesis']['mechty_sweet_sleep_bonus_permille'] = sweet_sleep_bonus
    if guardian_bonus:
        result['target_modifier_hypothesis']['mechty_guardian_bonus_permille'] = guardian_bonus
    if mechty_imprint_bonus:
        result['target_modifier_hypothesis']['mechty_imprint_bonus_permille'] = mechty_imprint_bonus
    if excitement_bonus:
        result['target_modifier_hypothesis']['mechty_excitement_acid_bonus_permille'] = excitement_bonus
    if mechty_crit_bonus:
        result['target_modifier_hypothesis'].update(mechty_crit_bonus_percent=mechty_crit_bonus,
            effective_crit_rate_percent=str(rate))
    return result
