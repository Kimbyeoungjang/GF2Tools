"""Mechty leap (921051): explicit sleepwalking observations, never an auto simulator."""
from .receipts import _int, _shape


def initial_leap(rank):
    return dict(sleepwalking=True, last_granted_sweet_sleep_stacks=0, stack_cap=2 if rank<3 else 3,
                turn_started=None, stack_grant_turn=None, last_granted_excitement_stacks=0)


def replay_leap_event(e, s, c, u, turn, n, roster, targets, vitals, heals, turns,
                      losses, linked, pending, vital, ids):
    common=('event','occurrence','isolated_observed')
    kind=e['event']
    leap=s.get('leap')
    if leap is None or not leap['sleepwalking']:
        raise ValueError('미슈티 몽유 도약키 상태 필요')
    if kind=='leap_turn_start':
        _shape(e,common+('points_before','points_after','debuffs_before','debuffs_after','recipients'))
        if leap['turn_started'] is not None and turn<=leap['turn_started']:
            raise ValueError('몽유 턴 시작 중복')
        if pending.get(u) is not None:
            raise ValueError('이전 몽유 행동 종료 관측 필요')
        before=_int(e['points_before'],0,c['cap'],'몽유 지수')
        if before!=s['points'] or _int(e['points_after'],0,c['cap'],'몽유 지수')!=0:
            raise ValueError('몽유 지수 전량 소비 필요')
        db=_int(e['debuffs_before'],0,64,'몽유 디버프')
        da=_int(e['debuffs_after'],0,db,'몽유 디버프')
        rec=ids(e['recipients'],roster,'꿈속 흥분 대상')
        if set(rec)!=set(roster): raise ValueError('꿈속 흥분 전체 아군 관측 필요')
        s['points']=0
        leap.update(turn_started=turn,stack_grant_turn=turn,last_granted_sweet_sleep_stacks=leap['stack_cap'],last_granted_excitement_stacks=before)
        return dict(points_consumed=before,nominal_dispelled=min(db,before),observed_dispelled=db-da,
                    dispel_error=db-da-min(db,before),recipients=rec,stack_buff_id=105107011 if c['rank']<3 else 105107021,
                    nominal_stack_duration=2,excitement_buff_id=1051091815,nominal_excitement_duration_full_turns=1,
                    nominal_acid_bonus_percent_per_stack=5,nominal_acid_bonus_percent=before*5,
                    damage_application_confirmed=False,turn_boundary_confirmed=False)
    if kind=='leap_awaken':
        _shape(e,common+('skill_id',))
        if _int(e['skill_id'],1,10**10,'각성 명령')!=105109089 or pending.get(u) is not None:
            raise ValueError('각성 명령 출처/행동 종료 오류')
        leap['sleepwalking']=False
        # No inference that awakening removes independently granted sweet-sleep/excitement buffs.
        return dict(skill_id=105109089,nominal_extra_movement=5,geometry_confirmed=False,other_buff_removal_confirmed=False)
    if kind=='leap_action_end':
        _shape(e,common+('action_occurrence','observed_sweet_sleep_stacks','loss_occurrences','effective_attack','heals'))
        source=_int(e['action_occurrence'],1,n-1,'몽유 행동 원인')
        if pending.get(u)!=source or turns.get(source)!=turn or leap['turn_started']!=turn:
            raise ValueError('동일 턴 몽유 행동 종료 원인 필요')
        stacks=_int(e['observed_sweet_sleep_stacks'],0,leap['stack_cap'],'몽유 관측 꿀잠 세트')
        numbers=e['loss_occurrences']
        if type(numbers) is not list or len(numbers)>stacks:
            raise ValueError('잠꼬대 유탄 횟수 오류')
        numbers=[_int(k,source+1,n-1,'잠꼬대 유탄 피해 번호') for k in numbers]
        if numbers!=sorted(set(numbers)) or any(k not in losses or k in linked or turns[k]!=turn for k in numbers):
            raise ValueError('잠꼬대 유탄 피해 중복/순서 오류')
        atk=_int(e['effective_attack'],0,10**9,'미슈티 회복 공격력')
        hs=e['heals']
        if type(hs) is not list or len(hs)>len(roster): raise ValueError('몽유 회복 목록 오류')
        seen=[]
        for h in hs:
            r=vital(h,roster,None,100,1,atk,vitals)
            if r['recipient_id'] in seen: raise ValueError('몽유 회복 대상 중복')
            seen.append(r['recipient_id'])
            heals.append(dict(r,occurrence=n,source_unit_id=u,source_kind='mechty_leap_action_end'))
        for i,k in enumerate(numbers,1):
            linked[k]=dict(unit_id=u,action_occurrence=source,receipt_occurrence=n,attack_index=i,
                           display_reference_id=900244,skill_id=None,nearest_target_confirmed=False,
                           final_damage_formula_confirmed=False)
        pending[u]=None
        return dict(action_occurrence=source,display_reference_id=900244,nominal_attack_count=stacks,
                    observed_sweet_sleep_stacks=stacks,stack_difference_from_last_grant=stacks-leap['last_granted_sweet_sleep_stacks'],
                    observed_attack_count=len(numbers),observed_heal_recipients=sorted(seen),effective_attack=atk,
                    nominal_heal_attack_permille=100,nominal_stability=1,
                    incomplete=len(numbers)!=stacks or set(seen)!=set(roster),
                    automatic_trigger_confirmed=False,heal_frequency_confirmed=False)
    raise ValueError('미슈티 미지원 도약키 이벤트')
