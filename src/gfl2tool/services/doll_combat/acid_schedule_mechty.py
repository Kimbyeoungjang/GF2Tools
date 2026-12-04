"""Opt-in Mechty night-cast buff and isolated healing research.

Round-boundary ticks, additive capped sweet-sleep grants and cast-local
activation are explicit research conventions, not confirmed game ordering.
"""
from fractions import Fraction
from .mechty_buffs import RULES
from .acid_schedule_nominal import NIGHT
from .acid_element_context import ACID_SKILLS
from .receipts import _bool, _int, _shape

MANAGED_MECHTY = frozenset((1051072,105107011,105107021))
PARENTS = (105107,10510712)


def _indexed(rows, fields, allowed, label):
    if type(rows) is not list or len(rows)>256:
        raise ValueError(label)
    result = {}
    for r in rows:
        _shape(r, fields)
        key = (_int(r['turn'],1,12,'턴'),_int(r['action_index'],1,12,'행동'))
        if key not in allowed or key in result:
            raise ValueError(label)
        result[key] = r
    return result


def _vitals(rows, roster):
    if type(rows) is not list or len(rows)!=len(roster):
        raise ValueError('전체 아군 초기 생존 상태 필요')
    result = {}
    for row in rows:
        _shape(row, ('doll_id','max_hp','hp','stability_cap','stability'))
        did = _int(row['doll_id'],1,1000000,'아군 ID')
        if did not in roster or did in result:
            raise ValueError('아군 생존 상태 중복/대상 오류')
        cap = _int(row['max_hp'],1,10**9,'최대 체력')
        sc = _int(row['stability_cap'],0,1000000,'최대 안정')
        result[did] = dict(max_hp=cap,hp=Fraction(_int(row['hp'],1,cap,'체력')),stability_cap=sc,
                           stability=_int(row['stability'],0,sc,'안정'))
    return result


def _heal(vitals, did, nominal, stability, turn, index):
    s = vitals[did]
    before, sb = s['hp'],s['stability']
    s['hp'] = min(s['max_hp'],before+nominal)
    s['stability'] = min(s['stability_cap'],sb+stability)
    return dict(turn=turn,action_index=index,doll_id=did,exact_hp_before=str(before),exact_hp_after=str(s['hp']),
                exact_nominal_hp=str(nominal),exact_capped_hp=str(s['hp']-before),
                exact_overflow_hp=str(nominal-s['hp']+before),stability_before=sb,stability_after=s['stability'],
                nominal_stability=stability,actual_recovery_confirmed=False)


def compile_mechty_schedule(plan, replays, rosters, mapping, special=None):
    """Replay night buffs from empty initial state and isolated nominal vitals."""
    _shape(plan, ('variants',))
    configs=plan['variants']
    if type(configs) is not list or len(configs)!=len(replays):
        raise ValueError('전체 조합 미슈티 계획 필요')
    seen, cases, summaries = set(), [], []
    for cfg in configs:
        _shape(cfg, ('variant_id','initial_vitals','night_casts','activations') + tuple(k for k in ('leap_actions','dispel_observations') if k in cfg))
        vid=cfg['variant_id']
        if type(vid) is not str or vid not in replays or vid in seen:
            raise ValueError('고유 미슈티 조합 필요')
        seen.add(vid)
        replay,roster=replays[vid],rosters[vid]
        if 1051 not in roster or replay['status']!='legal_under_supplied_rules':
            raise ValueError('실행 가능한 미슈티 계획 필요')
        rank=roster[1051]['rank']
        sweet=105107011 if rank<3 else 105107021
        cap,duration,scalar,raw=RULES[sweet]
        vitals=_vitals(cfg['initial_vitals'],roster)
        actions={(a['turn'],a['action_index']):a for a in replay['actions']}
        walking = replay.get('mechty_sleepwalking_initial',any('mechty_sleepwalking' in b for b in replay['round_boundaries']))
        if walking != ('leap_actions' in cfg):
            raise ValueError('몽유 상태 및 행동 종료 계획 일치 필요')
        active_turns = {b['turn']:b['mechty_sleepwalking'] for b in replay['round_boundaries'] if 'mechty_sleepwalking' in b}
        dispels = []
        if 'dispel_observations' in cfg:
            rows = cfg['dispel_observations']
            if not walking or type(rows) is not list or len(rows)!=len(active_turns):
                raise ValueError('몽유 활성 턴 전체 정화 관측 필요')
            seen_turns = set()
            for row in rows:
                _shape(row, ('turn','debuffs_before','debuffs_after'))
                t = _int(row['turn'],1,12,'정화 턴')
                if t not in active_turns or t in seen_turns:
                    raise ValueError('정화 관측 턴 중복 또는 비활성')
                seen_turns.add(t)
                before = _int(row['debuffs_before'],0,64,'정화 전 디버프')
                after = _int(row['debuffs_after'],0,before,'정화 후 디버프')
                expected = min(before,active_turns[t]['nominal_dispel_cap'])
                dispels.append(dict(turn=t,debuffs_before=before,debuffs_after=after,nominal_dispelled=expected,
                    observed_dispelled=before-after,dispel_error=before-after-expected,identity_confirmed=False))
        leap_keys = {k for k,a in actions.items() if a['doll_id']==1051 and a.get('mechty_sleepwalking_active',True)} if walking else set()
        leaps = _indexed(cfg.get('leap_actions',[]),('turn','action_index','effective_attack','remaining_stacks'),leap_keys,'몽유 행동 종료 목록 오류')
        if set(leaps)!=leap_keys:
            raise ValueError('모든 몽유 행동 종료 계획 필요')
        special_variant = next((v for v in special['variants'] if v['variant_id']==vid),None) if special is not None else None
        grenade_groups = {}
        if walking and special_variant is not None:
            for receipt in special_variant['signature']:
                e=receipt['receipt']
                if e['event']=='mechty_leap_cast':
                    grenade_groups.setdefault((receipt['turn'],receipt['after_action']),[]).append(e)
        missing_grenades = []
        managed = sorted(MANAGED_MECHTY | ({1051091815} if walking else set()))
        excitement = 0
        nights={k for k,a in actions.items() if a['doll_id']==1051 and a['resolved_skill_id'] in NIGHT}
        night=_indexed(cfg['night_casts'],('turn','action_index','recipients','ally_heal_target'),nights,'꿈 없이 좋은 밤 부여 목록 오류')
        if set(night)!=nights:
            raise ValueError('모든 꿈 없이 좋은 밤 부여 목록 필요')
        groups={}
        for h in mapping:
            if h['variant_id']==vid:
                groups.setdefault((h['turn'],h['action_index'],h.get('support_index',0)),[]).append(h)
        act=_indexed(cfg['activations'],('turn','action_index','eligible'),{k[:2] for k in groups if k[2]==0},'조건부 피해 발동 목록 오류')
        used=set()
        parents, stacks, expiry = {},0,0
        transitions, heals = [],[]
        for boundary in replay['round_boundaries']:
            turn=boundary['turn']
            if stacks and turn>=expiry:
                transitions.append(dict(turn=turn,event='sweet_sleep_expire',before=stacks,after=0))
                stacks=0
            excitement=0
            if 'mechty_sleepwalking' in boundary:
                old=stacks
                stacks=cap
                expiry=turn+duration
                excitement=boundary['mechty_sleepwalking']['nominal_excitement_stacks']
                transitions.append(dict(turn=turn,event='sleepwalking_turn_start',before=old,after=stacks,
                    expiry_turn=expiry,excitement_stacks=excitement,excitement_expiry_turn=turn+1,
                    points_consumed=boundary['mechty_sleepwalking']['points_consumed']))
            for did in list(parents):
                bid,end=parents[did]
                if turn>=end:
                    transitions.append(dict(turn=turn,event='parent_expire',doll_id=did,buff_id=bid))
                    del parents[did]
            for key,a in actions.items():
                if key[0]!=turn:
                    continue
                did=a['doll_id']
                direct=groups.get((*key,0),[])
                if direct:
                    terms=[]
                    if did in parents:
                        if key not in act:
                            raise ValueError('활성 부모 버프의 타격 발동 조건 필요')
                        used.add(key)
                        if _bool(act[key]['eligible']):
                            terms.append(dict(buff_id=1051072,scalar='hit_damage',raw_permille=RULES[1051072][3]))
                            transitions.append(dict(turn=turn,action_index=key[1],event='conditional_child_cast_consume',doll_id=did))
                    if did==1051 and stacks:
                        terms.append(dict(buff_id=sweet,scalar=scalar,raw_permille=raw*stacks))
                    for h in direct:
                        extra = [dict(buff_id=1051091815,scalar=RULES[1051091815][2],raw_permille=excitement*RULES[1051091815][3])] if excitement and h['skill_id'] in ACID_SKILLS else []
                        cases.append(dict(case_id=h['case_id'],variant_id=vid,terms=list(terms)+extra,unresolved=[],managed_ids=managed))
                if key in night:
                    row=night[key]
                    rec=row['recipients']
                    if type(rec) is not list or len(rec)>len(roster):
                        raise ValueError('밤 버프 수신자 목록 오류')
                    granted=set()
                    for r in rec:
                        _shape(r, ('doll_id','parent_buff_id'))
                        target=_int(r['doll_id'],1,1000000,'버프 수신자')
                        bid=_int(r['parent_buff_id'],1,10**10,'부모 버프')
                        if target not in roster or target in granted or bid not in PARENTS:
                            raise ValueError('밤 버프 수신자/부모 중복 오류')
                        granted.add(target)
                        parents[target]=(bid,turn+RULES[bid][1])
                        transitions.append(dict(turn=turn,action_index=key[1],event='parent_grant',doll_id=target,buff_id=bid,expiry_turn=parents[target][1]))
                    dream=a['nominal_state']['mechty_dream_remaining']
                    if dream is None:
                        raise ValueError('미슈티 꿈 상태 명시 필요')
                    if dream:
                        before=stacks
                        stacks=min(cap,stacks+(1 if rank<3 else 2))
                        expiry=turn+duration
                        transitions.append(dict(turn=turn,action_index=key[1],event='sweet_sleep_grant',before=before,after=stacks,expiry_turn=expiry))
                    basis=vitals[1051]['max_hp']
                    heals.append(_heal(vitals,1051,Fraction(basis*300,1000) if rank>=3 else Fraction(0),6,*key))
                    target=row['ally_heal_target']
                    if rank>=3:
                        target=_int(target,1,1000000,'아군 회복 대상')
                        if target not in roster:
                            raise ValueError('아군 회복 대상 오류')
                        heals.append(_heal(vitals,target,Fraction(basis*150,1000),3,*key))
                    elif target is not None:
                        raise ValueError('3돌 이전 아군 회복 불가')
                for group_key, hits in groups.items():
                    if group_key[:2]!=key or not group_key[2]:
                        continue
                    for h in hits:
                        reasons=['mechty_conditional_support_trigger_unconfirmed'] if h['doll_id'] in parents else []
                        extra = [dict(buff_id=1051091815,scalar=RULES[1051091815][2],raw_permille=excitement*RULES[1051091815][3])] if excitement and h['skill_id'] in ACID_SKILLS else []
                        cases.append(dict(case_id=h['case_id'],variant_id=vid,terms=extra,unresolved=reasons,managed_ids=managed))
                if key in leaps:
                    row=leaps[key]
                    atk=_int(row['effective_attack'],0,10**9,'몽유 회복 공격력')
                    remaining=_int(row['remaining_stacks'],0,stacks,'몽유 행동 종료 스택')
                    grenades=grenade_groups.pop(key,[])
                    if any(g['sweet_sleep_stacks']!=stacks for g in grenades) or len(grenades)>stacks:
                        raise ValueError('몽유 유탄 스택 원장 불일치')
                    if len(grenades)!=stacks:
                        missing_grenades.append(dict(turn=turn,action_index=key[1],expected=stacks,provided=len(grenades)))
                    for target in sorted(roster):
                        heals.append(dict(_heal(vitals,target,Fraction(atk,10),1,*key),source_kind='sleepwalking_action_end'))
                    transitions.append(dict(turn=turn,action_index=key[1],event='sleepwalking_action_end',before=stacks,
                        after=remaining,nominal_grenade_count=stacks,provided_grenade_count=len(grenades),consumption_confirmed=False))
                    stacks=remaining
        if grenade_groups:
            raise ValueError('몽유 행동 종료 없는 유탄 발생')
        if used!=set(act):
            raise ValueError('활성 부모 없는 발동 조건 입력')
        summaries.append(dict(variant_id=vid,transitions=transitions,heals=heals,
            final_vitals={str(d):dict(v,hp=str(v['hp'])) for d,v in sorted(vitals.items())},
            final_parent_buffs=[dict(doll_id=d,buff_id=b,expiry_turn=e) for d,(b,e) in sorted(parents.items())],
            final_sweet_sleep_stacks=stacks, missing_sleepwalking_grenades=missing_grenades,
            sleepwalking_under_supplied_rules=walking, final_sleepwalking=replay.get('mechty_sleepwalking_final',walking),
            awakening=replay.get('mechty_awaken'), final_excitement_stacks=excitement,
            dispel_observations=sorted(dispels,key=lambda r:r['turn']),
            dispel_observations_complete='dispel_observations' in cfg, actual_dispel_rules_confirmed=False))
    cases.sort(key=lambda r:r['case_id'])
    if [r['case_id'] for r in cases]!=sorted(h['case_id'] for h in mapping):
        raise ValueError('미슈티 버프 타격 연결 누락')
    return dict(scope='night_cast_nominal_isolated_recovery_and_buffs',cases=cases,variants=sorted(summaries,key=lambda r:r['variant_id']),
                unresolved_case_ids=[r['case_id'] for r in cases if r['unresolved']],actual_damage_application_confirmed=False,
                actual_healing_confirmed=False,complete_buff_state_confirmed=False)
