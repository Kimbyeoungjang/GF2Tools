"""Explicit resource-conditioned choices for a fixed primary-action timeline.

The supplied checkpoint resource state is hypothetical, not an observed account
state. No support, movement, extra actions, or unlisted triggers are inferred.
Explicit bounded additional slots are supported as hypotheses.
"""
from .acid_element_context import ACID_SKILLS, PHYSICAL_SKILLS
from .acid_formula_comparison import LITERAL
from .acid_schedule_vitals import _nominal_stability
from .receipts import _bool, _int, _shape
from .acid_schedule_nominal import AREA, ULT
from .klukai_resources import nominal_resource_step
from .peritya_support import nominal_support_gain, nominal_support_skill
from .peritya_keys import configure_keys, key_checkpoint
from .peritya_area import configure_peritya_area
from .mechty_night import configure_night
from .mechty_area import configure_mechty_area, configure_dream_cycle, BASIC as MECHTY_BASIC, DREAM_BURST
from .acid_matrix_lifecycle import configure_lifecycle
from .acid_matrix_target_modifiers import configure_nominal_defense
from .acid_matrix_tusk import configure_tusk
from .acid_matrix_zeal import configure_zeal
from .acid_matrix_precision import configure_precision, PRECISION
from .acid_matrix_ultimate_area import configure_ultimate_area
from .acid_matrix_toxic_cast import configure_toxic_cast


def _skill(sid, did):
    return (type(sid) is int and sid // 10000 == did and sid in LITERAL
            and sid in ACID_SKILLS | PHYSICAL_SKILLS and _nominal_stability(sid) is not None)


def configure_skill_policy(config, paths, refs, states, checkpoint, reserved_ids, roster=None, *, action_limit=12):
    optional = tuple(k for k in ('action_order','assume_order_independent_operands','resource_effects','extra_actions','assume_extra_actions_required_normal_cost','peritya_support','klukai_resource','peritya_keys','peritya_area','mechty_area','acid_vulnerability','assume_first_alive_fallback','assume_extra_first_alive_fallback') if isinstance(config,dict) and k in config)
    _shape(config, ('objective','assume_fixed_primary_slots','assume_no_other_resource_or_trigger_changes','units','choices')+optional)
    if 'action_order' in config and config['action_order']!='within_turn':
        raise ValueError('동적 행동 순서 가정 오류')
    reorder = 'action_order' in config
    if (reorder and config.get('assume_order_independent_operands') is not True) or (not reorder and 'assume_order_independent_operands' in config):
        raise ValueError('동적 행동 순서 독립 피해 입력 가정 필요')
    if any(config[k] is not True for k in ('assume_fixed_primary_slots','assume_no_other_resource_or_trigger_changes')):
        raise ValueError('동적 스킬 고정 행동 및 외부 효과 없음 가정 필요')
    if config['objective'] not in ('expected_kills_then_effective_hp_loss','effective_hp_loss_then_expected_kills'):
        raise ValueError('동적 스킬 탐색 목적 오류')
    if len(paths)!=1:
        raise ValueError('동적 스킬 탐색은 단일 조합 필요')
    steps = next(iter(paths.values()))
    base = {}
    slots = set()
    for action, rows in steps:
        did = action['doll_id']
        if (action['turn'],did) in slots or action.get('kind')!='primary' or len(rows)!=1:
            raise ValueError('동적 스킬 탐색은 턴별 인형당 단일 주 행동 필요')
        slots.add((action['turn'],did))
        ref = rows[0]
        if (ref['kind']!='direct' or ref['hit_source']!='declared_cast' or ref['skill_id']!=action['skill_id']
                or (ref['turn'],ref['action_index'])!=(action['turn'],action['action_index'])
                or not _skill(ref['skill_id'],did) or ref['target_id'] not in states):
            raise ValueError('동적 스킬 탐색은 검토된 단일 직접 타격 필요')
        if ref['case_id'] in base:
            raise ValueError('동적 스킬 기본 타격 중복')
        base[ref['case_id']] = (action,ref)
    allowed = None
    if roster is not None:
        # Rank-specific reviewed casts from the same loadout, with already
        # resolved variants replacing (not supplementing) their original family.
        allowed = {did:{r['skill_id'] for r in member['skills']} for did,member in roster.items()}
        if 1052 in roster and 205205 in roster[1052].get('loadout',{}).get('other_key_ids',[]):
            allowed[1052] = {sid+10 if sid in (10520401,10520402,10520403) else sid for sid in allowed[1052]}
        for action,ref in base.values():
            did,sid = action['doll_id'],ref['skill_id']
            allowed[did] = {old for old in allowed[did] if old//100!=sid//100}|{sid}
    dream_raw = config.get('mechty_area')
    dream_raw = dream_raw.get('dream_state') if isinstance(dream_raw,dict) else None
    dream_cycle = isinstance(dream_raw,dict) and 'cycle' in dream_raw
    if dream_cycle and allowed is not None and 1051 in allowed:
        allowed[1051] |= MECHTY_BASIC
    units = {}
    if type(config['units']) is not list or len(config['units'])>12:
        raise ValueError('동적 스킬 인형 목록 필요')
    for u in config['units']:
        _shape(u, ('doll_id','point_cap','initial_points','turn_gain','turn_cooldown_tick','skills'))
        did = _int(u['doll_id'],1,1000000,'동적 스킬 인형')
        if did in units:
            raise ValueError('동적 스킬 인형 중복')
        cap = _int(u['point_cap'],0,1000,'지수 상한')
        rules = {}
        if type(u['skills']) is not list or not 1<=len(u['skills'])<=16:
            raise ValueError('동적 스킬 규칙 1~16개 필요')
        for r in u['skills']:
            _shape(r, ('skill_id','initial_cooldown','cost','gain','cooldown'))
            sid = r['skill_id']
            if (not _skill(sid,did) or any(sid//100==old//100 and not (dream_cycle and did==1051 and sid in MECHTY_BASIC and old in MECHTY_BASIC and sid!=old) for old in rules)
                    or (allowed is not None and sid not in allowed.get(did,set()))):
                raise ValueError('동적 스킬 규칙 중복 계열 또는 미검토 돌파/인형 스킬')
            cost = r['cost']
            if cost!='all':
                _int(cost,0,cap,'시전 비용')
            rules[sid] = dict(cost=cost,gain=_int(r['gain'],0,1000,'획득 지수'),
                cooldown=_int(r['cooldown'],0,1000,'시전 후 쿨다운'),
                initial_cooldown=_int(r['initial_cooldown'],0,1000,'초기 쿨다운'))
        units[did] = dict(cap=cap,initial=_int(u['initial_points'],0,cap,'초기 지수'),
            gain=_int(u['turn_gain'],0,1000,'턴 지수 획득'),tick=_int(u['turn_cooldown_tick'],0,1000,'턴 쿨다운 감소'),rules=rules)
    expected_units = {a['doll_id'] for a,_ in base.values()}
    if 'peritya_support' in config:
        expected_units.add(1021)
    if 'klukai_resource' in config:
        expected_units.add(1052)
    if set(units)!=expected_units:
        raise ValueError('동적 스킬 행동 인형 전체 규칙 필요')
    klukai_config = config.get('klukai_resource')
    area_config = klukai_config.get('ultimate_area') if isinstance(klukai_config,dict) else None
    geometric = isinstance(area_config,dict) and 'geometry' in area_config
    options = {cid:[(a,[r])] for cid,(a,r) in base.items()}
    if type(config['choices']) is not list or not (0 if optional else 1)<=len(config['choices'])<=128:
        raise ValueError('동적 스킬 선택지 범위 오류 (고정 기본 1~128, 확장 0~128)')
    all_refs = dict(refs)
    seen = {(cid,r['skill_id'],r['target_id']) for cid,(a,r) in base.items()}
    for row in config['choices']:
        _shape(row, ('base_case_id','case_id','skill_id','target_id'))
        base_id = _int(row['base_case_id'],1,256,'기본 타격 ID')
        cid = _int(row['case_id'],1,256,'대안 타격 ID')
        tid = _int(row['target_id'],1,1000000,'대안 대상 ID')
        sid = _int(row['skill_id'],1,10**10,'대안 스킬 ID')
        if base_id not in base or (cid in all_refs or cid in reserved_ids) or tid not in states:
            raise ValueError('동적 스킬 대안 타격 중복 또는 미등록')
        a,r = base[base_id]
        if not _skill(sid,a['doll_id']) or ((base_id,sid,tid) in seen and not (geometric and sid in ULT)):
            raise ValueError('동적 스킬 대안 중복 또는 미검토 인형 스킬')
        seen.add((base_id,sid,tid))
        newref = dict(r,case_id=cid,skill_id=sid,target_id=tid,hit_source='hypothetical_skill_choice')
        all_refs[cid] = newref
        options[base_id].append((dict(a,skill_id=sid),[newref]))
    fallback = 'assume_first_alive_fallback' in config
    extra_fallback = 'assume_extra_first_alive_fallback' in config
    if extra_fallback and (not fallback or config['assume_extra_first_alive_fallback'] is not True or not reorder or 'extra_actions' not in config):
        raise ValueError('추가 행동 대체에는 명시 순서 및 대체 가정 필요')
    if fallback:
        # This bounded mode preserves the primary skill and resource rule. Do
        # not mix it with the optimizer's other choice-generating mechanisms.
        allowed_fallback = {'klukai_resource','assume_first_alive_fallback','peritya_support'}
        if extra_fallback:
            allowed_fallback |= {'assume_extra_first_alive_fallback','action_order','assume_order_independent_operands','extra_actions','assume_extra_actions_required_normal_cost'}
        if (config['assume_first_alive_fallback'] is not True or (not config['choices'] and not extra_fallback) or
                set(optional)-allowed_fallback or
                not isinstance(klukai_config,dict) or
                set(klukai_config)-{'rank','initial_counter','support_key','assume_no_single_enemy_turn_key','strong_acid'} or
                any(a['skill_id']!=base[cid][0]['skill_id'] for cid,entries in options.items() for a,_ in entries)):
            raise ValueError('대체 대상 연구는 동일 스킬·고정 순서·독립 강산 원장만 허용')
    for entries in options.values():
        for a,rs in entries:
            if a['skill_id'] not in units[a['doll_id']]['rules']:
                raise ValueError('동적 스킬 후보 전체 자원 규칙 필요')
    key_config = configure_keys(config['peritya_keys'],units,states,checkpoint,roster) if 'peritya_keys' in config else None
    if key_config:
        unit = units[1021]
        if any((sid in (10210511,10210512) and 202106 not in key_config['keys']) or
               (sid in (10210711,10210712) and 202104 not in key_config['keys']) for sid in unit['rules']):
            raise ValueError('페리티아 고유키 변형 스킬과 장착 키 불일치')
        unit['initial'] = key_checkpoint(key_config['keys'],unit['initial'],unit['cap'],key_config['battle_start'])
    initial = {did:(u['initial'],tuple(sorted((sid,r['initial_cooldown']) for sid,r in u['rules'].items()))) for did,u in units.items()}
    policy = dict(objective=config['objective'],units=units,options=options,initial=initial,checkpoint_turn=checkpoint[0])
    if fallback:
        policy['first_alive_fallback'] = True
    if key_config:
        policy['peritya_keys'] = key_config
    if reorder:
        policy['reorder'] = True
    if 'extra_actions' in config:
        if not reorder or config.get('assume_extra_actions_required_normal_cost') is not True:
            raise ValueError('추가 행동은 턴 내 순서 및 일반 비용/필수 소비 가정 필요')
        extras = _extra_actions(config['extra_actions'],base,options,units,all_refs,reserved_ids,states,action_limit,geometric=geometric)
        if extra_fallback:
            if (not any(len(e['choice_case_ids'])>1 for e in extras) or any(e['trigger']=='ultimate_recast' or
                    len({a['skill_id'] for a,_ in options[e['slot_case_id']]})!=1 for e in extras)):
                raise ValueError('추가 행동 대체는 동일 스킬의 명시 후보만 허용 (결전기 재시전 제외)')
            policy['extra_first_alive_fallback'] = True
        policy['extras'] = extras
        policy['checkpoint'] = checkpoint
    elif 'assume_extra_actions_required_normal_cost' in config:
        raise ValueError('추가 행동 규칙 필요')
    if 'resource_effects' in config:
        policy['effects'] = _resource_effects(config['resource_effects'],units,options)
    if 'peritya_support' in config:
        policy['support'] = _support_config(config['peritya_support'], options, units, all_refs, reserved_ids, roster, states)
        if fallback and set(policy['support']) - {'rank','cap','initial_used','rules','leap','multi'}:
            raise ValueError('대체 대상은 고정 일반/명시 도약 범위 지원만 허용')
    if 'klukai_resource' in config:
        policy['klukai'] = _klukai_config(config['klukai_resource'], units, roster, policy.get('effects',()), states, steps, checkpoint, options, peritya_moving='peritya_area' in config)
        k = policy['klukai']
        geo = k.get('ultimate_area',{}).get('geometry') or (k.get('precision',{}).get('pull') or {}).get('geometry') or {}
        if 'allies' in geo:
            allies = geo['allies']
            if set(allies['units']) != set(units)-{1052}:
                raise ValueError('전체 아군 좌표와 편성 불일치')
            for did,row in allies['units'].items():
                if set(row['ranges']) != set(units[did]['rules']):
                    raise ValueError('아군 전체 등록 스킬 사거리 필요')
            if (allies['support_radius'] is not None) != ('support' in policy):
                raise ValueError('페리티아 지원 설정 및 반경 불일치')
    if 'peritya_area' in config:
        k = policy.get('klukai',{})
        geo = k.get('ultimate_area',{}).get('geometry') or (k.get('precision',{}).get('pull') or {}).get('geometry')
        policy['peritya_area'] = configure_peritya_area(config['peritya_area'],options,all_refs,reserved_ids,states,geo,key_config,policy.get('effects',()),roster)
        if policy.get('support') and 'leap_ring_pull' in config['peritya_area'] and policy['support']['leap']!=policy['peritya_area']['leap_ring_pull']:
            raise ValueError('페리티아 범위/지원 도약 장착 불일치')
        if policy.get('support') and policy['support']['rank']!=policy['peritya_area']['rank']:
            raise ValueError('페리티아 범위/지원 돌파 불일치')
    if 'mechty_area' in config:
        k = policy.get('klukai',{})
        geo = k.get('ultimate_area',{}).get('geometry') or (k.get('precision',{}).get('pull') or {}).get('geometry')
        policy['mechty_area'] = configure_mechty_area(config['mechty_area'],options,all_refs,reserved_ids,states,geo,roster)
    mk = policy.get('mechty_area',{}).get('fixed_keys')
    if mk is not None:
        shared = policy.get('peritya_area',{}).get('enemy_buffs')
        if shared is not None and 'enemy_buffs' in mk and shared!=mk['enemy_buffs']:
            raise ValueError('미슈티/페리티아 적 버프 원장 불일치')
        if 205105 in mk['keys'] and shared is None and 'enemy_buffs' not in mk:
            raise ValueError('미슈티 공격 전 정화 적 버프 원장 필요')
    if dream_cycle:
        ma = policy['mechty_area']
        ma['dream_state']['cycle'] = configure_dream_cycle(config['mechty_area']['dream_state']['cycle'],ma,options,units,checkpoint,action_limit)
    if isinstance(dream_raw,dict) and 'night' in dream_raw:
        if reorder or policy.get('extras'):
            raise ValueError('밤 예약은 고정 행동 순서 필요')
        ma = policy['mechty_area']
        if roster is not None and 205104 in roster[1051].get('loadout',{}).get('other_key_ids',[]) and not ma.get('fixed_keys'):
            raise ValueError('밤 고유키 장착 설정 필요')
        ma['dream_state']['night'] = configure_night(dream_raw['night'],ma,options,units,checkpoint,action_limit,geo)
        if roster is not None and ma['dream_state']['night']['sleepwalking'] and 921051 not in roster[1051].get('loadout',{}).get('other_key_ids',[]):
            raise ValueError('몽유 도약키 장착 필요')
    grenade = policy.get('mechty_area',{}).get('dream_state',{}).get('night',{}).get('grenades')
    if 'acid_vulnerability' in config:
        v = config['acid_vulnerability']
        _shape(v, ('assume_base_excludes_341101','assume_separate_resistance_factor','assume_action_start_snapshot') +
            (('assume_special_inputs_exclude_341101',) if isinstance(v,dict) and 'assume_special_inputs_exclude_341101' in v else ()))
        if any(x is not True for x in v.values()) or not (205102 in policy.get('mechty_area',{}).get('fixed_keys',{}).get('keys',()) or (grenade or {}).get('pre_attack_acid_vulnerability')):
            raise ValueError('산성 방어 연구에는 341101 원장 및 명시 가정 필요')
        policy['acid_vulnerability'] = True
        if v.get('assume_special_inputs_exclude_341101'):
            special = [policy['klukai'][k] for k in ('precision','ultimate_area') if k in policy.get('klukai',{})]
            if not special:
                raise ValueError('산성 특수 피해 연구에는 정밀 폭진 또는 결전기 범위 필요')
            for item in special:
                item['acid_vulnerability'] = True
            policy['acid_vulnerability_special'] = True
    if grenade is not None and grenade.get('extra_effects') is not None and (not policy.get('support',{}).get('spatial') or policy['support'].get('movement_state') is None or not policy.get('klukai')):
        raise ValueError('유탄 추가 효과는 공간 지원/이동 원장 및 클루카이 자원 필요')
    if grenade is not None and (grenade.get('strong_acid_defense') or grenade.get('support_strong_acid_defense')) and not policy.get('klukai',{}).get('strong_acid',{}).get('target_modifiers'):
        raise ValueError('유탄 강산 방어 연구에는 기존 대상 수정 원장 필요')
    if grenade is not None and grenade.get('support_guardian') and not policy['mechty_area']['dream_state']['night']['damage_buffs']:
        raise ValueError('유탄 지원 수호자 연구에는 기존 밤 피해 원장 필요')
    if grenade is not None and grenade.get('support_debuff') and policy.get('support',{}).get('debuff_state') is None:
        raise ValueError('유탄 지원 디버프 연구에는 기존 도약 디버프 원장 필요')
    if grenade is not None and (grenade.get('support_enemy_defense') or grenade.get('enemy_buff_defense')) and not ('enemy_buffs' in policy.get('peritya_area',{}) or 'enemy_buffs' in policy.get('mechty_area',{}).get('fixed_keys',{})):
        raise ValueError('유탄 지원 적 방어 연구에는 기존 적 버프 원장 필요')
    if grenade is not None and grenade.get('support_mechty_keys') and not grenade.get('pre_attack_acid_vulnerability') and not set(policy.get('mechty_area',{}).get('fixed_keys',{}).get('keys',())) & {205102,205103}:
        raise ValueError('유탄 지원 키 디버프 연구에는 미슈티 205102/205103 원장 필요')
    spatial_support = policy.get('support',{}).get('spatial',False)
    dream_cases = {r['case_id'] for entries in options.values() for a,rs in entries for r in rs if a['skill_id'] in DREAM_BURST}
    dream_rules = bool(dream_cases & policy.get('support',{}).get('rules',{}).keys())
    if dream_rules and (spatial_support != ('mechty_area' in policy)):
        raise ValueError('미슈티 범위 지원과 공간 범위 연구 일치 필요')
    ultimate = policy.get('klukai',{}).get('ultimate_area',{})
    precision = policy.get('klukai',{}).get('precision',{})
    precision_support = precision.get('assume_precision_child_support_after_pull',False)
    ally_geometry = (ultimate.get('geometry') or (precision.get('pull') or {}).get('geometry') or {}).get('allies',{})
    if (ultimate and spatial_support != bool(ultimate.get('spatial_support'))) or spatial_support != bool(ally_geometry.get('spatial_support')):
        raise ValueError('공간 지원 결전기 및 아군 좌표 가정 일치 필요')
    precision_cases = {ref['case_id'] for choices in options.values() for a,rs in choices if a['skill_id'] in PRECISION for ref in rs}
    precision_rules = bool(precision_cases & policy.get('support',{}).get('rules',{}).keys())
    if precision_support != precision_rules or (precision_support and not spatial_support):
        raise ValueError('정밀 폭진 공간 지원 규칙 및 명시 가정 일치 필요')
    if spatial_support and not ultimate and not precision_support:
        raise ValueError('공간 지원 결전기 및 아군 좌표 가정 일치 필요')
    if spatial_support and (1021 not in ally_geometry.get('units',{}) or ally_geometry.get('support_radius') is None):
        raise ValueError('공간 지원에 페리티아 좌표 및 반경 필요')
    if policy.get('support',{}).get('movement_state') is not None:
        geo = policy.get('klukai',{}).get('ultimate_area',{}).get('geometry') or (policy.get('klukai',{}).get('precision',{}).get('pull') or {}).get('geometry') or {}
        unit = geo.get('allies',{}).get('units',{}).get(1021)
        initial_bonus = 2 if key_config and key_config.get('state') and key_config['state'][1] else 0
        if unit is None or policy['support']['movement_state']['initial_spent'] > unit['budget']+initial_bonus:
            raise ValueError('페리티아 이동 원장에 아군 좌표 및 유효 초기 소비 필요')
    if key_config and key_config['keys'] & {202102,202103} and policy.get('support',{}).get('movement_state') is None:
        raise ValueError('이동/정화 고유키에는 페리티아 이동 원장 필요')
    if policy.get('support',{}).get('debuff_state') is not None and 'toxic_lifecycle' not in policy.get('klukai',{}).get('strong_acid',{}):
        raise ValueError('페리티아 디버프 연구에 강산 및 독성 수명 원장 필요')
    if any(e['trigger']=='ultimate_recast' for e in policy.get('extras',())) and not policy.get('klukai',{}).get('ultimate_area'):
        raise ValueError('결전기 재시전에는 클루카이 결전기 범위 규칙 필요')
    return policy,all_refs


def tick_resources(policy, resource, elapsed):
    return {did:(min(u['cap'],points+elapsed*u['gain']),tuple((sid,max(0,cd-elapsed*u['tick'])) for sid,cd in cds))
            for did,(points,cds) in resource.items() for u in (policy['units'][did],)}


def cast_resources(policy, resource, action, *, ignore_cooldown=False):
    did,sid = action['doll_id'],action['skill_id']
    points,cds = resource[did]
    cds = dict(cds)
    u = policy['units'][did]
    r = u['rules'][sid]
    cost = points if r['cost']=='all' else r['cost']
    reasons = []
    if cds[sid] and not ignore_cooldown:
        reasons.append('cooldown_active')
    if points<cost:
        reasons.append('insufficient_points')
    if reasons:
        return None,reasons
    after = dict(resource)
    cds[sid] = r['cooldown']
    after[did] = (min(u['cap'],points-cost+r['gain']),tuple(sorted(cds.items())))
    return after,[]


def resource_receipt(resource):
    return {did:dict(points=points,cooldowns=dict(cds)) for did,(points,cds) in sorted(resource.items())}


def _resource_effects(rows, units, options):
    """Validate explicit hypothetical cross-unit effects; no skill trigger inference."""
    if type(rows) is not list or not 1<=len(rows)<=32:
        raise ValueError('연쇄 자원 효과 1~32개 필요')
    effects, seen = [], set()
    possible = {(a['doll_id'],a['skill_id']) for choices in options.values() for a,_ in choices}
    for row in rows:
        _shape(row, ('source_doll_id','source_skill_id','trigger','recipient_doll_id','point_gain','cooldown_skill_id','cooldown_reduction'))
        source = _int(row['source_doll_id'],1,1000000,'연쇄 출발 인형')
        sid = _int(row['source_skill_id'],1,10**10,'연쇄 출발 스킬')
        dest = _int(row['recipient_doll_id'],1,1000000,'연쇄 수신 인형')
        trigger = row['trigger']
        if (source,sid) not in possible or dest not in units or trigger not in ('cast_complete','direct_target_killed','ultimate_recast'):
            raise ValueError('연쇄 자원 효과 발동/수신 조건 오류')
        gain = _int(row['point_gain'],0,1000,'연쇄 획득 지수')
        reduction = _int(row['cooldown_reduction'],0,1000,'연쇄 쿨다운 감소')
        cd_sid = row['cooldown_skill_id']
        if reduction:
            _int(cd_sid,1,10**10,'연쇄 쿨다운 스킬')
            if cd_sid not in units[dest]['rules']:
                raise ValueError('연쇄 쿨다운 미등록 스킬')
        elif cd_sid is not None:
            raise ValueError('연쇄 쿨다운 감소 없음은 null 필요')
        key = source,sid,trigger,dest,cd_sid
        if not (gain or reduction) or key in seen:
            raise ValueError('연쇄 자원 효과 중복 또는 무효')
        seen.add(key)
        effects.append(dict(row))
    return effects


def apply_resource_effects(policy, resource, leaf):
    """Apply only after a complete single direct-hit action and its death chain."""
    after, receipts = dict(resource), []
    if not leaf['complete']:
        return after,receipts
    action = leaf['actions'][0]
    hit = action['hits'][0]
    killed = hit['before']['hp']>0 and hit['after']['hp']==0
    for effect in policy.get('effects',()):
        if (effect['source_doll_id'],effect['source_skill_id'])!=(action['doll_id'],action['skill_id']):
            continue
        if effect['trigger']=='direct_target_killed' and not killed:
            continue
        did = effect['recipient_doll_id']
        points,cds = after[did]
        updated = dict(cds)
        sid = effect['cooldown_skill_id']
        if sid is not None:
            updated[sid] = max(0,updated[sid]-effect['cooldown_reduction'])
        new_points = min(policy['units'][did]['cap'],points+effect['point_gain'])
        after[did] = new_points,tuple(sorted(updated.items()))
        receipts.append(dict(effect,applied_point_gain=new_points-points,
            applied_cooldown_reduction=dict(cds)[sid]-updated[sid] if sid is not None else 0))
    return after,receipts


def _extra_actions(rows, base, options, units, refs, reserved, states, limit, *, geometric=False):
    """One explicitly granted same-turn slot per rule, never recursively granted."""
    if type(rows) is not list or not 1<=len(rows)<=8 or len(base)+len(rows)>limit:
        raise ValueError('추가 행동 포함 최대 행동 수 초과 또는 규칙 1~8개 필요')
    extras = []
    seen = set()
    for row in rows:
        recast = isinstance(row,dict) and row.get('trigger')=='ultimate_recast'
        _shape(row, ('source_base_case_id','source_skill_id','trigger','recipient_doll_id','choices') + (('recast_resource_mode',) if recast else ()))
        source = _int(row['source_base_case_id'],1,256,'추가 행동 출발 슬롯')
        sid = _int(row['source_skill_id'],1,10**10,'추가 행동 출발 스킬')
        did = _int(row['recipient_doll_id'],1,1000000,'추가 행동 수신 인형')
        trigger = row['trigger']
        if (source not in base or did not in units or trigger not in ('cast_complete','direct_target_killed','ultimate_recast')
                or not any(a['skill_id']==sid for a,_ in options[source])):
            raise ValueError('추가 행동 출발/수신/발동 조건 오류')
        if recast and (sid not in ULT or did!=1052 or row['recast_resource_mode'] not in ('normal_cost','normal_cost_ignore_cooldown')):
            raise ValueError('결전기 재시전 동일 스킬 및 자원 가정 필요')
        key = source,sid,trigger,did
        if key in seen:
            raise ValueError('추가 행동 규칙 중복')
        seen.add(key)
        if type(row['choices']) is not list or not 1<=len(row['choices'])<=16:
            raise ValueError('추가 행동 후보 1~16개 필요')
        choices = []
        seen_choices = set()
        for c in row['choices']:
            _shape(c, ('case_id','skill_id','target_id'))
            cid = _int(c['case_id'],1,256,'추가 행동 타격 ID')
            csid = _int(c['skill_id'],1,10**10,'추가 행동 스킬')
            tid = _int(c['target_id'],1,1000000,'추가 행동 대상')
            if cid in refs or cid in reserved or tid not in states or csid not in units[did]['rules'] or ((csid,tid) in seen_choices and not (geometric and csid in ULT)):
                raise ValueError('추가 행동 후보 중복 또는 미등록')
            if recast and csid!=sid:
                raise ValueError('결전기 재시전 동일 스킬 필요')
            seen_choices.add((csid,tid))
            original, original_ref = base[source]
            action = dict(original,doll_id=did,skill_id=csid,kind='extra')
            ref = dict(original_ref,case_id=cid,skill_id=csid,doll_id=did,target_id=tid,hit_source='hypothetical_extra_action')
            refs[cid] = ref
            choices.append((action,[ref]))
        slot_id = choices[0][1][0]['case_id']
        options[slot_id] = choices
        extras.append(dict(source_base_case_id=source,source_skill_id=sid,trigger=trigger,
                           recipient_doll_id=did,slot_case_id=slot_id,choice_case_ids=[r[0]['case_id'] for _,r in choices],template=choices[0]))
        if recast:
            extras[-1]['recast_resource_mode'] = row['recast_resource_mode']
    for e in extras:
        if e['trigger']=='ultimate_recast' and any(other is not e and other['template'][0]['turn']==e['template'][0]['turn'] and any(a['skill_id'] in ULT for a,_ in options[other['slot_case_id']]) for other in extras):
            raise ValueError('동일 턴 결전기 추가 행동 중복')
    return extras


def _support_config(config, options, units, refs, reserved, roster, states):
    """One support occurrence; optional declared leap area hit list."""
    spatial = isinstance(config,dict) and 'assume_spatial_target_selection' in config
    spatial_leap = isinstance(config,dict) and 'assume_leap_spatial_area' in config
    multi = isinstance(config,dict) and 'assume_leap_declared_area' in config
    leap = spatial_leap or multi or isinstance(config,dict) and 'assume_leap_primary_only' in config
    mode = 'assume_leap_spatial_area' if spatial_leap else 'assume_leap_declared_area' if multi else 'assume_leap_primary_only' if leap else 'assume_no_leap'
    if (spatial and leap and not spatial_leap) or (spatial_leap and not spatial):
        raise ValueError('공간 지원과 도약 공간 범위 가정 일치 필요')
    dynamic = isinstance(config,dict) and 'movement_state' in config
    movement_mode = 'movement_state' if dynamic else 'assume_fixed_eligibility_and_movement'
    debuff_mode = isinstance(config,dict) and 'debuff_state' in config
    _shape(config, ('rank','initial_used',movement_mode,'assume_support_before_death_chain','rules') + (mode,) + (('assume_spatial_target_selection',) if spatial else ()) + (('debuff_state',) if debuff_mode else ()))
    if spatial and config['assume_spatial_target_selection'] is not True:
        raise ValueError('공간 지원 선택 가정 필요')
    if any(config[k] is not True for k in (mode,'assume_support_before_death_chain')) or (not dynamic and config[movement_mode] is not True):
        raise ValueError('지원 공격 격리 가정 필요')
    if dynamic:
        movement = config['movement_state']
        _shape(movement, ('initial_spent','assume_shared_turn_budget','assume_reset_each_turn','assume_base_and_terms_exclude_movement_bonus'))
        if any(movement[k] is not True for k in movement if k.startswith('assume_')):
            raise ValueError('페리티아 이동 연구 가정 필요')
        spent = _int(movement['initial_spent'],0,10,'초기 소비 이동력')
    if debuff_mode:
        d = config['debuff_state']
        _shape(d, ('other_counts','assume_action_start_snapshot','assume_each_tracked_effect_once','assume_other_counts_static_exclude_tracked','assume_base_and_terms_exclude_debuff_bonus'))
        if not leap or any(d[k] is not True for k in d if k.startswith('assume_')):
            raise ValueError('도약 및 디버프 계산 명시 가정 필요')
        counts = {}
        if type(d['other_counts']) is not list or len(d['other_counts'])!=len(states):
            raise ValueError('전체 대상 기타 디버프 수 필요')
        for item in d['other_counts']:
            _shape(item, ('target_id','count'))
            tid = _int(item['target_id'],1,1000000,'대상')
            if tid not in states or tid in counts:
                raise ValueError('디버프 대상 중복 또는 미등록')
            counts[tid] = _int(item['count'],0,64,'기타 디버프 수')
    rank = _int(config['rank'],0,6,'페리티아 돌파')
    if 1021 not in units or (roster is not None and (1021 not in roster or roster[1021]['rank']!=rank or (921021 in roster[1021].get('loadout',{}).get('other_key_ids',[]))!=leap)):
        raise ValueError('일반 지원 페리티아 명단/돌파/도약 불일치')
    cap = 10 if rank==6 else 6
    initial = _int(config['initial_used'],0,cap,'초기 지원 횟수')
    sid = nominal_support_skill(rank,False,1)
    if any(sid in (102108011,102108031,102109081) for sid in units[1021]['rules']):
        raise ValueError('지원 스킬을 능동 시전 규칙으로 등록할 수 없음')
    choices = {r['case_id']:(a,r) for rows in options.values() for a,rs in rows for r in rs}
    rules = {}
    if type(config['rules']) is not list or not 1<=len(config['rules'])<=128:
        raise ValueError('지원 공격 규칙 1~128개 필요')
    for row in config['rules']:
        _shape(row, ('source_case_id','case_id') + (() if dynamic else ('moved_before',)) + (('leap_case_id',) if leap else ()) + (('leap_area_hits',) if multi else ()) + (('spatial_hits',) if spatial else ()))
        source = _int(row['source_case_id'],1,256,'지원 출발 타격')
        cid = _int(row['case_id'],1,256,'지원 타격 ID')
        moved = None if dynamic else _bool(row['moved_before'])
        if source not in choices or source in rules or cid in refs or cid in reserved:
            raise ValueError('지원 공격 출발/타격 ID 중복 또는 미등록')
        a,ref = choices[source]
        if spatial and a['skill_id'] not in ULT|PRECISION|DREAM_BURST:
            raise ValueError('공간 지원은 결전기, 정밀 폭진 및 드림 버스트 범위만 지원')
        if a['doll_id']==1021 or a['skill_id'] not in (AREA|PRECISION if spatial else AREA):
            raise ValueError('지원 공격 검토된 아군 범위 공격 필요')
        support_ref = dict(ref,case_id=cid,skill_id=sid,doll_id=1021,hit_source='hypothetical_peritya_support')
        refs[cid] = support_ref
        rules[source] = dict(ref=support_ref,moved_before=moved,gain=None if dynamic else nominal_support_gain(rank,moved))
        if leap:
            lid = _int(row['leap_case_id'],1,256,'도약 지원 타격 ID')
            if lid in refs or lid in reserved:
                raise ValueError('도약 지원 타격 ID 충돌')
            enhanced = dict(support_ref,case_id=lid,skill_id=nominal_support_skill(rank,True,3))
            refs[lid] = enhanced
            rules[source]['leap_ref'] = enhanced
            if multi:
                area = row['leap_area_hits']
                if type(area) is not list or len(area)>min(8,len(states)-1):
                    raise ValueError('도약 범위 추가 대상 0~8개 필요')
                seen = {ref['target_id']}
                extras = []
                for item in area:
                    _shape(item, ('case_id','target_id'))
                    eid = _int(item['case_id'],1,256,'도약 추가 타격 ID')
                    tid = _int(item['target_id'],1,1000000,'도약 추가 대상 ID')
                    if eid in refs or eid in reserved or tid in seen or tid not in states:
                        raise ValueError('도약 범위 추가 대상/타격 중복 또는 미등록')
                    seen.add(tid)
                    hit = dict(enhanced,case_id=eid,target_id=tid)
                    refs[eid] = hit
                    extras.append(hit)
                rules[source]['leap_area_refs'] = extras
        if spatial:
            raw = row['spatial_hits']
            if type(raw) is not list or len(raw)!=len(states)-1:
                raise ValueError('공간 지원 모든 비중심 대상 타격 ID 필요')
            normal_refs = {ref['target_id']:support_ref}
            leap_refs = {ref['target_id']:rules[source]['leap_ref']} if leap else {}
            for item in raw:
                _shape(item, ('target_id','case_id') + (('leap_case_id',) if leap else ()))
                tid = _int(item['target_id'],1,1000000,'공간 지원 대상')
                if tid not in states or tid in normal_refs:
                    raise ValueError('공간 지원 대상 중복 또는 미등록')
                for field,template,output in [('case_id',support_ref,normal_refs)] + ([('leap_case_id',rules[source]['leap_ref'],leap_refs)] if leap else []):
                    hit_id = _int(item[field],1,256,'공간 지원 타격 ID')
                    if hit_id in refs or hit_id in reserved:
                        raise ValueError('공간 지원 타격 ID 충돌')
                    hit = dict(template,case_id=hit_id,target_id=tid)
                    refs[hit_id] = hit
                    output[tid] = hit
            rules[source]['spatial_refs'] = normal_refs
            rules[source]['spatial_leap_refs'] = leap_refs
    result = dict(rank=rank,cap=cap,initial_used=initial,rules=rules,leap=leap)
    if spatial:
        result['spatial'] = True
    if multi:
        result['multi'] = True
    if dynamic:
        result['movement_state'] = dict(initial_spent=spent)
    if debuff_mode:
        result['debuff_state'] = counts
    return result


def _klukai_config(config, units, roster, effects, states, steps, checkpoint, options, *, peritya_moving=False):
    acid = isinstance(config,dict) and 'strong_acid' in config
    spatial = isinstance(config,dict) and 'assume_spatial_effect_distances' in config
    _shape(config, ('rank','initial_counter','support_key','assume_no_single_enemy_turn_key') + (('strong_acid',) if acid else ('assume_no_extra_acid_damage',)) + tuple(k for k in ('tusk','zeal','precision','toxic_cast','ultimate_area','assume_spatial_effect_distances') if isinstance(config,dict) and k in config))
    if config['assume_no_single_enemy_turn_key'] is not True or (not acid and config['assume_no_extra_acid_damage'] is not True):
        raise ValueError('클루카이 격리 자원 가정 필요')
    if spatial and config['assume_spatial_effect_distances'] is not True:
        raise ValueError('공간 효과 거리 가정 필요')
    rank = _int(config['rank'],0,6,'클루카이 돌파')
    key = _bool(config['support_key'])
    if 1052 not in units:
        raise ValueError('클루카이 자원 규칙 필요')
    ult = ULT & units[1052]['rules'].keys()
    if len(ult)!=1:
        raise ValueError('클루카이 결전기 규칙 필요')
    sid = next(iter(ult))
    allowed_ult = (10520401,10520411) if rank<3 else (10520402,10520412) if rank<6 else (10520403,10520413)
    if sid not in allowed_ult:
        raise ValueError('클루카이 결전기 돌파 불일치')
    if roster is not None:
        member = roster.get(1052,{})
        keys = member.get('loadout',{}).get('other_key_ids',[])
        if member.get('rank')!=rank or (205204 in keys)!=key or 205201 in keys:
            raise ValueError('클루카이 돌파/고유키 불일치')
    if any(e['recipient_doll_id']==1052 and e['cooldown_skill_id']==sid for e in effects):
        raise ValueError('클루카이 자동/수동 결전기 쿨다운 효과 중복 가능')
    result = dict(rank=rank,initial_counter=_int(config['initial_counter'],0,2,'클루카이 누적 카운터'),support_key=key,ultimate=sid)
    if 'toxic_cast' in config:
        if not acid or not isinstance(config['strong_acid'],dict) or 'toxic_lifecycle' not in config['strong_acid']:
            raise ValueError('독성 시전에는 통합 수명 필요')
        result['toxic_cast'] = configure_toxic_cast(config['toxic_cast'],states,rank,options,spatial=spatial)
    if 'ultimate_area' in config:
        if rank>=3 and 'toxic_cast' not in result:
            raise ValueError('3돌 이상 결전기 범위에는 독성 선부여 필요')
        result['ultimate_area'] = configure_ultimate_area(config['ultimate_area'],states,rank,options)
    if 'precision' in config:
        if not acid:
            raise ValueError('정밀 폭진 강산 상태 필요')
        result['precision'] = configure_precision(config['precision'],states,rank,units,effects,options,result.get('ultimate_area'),spatial=spatial)
    if result.get('ultimate_area',{}).get('geometry',{}).get('moving_targets') and not result.get('precision',{}).get('pull') and not peritya_moving:
        raise ValueError('분기별 적 이동에는 정밀 폭진 이동 규칙 필요')
    if spatial:
        geometry = result.get('ultimate_area',{}).get('geometry') or (result.get('precision',{}).get('pull') or {}).get('geometry')
        if not geometry or not acid or 'toxic_lifecycle' not in config['strong_acid']:
            raise ValueError('공간 효과 거리에는 공유 좌표 및 독성 수명 필요')
        result['spatial_effect_distances'] = True
    if 'zeal' in config:
        zeal = configure_zeal(config['zeal'],rank)
        if roster is not None and (921052 in keys)!=zeal['leap_key']:
            raise ValueError('호승심 도약키 장착 불일치')
        if 'tusk' in config and not zeal['leap_key']:
            raise ValueError('터스크와 호승심 도약키 불일치')
        if zeal['leap_key'] and (not acid or not isinstance(config['strong_acid'],dict) or 'toxic_lifecycle' not in config['strong_acid']):
            raise ValueError('도약 강산 계수에는 통합 수명 필요')
        result['zeal'] = zeal
    if 'tusk' in config:
        if not acid or not isinstance(config['strong_acid'],dict) or 'toxic_lifecycle' not in config['strong_acid']:
            raise ValueError('터스크에는 통합 강산/독성 수명 필요')
        if roster is not None and 921052 not in keys:
            raise ValueError('클루카이 도약키 필요')
        result['tusk'] = configure_tusk(config['tusk'],states,spatial=spatial)
    if acid:
        cfg = config['strong_acid']
        if isinstance(cfg,dict) and 'boundaries' in cfg:
            result['strong_acid'] = configure_lifecycle(cfg,states,checkpoint,steps,rank,spatial=spatial)
            return result
        _shape(cfg, ('initial_stacks','assume_same_turn_no_enemy_actions','assume_hit_grants_before_thresholds','assume_no_other_stack_changes','assume_new_own_grant_one') + (('defense_research',) if isinstance(cfg,dict) and 'defense_research' in cfg else ()))
        if any(cfg[k] is not True for k in ('assume_same_turn_no_enemy_actions','assume_hit_grants_before_thresholds','assume_no_other_stack_changes','assume_new_own_grant_one')) or any(a['turn']!=checkpoint[0] for a,_ in steps):
            raise ValueError('동일 턴 강산 주입 격리 가정 필요')
        rows = cfg['initial_stacks']
        if type(rows) is not list or len(rows)>len(states):
            raise ValueError('강산 주입 초기 목록 필요')
        initial = {}
        cap = 10 if rank<2 else 15
        for row in rows:
            _shape(row, ('target_id','stacks'))
            tid = _int(row['target_id'],1,1000000,'강산 주입 대상')
            if tid not in states or tid in initial or not states[tid]['hp']:
                raise ValueError('강산 주입 초기 대상 중복 또는 비생존')
            initial[tid] = _int(row['stacks'],1,cap,'강산 주입 스택')
        result['strong_acid'] = dict(initial_stacks=initial,cap=cap,nominal_duration=2,existing_hit_gain=1 if rank<2 else 2,threshold_grants=rank>=2)
        if 'defense_research' in cfg:
            result['strong_acid']['defense_research'] = configure_nominal_defense(cfg['defense_research'], rank)
    return result


def apply_klukai_resource(policy, resource, counter, leaf):
    """Once per positive direct/support occurrence, never per HP loss or death burst."""
    cfg = policy['klukai']
    changed, events = dict(resource), []
    if not leaf['complete']:
        return changed,counter,events
    action = leaf['actions'][0]
    hits = action['hits']
    causes = []
    direct = hits[0]
    precision = action.get('precision')
    area = action.get('ultimate_area')
    if (direct['predicted_damage']>0 or any(h['predicted_damage']>0 and h['hit_source'] in ('hypothetical_peritya_area','hypothetical_mechty_area') for h in hits[1:]) or (precision and any(h['assumed_damage']>0 for h in precision['hits']))
            or (area and any(h['assumed_damage']>0 for h in area['secondary_hits']))):
        if action['doll_id']==1052 and direct['skill_id']!=10520101:
            causes.append('own_active_damage')
        elif action['doll_id']!=1052 and direct['skill_id'] in ACID_SKILLS:
            causes.append('ally_acid_damage')
    support_hits = [h for h in hits[1:] if h['predicted_damage']>0 and h['hit_source']=='hypothetical_peritya_support']
    if support_hits:
        if any(h['skill_id'] in ACID_SKILLS for h in support_hits):
            causes.append('ally_acid_support_damage')
        if cfg['support_key']:
            causes.append('ally_support_key')
    origins = [None]*len(causes)
    for grenade in action.get('mechty_grenades',{}).get('events',()):
        added = _grenade_resource_causes(cfg, grenade, 'grenade') + _grenade_resource_causes(cfg, grenade, 'support')
        causes.extend(added)
        origins.extend([grenade['index']]*len(added))
    return _advance_klukai_causes(cfg, changed, counter, causes, origins)


def _grenade_resource_causes(cfg, grenade, stage):
    """Shared occurrence classification for provisional and committed ledgers."""
    if stage == 'grenade':
        return ['ally_acid_damage'] if grenade.get('acid_occurrence_positive') else []
    extra = grenade.get('support',{})
    causes = []
    if any(h['assumed_damage']>0 for h in extra.get('hits',())):
        if extra['skill_id']==102109081:
            causes.append('ally_acid_support_damage')
        if cfg['support_key']:
            causes.append('ally_support_key')
    return causes


def _advance_klukai_causes(cfg, resource, counter, causes, origins):
    changed, events = dict(resource), []
    points, raw_cds = changed[1052]
    cds = dict(raw_cds)
    sid = cfg['ultimate']
    for cause, origin in zip(causes,origins):
        before, cd = counter, cds[sid]
        counter, cds[sid], thresholds = nominal_resource_step(counter,cd,1,cfg['rank'])
        events.append(dict(cause=cause,gain=1,counter_before=before,counter_after=counter,
            cooldown_before=cd,cooldown_after=cds[sid],thresholds=thresholds,
            extra_acid_grant_candidate=cfg['rank']>=2 and thresholds>0))
        if origin is not None:
            events[-1]['grenade_index'] = origin
    changed[1052] = (points,tuple(sorted(cds.items())))
    return changed,counter,events


def _strong_acid_direct_prefix(cfg, stacks, action, living):
    """Replay the existing direct-hit grants against a supplied living set."""
    current = {tid:n for tid,n in stacks.items() if tid in living}
    events = []
    cap = cfg['cap']
    def grant(tid,gain,cause):
        old = current.get(tid,0)
        new = min(cap,old+gain)
        current[tid] = new
        events.append(dict(target_id=tid,cause=cause,stacks_before=old,stacks_after=new,nominal_gain=gain,nominal_duration=cfg['nominal_duration']))
    for i,h in enumerate(action['hits']):
        tid = h['target_id']
        if not h['predicted_damage'] or tid not in living:
            continue
        own = i==0 and action['doll_id']==1052 and h['skill_id']!=10520101
        ally = (i>0 or action['doll_id']!=1052) and h['skill_id'] in ACID_SKILLS
        # Display distinguishes new active grant (1) from existing stack gain (rank-bound).
        # Whether both triggers can fire on the first hit remains a hypothesis.
        if own or (ally and tid in current):
            grant(tid,cfg['existing_hit_gain'] if tid in current else 1,'own_active_damage' if own else 'ally_acid_damage')
    return current,events


def _strong_acid_threshold_grants(cfg, current, resource_events):
    """Apply nominal threshold grants to existing stacks only; no resource mutation."""
    counts = dict(current)
    events = []
    for event in resource_events if cfg['threshold_grants'] else ():
        for _ in range(event['thresholds']):
            for tid in sorted(counts):
                old = counts[tid]
                counts[tid] = min(cfg['cap'], old+1)
                events.append(dict(target_id=tid,cause='resource_threshold',stacks_before=old,
                    stacks_after=counts[tid],nominal_gain=1,nominal_duration=cfg['nominal_duration']))
    return counts,events


def _strong_acid_step(cfg, stacks, leaf, resource_events):
    """Isolated same-turn grant ledger, never generates tick damage.

    Reviewed nominal hit grants precede all threshold grants in this hypothesis.
    Use the final living target set; no inferred enemy actions or expiry.
    """
    if not leaf['complete']:
        return dict(stacks),[]
    living = {tid for tid,v in leaf['projected_targets'].items() if v['hp']}
    action = leaf['actions'][0]
    current,events = _strong_acid_direct_prefix(cfg,stacks,action,living)
    cap = cfg['cap']
    def grant(tid,gain,cause):
        old = current.get(tid,0)
        new = min(cap,old+gain)
        current[tid] = new
        events.append(dict(target_id=tid,cause=cause,stacks_before=old,stacks_after=new,nominal_gain=gain,nominal_duration=cfg['nominal_duration']))
    area = action.get('ultimate_area')
    if area:
        for h in area['secondary_hits']:
            tid = h['target_id']
            if tid in living and h['assumed_damage']:
                grant(tid,cfg['existing_hit_gain'] if tid in current else 1,'ultimate_area_damage')
    precision = action.get('precision')
    if precision:
        for h in precision['hits']:
            tid = h['target_id']
            if tid in living and h['assumed_damage']:
                grant(tid,cfg['existing_hit_gain'] if tid in current else 1,'precision_secondary_damage')
        for tid in precision['no_kill_grant_target_ids']:
            if tid in living:
                grant(tid,1,'precision_no_kill')
    for grenade in action.get('mechty_grenades',{}).get('events',()):
        if 'acid_occurrence_positive' not in grenade:
            continue
        for h in grenade['hits']:
            tid = h['target_id']
            if tid in current and h['assumed_damage']:
                grant(tid,cfg['existing_hit_gain'],'mechty_grenade_acid_damage')
        support = grenade['support']
        if support.get('skill_id')==102109081:
            for h in support['hits']:
                tid = h['target_id']
                if tid in current and h['assumed_damage']:
                    grant(tid,cfg['existing_hit_gain'],'mechty_grenade_acid_support_damage')
    current,threshold_events = _strong_acid_threshold_grants(cfg,current,resource_events)
    return current,events+threshold_events
