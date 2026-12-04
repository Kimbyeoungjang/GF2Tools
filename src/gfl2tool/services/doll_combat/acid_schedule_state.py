"""Opt-in conditional state replay for a declared direct-hit schedule.

All transition terms are supplied assumptions, not inferred game rules.
"""
from copy import deepcopy

from .receipts import _bool, _int, _shape
from .acid_schedule_nominal import (configure_nominal, nominal_turn, nominal_snapshot,
                                    nominal_cast_reasons, nominal_after_cast, BASIC, ULT)


def _list(value, maximum, label):
    if type(value) is not list or len(value) > maximum:
        raise ValueError(label)
    return value


def _config(model, roster, actions, round_count, targets, resolve_hits, *, allow_unused_skills=False):
    _shape(model, ('variant_id', 'units', 'effects') + tuple(k for k in ('nominal','mechty_sleepwalking','mechty_awaken') if k in model))
    units = {}
    used = {did: {a['skill_id'] for a in actions if a['doll_id'] == did} for did in roster}
    for row in _list(model['units'], len(roster), '상태 인형 목록 오류'):
        _shape(row, ('doll_id', 'point_cap', 'initial_points', 'turn_gain', 'turn_cooldown_tick', 'skills'))
        did = _int(row['doll_id'], 1, 1000000, '상태 인형')
        if did not in roster or did in units:
            raise ValueError('상태 인형 중복 또는 미등록')
        cap = _int(row['point_cap'], 0, 1000, '지수 상한')
        terms = {}
        for rule in _list(row['skills'], 4, '상태 스킬 규칙 목록 오류'):
            _shape(rule, ('skill_id', 'initial_cooldown', 'cost', 'gain', 'cooldown', 'extra_grants'))
            sid = _int(rule['skill_id'], 1, 10**10, '상태 스킬')
            if (not allow_unused_skills and sid not in used[did]) or sid in terms:
                raise ValueError('계획 스킬 규칙 중복 또는 미등록')
            cost = rule['cost']
            if cost != 'all':
                _int(cost, 0, cap, '시전 비용')
            for key in ('initial_cooldown', 'cooldown', 'gain'):
                _int(rule[key], 0, 1000, key)
            _int(rule['extra_grants'], 0, 12, '추가 행동권')
            terms[sid] = deepcopy(rule)
        if not used[did] <= set(terms) or (not allow_unused_skills and set(terms)!=used[did]):
            raise ValueError('계획 스킬 전체 규칙 필요')
        units[did] = dict(cap=cap, points=_int(row['initial_points'], 0, cap, '초기 지수'),
                          turn_gain=_int(row['turn_gain'], 0, 1000, '턴 지수 획득'),
                          tick=_int(row['turn_cooldown_tick'], 0, 1000, '턴 쿨다운 감소'),
                          terms=terms, cooldowns={sid: r['initial_cooldown'] for sid,r in terms.items()}, extras=0)
    if set(units) != set(roster):
        raise ValueError('제대 전체 상태 설정 필요')
    effects = {}
    valid = {(a['turn'], a['action_index']) for a in actions} | {(t, 0) for t in range(1, round_count+1)}
    seen = set()
    for e in _list(model['effects'], 256, '상태 외부 효과 목록 오류'):
        _shape(e, ('turn', 'after_action', 'source_id', 'doll_id', 'point_gain', 'cooldown_reductions', 'extra_grants'))
        turn = _int(e['turn'], 1, round_count, '효과 턴')
        anchor = _int(e['after_action'], 0, 12, '효과 시점')
        source = _int(e['source_id'], 1, 1000000, '효과 원인 번호')
        did = _int(e['doll_id'], 1, 1000000, '효과 수신 인형')
        if (turn, anchor) not in valid or did not in units or source in seen:
            raise ValueError('효과 시점/수신 인형/원인 중복 오류')
        seen.add(source)
        _int(e['point_gain'], 0, 1000, '외부 지수 획득')
        _int(e['extra_grants'], 0, 12, '외부 추가 행동권')
        sids = set()
        for r in _list(e['cooldown_reductions'], 4, '외부 쿨다운 감소 목록 오류'):
            _shape(r, ('skill_id', 'amount'))
            sid = _int(r['skill_id'], 1, 10**10, '감소 대상 스킬')
            if sid not in units[did]['terms'] or sid in sids:
                raise ValueError('감소 대상 스킬 중복 또는 미등록')
            sids.add(sid)
            _int(r['amount'], 0, 1000, '쿨다운 감소량')
        effects.setdefault((turn, anchor), []).append(deepcopy(e))
    nominal = configure_nominal(model['nominal'], roster, units, actions, targets, resolve_hits=resolve_hits) if 'nominal' in model else None
    if resolve_hits and nominal is None:
        raise ValueError('자동 타격 연결에 명목 상태 규칙 필요')
    if nominal is not None:
        for rows in effects.values():
            for e in rows:
                if (nominal['counter'] is not None and e['doll_id']==1052 and
                        any(r['skill_id']==nominal['ultimate'] for r in e['cooldown_reductions'])):
                    raise ValueError('명목 결전기 감소와 외부 효과 중복 방지')
                if nominal['dream'] is not None and e['doll_id']==1051 and e['extra_grants']:
                    raise ValueError('명목 꿈 행동권과 외부 효과 중복 방지')
                if nominal['leap'] is not None and e['doll_id']==1021 and e['point_gain']:
                    raise ValueError('명목 지원 지수와 외부 효과 중복 방지')
    sleepwalking = _bool(model.get('mechty_sleepwalking',False))
    if sleepwalking and (not resolve_hits or 1051 not in roster or
            921051 not in roster[1051].get('loadout',{}).get('other_key_ids',[])):
        raise ValueError('몽유 명목 상태에 미슈티 도약키 및 타격 연결 필요')
    if sleepwalking and units[1051]['cap']>999:
        raise ValueError('꿈속 흥분 스택 상한 초과')
    awaken = None
    if 'mechty_awaken' in model:
        row = model['mechty_awaken']
        _shape(row, ('turn','after_action','skill_id'))
        anchor = (_int(row['turn'],1,round_count,'각성 턴'),_int(row['after_action'],0,12,'각성 경계'))
        if not sleepwalking or anchor not in valid or _int(row['skill_id'],1,10**10,'각성 명령')!=105109089:
            raise ValueError('몽유 각성 명령 또는 경계 오류')
        awaken = anchor
    return units, effects, nominal, sleepwalking, awaken


def _snapshot(state):
    return dict(points=state['points'], cooldowns={str(k):v for k,v in sorted(state['cooldowns'].items())},
                extra_actions=state['extras'])


def _apply_effects(units, effects):
    receipts = []
    for e in effects:
        s = units[e['doll_id']]
        before = _snapshot(s)
        s['points'] = min(s['cap'], s['points']+e['point_gain'])
        s['extras'] += e['extra_grants']
        for r in e['cooldown_reductions']:
            sid = r['skill_id']
            s['cooldowns'][sid] = max(0, s['cooldowns'][sid]-r['amount'])
        receipts.append(dict(source_id=e['source_id'], doll_id=e['doll_id'], before=before, after=_snapshot(s)))
    return receipts


def _replay(units, effects, nominal, sleepwalking, awaken, actions, round_count):
    rows, boundaries = [], []
    blocked = None
    walking = sleepwalking
    awaken_receipt = None
    for turn in range(1, round_count+1):
        before = {str(d):_snapshot(s) for d,s in sorted(units.items())}
        for s in units.values():
            # Initial state is already the opening state. Tick only between rounds.
            if turn > 1:
                s['points'] = min(s['cap'], s['points']+s['turn_gain'])
                s['cooldowns'] = {k:max(0,v-s['tick']) for k,v in s['cooldowns'].items()}
            s['extras'] = 0
        if nominal is not None:
            nominal_turn(nominal,turn)
        external = _apply_effects(units, effects.get((turn,0), ()))
        consumed = None
        if awaken == (turn,0):
            walking = False
            awaken_receipt = dict(turn=turn,after_action=0,skill_id=105109089,nominal_extra_movement=5,
                                  action_cost_confirmed=False,geometry_confirmed=False,other_buff_removal_confirmed=False)
        if walking:
            consumed = units[1051]['points']
            units[1051]['points'] = 0
        boundaries.append(dict(turn=turn, before=before, after={str(d):_snapshot(s) for d,s in sorted(units.items())}, effects=external))
        if walking:
            boundaries[-1]['mechty_sleepwalking'] = dict(points_consumed=consumed, points_after=0,
                nominal_excitement_stacks=consumed, nominal_dispel_cap=consumed, actual_order_confirmed=False)
        if nominal is not None:
            boundaries[-1]['nominal_state'] = nominal_snapshot(nominal)
        for a in (x for x in actions if x['turn']==turn):
            s = units[a['doll_id']]
            sid = a['skill_id']
            rule = s['terms'][sid]
            recast = None if nominal is None else nominal['recasts'].get((turn,a['action_index']))
            if recast is not None:
                rule = dict(cost=recast['cost'], gain=recast['gain'], extra_grants=0,
                            cooldown=s['cooldowns'][sid] if recast['cooldown_after']=='keep' else recast['cooldown_after'])
            cost = s['points'] if rule['cost']=='all' else rule['cost']
            reasons = []
            if a['kind']=='recast':
                if recast is None or not recast['eligible']:
                    reasons.append('nominal_recast_not_eligible')
            elif s['cooldowns'][sid]:
                reasons.append('cooldown_active')
            if s['points'] < cost:
                reasons.append('insufficient_points')
            if a['kind']=='extra' and s['extras']==0:
                reasons.append('no_extra_action_credit')
            if nominal is not None:
                reasons.extend(nominal_cast_reasons(nominal,a))
            before = _snapshot(s)
            if reasons:
                blocked = dict(a, reasons=reasons, state=before)
                break
            if a['kind']=='extra':
                s['extras'] -= 1
            s['points'] = min(s['cap'], s['points']-cost+rule['gain'])
            s['cooldowns'][sid] = rule['cooldown']
            s['extras'] += rule['extra_grants']
            executed = a
            if (nominal is not None and nominal['resolve_hits'] and nominal['dream'] is not None
                    and a['doll_id']==1051 and sid in BASIC):
                executed = dict(a, skill_id=10510102 if nominal['dream'] else 10510101)
            if (nominal is not None and nominal['resolve_hits'] and a['doll_id']==1052 and sid in ULT):
                normal = sid-10 if sid in (10520411,10520412,10520413) else sid
                executed = dict(a, skill_id=normal+(10 if 205205 in nominal['keys'] else 0))
            if nominal is not None:
                nominal_after_cast(nominal,units,executed)
            after = _snapshot(s)
            external = _apply_effects(units, effects.get((turn,a['action_index']), ()))
            rows.append(dict(a, before=before, spent_points=cost, after_cast=after, external_effects=external))
            if sleepwalking:
                rows[-1]['mechty_sleepwalking_active'] = walking
            if awaken == (turn,a['action_index']):
                walking = False
                awaken_receipt = dict(turn=turn,after_action=a['action_index'],skill_id=105109089,nominal_extra_movement=5,
                                      action_cost_confirmed=False,geometry_confirmed=False,other_buff_removal_confirmed=False)
            if nominal is not None:
                if nominal['resolve_hits']:
                    rows[-1]['resolved_skill_id'] = executed['skill_id']
                    if recast is not None:
                        rows[-1]['nominal_recast'] = dict(recast, permission_confirmed=False)
                rows[-1]['nominal_state'] = nominal_snapshot(nominal)
        if blocked is not None:
            break
    result = dict(status='blocked' if blocked else 'legal_under_supplied_rules', blocked_action=blocked,
                actions=rows, round_boundaries=boundaries,
                final_state={str(d):_snapshot(s) for d,s in sorted(units.items())})

    if sleepwalking:
        result['mechty_sleepwalking_initial'] = True
        result['mechty_sleepwalking_final'] = walking
        result['mechty_awaken'] = awaken_receipt
    if nominal is not None:
        result['nominal'] = dict(final=nominal_snapshot(nominal), resource_events=nominal['events'],
                                 support_candidates=nominal['supports'], suppressed_support_candidates=nominal['suppressed'], actual_rules_confirmed=False,
                                 unpriced_support=bool(nominal['supports']))
    return result


def replay_schedule_state(models, variant_ids, roster, casts, round_count, *, variant_rosters=None, targets=None, resolve_hits=False):
    """One cast per action, not per target; reject incomplete variant rules."""
    actions = [{k:s[k] for k in ('turn','action_index','kind','doll_id','skill_id','utility')} for s in casts]
    indexed = {}
    for model in _list(models, len(variant_ids), '조합별 상태 모델 목록 오류'):
        if not isinstance(model, dict):
            raise ValueError('조합별 상태 모델 형식 오류')
        vid = model.get('variant_id')
        if type(vid) is not str or vid not in variant_ids or vid in indexed:
            raise ValueError('고유 조합 상태 모델 필요')
        members = variant_rosters[vid] if variant_rosters is not None else roster
        indexed[vid] = _config(model, members, actions, round_count, targets or {}, resolve_hits)
    if set(indexed)!=set(variant_ids):
        raise ValueError('비교 조합 전체 상태 모델 필요')
    modes = {tuple(k for k in ('counter','dream','leap') if cfg[2] is not None and cfg[2][k] is not None) for cfg in indexed.values()}
    if len(modes)>1:
        raise ValueError('비교 조합 명목 규칙 범위 일치 필요')
    variants = [dict(variant_id=vid, **_replay(*indexed[vid], actions, round_count)) for vid in variant_ids]
    result = dict(scope='conditional_declared_transitions_only', actual_game_rules_confirmed=False,
                  all_legal_under_supplied_rules=all(v['status']=='legal_under_supplied_rules' for v in variants), variants=variants)
    if any('nominal' in v for v in variants):
        result['unpriced_nominal_support'] = any(v.get('nominal',{}).get('unpriced_support',False) for v in variants)
    return result


def enumerate_mechty_awakening_boundaries(model, roster, casts, round_count, *, targets):
    """Compare every declared boundary and no awakening under identical resource assumptions.

    This is not movement/action-cost validation or damage optimization. A fixed
    plan that blocks before its candidate boundary is retained as blocked.
    """
    _int(round_count,1,12,'탐색 턴')
    _list(casts,144,'탐색 행동 목록')
    if model.get('mechty_sleepwalking') is not True or 'mechty_awaken' in model:
        raise ValueError('각성 없는 초기 몽유 모델 필요')
    vid = model['variant_id']
    anchors = {(t,0) for t in range(1,round_count+1)}
    last = (0,0)
    for a in casts:
        anchor = (_int(a['turn'],1,round_count,'탐색 턴'),_int(a['action_index'],1,12,'탐색 행동'))
        if anchor in anchors or anchor<=last or anchor[1]!=(last[1]+1 if anchor[0]==last[0] else 1):
            raise ValueError('탐색 행동 경계 중복 또는 순서 오류')
        anchors.add(anchor)
        last=anchor
    rows = []
    for anchor in [None,*sorted(anchors)]:
        candidate = deepcopy(model)
        if anchor is not None:
            candidate['mechty_awaken'] = dict(turn=anchor[0],after_action=anchor[1],skill_id=105109089)
        replay = replay_schedule_state([candidate],[vid],roster,casts,round_count,targets=targets,resolve_hits=True)['variants'][0]
        rows.append(dict(candidate=candidate.get('mechty_awaken'),status=replay['status'],
                         reached_awakening=replay['mechty_awaken'] is not None,
                         blocked_action=replay['blocked_action'],final_state=replay['final_state'],
                         completed_actions=len(replay['actions']),
                         nominal_points_consumed=sum(b.get('mechty_sleepwalking',{}).get('points_consumed',0) for b in replay['round_boundaries'])))
    return dict(scope='exhaustive_declared_awakening_boundaries_only',candidates=rows,
                candidate_count=len(rows),legal_count=sum(r['status']=='legal_under_supplied_rules' for r in rows),
                actual_action_legality_confirmed=False,damage_ranked=False)
