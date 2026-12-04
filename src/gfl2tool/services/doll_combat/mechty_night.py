"""Opt-in scheduled No Dream Good Night, isolated allied vital ledger."""
from .receipts import _shape, _int
from .acid_matrix_ultimate_area import position_areas, footprint_distance, _tile
from .mechty_area import DREAM_BURST, acid_tile_cast
from .acid_matrix_movement import reachable_walks
from .mechty_grenade import configure_grenades


def configure_night(raw, cfg, options, units, checkpoint, action_limit, geometry=None):
    _shape(raw, ('casts','initial_vitals','initial_self_debuff_ids','cooldown','initial_cooldown',
                 'assume_floor_healing','assume_lowest_absolute_hp_other_ally','assume_no_incoming_damage',
                 'assume_cast_before_turn_actions_no_movement','assume_round_tick','assume_all_self_debuffs_removable') + tuple(k for k in ('damage_buffs','sleepwalking') if isinstance(raw,dict) and k in raw))
    if any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('꿈 없이 좋은 밤 연구 가정 필요')
    rows=raw['initial_vitals']
    if type(rows) is not list or len(rows)!=len(units):
        raise ValueError('전체 아군 생존 상태 필요')
    vitals={}
    for row in rows:
        _shape(row, ('doll_id','max_hp','hp','stability_cap','stability'))
        did=_int(row['doll_id'],1,1000000,'아군 ID')
        if did not in units or did in vitals:
            raise ValueError('아군 생존 상태 중복 또는 미등록')
        cap=_int(row['max_hp'],1,10**9,'최대 체력')
        sc=_int(row['stability_cap'],0,1000000,'최대 안정')
        vitals[did]=(cap,_int(row['hp'],1,cap,'생존 아군 체력'),sc,_int(row['stability'],0,sc,'아군 안정'))
    debuffs=raw['initial_self_debuff_ids']
    if type(debuffs) is not list or len(debuffs)>64 or any(type(x) is not int or not 1<=x<=10**10 for x in debuffs) or len(set(debuffs))!=len(debuffs):
        raise ValueError('미슈티 자체 디버프 목록 오류')
    cd=_int(raw['cooldown'],0,1000,'밤 쿨타임')
    initial_cd=_int(raw['initial_cooldown'],0,cd,'밤 초기 쿨타임')
    keys=cfg.get('fixed_keys',{}).get('keys',())
    key=205104 in keys
    if key and 'acid_tiles' not in cfg['dream_state']:
        raise ValueError('밤 산성 타일 원장 필요')
    expected=(10510702 if cfg['rank']>=3 else 10510701)+10*int(key)
    actions=[rows[0][0] for rows in options.values()]
    casts=raw['casts']
    cycles=cfg['dream_state'].get('cycle',{})
    if type(casts) is not list or len(casts)+len(actions)+len(cycles)>action_limit:
        raise ValueError('밤 포함 행동 제한 초과')
    result={}
    for row in casts:
        _shape(row, ('turn','skill_id','point_cost'))
        turn=_int(row['turn'],checkpoint[0]+1,1000000,'밤 예약 턴')
        scheduled=[a for a in actions if a['turn']==turn]
        if not scheduled or turn in result or turn in cycles or row['skill_id']!=expected:
            raise ValueError('밤 예약 턴/스킬/중복 오류')
        own=any(a['doll_id']==1051 for a in scheduled)
        if own and scheduled[0]['doll_id']!=1051:
            raise ValueError('밤 후속 공격은 턴 첫 직접 행동 필요')
        if own and any(a['skill_id'] not in DREAM_BURST|{10510102} for entries in options.values() for a,_ in entries if a['turn']==turn and a['doll_id']==1051):
            raise ValueError('밤 후속 공격 스킬 제한')
        result[turn]=(expected,_int(row['point_cost'],0,units[1051]['cap'],'밤 지수 비용'),own)
    initial=(tuple(sorted(vitals.items())),tuple(debuffs),initial_cd,0,0)
    enabled='damage_buffs' in raw
    if enabled:
        buffs=raw['damage_buffs']
        _shape(buffs, ('assume_operands_exclude_night_bonuses','assume_hit_damage_additive',
                       'assume_guardian_two_rounds_refresh','assume_guardian_each_range_support') +
               (('initial_guardian',) if 'initial_guardian' in buffs else ()))
        if any(v is not True for k,v in buffs.items() if k.startswith('assume_')):
            raise ValueError('꿀잠 세트/꿈속 수호자 연구 가정 필요')
        guardian = {}
        if 'initial_guardian' in buffs:
            initial_guardian = buffs['initial_guardian']
            _shape(initial_guardian, ('rows','assume_checkpoint_remaining_rounds'))
            if initial_guardian['assume_checkpoint_remaining_rounds'] is not True:
                raise ValueError('꿈속 수호자 체크포인트 가정 필요')
            rows = initial_guardian['rows']
            if type(rows) is not list or len(rows)>len(units):
                raise ValueError('꿈속 수호자 초기 대상 오류')
            for row in rows:
                _shape(row, ('doll_id','remaining'))
                did = _int(row['doll_id'],1,1000000,'꿈속 수호자 대상')
                if did not in units or did in guardian:
                    raise ValueError('꿈속 수호자 초기 대상 중복/미등록')
                guardian[did] = _int(row['remaining'],1,2,'꿈속 수호자 초기 잔여 턴')
        initial+=(tuple(sorted(guardian.items())),)
    leap = 'sleepwalking' in raw
    recovery = awakening = grenades = None
    combined_followup = False
    if leap:
        spec = raw['sleepwalking']
        _shape(spec, ('assume_active_through_horizon','assume_turn_start_after_resource_gain',
            'assume_operands_exclude_excitement','assume_excitement_one_round','assume_omit_action_end_effects')
            + tuple(k for k in ('action_end_recovery','awakening','assume_night_followup_after_turn_start') if k in spec))
        if not enabled or any(spec[k] is not True for k in ('assume_turn_start_after_resource_gain',
                'assume_operands_exclude_excitement','assume_excitement_one_round')):
            raise ValueError('몽유 턴 시작 연구 가정 및 피해 원장 필요')
        turns = sorted({a['turn'] for a in actions})
        if turns != list(range(checkpoint[0]+1, checkpoint[0]+1+len(turns))):
            raise ValueError('몽유 연구는 연속 턴 입력 필요')
        combined_followup = 'assume_night_followup_after_turn_start' in spec
        if cycles or (result and not combined_followup):
            raise ValueError('몽유 턴 시작 연구는 별도 유틸리티 예약과 병용 미지원')
        if combined_followup and (spec['assume_night_followup_after_turn_start'] is not True or not result or
                                  any(not cast[2] for cast in result.values())):
            raise ValueError('몽유 밤 병용은 명시 후속 공격 예약 필요')
        if spec['assume_omit_action_end_effects'] is not ('action_end_recovery' not in spec):
            raise ValueError('몽유 행동 종료 생략/회복 설정 불일치')
        if 'action_end_recovery' in spec:
            r = spec['action_end_recovery']
            _shape(r, ('effective_attack','assume_single_heal_after_declared_action','assume_omit_grenade_damage')+ (('grenades',) if 'grenades' in r else ()))
            if r['assume_single_heal_after_declared_action'] is not True or r['assume_omit_grenade_damage'] is not ('grenades' not in r):
                raise ValueError('몽유 회복 연구 가정 필요')
            recovery = _int(r['effective_attack'],0,10**9,'몽유 회복 공격력')
            if 'grenades' in r:
                grenades = configure_grenades(r['grenades'],geometry,cfg['rank'])
                if grenades['secondary_effects'].get('acid_tiles') and 'acid_tiles' not in cfg['dream_state']:
                    raise ValueError('유탄 산성 타일 원장 필요')
        if spec['assume_active_through_horizon'] is not ('awakening' not in spec):
            raise ValueError('몽유 유지/각성 설정 불일치')
        if 'awakening' in spec:
            a = spec['awakening']
            _shape(a, ('turn','skill_id','destination','assume_before_turn_start','assume_separate_five_cost_walk','assume_keep_existing_buffs'))
            if not geometry or any(a[k] is not True for k in a if k.startswith('assume_')):
                raise ValueError('각성 위치 연구 가정 필요')
            turn = _int(a['turn'],checkpoint[0]+1,1000000,'각성 턴')
            if turn not in turns or a['skill_id']!=105109089 or len(actions)+len(result)+len(cycles)+1>action_limit:
                raise ValueError('각성 예약 턴/스킬/행동 제한 오류')
            awakening = dict(turn=turn,destination=_tile(a['destination'],geometry['board_size']))
        initial += (0,)
        if awakening is not None or (grenades and grenades['carry_alternation']):
            initial += (True,)
        if grenades and grenades['carry_alternation']:
            initial += (grenades['first_kind'],)
    return dict(casts=result,cooldown=cd,key=key,rank=cfg['rank'],initial=initial,damage_buffs=enabled,
                sleepwalking=leap,action_end_recovery=recovery,awakening=awakening,grenades=grenades,
                combined_followup=combined_followup)


def night_tick(state, elapsed, cooldown_tick):
    v,d,cd,stacks,left=state[:5]
    left=max(0,left-elapsed)
    updated=(v,d,max(0,cd-elapsed*cooldown_tick),stacks if left else 0,left)
    if len(state)>5:
        updated+=(tuple((i,t-elapsed) for i,t in state[5] if t>elapsed),)
    if len(state)>6:
        updated += (0 if elapsed else state[6],)+state[7:]
    return updated


def night_receipt(state):
    v,d,cd,stacks,left=state[:5]
    result=dict(vitals={i:dict(max_hp=c,hp=h,stability_cap=sc,stability=s) for i,(c,h,sc,s) in v},
                self_debuff_ids=list(d),cooldown=cd,sweet_sleep_stacks=stacks,sweet_sleep_remaining=left,
                actual_recovery_confirmed=False)
    if len(state)>5:
        result.update(guardian_remaining=dict(state[5]),damage_buffs_research=True,
                      sweet_sleep_bonus_permille=stacks*100,actual_damage_application_confirmed=False)
    if len(state)>6:
        result.update(sleepwalking=sleepwalking_active(state),excitement_stacks=state[6],excitement_acid_bonus_permille=50*state[6],
                      leap_action_end_modeled=False)
    if len(state)>8:
        result['grenade_next_kind']=state[8] if sleepwalking_active(state) else None
    return result


def sleepwalking_turn_start(cfg, state, resources, turn):
    points,cds = resources[1051]
    v,d,cd,_,_,guardian = state[:6]
    removed = d[:points]
    cap = 2 if cfg['rank']<3 else 3
    updated = (v,d[len(removed):],cd,cap,2,guardian,min(999,points))+state[7:]
    after = dict(resources)
    after[1051] = (0,cds)
    return updated,after,dict(turn=turn,points_consumed=points,points_after=0,
        removed_self_debuff_ids=list(removed),recipient_ids=sorted(resources),
        before=night_receipt(state),after=night_receipt(updated),
        actual_timing_confirmed=False,action_end_effects_omitted=cfg.get('action_end_recovery') is None)


def sleepwalking_active(state):
    return len(state)>6 and (len(state)==7 or state[7])


def sleepwalking_recovery(state, attack):
    """One explicit recovery bundle; grenade damage and healing frequency unverified."""
    nominal = attack//10
    vitals = dict(state[0])
    heals = []
    for did,(cap,hp,sc,stability) in sorted(vitals.items()):
        after = min(cap,hp+nominal)
        stable = min(sc,stability+1)
        vitals[did] = (cap,after,sc,stable)
        heals.append(dict(doll_id=did,nominal_hp=nominal,applied_hp=after-hp,nominal_stability=1,applied_stability=stable-stability))
    updated = (tuple(sorted(vitals.items())),)+state[1:]
    return updated,dict(effective_attack=attack,heals=heals,nominal_grenade_count=state[3],
        grenade_display_reference=900244,grenade_damage_omitted=True,heal_frequency_confirmed=False,
        actual_recovery_confirmed=False)


def sleepwalking_awaken(state, position, targets, geometry, config):
    allies = dict(position[3])
    start = allies[1051]
    occupied = {t for i,area in position_areas(position).items() if targets[i]['hp'] for t in area}
    occupied.update(t for i,t in allies.items() if i!=1051)
    occupied.add(position[0])
    movement = dict(budget=5,costs=geometry.get('movement',{}).get('costs',{}))
    walk = next((w for t,w in reachable_walks(start,geometry['board_size'],geometry['blocked_tiles'],occupied,movement)
                 if t==config['destination']),None)
    receipt = dict(skill_id=105109089,turn=config['turn'],complete=walk is not None,
                   nominal_extra_movement=5,actual_timing_confirmed=False,actual_geometry_confirmed=False,
                   before=night_receipt(state),movement=walk)
    if walk is None:
        return position,dict(receipt,reason='awakening_destination_unreachable')
    allies[1051] = config['destination']
    updated = state[:7]+(False,)+state[8:]
    return position[:3]+(tuple(sorted(allies.items())),)+position[4:8]+(updated,),dict(receipt,after=night_receipt(updated))


def night_damage_terms(state, ref):
    """Only reviewed direct hits and range support; no fixed or secondary effect inputs."""
    if len(state)<=5:
        return 0,0
    sid=ref['skill_id']
    support=ref['hit_source']=='hypothetical_peritya_support'
    owner=ref.get('doll_id',sid//10000)
    sleep=state[3]*100 if owner==1051 and not support else 0
    guardian=300 if support and owner==1021 and sid in (102108011,102108031,102109081) and dict(state[5]).get(owner,0) else 0
    return sleep,guardian


def night_cast(cfg, state, dream, resources, cast, position, targets, geometry, turn, *, ownership=None):
    sid,cost,own=cast
    points,cds=resources[1051]
    v,d,cd,stacks,left=state[:5]
    receipt=dict(turn=turn,skill_id=sid,point_cost=cost,points_before=points,before=night_receipt(state))
    reason='insufficient_points' if points<cost else 'cooldown_active' if cd else 'extra_action_requires_dream' if own and not dream[0] else None
    if reason:
        return state,resources,position[7],dict(receipt,complete=False,reason=reason)
    vitals=dict(v)
    rank=cfg['rank']
    basis=vitals[1051][0]
    heals=[]
    def heal(did, hp, stability):
        c,h,sc,s=vitals[did]
        after=min(c,h+hp)
        stable=min(sc,s+stability)
        vitals[did]=(c,after,sc,stable)
        heals.append(dict(doll_id=did,nominal_hp=hp,applied_hp=after-h,nominal_stability=stability,applied_stability=stable-s))
    heal(1051,basis*30//100 if rank>=3 else 0,6)
    ally=None
    if rank>=3:
        ally=min((i for i in vitals if i!=1051),key=lambda i:(vitals[i][1],i),default=None)
        if ally is not None:
            heal(ally,basis*15//100,3)
    origin=dict(position[3])[1051]
    allies={1052:position[0],**dict(position[3])}
    recipients=sorted(i for i,t in allies.items() if footprint_distance((origin,),(t,))<=8)
    if dream[0]:
        stacks=min(3 if rank>=3 else 2,stacks+(2 if rank>=3 else 1))
        left=2
    tiles=position[7]
    tile_receipt=None
    nearest=None
    if cfg['key']:
        areas=position_areas(position)
        nearest=min((i for i in areas if targets[i]['hp']),key=lambda i:(footprint_distance((origin,),areas[i]),i),default=None)
        if nearest is not None:
            tiles,tile_receipt=acid_tile_cast(tiles,dict(position[1])[nearest],geometry,radius=2,ownership=ownership,source_skill_id=sid)
    after=(tuple(sorted(vitals.items())),(),cfg['cooldown'],stacks,left)
    if cfg['damage_buffs']:
        guardian=dict(state[5])
        guardian.update((i,2) for i in recipients)
        after+=(tuple(sorted(guardian.items())),)
    # Preserve excitement, awakening and grenade phase; night does not reset them.
    after += state[6:]
    updated=dict(resources)
    updated[1051]=(points-cost,cds)
    return after,updated,tiles,dict(receipt,complete=True,points_after=points-cost,after=night_receipt(after),heals=heals,
        ally_heal_target=ally,removed_self_debuff_ids=list(d),nominal_buff_recipient_ids=recipients,nominal_buff_duration=2,
        nominal_damage_buff_applied=cfg['damage_buffs'],sweet_sleep_damage_applied=cfg['damage_buffs'] and bool(stacks),extra_action_granted=bool(dream[0]),
        reserved_followup=own,nearest_target_id=nearest,acid_tiles=tile_receipt,actual_order_confirmed=False)
