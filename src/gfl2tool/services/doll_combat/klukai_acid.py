"""Rank-bound acid debuff and resource receipts; no automatic combat execution."""
from fractions import Fraction

from .receipts import _shape, _int, _events, _bool
from .springfield_overflow import _amount


def _id(value):
    return _int(value, 1, 1000000, '관측 ID')


def _unique(seen, key):
    if key in seen:
        raise ValueError('동일 원인 중복 관측')
    seen.add(key)


def _basis(attack, permille, observed):
    expected = attack * Fraction(permille, 1000)
    return dict(exact_permille=str(permille), exact_basis=str(expected),
                exact_error=None if observed is None else str(observed-expected))


def _burst(event, rank, allowed, toxic, seen):
    _shape(event, ('event','occurrence','isolated_observed','target_id','source_id','trigger',
                   'skill_id','attack','candidates','hits'))
    target = _id(event['target_id'])
    source = _id(event['source_id'])
    if target not in toxic:
        raise ValueError('독성 침투 활성 대상 필요')
    trigger = event['trigger']
    sid = event['skill_id']
    if sid is not None:
        sid = _int(sid,1,10**10,'스킬 ID')
    forced = ((rank >= 1 and sid in (10520702,10520703) and sid in allowed) or
              (rank == 6 and sid in (10520403,10520413) and sid in allowed))
    if not ((trigger == 'death' and sid is None) or (trigger == 'forced' and forced)):
        raise ValueError('현재 돌파의 독성 침투 발동 경로 필요')
    _unique(seen, ('burst',target,source))
    radius = 4 if rank >= 5 else 3
    permille = 800 if rank >= 5 else 600
    attack = _amount(event['attack'],'참조 공격력',True)
    candidates = event['candidates']
    if type(candidates) is not list or len(candidates)>64:
        raise ValueError('폭발 대상 후보 필요')
    distances = {}
    for c in candidates:
        _shape(c,('target_id','distance'))
        cid = _id(c['target_id'])
        dist = _int(c['distance'],0,1000000,'거리')
        if cid in distances or (cid==target)!=(dist==0):
            raise ValueError('폭발 중심 또는 중복 대상 오류')
        distances[cid] = dist
    if target not in distances:
        raise ValueError('폭발 중심 관측 필요')
    eligible = sorted(i for i,d in distances.items() if d<=radius)
    actual = event['hits']
    if type(actual) is not list or len(actual)>64:
        raise ValueError('폭발 명중 관측 필요')
    hits = {}
    for h in actual:
        _shape(h,('target_id','observed_basis'))
        cid = _id(h['target_id'])
        if cid not in eligible or cid in hits:
            raise ValueError('폭발 범위 또는 중복 명중 오류')
        observed = None if h['observed_basis'] is None else _amount(h['observed_basis'],'관측 기초값')
        hits[cid] = _basis(attack,permille,observed)
    if trigger == 'death':
        toxic.remove(target)
    return dict(target_id=target,source_id=source,trigger=trigger,skill_id=sid,radius=radius,
                eligible_ids=eligible,observed_hits=[dict(target_id=i,**v) for i,v in sorted(hits.items())],
                missing_hit_ids=sorted(set(eligible)-set(hits)),candidate_completeness_confirmed=False,
                automatic_spread=False)


def acid_observations(module, allowed, state, rank):
    """Replay only explicit grants, ticks and bursts, retaining independent raw operands."""
    _shape(state, ('keys','events') + (('lifecycle',) if 'lifecycle' in state else ()))
    lifecycle = _bool(state.get('lifecycle',False))
    keys = state['keys']
    if module.DOLL_ID!=1052 or type(keys) is not list or any(type(k) is not int or k not in (205201,205202,205203,205204,205205,205206,901052,921052) for k in keys) or len(set(keys))!=len(keys) or len(set(keys)&set(range(205201,205207)))>3:
        raise ValueError('클루카이 키 목록 오류')
    if rank==6 and 205205 in keys:
        allowed = (allowed-{10520403})|{10520413}
    acid_cap = 10 if rank<2 else 15
    toxic_buff = 340701 if rank==0 else 340702 if rank<5 else 340703
    acid, toxic, seen, dead, rows = {}, set(), set(), set(), []
    provider_alive = True
    acid_time, toxic_time = {}, {}
    for e in _events(state['events']):
        kind = e.get('event')
        common = ('event','occurrence','isolated_observed')
        if e.get('isolated_observed') is not True or not provider_alive:
            raise ValueError('생존 부여자의 명시적 분리 관측 필요')
        if kind=='acid_grant':
            _shape(e,common+('target_id','source_id','trigger','stacks_before','stacks_after'))
            target, source = _id(e['target_id']), _id(e['source_id'])
            trigger = e['trigger']
            if trigger not in ('own_active_damage','ally_acid_damage','toxic_action_end','observed_single_grant') or target in dead:
                raise ValueError('검토된 강산 주입 원인 필요')
            if lifecycle and trigger=='toxic_action_end':
                raise ValueError('자동 수명 모드의 행동 종료 부여 중복 금지')
            if trigger=='toxic_action_end' and target not in toxic:
                raise ValueError('독성 침투 활성 대상 필요')
            _unique(seen,('acid_grant',target,source))
            before = _int(e['stacks_before'],0,acid_cap,'강산 주입 이전')
            after = _int(e['stacks_after'],0,acid_cap,'강산 주입 이후')
            gain = 2 if rank>=2 and trigger in ('own_active_damage','ally_acid_damage') else 1
            if before!=acid.get(target,0) or after!=min(acid_cap,before+gain):
                raise ValueError('강산 주입 스택 불연속 또는 표시 수치 불일치')
            acid[target] = after
            acid_time[target] = 2
            d = dict(target_id=target,source_id=source,trigger=trigger,stacks_before=before,stacks_after=after,
                     nominal_gain=gain,nominal_duration=2,source_identity_confirmed=False)
        elif kind=='acid_tick':
            if lifecycle:
                raise ValueError('자동 수명 모드의 별도 틱 금지')
            _shape(e,common+('target_id','action_id','attack','stacks_observed','raw_operands','observed_basis'))
            target, action = _id(e['target_id']), _id(e['action_id'])
            stacks = _int(e['stacks_observed'],1,acid_cap,'강산 주입')
            if target in dead or stacks!=acid.get(target,0):
                raise ValueError('활성 강산 주입 스택 불일치')
            _unique(seen,('acid_tick',target,action))
            atk = _amount(e['attack'],'참조 공격력',True)
            obs = None if e['observed_basis'] is None else _amount(e['observed_basis'],'관측 기초값')
            models = {'display':_basis(atk,120*stacks,obs)}
            raw = e['raw_operands']
            if raw is not None:
                if type(raw) is not list or len(raw)!=4:
                    raise ValueError('원시 피연산자 4개 필요')
                a,b,c,f = (_int(v,0,1000000,'원시 피연산자') for v in raw)
                models['raw'] = _basis(atk,a*(120+b*(c+f)*10),obs)
            d = dict(target_id=target,action_id=action,stacks=stacks,models=models,
                     raw_formula_id=340601,raw_operand_mapping_confirmed=False)
        elif kind=='toxic_grant':
            _shape(e,common+('target_id','source_id','buff_id'))
            target, source = _id(e['target_id']), _id(e['source_id'])
            if target in dead or _int(e['buff_id'],1,10**10,'독성 침투 ID')!=toxic_buff:
                raise ValueError('현재 돌파 독성 침투 대상 필요')
            _unique(seen,('toxic_grant',target,source))
            toxic.add(target)
            toxic_time[target] = 2
            d = dict(target_id=target,source_id=source,buff_id=toxic_buff,nominal_duration=2,automatic_spread=False)
        elif kind=='toxic_burst':
            d = _burst(e,rank,allowed,toxic,seen)
            if d['target_id'] in dead:
                raise ValueError('사망 대상 중복 발동')
            if d['trigger']=='death':
                dead.add(d['target_id'])
                acid.pop(d['target_id'],None)
                acid_time.pop(d['target_id'],None)
                toxic_time.pop(d['target_id'],None)
                if lifecycle:
                    spread = sorted(set(d['eligible_ids'])-dead)
                    toxic.update(spread)
                    toxic_time.update({i:2 for i in spread})
                    d['spread_targets'] = spread
                    d['automatic_spread'] = True
        elif lifecycle and kind=='target_action_end':
            _shape(e,common+('target_id','action_id','attack','tick_order','candidates'))
            target, action = _id(e['target_id']), _id(e['action_id'])
            if target in dead:
                raise ValueError('사망 대상 행동 종료 금지')
            _unique(seen,('target_action_end',target,action))
            order = e['tick_order']
            if order not in ('tick_first','grant_first'):
                raise ValueError('명시적 틱 순서 가설 필요')
            before = acid.get(target,0)
            after = min(acid_cap,before+int(target in toxic))
            if target in toxic:
                acid[target] = after
                acid_time[target] = 2
            stacks = before if order=='tick_first' else after
            attack = e['attack']
            if (stacks>0)!=(attack is not None):
                raise ValueError('틱 발생과 참조 공격력 입력 불일치')
            basis = None if not stacks else _basis(_amount(attack,'참조 공격력',True),120*stacks,None)
            candidates = e['candidates']
            if type(candidates) is not list or len(candidates)>64:
                raise ValueError('행동 종료 전파 후보 목록 필요')
            spread = []
            if target in toxic and rank>=1:
                distances = {}
                for c in candidates:
                    _shape(c,('target_id','distance'))
                    cid = _id(c['target_id'])
                    dist = _int(c['distance'],0,1000000,'거리')
                    if cid in distances or (cid==target)!=(dist==0) or cid in dead:
                        raise ValueError('전파 중심 또는 중복/사망 대상 오류')
                    distances[cid] = dist
                if target not in distances:
                    raise ValueError('전파 중심 명시 필요')
                spread = sorted(i for i,dist in distances.items() if dist<=(4 if rank>=5 else 3) and i not in toxic)
                toxic.update(spread)
                toxic_time.update({i:2 for i in spread})
            elif candidates:
                raise ValueError('행동 종료 전파 조건 불충족')
            d = dict(target_id=target,action_id=action,stacks_before=before,stacks_after=after,
                     tick_order=order,tick_stacks=stacks,tick_model=basis,spread_targets=spread,
                     candidate_completeness_confirmed=False)
        elif lifecycle and kind=='duration_step':
            _shape(e,common+('target_id','boundary_id'))
            target, boundary = _id(e['target_id']), _id(e['boundary_id'])
            if target in dead:
                raise ValueError('사망 대상 수명 경계 금지')
            _unique(seen,('duration_step',target,boundary))
            expired = []
            before = dict(acid=acid_time.get(target,0),toxic=toxic_time.get(target,0))
            for effect,times in (('acid',acid_time),('toxic',toxic_time)):
                if target not in times:
                    continue
                times[target] -= 1
                if times[target]==0:
                    del times[target]
                    expired.append(effect)
                    if effect=='acid':
                        acid.pop(target)
                    else:
                        toxic.remove(target)
            d = dict(target_id=target,boundary_id=boundary,duration_before=before,
                     duration_after=dict(acid=acid_time.get(target,0),toxic=toxic_time.get(target,0)),expired=expired)
        elif kind=='remove':
            _shape(e,common+('target_id','effect','reason'))
            target = _id(e['target_id'])
            if lifecycle and e['reason']=='expired':
                raise ValueError('자동 수명 모드의 수동 만료 금지')
            if e['effect']=='acid' and target in acid and e['reason']=='expired':
                acid.pop(target)
                acid_time.pop(target,None)
            elif e['effect']=='toxic' and target in toxic and e['reason'] in ('expired','purified'):
                toxic.remove(target)
                toxic_time.pop(target,None)
            else:
                raise ValueError('활성 효과 제거 또는 정화 조건 오류')
            d = dict(target_id=target,effect=e['effect'],reason=e['reason'])
        elif kind=='provider_death':
            _shape(e,common)
            acid.clear()
            toxic.clear()
            acid_time.clear()
            toxic_time.clear()
            provider_alive = False
            d = dict(all_provider_debuffs_cleared=True)
        else:
            raise ValueError('검토되지 않은 산성 관측')
        rows.append(dict(event=kind,occurrence=e['occurrence'],detail=d))
    result = dict(events=rows,acid_cap=acid_cap,toxic_buff_id=toxic_buff,acid_stacks=acid,
                toxic_targets=sorted(toxic),provider_alive=provider_alive,automatic_activation=False,
                damage_scoring=False,raw_operand_mapping_confirmed=False)

    if lifecycle:
        result['lifecycle'] = dict(acid_remaining=acid_time,toxic_remaining=toxic_time,
                                   boundary_policy='explicit_target_duration_step',
                                   actual_timing_confirmed=False)
    return result
