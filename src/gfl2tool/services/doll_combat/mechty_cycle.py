"""Explicit Mechty support/state receipts on the shared acid observation clock.

No implicit turn ticks, targeting, rounding, or automatic damage application.
"""
from fractions import Fraction
from copy import deepcopy

from .mechty_leap import initial_leap, replay_leap_event

from .receipts import _bool, _int, _shape
from .mechty_attacks import prepare_mechty


def cycle_events(scenario, roster):
    configs = scenario.get('mechty_cycle_observations', [])
    if type(configs) is not list or len(configs)>4:
        raise ValueError('미슈티 사이클 목록 오류')
    attacks = prepare_mechty(scenario, roster)
    units, rows = {}, []
    for c in configs:
        _shape(c, ('unit_id','initial_points','initial_dreaming','events') + (('leap',) if 'leap' in c else ()))
        u = _int(c['unit_id'],1,1000000,'미슈티 ID')
        if u in units or u not in attacks or roster.get(u,{}).get('doll_id')!=1051:
            raise ValueError('미슈티 공격 관측 설정 필요')
        cap = attacks[u]['point_cap']
        units[u] = dict(rank=roster[u]['rank'],keys=attacks[u]['keys'],cap=cap,
                        points=_int(c['initial_points'],0,cap,'초기 지수'),dreaming=_bool(c['initial_dreaming']),leap=_bool(c.get('leap',False)))
        if type(c['events']) is not list or len(c['events'])>64:
            raise ValueError('미슈티 사이클 이벤트 목록 오류')
        prev=0
        for e in c['events']:
            if not isinstance(e,dict): raise ValueError('미슈티 이벤트 형식 오류')
            n=_int(e.get('occurrence'),prev+1,1000000,'미슈티 이벤트 번호')
            rows.append(dict(occurrence=n,event='mechty_'+str(e.get('event')),unit_id=u,detail=e))
            prev=n
    return units, rows


def _vital(v, roster, unit, hp_rate, stability, basis, previous):
    _shape(v, ('recipient_id','max_hp','hp_before','hp_after','stability_cap','stability_before','stability_after'))
    u=_int(v['recipient_id'],1,1000000,'회복 대상')
    if u not in roster or (unit is not None and u!=unit): raise ValueError('미슈티 회복 대상 오류')
    cap=_int(v['max_hp'],1,10**9,'최대 체력')
    before=_int(v['hp_before'],1,cap,'회복 전 체력')
    after=_int(v['hp_after'],before,cap,'회복 후 체력')
    sc=_int(v['stability_cap'],0,1000000,'최대 안정')
    sb=_int(v['stability_before'],0,sc,'회복 전 안정')
    sa=_int(v['stability_after'],sb,sc,'회복 후 안정')
    if u in previous and previous[u]!=(cap,before,sc,sb):
        raise ValueError('미슈티 회복 관측 연속성 오류; 별도 생존 상태 관측 필요')
    previous[u]=(cap,after,sc,sa)
    nominal=Fraction((cap if basis is None else basis)*hp_rate,1000)
    expected=min(nominal,cap-before)
    return dict(v,exact_nominal_hp=str(nominal),exact_capped_hp=str(expected),exact_observed_hp=str(after-before),
                exact_hp_error=str(after-before-expected),exact_overflow_candidate=str(nominal-expected),
                nominal_stability=stability,expected_stability=min(sc-sb,stability),observed_stability=sa-sb,
                stability_error=sa-sb-min(sc-sb,stability),rounding_confirmed=False)


def _ids(values, allowed, label):
    if type(values) is not list or len(values)>64: raise ValueError(label)
    ids=[_int(v,1,1000000,label) for v in values]
    if ids!=sorted(set(ids)) or not set(ids)<=set(allowed): raise ValueError(label)
    return ids


def replay_cycle(units, rows, allies, turns, roster, targets, chain_rows=()):
    """Return immutable checkpoints and observation-only candidate receipts."""
    states={u:dict(dreaming=c['dreaming'],patch_mode=not c['dreaming'] or c['rank']>=1,
                   points=c['points'],dream_started_turn=None,extra_action_pending=False,extra_action_turn=None) for u,c in units.items()}
    for u,c in units.items():
        if c['leap']: states[u]['leap']=initial_leap(c['rank'])
    initial=deepcopy(states)
    leap_losses={r['occurrence']:r for r in chain_rows if r['event']=='external_loss' and r['occurrence'] not in allies['losses'] and r['occurrence'] not in allies['fixed']}
    linked_leap, pending_leap, leap_incomplete = {}, {}, False
    events={r['occurrence']:r for r in rows}
    attacks={a['anchor_occurrence']:a for a in allies['attacks'] if a['unit_id'] in units}
    # A cast is atomic for these snapshots; disallow sidecar state changes between its hits.
    for a in attacks.values():
        if any(a['loss_occurrences'][0]<=n<=a['anchor_occurrence'] and r['unit_id']==a['unit_id'] for n,r in events.items()):
            raise ValueError('미슈티 공격 중 상태 변경 불가')
    receipts, checkpoints, heals, vitals, incomplete = [], {}, [], {}, False
    for n in sorted(events.keys()|attacks.keys()):
        row=events.get(n)
        a=attacks.get(n)
        u=(row or a)['unit_id']
        c=units[u]
        s=states[u]
        rank=c['rank']
        turn=turns[n]
        detail={}
        kind='attack'
        if a is not None:
            cand=a['mechty_candidate']
            if cand['dreaming']!=s['dreaming']: raise ValueError('미슈티 공격/사이클 상태 불일치')
            if s['dream_started_turn'] is not None and turn-s['dream_started_turn']>3:
                raise ValueError('미슈티 상태 만료 관측 누락')
            p=cand['basic_gain']
            if p is not None:
                if p['before']!=s['points']: raise ValueError('미슈티 일반공격 지수 연속성 오류')
                s['points']=p['after']
                # RC328's +1 is the direct command. Rank 5 has a separate +1
                # acquisition modifier; do not overwrite the original receipt.
                nominal=p['nominal_gain']*(2 if rank>=5 and s['dreaming'] else 1)
                detail.update(nominal_basic_gain_candidate=nominal,expected_points=min(c['cap'],p['before']+nominal),
                              points_error=p['after']-min(c['cap'],p['before']+nominal))
            if s['extra_action_pending'] and s['extra_action_turn']!=turn:
                raise ValueError('미슈티 추가 행동 동일 턴 관측 필요')
            detail.update(skill_id=a['skill_id'],extra_action_consumed=s['extra_action_pending'])
            s.update(extra_action_pending=False,extra_action_turn=None)
        else:
            e=row['detail']
            kind=e['event']
            common=('event','occurrence','isolated_observed')
            if not _bool(e.get('isolated_observed')): raise ValueError('미슈티 명시적 관측 필요')
            if s['dream_started_turn'] is not None and turn-s['dream_started_turn']>3 and kind=='night_cast':
                raise ValueError('미슈티 상태 만료 관측 누락')
            if s['extra_action_pending'] and kind in ('dream_cast','dream_expire','night_cast'):
                raise ValueError('미슈티 추가 행동 공격 관측 필요')
            if kind.startswith('leap_'):
                detail=replay_leap_event(e,s,c,u,turn,n,roster,targets,vitals,heals,turns,leap_losses,linked_leap,pending_leap,_vital,_ids)
                leap_incomplete |= detail.get('incomplete',False)
            elif kind=='dream_cast':
                _shape(e,common+('skill_id','points_before','points_after','recipients','nearest_target_id'))
                sid=10510401 if rank==0 else 10510402 if rank<5 else 10510403
                if _int(e['skill_id'],1,10**10,'스킬 ID')!=sid or s['dreaming']: raise ValueError('미슈티 꿈나라 여행 돌파/상태 오류')
                if _int(e['points_before'],0,c['cap'],'지수')!=s['points']: raise ValueError('미슈티 지수 연속성 오류')
                s['points']=_int(e['points_after'],0,c['cap'],'지수')
                rec=_ids(e['recipients'],roster,'미슈티 꿈나라 여행 대상')
                if set(rec)!=set(roster): raise ValueError('미슈티 전체 아군 관측 필요')
                target=_int(e['nearest_target_id'],1,1000000,'미슈티 근접 대상')
                if target not in targets: raise ValueError('미슈티 적 대상 오류')
                s.update(dreaming=True,patch_mode=rank>=1,dream_started_turn=turn)
                detail.update(skill_id=sid,recipients=rec,nearest_target_id=target,nominal_duration=3,
                              ally_buff_id=10510401 if rank==0 else 105104021,enemy_debuff_id=341102,
                              enemy_debuff_turns=1,basic_crit_bonus_percent=30 if rank>=1 else 0,
                              movement_bonus=2 if rank>=5 else 0,point_gain_bonus_candidate=1 if rank>=5 else 0,
                              geometry_confirmed=False,point_cost_confirmed=False)
            elif kind=='dream_expire':
                _shape(e,common)
                if not s['dreaming']: raise ValueError('미슈티 만료할 꿈 상태 없음')
                elapsed=None if s['dream_started_turn'] is None else turn-s['dream_started_turn']
                if elapsed is not None and elapsed not in (2,3): raise ValueError('미슈티 꿈 상태 지속 턴 오류')
                detail.update(elapsed_turn_labels=elapsed,nominal_duration=3,turn_boundary_confirmed=False)
                s.update(dreaming=False,patch_mode=True,dream_started_turn=None)
            elif kind=='points_observed':
                _shape(e,common+('before','after'))
                if _int(e['before'],0,c['cap'],'지수')!=s['points']: raise ValueError('미슈티 지수 연속성 오류')
                s['points']=_int(e['after'],0,c['cap'],'지수')
                detail.update(points_before=e['before'],points_after=e['after'],source_confirmed=False)
            elif kind=='vitals_observed':
                _shape(e,common+('recipient_id','max_hp','hp','stability_cap','stability'))
                r=_int(e['recipient_id'],1,1000000,'대상')
                if r not in roster: raise ValueError('미슈티 생존 관측 대상 오류')
                hp_cap=_int(e['max_hp'],1,10**9,'최대 체력')
                sc=_int(e['stability_cap'],0,1000000,'최대 안정')
                vitals[r]=(hp_cap,_int(e['hp'],0,hp_cap,'체력'),sc,_int(e['stability'],0,sc,'안정'))
                detail.update(recipient_id=r,max_hp=hp_cap,hp=e['hp'],stability_cap=sc,stability=e['stability'],external_cause_confirmed=False)
            elif kind=='night_cast':
                _shape(e,common+('skill_id','self_heal','ally_heal','recipients','debuffs_before','debuffs_after','tile_target_id'))
                sid=(10510702 if rank>=3 else 10510701)+10*int(205104 in c['keys'])
                if _int(e['skill_id'],1,10**10,'스킬 ID')!=sid: raise ValueError('미슈티 꿈 없이 좋은 밤 변형 오류')
                self_h=_vital(e['self_heal'],roster,u,300 if rank>=3 else 0,6,None,vitals)
                if rank>=3:
                    ally_h=_vital(e['ally_heal'],roster,None,150,3,self_h['max_hp'],vitals)
                else:
                    if e['ally_heal'] is not None: raise ValueError('미슈티 3돌 이전 아군 회복 불가')
                    ally_h=None
                for h in [self_h]+([ally_h] if ally_h else []): heals.append(dict(h,occurrence=n,source_unit_id=u,source_kind='mechty_night_cast'))
                rec=_ids(e['recipients'],roster,'미슈티 버프 대상')
                db=_int(e['debuffs_before'],0,64,'디버프')
                da=_int(e['debuffs_after'],0,db,'디버프')
                tile=e['tile_target_id']
                if 205104 in c['keys']:
                    tile=_int(tile,1,1000000,'타일 대상')
                    if tile not in targets: raise ValueError('미슈티 타일 대상 오류')
                elif tile is not None: raise ValueError('미슈티 타일 고유키 필요')
                s['extra_action_pending']=s['dreaming']
                s['extra_action_turn']=turn if s['dreaming'] else None
                detail.update(skill_id=sid,recipients=rec,nominal_buff_id=105107,nominal_buff_turns=2,
                              conditional_damage_bonus_percent=30,damage_bonus_child_id=1051072,damage_bonus_application_confirmed=False,
                              nominal_self_stacks=(2 if rank>=3 else 1) if s['dreaming'] else 0,
                              self_stack_buff_id=105107021 if rank>=3 else 105107011,self_stack_duration=2,
                              self_stack_cap=3 if rank>=3 else 2,self_damage_percent_per_stack=10,
                              remaining_debuffs=da,nominal_removed_debuffs=db,observed_removed_debuffs=db-da,
                              tile_target_id=tile,tile_radius=2 if tile is not None else 0,tile_turns=2 if tile is not None else 0,
                              extra_action_granted=s['dreaming'],target_selection_confirmed=False)
            else: raise ValueError('미슈티 미지원 사이클 이벤트')
        if s.get('leap',{}).get('sleepwalking') and (kind=='attack' or kind=='dream_cast' or (kind=='night_cast' and not s['extra_action_pending'])):
            if pending_leap.get(u) is not None or s['leap']['turn_started']!=turn:
                leap_incomplete=True
            pending_leap[u]=n
        receipts.append(dict(occurrence=n,turn=turn,unit_id=u,event=kind,detail=detail,after=deepcopy(s)))
        checkpoints[n]=deepcopy(states)
    incomplete=any(s['extra_action_pending'] for s in states.values())
    totals={u:dict(exact_observed_hp=str(sum(Fraction(h['exact_observed_hp']) for h in heals if h['recipient_id']==u)),
                   observed_stability=sum(h['observed_stability'] for h in heals if h['recipient_id']==u),
                   receipt_count=sum(h['recipient_id']==u for h in heals)) for u in sorted({h['recipient_id'] for h in heals})}
    return dict(initial=initial,final=states,events=receipts,checkpoints=checkpoints,heals=heals,heal_totals_by_recipient=totals,incomplete=incomplete,
                leap_damage_links=linked_leap,leap_incomplete=leap_incomplete or any(v is not None for v in pending_leap.values()))
