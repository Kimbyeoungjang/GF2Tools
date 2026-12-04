"""Observed second leap-key summons and ultimate cooldown; no auto execution."""
from fractions import Fraction

from .receipts import _shape, _events, _int
from .springfield_overflow import _amount
from .tololo_refraction import refraction_grant, refraction_action, refraction_end


def _id(value):
    return _int(value, 1, 1000000, '인스턴스/대상 번호')


def _confirmed(e):
    if e.get('isolated_observed') is not True:
        raise ValueError('격리 관측 필요')


def starlight_observations(module, allowed, state, rank):
    extended = 'track_refraction' in state
    _shape(state, ('keys','summon_cap','events') + (('track_refraction',) if extended else ()))
    if extended and state['track_refraction'] is not True:
        raise ValueError('성광 굴절 추적 명시 확인 필요')
    refraction, refraction_actions = {}, set()
    ended = False
    keys = state['keys']
    if not isinstance(keys,list) or any(type(k) is not int for k in keys) or len(keys)!=len(set(keys)) or not {921025,92102501} <= set(keys):
        raise ValueError('도약키 1·2단계 장착 필요')
    cap = _int(state['summon_cap'],1,12,'관측 소환물 상한')
    energy = None
    turn = 0
    refresh_turn = 0
    mark = None
    orbit = 0
    active = {}
    seen, actions, attacked, owner_hits = set(), set(), set(), set()
    rows = []
    for e in _events(state['events']):
        kind = e['event']
        if extended and ended and kind!='turn_start':
            raise ValueError('전체턴 종료 이후 다음 턴 시작 필요')
        n = e['occurrence']
        _confirmed(e)
        common = ('event','occurrence','isolated_observed')
        detail = {}
        if kind == 'battle_start':
            _shape(e,common+('energy_after',))
            if rows or _int(e['energy_after'],0,3,'별 에너지')!=3:
                raise ValueError('최초 별 에너지 3스택 관측 필요')
            energy = 3
        elif energy is None:
            raise ValueError('전투 시작 관측 필요')
        elif kind == 'turn_start':
            _shape(e,common+('turn',))
            if extended and turn and (not ended or e['turn']!=turn+1):
                raise ValueError('이전 전체턴 종료 관측 필요')
            turn = _int(e['turn'],turn+1,1000000,'턴')
            ended = False
        elif not turn:
            raise ValueError('턴 시작 필요')
        elif extended and kind == 'refraction_action_start':
            detail = refraction_action(e, refraction, refraction_actions)
        elif extended and kind == 'full_turn_end':
            detail = refraction_end(e, refraction)
            ended = True
        elif kind == 'energy_refresh':
            _shape(e,common+('energy_before','energy_after'))
            if refresh_turn == turn or _int(e['energy_before'],0,3,'별 에너지 전') != energy or _int(e['energy_after'],0,3,'별 에너지 후')!=3:
                raise ValueError('별 에너지 회복 불연속 또는 중복')
            detail = dict(nominal_gain=3,actual_gain=3-energy,cadence_confirmed=False)
            energy = 3
            refresh_turn = turn
        elif kind == 'action_end':
            _shape(e,common+('action_id','energy_before','energy_after','instance_id','duration','advantage_observed'))
            action = _id(e['action_id'])
            if action in actions or _int(e['energy_before'],0,3,'별 에너지 전') != energy or e['advantage_observed'] is not True:
                raise ValueError('행동 종료 중복 또는 별 에너지 불연속')
            actions.add(action)
            instance = e['instance_id']
            if instance is None:
                if e['duration'] is not None or _int(e['energy_after'],0,3,'별 에너지 후')!=energy:
                    raise ValueError('미소환 에너지 소비 불가')
                if energy and len(active)<cap:
                    raise ValueError('소환 가능 조건에서 미소환 원인 미지원')
            else:
                instance = _id(instance)
                if instance in seen or len(active)>=cap or not energy or _int(e['duration'],2,2,'지속시간')!=2 or _int(e['energy_after'],0,3,'별 에너지 후')!=energy-1:
                    raise ValueError('소환 인스턴스/상한/소비 오류')
                seen.add(instance)
                active[instance] = turn
                energy -= 1
            detail = dict(instance_id=instance,nominal_advantage_gain=1,nominal_advantage_duration=1)
        elif kind == 'remove':
            _shape(e,common+('instance_id',))
            instance = _id(e['instance_id'])
            if instance not in active:
                raise ValueError('활성 소환물 필요')
            del active[instance]
        elif kind == 'active_hit':
            _shape(e,common+('skill_id','target_id','hit_id','orbit_before','orbit_after','refraction_granted'))
            sid = _int(e['skill_id'],1,1000000000,'스킬 ID')
            hit = _id(e['hit_id'])
            if sid not in allowed or sid not in module.DIRECT_RECEIPTS or sid==10250101 or hit in owner_hits or _int(e['orbit_before'],0,3,'궤도 공명 전')!=orbit:
                raise ValueError('토로로 액티브 공격 및 공명 관측 필요')
            owner_hits.add(hit)
            grant = 3 if orbit==3 else 0
            if _int(e['refraction_granted'],0,3,'성광 굴절 부여')!=grant or _int(e['orbit_after'],0,3,'궤도 공명 후')!=(0 if grant else orbit):
                raise ValueError('궤도 공명 소비 관측 오류')
            mark = _id(e['target_id'])
            orbit = e['orbit_after']
            detail = dict(mark_target_id=mark,refraction_granted=grant,mark_buff_id=102509090)
            if extended and grant:
                detail['refraction_transition'] = refraction_grant(refraction, mark, grant)
        elif kind == 'mark_remove':
            _shape(e,common+('target_id',))
            if _id(e['target_id'])!=mark:
                raise ValueError('현재 인력 표식 대상 필요')
            mark = None
        elif kind == 'star_call':
            _shape(e,common+('instance_id','target_id','phase','candidates','attack','advantage_stacks','raw_operand','observed_basis','positive_damage_observed','orbit_before','orbit_after','refraction_granted'))
            instance = _id(e['instance_id'])
            target = _id(e['target_id'])
            if instance not in active or (turn,instance) in attacked or e['phase']!='allied_turn_end':
                raise ValueError('활성 소환물의 아군 진영 턴 종료 공격 필요')
            candidates = e['candidates']
            if not isinstance(candidates,list) or not 1<=len(candidates)<=64:
                raise ValueError('관측 공격 대상 후보 필요')
            distances = {}
            for c in candidates:
                _shape(c,('target_id','distance'))
                t = _id(c['target_id'])
                if t in distances:
                    raise ValueError('중복 공격 후보')
                distances[t] = _int(c['distance'],0,7,'공격 거리')
            if target not in distances or (mark is not None and mark not in distances) or (mark is not None and target!=mark) or (mark is None and distances[target]!=min(distances.values())):
                raise ValueError('인력 표식/최근접 대상 관측 불일치 또는 범위 밖 표식 미지원')
            attack = _amount(e['attack'],'참조 공격력',True)
            stacks = _int(e['advantage_stacks'],0,3,'관측 우위')
            operand = e['raw_operand']
            if operand is not None:
                operand = _int(operand,0,1,'원시 계수 피연산자')
            basis = _amount(e['observed_basis'],'피해 기초값')
            if e['positive_damage_observed'] is not True or _int(e['orbit_before'],0,3,'궤도 공명 전')!=orbit or _int(e['orbit_after'],0,3,'궤도 공명 후')!=min(3,orbit+1) or _int(e['refraction_granted'],1,1,'성광 굴절 부여')!=1:
                raise ValueError('실피해 이후 공명 및 굴절 관측 필요')
            orbit = e['orbit_after']
            attacked.add((turn,instance))
            displayed = attack*Fraction(1300+600*int(stacks==3),1000)
            raw = None if operand is None else attack*Fraction(1300+600*operand,1000)
            detail = dict(instance_id=instance,target_id=target,skill_id=102509095,nominal_stability_damage=1,
                          exact_displayed_basis=str(displayed),exact_raw_operand_basis=None if raw is None else str(raw),
                          exact_displayed_error=str(basis-displayed),exact_raw_error=None if raw is None else str(basis-raw),
                          displayed_advantage_attack_percent=5*stacks+10*int(stacks==3),
                          displayed_advantage_damage_percent=20*stacks+40*int(stacks==3),
                          displayed_advantage_crit_damage_percent=5*stacks+10*int(stacks==3),
                          attack_reference_includes_advantage_unverified=True,damage_scoring=False)
            if extended:
                detail['refraction_transition'] = refraction_grant(refraction, target, 1)
        else:
            raise ValueError('검토되지 않은 별빛 이벤트')
        rows.append(dict(event=kind,occurrence=n,turn=turn,energy=energy,orbit=orbit,mark_target_id=mark,active_instances=sorted(active),detail=detail))
        if extended:
            rows[-1]['refraction_by_target'] = dict(refraction)
    result = dict(events=rows,energy=energy,orbit=orbit,mark_target_id=mark,active_instances=sorted(active),
                observed_summon_cap=cap,automatic_expiry=False,automatic_targeting=False,raw_start_runtime_confirmed=False)
    if extended:
        result.update(refraction_by_target=dict(refraction),full_turn_end_observed=ended,refraction_automatic_control=False)
    return result


def ultimate_cooldown_observations(module, allowed, state, rank):
    if module.DOLL_ID != 1025:
        raise ValueError('토로로 전용 결전기 필요')
    _shape(state, ('skill_id','own_buff_count','target_killed','points_before','points_after_gain','cooldown_after_cast','cooldown_after_effect','isolated_observed'))
    _confirmed(state)
    sid = _int(state['skill_id'],1,1000000000,'스킬 ID')
    if sid not in allowed or sid not in module.SKILL_RECAST_RULES:
        raise ValueError('현재 돌파 소멸의 성휘 필요')
    count = _int(state['own_buff_count'],0,64,'버프 수')
    if type(state['target_killed']) is not bool:
        raise ValueError('처치 관측 필요')
    points = _int(state['points_before'],0,6,'지수 전')
    after = _int(state['points_after_gain'],points,6,'지수 후')
    cd = _int(state['cooldown_after_cast'],0,64,'효과 전 쿨타임')
    actual = _int(state['cooldown_after_effect'],0,cd,'효과 후 쿨타임')
    _, reduction, threshold, bonus, _, _ = module.SKILL_RECAST_RULES[sid]
    reduction = reduction if count>=threshold else 0
    gain = int(sid==10250403 and state['target_killed'])
    return dict(skill_id=sid,nominal_coefficient_permille=1800,nominal_stability_damage=4,
                nominal_damage_bonus_percent=bonus//10 if count>=threshold else 0,
                nominal_cooldown_reduction=reduction,nominal_cooldown_after=max(0,cd-reduction),
                cooldown_candidate_error=actual-max(0,cd-reduction),nominal_kill_gain=gain,
                point_candidate_error=after-min(6,points+gain),ready_observed=actual==0,
                automatic_recast=False,additional_action_consumption_not_included=True)
