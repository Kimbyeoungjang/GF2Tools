"""Shared Klukai key loadout, explicit cooldown and one-use recast receipts."""
from .klukai_chain import chain_observations
from .klukai_resources import drift_observations, resource_observations
from .receipts import _shape, _int, _bool, _events


def _number(value):
    return _int(value, 1, 1000000, '발생 번호')


def _imprint_hit(e, ready, area):
    consumed = _bool(e['imprint_consumed'])
    observed = _int(e['observed_imprint_bonus_percent'], 0, 100, '각인 피해 증가')
    nominal = 10 if ready and area else 0
    if consumed and not ready:
        raise ValueError('준비되지 않은 각인 소비')
    return dict(imprint_ready_before=ready, nominal_imprint_bonus_percent=nominal,
                observed_imprint_bonus_percent=observed, imprint_error=observed-nominal,
                imprint_consumed=consumed, imprint_ready_after=ready and not consumed,
                raw_trigger_mapping_confirmed=False, included_in_damage=False)


def key_cycle_observations(module, allowed, state, rank):
    """Reuse the chain and resource contracts without inferring damage or actions."""
    _shape(state, ('chain','initial_counter','initial_cooldown','events'))
    chain = chain_observations(module, allowed, state['chain'], rank)
    keys = state['chain']['keys']
    counter = _int(state['initial_counter'],0,2,'초기 누적 기록')
    cooldown = _int(state['initial_cooldown'],0,64,'초기 쿨타임')
    events = list(_events(state['events']))
    chain_rows = chain['events']
    if len({e['occurrence'] for e in events+chain_rows})!=len(events)+len(chain_rows):
        raise ValueError('공통 발생 번호 중복')
    death = next((e['occurrence'] for e in chain_rows if e['event']=='provider_death'),None)
    alive_targets = {r['target_id'] for r in state['chain']['targets']}
    chain_index = 0
    ready, token, turn = False, None, 0
    rows, used, actions, cast_sources, attacked_turns = [], set(), set(), set(), set()
    casts = {}
    extended = 'passive_initial' in state['chain']
    basic_occurrences = {r['occurrence'] for r in chain_rows if r['event'] == 'basic_attack'}
    checkpoint = dict(alive_ids=sorted(alive_targets),
                      acid_ids=sorted(r['target_id'] for r in state['chain']['targets'] if r['acid_stacks']),
                      toxic_ids=sorted(r['target_id'] for r in state['chain']['targets'] if r['toxic_active']))
    cast_checkpoints = {}
    common = ('event','occurrence','isolated_observed','turn')
    for e in events:
        n, kind = e['occurrence'], e.get('event')
        if e.get('isolated_observed') is not True or (death is not None and n>death):
            raise ValueError('생존 부여자의 격리 관측 필요')
        while chain_index<len(chain_rows) and chain_rows[chain_index]['occurrence']<n:
            row = chain_rows[chain_index]
            d = row['detail']
            if row['event']=='precision_attack':
                if token is not None or cooldown!=d['cooldown_before']:
                    raise ValueError('정밀 폭진 쿨타임 또는 재시전 권한 불일치')
                cooldown = d['cooldown_after']
            if extended:
                checkpoint = row['target_checkpoint_after']
                alive_targets = set(checkpoint['alive_ids'])
            elif row['event']=='external_loss' and d['killed']:
                alive_targets.discard(d['target_id'])
            elif row['event']=='burst':
                alive_targets.difference_update(h['target_id'] for h in d['observed_hits'] if h['killed'])
            chain_index += 1
        current_turn = _int(e.get('turn'),max(1,turn),1000000,'턴')
        if token is not None and current_turn!=turn:
            raise ValueError('이전 턴 재시전 권한 종료 필요')
        turn = current_turn
        if kind=='resource':
            _shape(e,common+('trigger','source_id','observed_gain','counter_after','cooldown_after','enemy_count'))
            trigger = e['trigger']
            source = _number(e['source_id'])
            if not isinstance(trigger,str) or (trigger,source) in used:
                raise ValueError('지수 원인 중복 또는 오류')
            if trigger == 'own_active_damage' and source in basic_occurrences:
                raise ValueError('일반공격은 액티브 피해 자원 원인이 아님')
            if trigger=='single_enemy_turn_start':
                if _int(e['enemy_count'],1,64,'생존 적 수')!=1 or len(alive_targets)!=1 or ('single_enemy_turn',turn) in used or turn in attacked_turns:
                    raise ValueError('턴 시작 단일 적 조건 필요')
                used.add(('single_enemy_turn',turn))
            elif e['enemy_count'] is not None:
                raise ValueError('단일 적 조건 외 적 수 입력 불가')
            used.add((trigger,source))
            item = {k:e[k] for k in ('occurrence','isolated_observed','source_id','observed_gain','counter_after','cooldown_after')}
            item['event'] = trigger
            result = resource_observations(module, allowed, dict(keys=[k for k in keys if k in (205201,205204)],
                initial_counter=counter,initial_cooldown=cooldown,events=[item]),rank)
            detail = result['events'][0]
            detail['single_enemy_acid_grant_candidate'] = trigger=='single_enemy_turn_start'
            detail['single_enemy_target_id_candidate'] = next(iter(alive_targets)) if trigger=='single_enemy_turn_start' else None
            detail['source_identity_confirmed'] = False
            counter, cooldown = result['final_counter'], result['final_cooldown']
        elif kind=='imprint_turn_start':
            _shape(e,common+('points','point_cap','prepared_observed'))
            cap = _int(e['point_cap'],1,64,'지수 상한')
            points = _int(e['points'],0,cap,'지수')
            if ('imprint_turn',turn) in used or turn in attacked_turns:
                raise ValueError('동일 턴 각인 중복 관측')
            used.add(('imprint_turn',turn))
            observed = _bool(e['prepared_observed'])
            nominal = 901052 in keys and points==cap
            if observed and 901052 not in keys:
                raise ValueError('각인 장착 필요')
            detail = dict(nominal_preparation=nominal,observed_preparation=observed,
                          preparation_matches=nominal==observed,imprint_ready_before=ready)
            ready = ready or observed
            detail['imprint_ready_after'] = ready
        elif kind=='imprint_remove':
            _shape(e,common)
            if not ready:
                raise ValueError('활성 각인 필요')
            ready = False
            detail = dict(imprint_ready_after=False,automatic_expiry=False)
        elif kind=='imprint_attack':
            _shape(e,common+('source_id','skill_id','area_observed','imprint_consumed','observed_imprint_bonus_percent'))
            source = _number(e['source_id'])
            sid = _int(e['skill_id'],1,10**10,'스킬 ID')
            if token is not None or source in cast_sources or sid not in allowed or sid not in (10520501,10520502,10520701,10520702,10520703):
                raise ValueError('독립 액티브 공격 출처 필요')
            cast_sources.add(source)
            attacked_turns.add(turn)
            detail = _imprint_hit(e,ready,_bool(e['area_observed']))
            detail['source_identity_confirmed'] = False
            ready = detail['imprint_ready_after']
        elif kind=='cooldown_observation':
            _shape(e,common+('cooldown_before','cooldown_after'))
            before = _int(e['cooldown_before'],0,64,'이전 쿨타임')
            after = _int(e['cooldown_after'],0,before,'관측 감소 이후')
            if before!=cooldown:
                raise ValueError('쿨타임 연속성 불일치')
            detail = dict(cooldown_before=before,cooldown_after=after,reason_confirmed=False)
            cooldown = after
        elif kind=='drift_cast':
            _shape(e,common+('action_id','skill_id','hit_count','kill_count','boss_hit','hit_list_complete',
                'recast_of','recast_permission_observed','cooldown_before','cooldown_after','imprint_consumed','observed_imprint_bonus_percent'))
            action = _number(e['action_id'])
            before = _int(e['cooldown_before'],0,64,'시전 전 쿨타임')
            after = _int(e['cooldown_after'],0,64,'시전 후 쿨타임')
            permission = _bool(e['recast_permission_observed'])
            complete = _bool(e['hit_list_complete'])
            recast = e['recast_of'] is not None
            if _int(e['hit_count'],0,64,'명중 수')>len(alive_targets):
                raise ValueError('생존 적 명단을 초과한 명중 수')
            if before!=cooldown or n in cast_sources:
                raise ValueError('시전 쿨타임 또는 출처 불일치')
            if recast:
                if token!=(_number(e['recast_of']),action) or not permission:
                    raise ValueError('동일 행동의 재시전 권한 관측 필요')
                token = None
            elif token is not None or action in actions or before!=0 or permission:
                raise ValueError('일반 시전 준비 또는 이전 권한 종료 필요')
            else:
                actions.add(action)
            cast_sources.add(n)
            attacked_turns.add(turn)
            detail = drift_observations(module,allowed,dict(keys=[k for k in keys if k in (205202,205205)],
                skill_id=e['skill_id'],hit_count=e['hit_count'],kill_count=e['kill_count'],boss_hit=e['boss_hit'],recast_used=recast),rank)
            # Partial hit lists can prove a positive threshold but not single-target or full damage bonuses.
            if not complete:
                detail['single_target_key_bonus_percent'] = None
                detail['hit_count_bonus_percent'] = None
            if detail['recast_eligible']:
                token = (n,action)
            detail.update(_imprint_hit(e,ready,True))
            ready = detail['imprint_ready_after']
            detail.update(action_id=action,recast_of=e['recast_of'],hit_list_declared_complete=complete,
                          hit_count=e['hit_count'],kill_count=e['kill_count'],boss_hit=e['boss_hit'],
                          cooldown_before=before,cooldown_after=after,recast_available=token is not None,
                          hit_target_identity_confirmed=False,
                          fieldwide_acid_toxic_trigger_candidate=rank==6,automatic_fieldwide_activation=False)
            casts[n] = e['skill_id']
            if extended:
                cast_checkpoints[n] = checkpoint
            cooldown = after
        elif kind=='close_recast':
            _shape(e,common+('cast_occurrence','action_id'))
            if token!=(_number(e['cast_occurrence']),_number(e['action_id'])):
                raise ValueError('종료할 재시전 권한 불일치')
            token = None
            detail = dict(recast_available=False)
        else:
            raise ValueError('검토되지 않은 클루카이 키 사이클 관측')
        rows.append(dict(event=kind,occurrence=n,turn=turn,detail=detail,
                         clock_after=dict(counter=counter,cooldown=cooldown,imprint_ready=ready,recast_pending=token is not None)))
    for row in chain_rows[chain_index:]:
        if row['event']=='precision_attack':
            d = row['detail']
            if token is not None or cooldown!=d['cooldown_before']:
                raise ValueError('정밀 폭진 쿨타임 또는 재시전 권한 불일치')
            cooldown = d['cooldown_after']
    linked_bursts = []
    for row in chain_rows:
        d = row['detail']
        if row['event']=='burst' and d['trigger']=='forced' and d['skill_id'] in (10520403,10520413):
            source = d['source_id']
            if source>=row['occurrence'] or casts.get(source)!=d['skill_id']:
                raise ValueError('6돌 결전기 강제 폭발 원인 시전 필요')
            linked_bursts.append(dict(cast_occurrence=source,burst_occurrence=row['occurrence'],target_id=d['target_id']))
    fieldwide = []
    direct_links = []
    if extended:
        cast_rows = {e['occurrence']:e for e in events if e['event']=='drift_cast'}
        for row in chain_rows:
            d = row['detail']
            kind = row['event']
            if kind in ('precision_attack', 'basic_attack') and d['source_id'] in casts:
                raise ValueError('일반/정밀 공격과 결전기 출처 충돌')
            if kind=='direct_attack' and (d['source_id'] in casts or d['skill_id'] in (10520401,10520402,10520403,10520411,10520412,10520413)):
                source = d['source_id']
                if source not in casts or source>=row['occurrence'] or casts[source]!=d['skill_id']:
                    raise ValueError('결전기 직접 피해 원인 시전 필요')
                cast = cast_rows[source]
                hits = d['observed_hits']
                killed = sum(h['killed'] for h in hits)
                if len(hits)>cast['hit_count'] or killed>cast['kill_count'] or (cast['hit_list_complete'] and (len(hits)!=cast['hit_count'] or killed!=cast['kill_count'])):
                    raise ValueError('결전기 명중/처치 관측 불일치')
                if not {h['target_id'] for h in hits}<=set(cast_checkpoints[source]['alive_ids']):
                    raise ValueError('시전 당시 생존 대상 필요')
                direct_links.append(dict(cast_occurrence=source,attack_occurrence=row['occurrence'],target_ids=sorted(h['target_id'] for h in hits),
                                         declared_hit_count_matches=len(hits)==cast['hit_count'],boss_identity_confirmed=False))
            elif kind=='acid_tick' and d['trigger']=='fieldwide':
                source = d['source_id']
                if rank!=6 or source not in casts or source>=row['occurrence']:
                    raise ValueError('6돌 결전기 강산 주입 원인 시전 필요')
            else:
                continue
            if any(source<n<row['occurrence'] for n in casts):
                raise ValueError('다음 결전기 이후 이전 시전 관측 연결 불가')
        for link in linked_bursts:
            if any(link['cast_occurrence']<n<link['burst_occurrence'] for n in casts):
                raise ValueError('다음 결전기 이후 이전 폭발 연결 불가')
        if rank==6:
            for source, checkpoint in sorted(cast_checkpoints.items()):
                ticks = {r['detail']['target_id'] for r in chain_rows if r['event']=='acid_tick' and r['detail']['trigger']=='fieldwide' and r['detail']['source_id']==source}
                bursts = {r['target_id'] for r in linked_bursts if r['cast_occurrence']==source}
                acid = set(checkpoint['acid_ids'])
                toxic = set(checkpoint['toxic_ids'])
                fieldwide.append(dict(cast_occurrence=source,precast_acid_ids=sorted(acid),precast_toxic_ids=sorted(toxic),
                                      observed_acid_tick_ids=sorted(ticks),observed_forced_burst_ids=sorted(bursts),
                                      precast_acid_without_tick=sorted(acid-ticks),precast_toxic_without_burst=sorted(toxic-bursts),
                                      newly_observed_tick_ids=sorted(ticks-acid),newly_observed_burst_ids=sorted(bursts-toxic),
                                      activation_snapshot_confirmed=False,coverage_confirmed=False))
    if death is not None:
        ready, token = False, None
    result = dict(chain=chain,events=rows,linked_drift_bursts=linked_bursts,final_counter=counter,final_cooldown=cooldown,
                imprint_ready=ready,pending_recast=None if token is None else dict(cast_occurrence=token[0],action_id=token[1]),
                automatic_recast=False,damage_scoring=False,unified_absolute_resource_confirmed=False)
    if extended:
        result.update(fieldwide_observation_comparison=fieldwide,linked_drift_direct_attacks=direct_links)
    return result
