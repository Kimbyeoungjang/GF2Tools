"""Explicit Dream Burst footprint research, independent direct hit operands."""
from .receipts import _shape, _int
from .acid_terrain import nominal_acid_terrain, compile_terrain_observations, configure_instability, configure_instability_cleanse, configure_action_end_probe, configure_action_end_schedule
from .mechty_attacks import KEYS
from .peritya_area import configure_enemy_buffs, dispel_enemy_buffs
from .acid_matrix_ultimate_area import position_areas, footprint_distance, _tile

BASIC = frozenset((10510101,10510102))

DREAM_CAST = (10510401,10510402,10510403)

DREAM_BURST = frozenset((10510501,10510502,10510511,10510512))


def configure_mechty_area(raw, options, refs, reserved, states, geometry, roster):
    _shape(raw, ('rank','key_205103','casts','assume_manhattan_radius','assume_one_hit_per_entity','assume_support_after_all_direct_hits')+ tuple(k for k in ('dream_state','fixed_keys','imprint') if k in raw))
    if any(v is not True for k,v in raw.items() if k.startswith('assume_')) or type(raw['key_205103']) is not bool:
        raise ValueError('미슈티 범위 연구 가정 필요')
    rank = _int(raw['rank'],0,6,'미슈티 돌파')
    if not geometry or 1051 not in geometry.get('allies',{}).get('units',{}):
        raise ValueError('미슈티 범위에는 아군 좌표 필요')
    if roster is not None and (roster[1051]['rank']!=rank or raw['key_205103']!=(205103 in roster[1051].get('loadout',{}).get('other_key_ids',[]))):
        raise ValueError('미슈티 돌파/고유키 편성 불일치')
    expected = (10510501 if rank<4 else 10510502)+10*int(raw['key_205103'])
    choices = {r['case_id']:r for rows in options.values() for a,rs in rows for r in rs if a['skill_id'] in DREAM_BURST}
    if not choices or type(raw['casts']) is not list or len(raw['casts'])!=len(choices):
        raise ValueError('미슈티 전체 범위 시전 등록 필요')
    casts = {}
    for row in raw['casts']:
        _shape(row, ('case_id','secondary_hits'))
        cid = _int(row['case_id'],1,256,'미슈티 범위 시전')
        if cid not in choices or cid in casts or choices[cid]['skill_id']!=expected:
            raise ValueError('미슈티 범위 돌파/고유키 불일치')
        primary = choices[cid]
        targets = {primary['target_id']:primary}
        if type(row['secondary_hits']) is not list or len(row['secondary_hits'])!=len(states)-1:
            raise ValueError('미슈티 범위 모든 대상 피연산자 필요')
        for h in row['secondary_hits']:
            _shape(h, ('case_id','target_id'))
            hid = _int(h['case_id'],1,256,'미슈티 추가 타격')
            tid = _int(h['target_id'],1,1000000,'미슈티 대상')
            if hid in refs or hid in reserved or tid not in states or tid in targets:
                raise ValueError('미슈티 범위 추가 타격 중복 또는 미등록')
            ref = dict(primary,case_id=hid,target_id=tid,hit_source='hypothetical_mechty_area')
            refs[hid] = ref
            targets[tid] = ref
        casts[cid] = targets
    result = dict(rank=rank,key_205103=raw['key_205103'],casts=casts)
    if 'imprint' in raw:
        _shape(raw['imprint'], ('equipped','assume_operands_exclude_imprint'))
        equipped = raw['imprint']['equipped']
        if type(equipped) is not bool or raw['imprint']['assume_operands_exclude_imprint'] is not True:
            raise ValueError('미슈티 각인 연구 가정 필요')
        if roster is not None and equipped != (901051 in roster[1051].get('loadout',{}).get('common_key_ids',[])):
            raise ValueError('미슈티 각인 장착 불일치')
        result['imprint'] = equipped
    if 'fixed_keys' in raw:
        result['fixed_keys'] = configure_mechty_keys(raw['fixed_keys'], raw['key_205103'], states, roster)
    if 'dream_state' in raw:
        d = raw['dream_state']
        _shape(d, ('initial_remaining','initial_basic_bonus_remaining','fixed_attack_by_case','assume_round_tick','assume_fixed_after_direct_before_support','assume_floor_fixed_damage','assume_basic_bonus_through_next_turn','assume_operands_exclude_basic_bonus') + tuple(k for k in ('cycle','critical_bonus','acid_tiles','night') if k in d))
        if any(v is not True for k,v in d.items() if k.startswith('assume_')):
            raise ValueError('미슈티 꿈 상태 연구 가정 필요')
        remaining = _int(d['initial_remaining'],0,3,'꿈 잔여 턴')
        bonus = _int(d['initial_basic_bonus_remaining'],0,1,'일반공격 강화 잔여 턴')
        if rank<4 and bonus:
            raise ValueError('4돌 이전 일반공격 강화 불가')
        attacks = {}
        rows = d['fixed_attack_by_case']
        if type(rows) is not list or len(rows)!=(len(casts) if rank>=4 else 0):
            raise ValueError('4돌 드림 버스트 전체 고정 피해 공격력 입력 필요')
        for row in rows:
            _shape(row, ('case_id','effective_attack'))
            cid = _int(row['case_id'],1,256,'고정 피해 시전')
            if cid not in casts or cid in attacks:
                raise ValueError('고정 피해 시전 중복 또는 미등록')
            attacks[cid] = _int(row['effective_attack'],0,10**9,'고정 피해 공격력')
        result['dream_state'] = dict(initial=(remaining,bonus),attacks=attacks)
        if 'critical_bonus' in d:
            _shape(d['critical_bonus'], ('assume_operands_exclude_dream_crit','assume_additive_cap_100'))
            if any(v is not True for v in d['critical_bonus'].values()):
                raise ValueError('꿈 일반공격 치명률 연구 가정 필요')
            result['dream_state']['critical_bonus'] = True
        if 'acid_tiles' in d:
            t = d['acid_tiles']
            _shape(t, ('initial','assume_manhattan_radius','assume_round_tick','assume_refresh','assume_exclude_blocked_tiles') + tuple(k for k in ('contact_report','observations','ownership','weakness','instability','instability_cleanse','action_end_probe','action_end_schedule') if k in t))
            if any(v is not True for k,v in t.items() if k.startswith('assume_')):
                raise ValueError('산성 타일 연구 가정 필요')
            if type(t['initial']) is not list or len(t['initial'])>geometry['board_size'][0]*geometry['board_size'][1]:
                raise ValueError('산성 타일 목록 필요')
            ownership = t.get('ownership')
            if 'ownership' in t:
                _shape(ownership, ('assume_replace_owner_on_refresh','generated_target_scope') + (('attack_snapshot',) if isinstance(ownership,dict) and 'attack_snapshot' in ownership else ()))
                if ownership['assume_replace_owner_on_refresh'] is not True or ownership['generated_target_scope'] not in (None,'ally','enemy','all'):
                    raise ValueError('독장 소유권 연구 가정 필요')
                if 'attack_snapshot' in ownership:
                    snapshot = ownership['attack_snapshot']
                    _shape(snapshot, ('assume_generation_snapshot','generated_creator_attack'))
                    if snapshot['assume_generation_snapshot'] is not True:
                        raise ValueError('독장 생성 시점 공격력 가정 필요')
                    _int(snapshot['generated_creator_attack'],0,10**9,'독장 생성 공격력')
                result['dream_state']['acid_tile_ownership'] = dict(ownership)
            snapshot_enabled = ownership is not None and 'attack_snapshot' in ownership
            initial = {}
            for row in t['initial']:
                _shape(row, ('tile','remaining') + (('owner_doll_id','target_scope') if ownership is not None else ()) + (('creator_attack',) if snapshot_enabled else ()))
                tile = _tile(row['tile'],geometry['board_size'])
                if tile in initial or tile in geometry['blocked_tiles']:
                    raise ValueError('산성 타일 중복 또는 장애물')
                left = _int(row['remaining'],1,2,'산성 타일 잔여 턴')
                if ownership is not None:
                    owner = row['owner_doll_id']
                    if owner is not None:
                        owner = _int(owner,1,1000000,'독장 부여자')
                    scope = row['target_scope']
                    if scope not in (None,'ally','enemy','all'):
                        raise ValueError('독장 대상 범위 오류')
                    initial[tile] = (left,owner,scope,None)
                    if snapshot_enabled:
                        attack = row['creator_attack']
                        if attack is not None:
                            _int(attack,0,10**9,'독장 초기 공격력')
                            if owner is None:
                                raise ValueError('공격력에는 독장 부여자 필요')
                        initial[tile] += (attack,)
                else:
                    initial[tile] = left
            result['dream_state']['acid_tiles'] = tuple(sorted(initial.items()))
            if 'weakness' in t:
                w = t['weakness']
                _shape(w, ('assume_base_excludes_terrain','assume_action_start_snapshot','assume_exhaustive_native_acid_weakness','native_acid_weakness_target_ids') + tuple(k for k in ('assume_grenade_operands_exclude_terrain','assume_intra_grenade_creation') if k in w))
                if ownership is None or any(v is not True for k,v in w.items() if k.startswith('assume_')):
                    raise ValueError('독장 약점에는 소유권 및 명시 가정 필요')
                native = w['native_acid_weakness_target_ids']
                if type(native) is not list or any(type(i) is not int or i not in states for i in native) or len(set(native))!=len(native):
                    raise ValueError('독장 기존 산성 약점 대상 목록 오류')
                result['dream_state']['acid_tile_weakness'] = frozenset(native)
                if w.get('assume_grenade_operands_exclude_terrain') is True:
                    result['dream_state']['acid_tile_grenade_weakness'] = True
                if w.get('assume_intra_grenade_creation'):
                    if not result['dream_state'].get('acid_tile_grenade_weakness'):
                        raise ValueError('독장 즉시 갱신에는 유탄 피연산자 제외 가정 필요')
                    result['dream_state']['acid_tile_intra_grenade'] = True

            if 'instability' in t:
                result['dream_state']['acid_tile_instability'] = configure_instability(t['instability'],states)
            if 'instability_cleanse' in t:
                if 'instability' not in t and 'action_end_schedule' not in t:
                    raise ValueError('불안정I 정화에는 부여 원장 필요')
                result['dream_state']['acid_tile_instability_cleanse'] = configure_instability_cleanse(t['instability_cleanse'],states)
            if 'contact_report' in t:
                if t['contact_report'] is not True:
                    raise ValueError('산성 타일 접촉 보고는 true 필요')
                result['dream_state']['acid_tile_contact'] = True
            if 'action_end_probe' in t:
                if not snapshot_enabled or t.get('contact_report') is not True:
                    raise ValueError('독장 종료 관측에는 공격력 원장 및 접촉 보고 필요')
                result['dream_state']['acid_tile_action_end_probe'] = configure_action_end_probe(t['action_end_probe'],states)
            if 'action_end_schedule' in t:
                if not snapshot_enabled or t.get('contact_report') is not True:
                    raise ValueError('독장 행동 종료 예약에는 공격력 원장 및 접촉 보고 필요')
                result['dream_state']['acid_tile_action_end_schedule'] = configure_action_end_schedule(t['action_end_schedule'],states)
            if 'observations' in t:
                result['dream_state']['acid_tile_observations'] = compile_terrain_observations(t['observations'])
    return result


def configure_dream_cycle(raw, cfg, options, units, checkpoint, action_limit):
    # Utility actions are declared separately; never fabricate a direct hit.
    _shape(raw, ('casts','assume_cast_before_other_actions','assume_no_movement_on_dream_cast',
                 'assume_basic_rule_excludes_dream_gain','assume_dream_movement_per_primary'))
    if any(raw[k] is not True for k in raw if k.startswith('assume_')):
        raise ValueError('미슈티 꿈 사이클 연구 가정 필요')
    unit = units[1051]
    if any(r['gain'] for sid,r in unit['rules'].items() if sid in BASIC):
        raise ValueError('꿈 사이클 일반공격 규칙 gain=0 필요')
    actions = [rows[0][0] for rows in options.values()]
    turns = {a['turn'] for a in actions}
    own_turns = {a['turn'] for a in actions if a['doll_id']==1051}
    rows = raw['casts']
    if type(rows) is not list or len(rows)+len(actions)>action_limit:
        raise ValueError('꿈나라 여행 포함 행동 제한 초과')
    rank = cfg['rank']
    expected = DREAM_CAST[0 if rank==0 else 1 if rank<5 else 2]
    casts = {}
    expiry = checkpoint[0]+cfg['dream_state']['initial'][0]
    previous = checkpoint[0]
    for row in rows:
        _shape(row, ('turn','skill_id','point_cost'))
        turn = _int(row['turn'],previous+1,1000000,'꿈나라 여행 턴')
        if turn not in turns or turn in own_turns or turn<expiry or row['skill_id']!=expected:
            raise ValueError('꿈나라 여행 턴/돌파/중복 행동/활성 꿈 충돌')
        cost = _int(row['point_cost'],0,unit['cap'],'꿈나라 여행 비용')
        casts[turn] = (expected,cost)
        expiry = turn+3
        previous = turn
    return casts


def dream_entry(state, resources, cast, turn, rank):
    sid,cost = cast
    points,cds = resources[1051]
    if state[0] or points<cost:
        return state,resources,dict(turn=turn,skill_id=sid,complete=False,
            reason='mechty_already_dreaming' if state[0] else 'insufficient_points',point_cost=cost,points_before=points)
    updated = (3,state[1])
    after = dict(resources)
    after[1051] = (points-cost,cds)
    return updated,after,dict(turn=turn,skill_id=sid,complete=True,point_cost=cost,
        points_before=points,points_after=points-cost,before=dream_receipt(state),after=dream_receipt(updated),
        nominal_movement_bonus=2 if rank>=5 else 0,actual_state_confirmed=False)


def dream_basic_gain(state, sid, rank):
    return (2 if rank>=5 else 1) if state[0] and sid in BASIC else 0


def dream_tick(state, elapsed):
    return tuple(max(0,v-elapsed) for v in state)


def dream_receipt(state):
    return dict(remaining=state[0],basic_bonus_remaining=state[1],actual_state_confirmed=False)


def dream_advance(state, sid, rank):
    if sid in BASIC:
        return state[0],0
    if sid in DREAM_BURST and rank>=4 and state[0]:
        return state[0],2
    return state


def dream_fixed_hits(plan, states, hits):
    """A separate fixed HP loss, without crit, stability or support triggers."""
    damage = plan['fixed_attack']//2
    result = []
    for h in hits:
        tid = h['target_id']
        before = states[tid]
        if not before['hp']:
            continue
        after = dict(before,hp=max(0,before['hp']-damage))
        loss = before['hp']-after['hp']
        states[tid] = after
        result.append(dict(target_id=tid,skill_id=10510503,assumed_damage=damage,
            effective_hp_loss=loss,overkill=damage-loss,hp_before=before['hp'],hp_after=after['hp']))
    return result


def mechty_area_candidate(cfg, ref, states, position):
    if not cfg or ref['case_id'] not in cfg['casts']:
        return None,[],[]
    center = ref['target_id']
    tile = dict(position[1])[center]
    caster = dict(position[3])[1051]
    areas = position_areas(position)
    distance = footprint_distance((caster,),areas[center])
    ids = [i for i,a in sorted(areas.items()) if states[i]['hp'] and footprint_distance((tile,),a)<=1]
    receipt = dict(kind='dream_burst',center_id=center,center_tile=list(tile),origin=list(caster),distance=distance,radius=1,
                   hit_target_ids=ids,actual_geometry_confirmed=False,fixed_damage_mode='not_modeled',dream_effects_mode='not_modeled',key_debuff_mode='explicit_operands_only')
    reasons = [] if distance<=8 else ['mechty_center_outside_radius']
    return receipt,reasons,[cfg['casts'][ref['case_id']][i] for i in ids if i!=center]


def acid_tile_tick(tiles, elapsed):
    result = []
    for tile,value in tiles:
        left = value[0] if isinstance(value,tuple) else value
        if left>elapsed:
            result.append((tile,(left-elapsed,)+value[1:] if isinstance(value,tuple) else left-elapsed))
    return tuple(result)


def acid_tile_receipt(tiles):
    result = []
    for tile,value in tiles:
        left = value[0] if isinstance(value,tuple) else value
        row = dict(tile=list(tile),remaining=left,terrain_id=51100)
        if isinstance(value,tuple):
            row.update(owner_doll_id=value[1],target_scope=value[2],source_skill_id=value[3],
                       creator_attack=value[4] if len(value)>4 else None,actual_ownership_confirmed=False)
        result.append(row)
    return result


def acid_tile_cast(tiles, center, geometry, *, radius=1, ownership=None, source_skill_id=None):
    x,y = center
    w,h = geometry['board_size']
    created = tuple(sorted((x+dx,y+dy) for dx in range(-radius,radius+1) for dy in range(-radius,radius+1)
        if abs(dx)+abs(dy)<=radius and 0<=x+dx<w and 0<=y+dy<h and (x+dx,y+dy) not in geometry['blocked_tiles']))
    updated = dict(tiles)
    replaced = []
    for tile in created:
        if ownership is not None:
            previous = updated.get(tile)
            if isinstance(previous,tuple) and previous[1]!=1051:
                replaced.append(list(tile))
            updated[tile] = (2,1051,ownership['generated_target_scope'],source_skill_id)
            if 'attack_snapshot' in ownership:
                updated[tile] += (ownership['attack_snapshot']['generated_creator_attack'],)
        else:
            updated[tile] = 2
    result = tuple(sorted(updated.items()))
    receipt = dict(terrain_id=51100,created_or_refreshed=[list(t) for t in created],
        before=acid_tile_receipt(tiles),after=acid_tile_receipt(result),
        damage_mode='not_modeled',actual_geometry_confirmed=False)
    if ownership is not None:
        receipt.update(owner_replaced_or_resolved=replaced,ownership_mode='assumed_latest_creator',
                       actual_ownership_confirmed=False)
    return result,receipt


def acid_tile_weakness_targets(tiles, areas, states, native):
    eligible = {t for t,v in tiles if v[2] in ('enemy','all') and v[1]==1051}
    return frozenset(tid for tid,area in areas.items()
        if tid not in native and states[tid]['hp']>0 and eligible.intersection(area))


def acid_tile_contact(position, states):
    """Geometric overlap only, not entry/turn-start triggers or terrain effects."""
    tiles = dict(position[7])
    def overlap(area):
        return acid_tile_receipt(tuple((t,tiles[t]) for t in sorted(set(area)&tiles.keys())))
    targets = [dict(target_id=tid,tiles=overlap(area)) for tid,area in sorted(position_areas(position).items())
               if states[tid]['hp']>0]
    allies = {1052:position[0],**dict(position[3])}
    return dict(terrain_id=51100,nominal_effects=nominal_acid_terrain(),targets=targets,
                declared_allies=[dict(doll_id=did,tiles=overlap((tile,))) for did,tile in sorted(allies.items())],
                ally_liveness_checked=False,trigger_timing_confirmed=False,damage_mode='not_modeled',
                debuff_mode='not_modeled',movement_cost_mode='not_modeled')


def acid_tile_contact_change(before, after):
    def contact_map(snapshot, group, key):
        return {r[key]:{tuple(t['tile']):t for t in r['tiles']} for r in snapshot[group]}
    result = {}
    for group,key in (('targets','target_id'),('declared_allies','doll_id')):
        b,a = contact_map(before,group,key),contact_map(after,group,key)
        changes = []
        for uid in sorted(b.keys()|a.keys()):
            old,new = b.get(uid,{}),a.get(uid,{})
            ownership_changes = []
            for tile in sorted(old.keys()&new.keys()):
                fields = ('owner_doll_id','target_scope','source_skill_id')
                if old[tile].get('creator_attack')!=new[tile].get('creator_attack'):
                    fields += ('creator_attack',)
                if any(old[tile].get(f)!=new[tile].get(f) for f in fields):
                    ownership_changes.append(dict(tile=list(tile),before={f:old[tile].get(f) for f in fields},
                                                  after={f:new[tile].get(f) for f in fields}))
            if old.keys()!=new.keys() or (uid in b)!=(uid in a) or ownership_changes:
                row = {key:uid,'new_overlap':[list(t) for t in sorted(new.keys()-old.keys())],
                       'lost_overlap':[list(t) for t in sorted(old.keys()-new.keys())],
                       'present_before':uid in b,'present_after':uid in a}
                if ownership_changes:
                    row['ownership_or_source_changes'] = ownership_changes
                changes.append(row)
        result[group] = changes
    return dict(before=before,after=after,overlap_changes=result,
                scope='after_movement_before_cast_to_after_completed_action',
                actual_entry_exit_events_confirmed=False)


def configure_mechty_keys(raw, area_key, states, roster):
    _shape(raw, ('keys','large_target_ids','assume_initial_no_key_debuffs','assume_round_tick_refresh','assume_list_order','assume_basic_dispel_before_damage')+ tuple(k for k in ('enemy_buff_state','observations') if k in raw))
    keys = raw['keys']
    if type(keys) is not list or len(keys)>3 or any(type(k) is not int or k not in KEYS for k in keys) or len(set(keys))!=len(keys):
        raise ValueError('미슈티 고유키 목록 오류')
    if (205103 in keys)!=area_key or any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('미슈티 고유키 장착/연구 가정 불일치')
    if roster is not None and set(keys)!=set(roster[1051].get('loadout',{}).get('other_key_ids',[])) & KEYS:
        raise ValueError('미슈티 고유키 편성 불일치')
    large = raw['large_target_ids']
    if type(large) is not list or any(type(i) is not int or i not in states for i in large) or len(set(large))!=len(large) or (large and 205103 not in keys):
        raise ValueError('미슈티 대형 대상 목록 오류')
    cfg = dict(keys=tuple(sorted(keys)),large=frozenset(large))
    if 'enemy_buff_state' in raw:
        if 205105 not in keys:
            raise ValueError('미슈티 정화 고유키 필요')
        # Reuse the common positive-buff validator without claiming Erosion timing.
        b = raw['enemy_buff_state']
        _shape(b, ('targets','assume_base_defense_excludes_buffs','assume_no_other_buff_changes'))
        cfg['enemy_buffs'] = configure_enemy_buffs(dict(b,assume_damage_before_dispel=True,assume_list_order=True),states)
    if 'observations' in raw:
        from .mechty_key_observations import compile_key_observations
        cfg['observations'] = compile_key_observations(keys, raw['observations'])
    return cfg


def mechty_key_tick(states, elapsed):
    return {tid:dict(st,mechty_key_debuffs=tuple((bid,n-elapsed) for bid,n in st['mechty_key_debuffs'] if n>elapsed)) for tid,st in states.items()}


def _grant_key_debuff(states, tid, bid, duration):
    old = dict(states[tid]['mechty_key_debuffs'])
    updated = dict(old)
    updated[bid] = max(duration,updated.get(bid,0))
    states[tid] = dict(states[tid],mechty_key_debuffs=tuple(sorted(updated.items())))
    return dict(target_id=tid,buff_id=bid,remaining_before=old.get(bid,0),remaining_after=updated[bid])


def mechty_key_pre(cfg, states, refs):
    """Copy-on-write candidate snapshot; never mutate sibling branches."""
    if cfg is None or refs[0]['skill_id'] not in BASIC|DREAM_BURST:
        return states,None
    sid = refs[0]['skill_id']
    keys = cfg['keys']
    updated = dict(states)
    receipt = dict(keys=list(keys),pre_grants=[],post_grants=[],random_buff_candidate=False,actual_application_confirmed=False)
    if sid in BASIC and 205105 in keys:
        tid = refs[0]['target_id']
        updated[tid] = dict(updated[tid])
        dispel = dict(hit_target_ids=[tid],nominal_buff_dispel_count=2)
        dispel_enemy_buffs(dispel,updated)
        dispel['dispel_order_hypothesis']='before_basic_damage_list_order'
        receipt['pre_dispel'] = dispel
    if sid in DREAM_BURST and 205103 in keys:
        for ref in refs:
            tid = ref['target_id']
            if tid in cfg['large'] and updated[tid]['hp']:
                receipt['pre_grants'].append(_grant_key_debuff(updated,tid,340902,2))
    return updated,receipt


def mechty_key_post(cfg, states, action, conditions, receipt):
    if receipt is None:
        return
    sid = action['skill_id']
    if 205101 in cfg['keys'] and sid in BASIC:
        receipt['random_buff_candidate'] = True
        receipt['nominal_random_buff_turns'] = 1
        receipt['random_buff_outcome_mode'] = 'not_modeled'
    if 205102 in cfg['keys']:
        for h in action['hits']:
            if h['hit_source']=='hypothetical_peritya_support' or h['skill_id']!=sid or not states[h['target_id']]['hp']:
                continue
            condition = conditions.get((h['case_id'],h['before']['broken']),{})
            if condition.get('base_prediction',{}).get('weakness_count',0)>0 or condition.get('target_modifier_hypothesis',{}).get('terrain_weakness'):
                receipt['post_grants'].append(_grant_key_debuff(states,h['target_id'],341101,1))
    action['mechty_fixed_keys'] = receipt
