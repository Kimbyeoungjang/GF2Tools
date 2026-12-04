"""Explicit strong-acid boundary ledger; nominal tick basis is not HP damage."""
from fractions import Fraction

from .acid_matrix_death_chain import death_chain_snapshot
from .receipts import _bool, _int, _shape
from .acid_matrix_target_modifiers import configure_target_modifiers, configure_nominal_defense
from .acid_matrix_tick_damage import configure_tick_damage, validate_tick_targets, apply_tick_damage, resolve_tick_area


def configure_lifecycle(cfg, states, checkpoint, steps, rank, *, spatial=False):
    cap = 10 if rank < 2 else 15
    combined = isinstance(cfg,dict) and 'toxic_lifecycle' in cfg
    damage = combined and 'tick_damage' in cfg
    removal = combined and 'effect_removal' in cfg
    if removal:
        _shape(cfg['effect_removal'], ('assume_toxic_cleansable',))
        _bool(cfg['effect_removal']['assume_toxic_cleansable'])
    _shape(cfg, ('initial_stacks','boundaries','assume_no_other_stack_changes',
                 'assume_hit_grants_before_thresholds','assume_new_own_grant_one',
                 'assume_explicit_enemy_boundaries_complete','assume_threshold_refresh',
                 'assume_provider_alive') + (('toxic_lifecycle',) if combined else ()) +
                 (('target_modifiers',) if combined and 'target_modifiers' in cfg else ()) +
                 (('defense_research',) if combined and 'defense_research' in cfg else ()) +
                 (('tick_damage',) if damage else ()) + (('effect_removal',) if removal else ()))
    if any(cfg[k] is not True for k in cfg if k.startswith('assume_')):
        raise ValueError('강산 수명 명시적 격리 가정 필요')
    rows = cfg['initial_stacks']
    if type(rows) is not list or len(rows)>len(states):
        raise ValueError('강산 초기 수명 목록 필요')
    initial = {}
    for row in rows:
        _shape(row, ('target_id','stacks','duration'))
        tid = _int(row['target_id'],1,1000000,'강산 대상')
        if tid in initial or tid not in states or not states[tid]['hp']:
            raise ValueError('강산 초기 대상 중복 또는 비생존')
        initial[tid] = (_int(row['stacks'],1,cap,'강산 스택'),_int(row['duration'],1,2,'강산 수명'))
    boundaries = cfg['boundaries']
    if type(boundaries) is not list or len(boundaries)>64:
        raise ValueError('강산 경계 최대 64개')
    last = max(a['turn'] for a,_ in steps)
    events, seen, prior = [],set(),checkpoint[0]
    provider_death_seen = False
    for row in boundaries:
        kind = row.get('event') if isinstance(row,dict) else None
        if removal and kind in ('provider_death','cleanse','effect_remove'):
            fields = ('event','before_turn','boundary_id')
            _shape(row, fields if kind=='provider_death' else fields+('target_id','effect'))
            turn = _int(row['before_turn'],checkpoint[0]+1,last,'효과 제거 경계 턴')
            bid = _int(row['boundary_id'],1,1000000,'효과 제거 경계 ID')
            tid = None if kind=='provider_death' else _int(row['target_id'],1,1000000,'효과 제거 대상')
            key = kind,tid,bid
            if turn<prior or key in seen or (tid is not None and tid not in states):
                raise ValueError('효과 제거 경계 순서/대상/중복 오류')
            if kind=='provider_death':
                if provider_death_seen:
                    raise ValueError('부여자 사망 중복')
                provider_death_seen = True
            elif row['effect'] not in ('strong_acid','toxic'):
                raise ValueError('효과 제거 종류 오류')
            prior = turn
            seen.add(key)
            events.append(dict(row))
            continue
        if kind not in ('target_action_end','duration_step'):
            raise ValueError('강산 경계 유형 오류')
        area = combined and kind=='target_action_end' and 'tick_target_ids' in row
        radius = combined and kind=='target_action_end' and 'tick_radius' in row
        if radius and (not spatial or area):
            raise ValueError('강산 틱 반경에는 좌표 모드 및 단일 범위 규칙 필요')
        if radius:
            _int(row['tick_radius'],0,254,'강산 틱 연구 반경')
        if damage and kind=='target_action_end' and not (area or radius):
            raise ValueError('강산 피해 가설에는 명시 범위 대상 필요')
        _shape(row, ('event','before_turn','target_id','boundary_id')+(('attack','tick_order') if combined and kind=='target_action_end' else ('attack',) if kind=='target_action_end' else ()) + (('tick_target_ids',) if area else ('tick_radius',) if radius else ()) + (('tick_damage_factors',) if damage and (area or radius) else ()))
        turn = _int(row['before_turn'],checkpoint[0]+1,last,'강산 경계 턴')
        tid = _int(row['target_id'],1,1000000,'강산 경계 대상')
        bid = _int(row['boundary_id'],1,1000000,'강산 경계 ID')
        key = kind,tid,bid
        if turn<prior or tid not in states or key in seen:
            raise ValueError('강산 경계 순서/대상/중복 오류')
        prior=turn
        seen.add(key)
        if kind=='target_action_end':
            _int(row['attack'],1,10**9,'강산 명목 참조 공격력')
            if combined and row['tick_order'] not in ('tick_first','grant_first'):
                raise ValueError('독성 침투와 강산 틱 순서 가설 필요')
        if area:
            targets = row['tick_target_ids']
            if (type(targets) is not list or len(targets)>len(states) or
                    any(type(i) is not int or i not in states for i in targets) or len(set(targets))!=len(targets)):
                raise ValueError('강산 범위 명목 대상 중복 또는 미등록')
        if damage and (area or radius):
            validate_tick_targets(row,states if radius else None)
        events.append(dict(row, tick_target_ids=list(row['tick_target_ids'])) if area else dict(row))
    result = dict(initial_stacks=initial,cap=cap,nominal_duration=2,existing_hit_gain=1 if rank<2 else 2,threshold_grants=rank>=2,lifecycle=True,boundaries=events)
    if combined:
        toxic = cfg['toxic_lifecycle']
        _shape(toxic, ('initial_durations','assume_branch_manhattan_distances' if spatial else 'assume_static_distances','assume_death_spread_refresh','assume_no_other_toxic_changes'))
        if any(toxic[k] is not True for k in toxic if k.startswith('assume_')):
            raise ValueError('독성 침투 격리 가정 필요')
        rows = toxic['initial_durations']
        if type(rows) is not list or len(rows)>len(states):
            raise ValueError('독성 초기 수명 목록 필요')
        initial_toxic = {}
        for row in rows:
            _shape(row, ('target_id','duration'))
            tid = _int(row['target_id'],1,1000000,'독성 대상')
            if tid in initial_toxic or tid not in states or not states[tid]['hp']:
                raise ValueError('독성 초기 대상 중복 또는 비생존')
            initial_toxic[tid] = _int(row['duration'],1,2,'독성 수명')
        result['toxic_lifecycle'] = dict(initial_durations=initial_toxic)
        if 'target_modifiers' in cfg:
            result['target_modifiers'] = configure_target_modifiers(cfg['target_modifiers'])
        if 'defense_research' in cfg:
            if 'target_modifiers' in cfg:
                raise ValueError('독립 방어 가설과 독성 피해 보정 중복 불가')
            result['defense_research'] = configure_nominal_defense(cfg['defense_research'], rank)
    if removal:
        result['effect_removal'] = dict(cfg['effect_removal'])
    if damage:
        result['tick_damage'] = configure_tick_damage(cfg['tick_damage'])
    return result


def stack_counts(acid):
    return {tid:n for tid,(n,_) in acid.items()}


def durations(acid):
    return {tid:d for tid,(_,d) in acid.items()}


def advance_lifecycle(cfg, acid, states, previous_turn, turn, tick_bonus=0):
    current = dict(acid)
    receipts = []
    for event in cfg['boundaries']:
        if not previous_turn<event['before_turn']<=turn:
            continue
        tid = event['target_id']
        before = current.get(tid,(0,0))
        after = before
        basis = None
        if not states[tid]['hp']:
            status = 'target_dead'
            current.pop(tid,None)
            after = (0,0)
        elif not before[0]:
            status = 'inactive'
        elif event['event']=='duration_step':
            status = 'expired' if before[1]==1 else 'decremented'
            after = (before[0],before[1]-1) if before[1]>1 else (0,0)
            if after[0]:
                current[tid]=after
            else:
                current.pop(tid)
        else:
            status = 'nominal_tick'
            basis = str(Fraction(event['attack']*(120+tick_bonus)*before[0],1000))
        receipts.append(dict(event,status=status,stacks_before=before[0],duration_before=before[1],
            stacks_after=after[0],duration_after=after[1],nominal_tick_basis=basis,actual_damage_applied=False))
    return current,receipts


def refresh_lifecycle(cfg, acid, counts, grants):
    refreshed = {e['target_id'] for e in grants}
    return {tid:(n,cfg['nominal_duration'] if tid in refreshed else acid[tid][1]) for tid,n in counts.items()}


def validate_combined_lifecycle(cfg, chain, rank, klukai_rank):
    """Reuse the validated complete geometry and one authoritative toxic roster."""
    if chain is None or not chain['provider_alive'] or rank != klukai_rank:
        raise ValueError('독성 수명에는 동일 돌파의 생존 부여자 사망 연쇄 설정 필요')
    if set(cfg['toxic_lifecycle']['initial_durations']) != set(chain['active_toxic_ids']):
        raise ValueError('독성 수명과 사망 연쇄 초기 대상 불일치')


def provider_alive_at(cfg, turn):
    """Declared irreversible death; determined by turn, never by enemy HP."""
    return not any(e['event']=='provider_death' and e['before_turn']<=turn for e in cfg['boundaries'])


def _remove_effect(event, cfg, current, active, states, alive):
    """Only explicit removal events. Cleanse immunity is not a forced removal."""
    before_acid, before_toxic = dict(current), dict(active)
    kind = event['event']
    if kind=='provider_death':
        current.clear()
        active.clear()
        status = 'provider_dead_effects_removed'
    else:
        tid, effect = event['target_id'],event['effect']
        ledger = current if effect=='strong_acid' else active
        if not states[tid]['hp']:
            status = 'target_dead'
            current.pop(tid,None)
            active.pop(tid,None)
        elif not alive:
            status = 'provider_dead'
        elif tid not in ledger:
            status = 'inactive'
        elif kind=='cleanse' and (effect=='strong_acid' or not cfg['effect_removal']['assume_toxic_cleansable']):
            status = 'cleanse_blocked'
        else:
            ledger.pop(tid)
            status = 'cleansed' if kind=='cleanse' else 'explicitly_removed'
    return dict(event,status=status,provider_alive_before=alive,provider_alive_after=alive and kind!='provider_death',
                removed_strong_acid_target_ids=sorted(set(before_acid)-set(current)),
                removed_toxic_target_ids=sorted(set(before_toxic)-set(active)),
                strong_acid_before=before_acid,strong_acid_after=dict(current),
                toxic_before=before_toxic,toxic_after=dict(active),nominal_tick_basis=None,
                nominal_tick_target_bases=[],actual_damage_applied=False,toxic_action_grant=False,
                toxic_spread_target_ids=[],actual_removal_execution_confirmed=False)


def advance_combined_lifecycle(cfg, acid, toxic, states, previous_turn, turn, chain, rank, tick_bonus=0, *, decisions=None):
    """One ordered ledger; only opt-in conditional ticks change supplied HP."""
    current, active = dict(acid), dict(toxic)
    alive = provider_alive_at(cfg,previous_turn)
    geo = {tuple(sorted((r['a'],r['b']))):r['distance'] for r in chain['distances']}
    radius = 4 if rank>=5 else 3
    receipts = []
    for event in cfg['boundaries']:
        if not previous_turn < event['before_turn'] <= turn:
            continue
        if event['event'] in ('provider_death','cleanse','effect_remove'):
            receipt = _remove_effect(event,cfg,current,active,states,alive)
            alive = receipt['provider_alive_after']
            receipts.append(receipt)
            continue
        tid = event['target_id']
        old_acid = current.get(tid,(0,0))
        old_toxic = active.get(tid,0)
        grants = []
        if not states[tid]['hp']:
            active.pop(tid,None)
        elif event['event']=='duration_step':
            if old_toxic>1:
                active[tid] = old_toxic-1
            else:
                active.pop(tid,None)
        def grant():
            if not alive or not old_toxic or not states[tid]['hp']:
                return
            current[tid] = (min(cfg['cap'],current.get(tid,(0,0))[0]+1),cfg['nominal_duration'])
            if rank==0:
                return
            for i,v in sorted(states.items()):
                if i!=tid and v['hp'] and i not in active and geo[tuple(sorted((tid,i)))]<=radius:
                    active[i]=2
                    grants.append(i)
        action_end = event['event']=='target_action_end'
        if action_end and event['tick_order']=='grant_first':
            grant()
        event = resolve_tick_area(event,states,chain)
        current, rows = advance_lifecycle(dict(boundaries=[event]),current,states,previous_turn,turn,tick_bonus)
        receipt = rows[0]
        if 'tick_target_ids' in receipt:
            receipt['tick_target_ids'] = list(receipt['tick_target_ids'])
        if action_end and tick_bonus:
            receipt['leap_tick_bonus_permille_per_stack'] = tick_bonus
        tick_stacks = receipt['stacks_before'] if action_end else None
        nominal_targets = ([dict(target_id=i,basis=receipt['nominal_tick_basis'])
            for i in event['tick_target_ids'] if states[i]['hp']] if 'tick_target_ids' in event else None) if receipt['nominal_tick_basis'] is not None else []
        damage_enabled = 'tick_damage' in cfg and action_end and alive
        if damage_enabled:
            receipt.update(apply_tick_damage(event,receipt['nominal_tick_basis'],states,active,death_chain_snapshot(chain,current,'enemy_tick_boundary'),rank,decisions=decisions))
            current = {i:v for i,v in current.items() if states[i]['hp']}
        granted = bool(alive and action_end and old_toxic and (event['tick_order']=='grant_first' or states[tid]['hp']))
        # In grant-first mode the grant already happened, even if its source died.
        if action_end and event['tick_order']=='tick_first' and receipt.get('conditional_tick_complete',True):
            grant()
        elif action_end and event['tick_order']=='tick_first':
            granted = False
        final_acid = current.get(tid,(0,0))
        receipt.update(stacks_before=old_acid[0],duration_before=old_acid[1],
            stacks_after=final_acid[0],duration_after=final_acid[1],
            tick_stacks=tick_stacks,
            toxic_duration_before=old_toxic,toxic_duration_after=active.get(tid,0),
            toxic_action_grant=granted,
            toxic_spread_target_ids=grants)
        if chain.get('distance_mode')=='branch_manhattan':
            receipt['toxic_distance_mode'] = 'branch_manhattan'
            receipt['toxic_distance_snapshot'] = chain['distances']
        receipt['nominal_tick_target_bases'] = nominal_targets
        if 'effect_removal' in cfg:
            receipt['provider_alive_after'] = alive
            if not alive and receipt['status']!='target_dead':
                receipt['status'] = 'provider_dead'
        receipts.append(receipt)
        if not receipt.get('conditional_tick_complete',True):
            break
    return current, tuple(sorted(active.items())), receipts


def refresh_toxic_after_action(toxic, leaf):
    """Refresh surviving recipients of completed death spreads, not forced bursts."""
    active = dict(toxic)
    for action in leaf['actions']:
        for tid in action.get('toxic_cast',{}).get('granted_target_ids',()):
            active[tid]=2
    for report in leaf['death_chains']:
        for burst in report['bursts']:
            for tid in burst['targets']:
                active[tid]=2
    return tuple(sorted((i,active[i]) for i in leaf['projected_active_toxic_ids']))
