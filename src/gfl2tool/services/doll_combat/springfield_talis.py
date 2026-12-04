"""Explicit Talis tracking and water-support observations, not automatic combat."""
from fractions import Fraction

from .receipts import _int, _shape, _events, _bool
from .springfield_overflow import _amount, _candidate


def _id(value):
    return _int(value, 1, 1000000, '인스턴스/대상 ID')


def _delta(before, after, offered, maximum):
    before = _amount(before, '회복 전 체력', True)
    after = _amount(after, '회복 후 체력', True)
    offered = _amount(offered, '상한 전 회복')
    maximum = _amount(maximum, '최대 체력', True)
    if before > maximum or after != min(maximum, before+offered):
        raise ValueError('격리된 회복 전후 체력 불일치')
    return after-before, offered-(after-before)


def talis_observations(module, allowed, state, rank):
    _shape(state, ('provider_id', 'ally_ids', 'skill_id', 'events'))
    provider = _id(state['provider_id'])
    allies = state['ally_ids']
    if not isinstance(allies, list) or not 1 <= len(allies) <= 12:
        raise ValueError('아군 목록 필요')
    allies = [_id(v) for v in allies]
    if len(set(allies)) != len(allies) or provider not in allies:
        raise ValueError('아군 목록 중복 또는 제공자 누락')
    sid = state['skill_id']
    expected = 10470401 if rank < 2 else 10470402 if rank < 5 else 10470403
    if type(sid) is not int or sid != expected or sid not in allowed:
        raise ValueError('현재 돌파의 수호의 길 필요')
    rate, stable, limit, support = module.TALIS_OBSERVATIONS[rank]
    duration = 2 if rank < 5 else 3
    turn, active, target, seen, dead = 0, None, None, set(), set()
    counts = dict(counter=0, support=0)
    triggers = set()
    rows = []
    for e in _events(state['events']):
        kind = e.get('event')
        row = dict(event=kind, occurrence=e['occurrence'])
        if kind == 'turn_start':
            _shape(e, ('event','occurrence','turn'))
            turn = _int(e['turn'],turn+1,1000000,'턴')
            counts = dict(counter=0,support=0)
        elif kind == 'summon':
            fields = ('event','occurrence','instance_id','target_id','distance','duration','isolated_observed')
            _shape(e, fields + ('insight_active',) if 'insight_active' in e else fields)
            instance, enemy = _id(e['instance_id']), _id(e['target_id'])
            if not turn or active is not None or instance in seen or enemy in allies or enemy in dead or e['isolated_observed'] is not True:
                raise ValueError('타리스 생성 관측 불일치')
            _int(e['distance'],0,10 if _bool(e.get('insight_active', False)) else 9,'소환 거리')
            if _int(e['duration'],1,3,'지속시간') != duration:
                raise ValueError('돌파별 지속시간 불일치')
            active,target = instance,enemy
            seen.add(instance)
        elif kind == 'remove':
            _shape(e, ('event','occurrence','instance_id','isolated_observed'))
            if active is None or _id(e['instance_id']) != active or e['isolated_observed'] is not True:
                raise ValueError('활성 타리스 제거 관측 필요')
            active,target = None,None
        elif kind == 'attack':
            _shape(e, ('event','occurrence','instance_id','target_id','recipient_id','trigger_id','trigger','trigger_element','active_attack','trigger_damage_observed','isolated_observed','provider_max_hp','hp_before','hp_after','max_hp','heal_offered','damage_basis_observed','stability_before','stability_after'))
            mode = e['trigger']
            recipient, trigger_id = _id(e['recipient_id']), _id(e['trigger_id'])
            if not turn or active is None or _id(e['instance_id']) != active or _id(e['target_id']) != target or recipient not in allies or e['isolated_observed'] is not True or e['trigger_damage_observed'] is not True:
                raise ValueError('타리스 공격의 대상/발동 관측 불일치')
            if mode not in ('counter','support') or (mode == 'support' and (not support or e['trigger_element'] != 'water' or e['active_attack'] is not True)):
                raise ValueError('돌파/탁류 액티브 지원 조건 불일치')
            _bool(e['active_attack'])
            if e['trigger_element'] not in ('physical','water','fire','ice','acid','electric'):
                raise ValueError('공격 속성 오류')
            if counts[mode] >= limit or (mode,trigger_id,recipient) in triggers:
                raise ValueError('타리스 턴당 한도 또는 중복 발동')
            counts[mode] += 1
            triggers.add((mode,trigger_id,recipient))
            base = _amount(e['provider_max_hp'],'스프링필드 최대 체력',True)*Fraction(rate,1000)
            recovered, overflow = _delta(e['hp_before'],e['hp_after'],e['heal_offered'],e['max_hp'])
            raw = None if e['damage_basis_observed'] is None else _amount(e['damage_basis_observed'],'관측 공격 기초값')
            sb = _int(e['stability_before'],0,1000000,'공격 전 안정')
            sa = _int(e['stability_after'],0,sb,'공격 후 안정')
            row.update(trigger=mode,trigger_id=trigger_id,target_id=target,recipient_id=recipient,
                       exact_nominal_damage_basis=str(base),exact_damage_basis_error=None if raw is None else str(raw-base),
                       exact_nominal_heal=str(base),exact_heal_offered_error=str(_amount(e['heal_offered'],'회복')-base),
                       exact_hp_recovered=str(recovered),exact_overflow=str(overflow),nominal_stability_damage=stable,
                       observed_stability_damage=sb-sa,stability_candidate_error=sb-sa-min(sb,stable),
                       preattack_water_vulnerability_stack_permille=50 if rank==6 else 0)
        elif kind == 'retarget':
            _shape(e, ('event','occurrence','instance_id','dead_target_id','dead_target_hp','new_target_id','eligible_enemies','complete_eligible_observed','provider_attack','splash_hits','isolated_observed'))
            if active is None or _id(e['instance_id']) != active or _id(e['dead_target_id']) != target or _amount(e['dead_target_hp'],'사망 대상 체력') != 0 or e['isolated_observed'] is not True or e['complete_eligible_observed'] is not True:
                raise ValueError('추적 대상 사망 및 후보 관측 필요')
            dead.add(target)
            candidates = e['eligible_enemies']
            if not isinstance(candidates,list) or len(candidates)>64:
                raise ValueError('추적 후보 목록 오류')
            hp = {}
            for c in candidates:
                _shape(c,('target_id','hp'))
                enemy = _id(c['target_id'])
                if enemy in hp or enemy in dead or enemy in allies:
                    raise ValueError('추적 후보 중복/사망/아군')
                hp[enemy] = _amount(c['hp'],'추적 후보 체력',True)
            new = None if e['new_target_id'] is None else _id(e['new_target_id'])
            if (not hp and new is not None) or (hp and (new not in hp or hp[new]!=max(hp.values()))):
                raise ValueError('최고 현재 체력 추적 대상 불일치')
            hits = e['splash_hits']
            if not isinstance(hits,list) or len(hits)>64 or (rank<5 and hits):
                raise ValueError('돌파별 고정 피해 관측 오류')
            base = _amount(e['provider_attack'],'스프링필드 공격력',True)*Fraction(2,5)
            processed = set()
            splash=[]
            for h in hits:
                _shape(h,('target_id','distance','damage_offered'))
                enemy = _id(h['target_id'])
                if enemy in processed or enemy in dead or enemy in allies:
                    raise ValueError('고정 피해 대상 중복/사망/아군')
                _int(h['distance'],0,4,'고정 피해 거리')
                processed.add(enemy)
                damage = _amount(h['damage_offered'],'관측 고정 피해')
                splash.append(dict(target_id=enemy,exact_offered=str(damage),exact_nominal_fixed_damage=str(base),exact_error=str(damage-base)))
            row.update(dead_target_id=target,new_target_id=new,splash_observations=splash,
                       candidate_snapshot='after_observed_splash',splash_completeness_confirmed=False)
            target=new
        else:
            raise ValueError('검토되지 않은 타리스 이벤트')
        row.update(turn=turn,active_instance_id=active,tracked_target_id=target,turn_counts=dict(counts))
        rows.append(row)
    return dict(provider_id=provider,skill_id=sid,nominal_duration=duration,nominal_rate_permille=rate,
                nominal_stability_damage=stable,per_trigger_turn_limit=limit,active_water_support_available=support,
                observations=rows,automatic_activation=False,automatic_expiry=False,damage_scoring=False)


def water_observations(module, allowed, state, rank):
    """Independent isolated scalar candidates; do not assume order or additive stacking."""
    _shape(state, ('skill_id','events'))
    sid = state['skill_id']
    expected = 10470501 if rank<4 else 10470502
    if type(sid) is not int or sid != expected or sid not in allowed:
        raise ValueError('현재 돌파의 정보 전술 필요')
    rate = module.FALSE_INFO_OBSERVATIONS[sid]
    rows=[]
    for e in _events(state['events']):
        _shape(e, ('occurrence','element','false_info_active','broken_before','talis_active','distance_to_tracked','out_of_turn','talis_debuff_stacks','base_stability_damage','stability_before','stability_after','observed_water_vulnerability_percent','observed_out_of_turn_bonus_percent'))
        element=e['element']
        if element not in ('physical','water','fire','ice','acid','electric'):
            raise ValueError('공격 속성 오류')
        info,broken,talis,out=(_bool(e[k]) for k in ('false_info_active','broken_before','talis_active','out_of_turn'))
        distance=e['distance_to_tracked']
        if (distance is None) != (not talis):
            raise ValueError('타리스 활성 거리 관측 불일치')
        if distance is not None:
            _int(distance,0,1000000,'추적 대상 거리')
        stacks=_int(e['talis_debuff_stacks'],0,3 if rank==6 else 0,'타리스 취약 스택')
        base=_int(e['base_stability_damage'],0,1000000,'기본 안정 피해')
        sb=_int(e['stability_before'],0,1000000,'공격 전 안정')
        sa=_int(e['stability_after'],0,sb,'공격 후 안정')
        water=element=='water'
        components=dict(false_info=rate if water and info and broken else 0,
                        tracked_area=10 if water and rank>=3 and talis and distance<=3 else 0,
                        talis_debuff=5*stacks if water else 0)
        actual=None if e['observed_water_vulnerability_percent'] is None else _amount(e['observed_water_vulnerability_percent'],'관측 탁류 취약')
        out_actual=None if e['observed_out_of_turn_bonus_percent'] is None else _amount(e['observed_out_of_turn_bonus_percent'],'관측 턴 외 피해 증가')
        rows.append(dict(occurrence=e['occurrence'],vulnerability_components_percent=components,
                         additive_vulnerability_candidate=_candidate(sum(components.values()),actual),
                         out_of_turn_candidate=_candidate(40 if water and rank>=3 and talis and out else 0,out_actual),
                         nominal_stability_damage=base,observed_stability_damage=sb-sa,
                         stability_candidates=dict(base_error=sb-sa-min(sb,base),false_info_error=sb-sa-min(sb,base+(2 if info else 0)))))
    return dict(skill_id=sid,false_info_duration=2,observations=rows,stacking_confirmed=False,
                automatic_activation=False,damage_scoring=False)
