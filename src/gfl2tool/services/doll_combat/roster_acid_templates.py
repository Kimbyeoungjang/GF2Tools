"""Opt-in account-bound acid roster recipes, not verified cast legality.

Caller supplies compact slot resource terms or explicitly opts into raw-field
hypotheses; rank, skills and research wiring come from the current account.
"""
from copy import deepcopy
from fractions import Fraction

from .receipts import _shape, _int
from .roster_search import _template, _DIRECT_EVENTS
from .sentinel_klukai import SKILL_RECAST_ELIGIBILITY
from .peritya_support import nominal_support_skill
from .acid_schedule_nominal import AREA
from ..combat_key_effects import key_effect_rules

SUPPORTED = {1021, 1051, 1052}
ZERO = dict(attack_buff_percent=0, crit_rate_bonus_pp=0, crit_damage_bonus_pp=0,
            damage_bonus_percent=0, fixed_damage=0)


def _hit(record, sid, element, kind, event='confirmed_hit'):
    keys = record['key_ids']
    # Explicit research profile excludes numeric key bonuses, not key ownership.
    conf = {r['effect_id']: False if r['max_stacks']==1 else 0
            for key in keys for r in key_effect_rules().get(key, [])}
    return dict(event=event, hit=dict(selection=dict(rank=record['rank'], skill_id=sid),
        component_index=0, element=element, attack_type=kind, panel=None, weakness_count=0,
        other_effects=ZERO.copy()), hit_observations=[dict(event='team_key_hit',
        confirmations=conf, guard_state={})])


def _burst_formula(cover):
    return dict(weakness_count=0,cover_multiplier=cover,other_effects=ZERO.copy(),
        assume_center_hit=True,assume_acid_area=True,assume_shared_cast_panel=True,
        assume_action_start_defense_and_cast_buffs=True,assume_community_formula=True,
        assume_omit_dynamic_key_equipment_and_secondary_effects=True)


def _strong_acid(rank, reference_attack, cover, has_toxic):
    cfg = dict(initial_stacks=0,assume_hit_grants_before_thresholds=True,
        assume_no_other_stack_changes=True,assume_new_own_grant_one=True,
        defense_research=dict(defense_mode='single_percent',assume_base_defense_excludes_strong_acid=True,
                              assume_action_start_snapshot=True),
        lifecycle=dict(initial_duration=0,attack_basis=reference_attack,factor_permille=1000,
            assume_target_survives=True,assume_fixed_attack_basis=True,
            assume_tick_then_duration_once_between_turns=True,assume_refresh_to_two=True))
    if rank>=3:
        toxic = cfg['toxic_lifecycle'] = dict(initial_duration=0,assume_drift_primary_grants=True,
            assume_tick_then_toxic_grant_then_duration=True,assume_single_surviving_target_no_other_toxic_effects=True)
        if has_toxic:
            toxic['cast_research'] = dict(panel_formula=_burst_formula(cover),
                assume_rank5_pregrant_from_tracked_acid=True,assume_additive_bonus_excluded=True,
                assume_posthit_force_retains_toxic_no_callbacks=True)
        if rank==6:
            toxic['global_research'] = dict(panel_formula=_burst_formula(cover),
                assume_after_action_grants_once_per_parent_cast=True,assume_tick_then_burst_no_duration_step=True,
                assume_no_secondary_callbacks_or_deaths=True,assume_single_target_projection_not_full_field=True)
    return cfg


def _grenades(cover):
    operands = dict(weakness_count=0,cover_multiplier=cover,other_effects=ZERO.copy())
    return dict(first_kind='area',assume_reset_each_action=True,assume_single_surviving_target=True,
        assume_omit_secondary_effects=True,assume_area_grenade_triggers_support=True,
        assume_positive_grenades_count_for_klukai=True,
        panel_formula=dict(area=deepcopy(operands),basic=deepcopy(operands),
            assume_community_formula=True,assume_both_acid=True,assume_shared_cast_panel=True,
            assume_action_end_buffs_start_defense=True,assume_additive_sleepwalking_excluded=True,
            assume_omit_dynamic_key_equipment_and_secondary_effects=True))


def _allowed_slots(did, rank, keys):
    allowed = {1021:{1,2,4},1051:({1,3,4} if 921051 in keys else {1,2,3,4}),1052:{1,2,4}}[did]
    if did==1052 and rank<3:
        allowed.remove(4)
    return allowed


def _base_resource_profile(record):
    # These are explicit wire-field hypotheses, not certified battle terms.
    did, rank, keys = record['doll_id'], record['rank'], record.get('key_ids')
    if rank is None or keys is None:
        return None
    base = record['base_gauge']
    cap = base['base_max_potential']
    slots = []
    allowed = _allowed_slots(did, rank, keys)
    for skill in record['skills']:
        if skill['position'] not in allowed:
            continue
        raw = skill['raw_resource_fields']
        if raw is None:
            return None
        slots.append(dict(position=skill['position'],spent_points=raw['field34'] or 0,
                          cooldown_on_use=raw['field31'] or 0,initial_cooldown=0))
    if {s['position'] for s in slots} != allowed:
        return None
    return dict(doll_id=did,initial_points=base['base_start_potential'],point_cap=cap,slots=slots)


def _panel_attack_reference(bundle, session, did, confirmed):
    from ..panel_calculation import AccountPanel
    if (confirmed is not True or bundle is None or not getattr(bundle,'archive_sha256',None)
            or not isinstance(session,dict) or session.get('bundle_sha256')!=bundle.archive_sha256):
        raise ValueError('참조 공격력 자동 구성은 동일 계정 패널 확인 필요')
    panel = AccountPanel(session)
    if did not in panel.doll_ids or 'attack' not in panel.results[did]['metrics']:
        return None, None
    result = panel.calculated_combat_metric(did,'attack')
    if result['status']!='calculated' or result['exact'] is None:
        return None, None
    exact = Fraction(result['exact'])
    value = exact.numerator//exact.denominator
    if not 1<=value<=10000000:
        return None, None
    return value, str(exact)


def _recipe(record, profile, config, target):
    did, rank, keys = record['doll_id'], record['rank'], record.get('key_ids')
    # Only explicitly implemented variants; other keys stay visible in coverage.
    if keys is None or rank is None:
        return None, 'unresolved_rank_or_keys'
    if (did==1052 and 205205 in keys or did==1051 and set(keys)&{205103,205104,901051}
            or did==1021 and set(keys)&{202105,202106}):
        return None, 'unsupported_key_variant'
    cap = _int(profile['point_cap'],1,64,'지수 상한')
    points = _int(profile['initial_points'],0,cap,'초기 지수')
    if not isinstance(profile['slots'],list) or not 1<=len(profile['slots'])<=4:
        raise ValueError('자동 연구 슬롯 1~4개 필요')
    by_slot = {s['position']:s['skill_id'] for s in record['skills']}
    allowed = _allowed_slots(did, rank, keys)
    actions, cds, seen = [], [], set()
    for term in profile['slots']:
        _shape(term,('position','spent_points','cooldown_on_use','initial_cooldown'))
        pos = _int(term['position'],1,4,'슬롯')
        if pos in seen or pos not in allowed or pos not in by_slot:
            raise ValueError('자동 연구 지원 슬롯만 중복 없이 지정 가능')
        seen.add(pos)
        sid=by_slot[pos]
        cost = _int(term['spent_points'],0,cap,'소비 지수')
        cd = _int(term['cooldown_on_use'],0,64,'시전 쿨다운')
        initial = _int(term['initial_cooldown'],0,64,'초기 쿨다운')
        element, kind = ('physical','single') if pos==1 else ('acid','area')
        a = dict(id=f'slot-{pos}',candidate=dict(skill_id=sid,spent_points=cost,
            cooldown_on_use=cd,other_requirements_confirmed=True),events=[])
        if did==1052 and pos==2:
            child = SKILL_RECAST_ELIGIBILITY[sid][0]
            a['events']=[_hit(record,child,element,kind,'klukai_drift_primary')]
            a['klukai_drift']=dict(boss_hit=config['boss_hit'],assume_no_extra_cost=True,
                recast_hit=_hit(record,child,element,kind,'klukai_recast_hit_if_available'))
        elif did==1051 and pos in (2,4):
            pass  # Utility slots are resolved by the dream/night gate below.
        else:
            a['events']=[_hit(record,sid,element,kind)]
        actions.append(a)
        cds.append(dict(skill_id=sid,remaining=initial))
    if 1 not in seen:
        raise ValueError('자동 연구 기본공격 슬롯 필요')
    if did==1052 and 2 not in seen:
        return None, 'missing_drift_resource_terms'
    row = dict(doll_id=did,rank=rank,resource=dict(initial_points=points,point_cap=cap,
        initial_cooldowns=cds),actions=actions)
    cover=target['cover_multiplier']
    if did==1052:
        row['klukai_counter']=dict(initial_counter=0,assume_positive_hits=True)
        if rank>=2:
            if config['klukai_tick_attack'] is None:
                return None, 'missing_klukai_tick_attack'
            row['klukai_counter']['strong_acid']=_strong_acid(rank,config['klukai_tick_attack'],cover,4 in seen)
    if did==1051:
        combined=921051 in keys
        if combined:
            row['mechty_sleepwalking']=dict(assume_active_through_horizon=True,
                assume_turn_start_after_resource_gain=True,assume_additive_bonuses_excluded=True,
                assume_omit_action_end_effects=False,grenades=_grenades(cover))
        if 4 in seen and 3 not in seen:
            raise ValueError('밤 스킬은 드림 버스트 자원 프로필 필요')
        if 4 in seen and not combined and 2 not in seen:
            raise ValueError('일반 꿈 상태 밤 스킬은 꿈나라 여행 자원 프로필 필요')
        if 2 in seen or 4 in seen:
            dream=row['mechty_dream']=dict(initial_remaining=0,assume_three_turn_dream=True,
                assume_immediate_normal_cost_followup=True,assume_omit_other_dream_night_effects=True,
                assume_guardian_peritya_in_range_and_additive_excluded=True)
            if combined:
                dream['assume_sleepwalking_night_followup']=True
                row['mechty_sleepwalking']['assume_sleepwalking_night_followup']=True
            else:
                dream.update(assume_sweet_sleep_additive_excluded_from_operands=True,
                             assume_dream_basic_gain_and_crit_excluded=True)
                if rank>=4:
                    if config.get('mechty_fixed_attack') is None:
                        return None, 'missing_mechty_fixed_attack'
                    dream.update(assume_high_rank_fixed_and_basic_bonus_excluded=True,
                                 fixed_reference_attack=config['mechty_fixed_attack'])
                variant=deepcopy(next(a for a in actions if a['id']=='slot-1'))
                variant['id']='dream-basic'
                variant['events'][0]['hit']['selection']['mechty_dream_variant_id']=10510102
                variant['events'][0]['hit']['element']='acid'
                actions.append(variant)
            if 4 in seen:
                night=next(a for a in actions if a['id']=='slot-4')
                night['mechty_followup_id']='slot-3'
                if not combined:
                    alt=deepcopy(night)
                    alt.update(id='night-basic',mechty_followup_id='dream-basic')
                    actions.append(alt)
        if rank==6:
            row['mechty_rank6_passive']=dict(assume_patch_mode_and_team_buff_active=True,
                assume_additive_bonuses_excluded=True)
    return row, None


def compile_acid_templates(records, config, target, existing, *, bundle=None, panel_session=None, confirmed_account_panel_no_overlap=False):
    """Compile only explicitly requested account records; never mutate inputs."""
    optional = ('mechty_fixed_attack','assume_base_resource_fields','assume_panel_attack_floor')
    _shape(config,('assume_research_profile','boss_hit','resource_profiles','klukai_tick_attack',
                   'peritya_remaining_movement','peritya_leap_gain') + tuple(k for k in optional if k in config))
    for flag in optional[1:]:
        if flag in config and type(config[flag]) is not bool:
            raise ValueError('자동 구성 가설은 불리언 필요')
    config = deepcopy(config)
    if config['assume_research_profile'] is not True or type(config['boss_hit']) is not bool:
        raise ValueError('강산 자동 구성 연구 가설과 보스 여부 명시 필요')
    if config['klukai_tick_attack'] is not None:
        _int(config['klukai_tick_attack'],1,10000000,'강산 참조 공격력')
    if config.get('mechty_fixed_attack') is not None:
        _int(config['mechty_fixed_attack'],1,10**9,'미슈티 고정 피해 참조 공격력')
    movement=_int(config['peritya_remaining_movement'],0,64,'페리티아 잔여 이동력')
    leap_gain=_int(config['peritya_leap_gain'],0,64,'도약 지원 가설 지수')
    profiles=config['resource_profiles']
    if not isinstance(profiles,list) or len(profiles)>3:
        raise ValueError('강산 인형 자원 프로필 최대 3개')
    bank, report = {}, []
    selected = {}
    for p in profiles:
        _shape(p,('doll_id','initial_points','point_cap','slots'))
        did=_int(p['doll_id'],1,1000000,'인형 ID')
        if did not in SUPPORTED or did not in records or did in existing or did in selected:
            raise ValueError('자동 구성 인형은 보유 강산 인형이며 수동/검토와 중복 불가')
        selected[did] = (p,'caller_declared_slot_terms_not_game_verified')
    if config.get('assume_base_resource_fields'):
        for did in sorted(SUPPORTED.intersection(records)-set(existing)-set(selected)):
            selected[did] = (_base_resource_profile(records[did]),'raw_field31_cooldown_field34_cost_absent_zero_hypothesis')
    for did,(p,source) in selected.items():
        record = records[did]
        reference = None
        if p is None:
            row, reason = None, 'missing_base_resource_profile'
        else:
            # First try manual operands; derive only the missing operand when needed.
            row, reason = _recipe(record,p,config,target)
            if config.get('assume_panel_attack_floor') and reason in ('missing_klukai_tick_attack','missing_mechty_fixed_attack'):
                key = 'klukai_tick_attack' if did==1052 else 'mechty_fixed_attack'
                value, exact = _panel_attack_reference(bundle,panel_session,did,confirmed_account_panel_no_overlap)
                if value is not None:
                    config[key] = value
                    reference = dict(source='fixed_floor_of_calculated_account_attack_hypothesis',exact=exact,value=value)
                    row, reason = _recipe(record,p,config,target)
        entry = dict(doll_id=did,status=reason or 'generated_research_template',
                     key_ids=record.get('key_ids'),rank=record['rank'],resource_terms_source=source,
                     resource_profile=deepcopy(p))
        if reference is not None:
            entry['reference_attack'] = reference
        elif did==1052 and config.get('klukai_tick_attack') is not None:
            entry['reference_attack'] = dict(source='caller_declared_fixed_attack',value=config['klukai_tick_attack'])
        elif did==1051 and config.get('mechty_fixed_attack') is not None:
            entry['reference_attack'] = dict(source='caller_declared_fixed_attack',value=config['mechty_fixed_attack'])
        if source.startswith('raw_field'):
            entry['raw_resource_evidence'] = dict(base_gauge=deepcopy(record.get('base_gauge')),
                skills=[dict(position=s['position'],skill_id=s['skill_id'],fields=deepcopy(s['raw_resource_fields']))
                        for s in record['skills'] if p is not None and s['position'] in {t['position'] for t in p['slots']}])
        report.append(entry)
        if row is not None:
            bank[did]=row
    if 1021 in bank:
        p=bank[1021]
        rec=records[1021]
        # Only known, generated single-component area paths. No inference from manual inputs.
        sources=sorted({a['candidate']['skill_id'] for did,row in bank.items() if did!=1021
            for a in row['actions'] if len(a['events'])==1 and a['events'][0]['event'] in _DIRECT_EVENTS
            and a['events'][0]['hit']['attack_type']=='area'})
        if sources:
            normal=_hit(rec,nominal_support_skill(p['rank'],False,1),'physical','single')
            sup=p['peritya_support']=dict(eligible_source_skill_ids=sources,confirmed_in_range=True,
                moved_before=False,remaining_movement=movement,hit=normal['hit'],
                hit_observations=normal['hit_observations'],assume_recast_triggers_support=True)
            extra=sorted(set(sources)-AREA)
            if extra: sup['reviewed_additional_area_skill_ids']=extra
            if 921021 in rec['key_ids']:
                leap=_hit(rec,nominal_support_skill(p['rank'],True,3),'acid','area')
                sup.update(leap_hit=leap['hit'],leap_hit_observations=leap['hit_observations'],
                           leap_gain=leap_gain,leap_movement_bonus_percent=min(movement,3)*10)
    for row in bank.values(): _template(row,True)
    for entry in report:
        did=entry['doll_id']
        row=bank.get(did)
        entry['included_skill_ids']=sorted({a['candidate']['skill_id'] for a in row['actions']}) if row else []
        entry['omitted_skill_ids']=sorted({s['skill_id'] for s in records[did]['skills']}-set(entry['included_skill_ids']))
        entry['mechanic_profiles']=sorted(set(row)-{'doll_id','rank','resource','actions'}) if row else []
        entry['numeric_key_effects_omitted']=True
    return bank, report
