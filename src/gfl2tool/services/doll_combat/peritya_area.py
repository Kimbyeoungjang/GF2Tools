"""Opt-in area casts: source variants, explicit operands, unconfirmed geometry."""
from .receipts import _shape, _int
from .acid_matrix_ultimate_area import position_areas, footprint_distance, occupied_tiles
from .acid_matrix_precision import _pull_targets
from .peritya_keys import SUPPRESSION, EROSION

RING = frozenset((10210401,10210402,10210403))
AREA_SKILLS = RING | SUPPRESSION | EROSION


def configure_peritya_area(raw, options, refs, reserved, states, geometry, keys, effects, roster):
    _shape(raw, ('rank','casts','immune_target_ids','assume_square_ring','assume_manhattan_pull_radius',
                 'assume_damage_then_pull','assume_nearest_first_x_then_y','assume_hit_count_cooldown',
                 'assume_base_excludes_ring_bonus') + tuple(k for k in ('imprint','leap_ring_pull','erosion','enemy_buff_state','enumerate_centers') if isinstance(raw,dict) and k in raw))
    imprint = raw.get('imprint',False)
    leap = raw.get('leap_ring_pull',False)
    erosion = raw.get('erosion',False)
    enumerate_centers = raw.get('enumerate_centers',False)
    if type(enumerate_centers) is not bool:
        raise ValueError('영역 제압 중심 자동 탐색 설정 오류')
    if type(imprint) is not bool or type(leap) is not bool or type(erosion) is not bool:
        raise ValueError('페리티아 각인/도약 연구 설정 오류')
    if roster is not None:
        loadout = roster[1021].get('loadout',{})
        if 'imprint' in raw and imprint != (901021 in loadout.get('common_key_ids',[])):
            raise ValueError('페리티아 각인 편성 불일치')
        if 'leap_ring_pull' in raw and leap != (921021 in loadout.get('other_key_ids',[])):
            raise ValueError('페리티아 도약 편성 불일치')
    if any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('페리티아 범위 연구 가정 필요')
    rank = _int(raw['rank'],0,6,'페리티아 돌파')
    if not geometry or not geometry.get('moving_targets') or 1021 not in geometry.get('allies',{}).get('units',{}):
        raise ValueError('페리티아 범위에는 분기별 아군/적 좌표 필요')
    if roster is not None and roster[1021]['rank']!=rank:
        raise ValueError('페리티아 돌파 불일치')
    immune = raw['immune_target_ids']
    if type(immune) is not list or any(type(i) is not int or i not in states for i in immune) or len(set(immune))!=len(immune):
        raise ValueError('페리티아 이동 면역 목록 오류')
    if keys and 202104 in keys['keys'] and set(immune)!=keys['immune']:
        raise ValueError('페리티아 이동 면역 목록 불일치')
    allowed = {10210401 if rank<3 else 10210402 if rank<4 else 10210403,
               (10210711 if rank<2 else 10210712) if keys and 202104 in keys['keys'] else (10210701 if rank<2 else 10210702)}
    allowed.add((10210511 if rank==0 else 10210512) if keys and 202106 in keys['keys'] else (10210501 if rank==0 else 10210502))
    choices = {r['case_id']:r for rows in options.values() for a,rs in rows for r in rs if a['skill_id'] in (AREA_SKILLS if erosion else RING | SUPPRESSION)}
    if enumerate_centers and not any(r['skill_id'] in SUPPRESSION for r in choices.values()):
        raise ValueError('중심 자동 탐색에는 영역 제압 후보 필요')
    if not choices or type(raw['casts']) is not list or len(raw['casts'])!=len(choices):
        raise ValueError('페리티아 범위 전체 후보 등록 필요')
    if any(e['source_skill_id'] in SUPPRESSION and e['recipient_doll_id']==1021 and e['cooldown_skill_id'] in SUPPRESSION for e in effects):
        raise ValueError('영역 제압 자동 쿨다운과 수동 효과 중복')
    casts = {}
    for row in raw['casts']:
        _shape(row, ('case_id','secondary_hits'))
        cid = _int(row['case_id'],1,256,'페리티아 범위 시전')
        if cid not in choices or cid in casts or choices[cid]['skill_id'] not in allowed:
            raise ValueError('페리티아 범위 시전/돌파/고유키 불일치')
        primary = choices[cid]
        if type(row['secondary_hits']) is not list or len(row['secondary_hits'])!=len(states)-1:
            raise ValueError('페리티아 범위 대상별 전체 피연산자 ID 필요')
        targets = {primary['target_id']:primary}
        for hit in row['secondary_hits']:
            _shape(hit, ('case_id','target_id'))
            hid = _int(hit['case_id'],1,256,'페리티아 추가 타격')
            tid = _int(hit['target_id'],1,1000000,'페리티아 대상')
            if hid in refs or hid in reserved or tid not in states or tid in targets:
                raise ValueError('페리티아 범위 타격 중복 또는 미등록')
            ref = dict(primary,case_id=hid,target_id=tid,hit_source='hypothetical_peritya_area')
            refs[hid] = ref
            targets[tid] = ref
        casts[cid] = targets
    result = dict(rank=rank,casts=casts,geometry=geometry,immune_target_ids=frozenset(immune),imprint=imprint,leap_ring_pull=leap,erosion=erosion,enumerate_centers=enumerate_centers)
    if 'enemy_buff_state' in raw:
        if not erosion or not any(r['skill_id'] in EROSION for r in choices.values()):
            raise ValueError('적 버프 연구에는 지정 침식 후보 필요')
        result['enemy_buffs'] = configure_enemy_buffs(raw['enemy_buff_state'],states)
    return result


def configure_enemy_buffs(raw, states):
    """Explicit ordered positive effects; flat defense offsets only."""
    _shape(raw, ('targets','assume_damage_before_dispel','assume_list_order','assume_base_defense_excludes_buffs','assume_no_other_buff_changes'))
    if any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('적 버프 명시 연구 가정 필요')
    rows = raw['targets']
    if type(rows) is not list or len(rows)!=len(states):
        raise ValueError('전체 적 버프 목록 필요')
    result = {}
    for row in rows:
        _shape(row, ('target_id','buffs'))
        tid = _int(row['target_id'],1,1000000,'적 버프 대상')
        if tid not in states or tid in result:
            raise ValueError('적 버프 대상 중복 또는 미등록')
        buffs = row['buffs']
        if type(buffs) is not list or len(buffs)>64:
            raise ValueError('적 버프 0~64개 필요')
        seen = set()
        active = []
        for buff in buffs:
            _shape(buff, ('buff_id','dispellable','flat_defense'))
            bid = _int(buff['buff_id'],1,10**10,'적 버프 ID')
            if bid in seen or bid in (340601,340602,340603,340701,340702,340703):
                raise ValueError('적 버프 중복 또는 강산/독성 디버프 입력 금지')
            seen.add(bid)
            if type(buff['dispellable']) is not bool:
                raise ValueError('정화 가능 여부 명시 필요')
            defense = _int(buff['flat_defense'],0,1000000,'명시 방어력 증가')
            active.append((bid,buff['dispellable'],defense))
        result[tid] = tuple(active)
    return result


def dispel_enemy_buffs(receipt, states):
    events = []
    for tid in receipt['hit_target_ids']:
        buffs = states[tid]['enemy_buffs']
        removed = []
        kept = []
        for buff in buffs:
            if states[tid]['hp'] and buff[1] and len(removed)<receipt['nominal_buff_dispel_count']:
                removed.append(buff)
            else:
                kept.append(buff)
        states[tid]['enemy_buffs'] = tuple(kept)
        events.append(dict(target_id=tid,alive=bool(states[tid]['hp']),before_ids=[b[0] for b in buffs],
            removed_ids=[b[0] for b in removed],after_ids=[b[0] for b in kept],
            immune_ids=[b[0] for b in buffs if not b[1]],flat_defense_before=sum(b[2] for b in buffs),
            flat_defense_after=sum(b[2] for b in kept)))
    receipt.update(buff_dispel_automatically_applied=True,buff_dispel_events=events,
                   actual_dispel_confirmed=False,dispel_order_hypothesis='damage_then_surviving_targets_list_order')


def area_center_candidates(cfg, action, ref, states, position):
    """Enumerate tiles for tile-targeted Suppression; keep operand anchor bound."""
    if not cfg or not cfg.get('enumerate_centers') or action['skill_id'] not in SUPPRESSION or ref['case_id'] not in cfg['casts']:
        yield None
        return
    caster = dict(position[3])[1021]
    geometry = cfg['geometry']
    width,height = geometry['board_size']
    radius = 1 if action['skill_id'] in (10210701,10210711) else 2
    anchor = position_areas(position)[ref['target_id']]
    # Every legal center is within range of the caster and overlaps the
    # reference target's footprint. No zero-hit or unbound operand cast.
    found = False
    for x in range(max(0,caster[0]-8),min(width,caster[0]+9)):
        for y in range(max(0,caster[1]-8),min(height,caster[1]+9)):
            tile = x,y
            if tile in geometry['blocked_tiles'] or footprint_distance((caster,),(tile,))>8 or footprint_distance((tile,),anchor)>radius:
                continue
            found = True
            yield tile
    if not found:
        # Keep a diagnostic candidate; do not fall back to an unvalidated cast.
        yield dict(position[1])[ref['target_id']]


def area_candidate(cfg, action, ref, states, position, center_tile=None):
    if not cfg or ref['case_id'] not in cfg['casts']:
        return None,[],[]
    sid = action['skill_id']
    areas = position_areas(position)
    anchors = dict(position[1])
    caster = dict(position[3])[1021]
    center = ref['target_id']
    reasons = []
    if sid in RING:
        inner = 1 if sid==10210403 else 2
        ids = [i for i,a in areas.items() if states[i]['hp'] and any(inner<max(abs(x-caster[0]),abs(y-caster[1]))<=4 for x,y in a)]
        receipt = dict(kind='ring',inner_excluded_radius=inner,outer_radius=4,origin=list(caster),
                       ring_bonus_permille=min(len(ids),3 if sid==10210401 else 5)*50,
                       leap_pull_distance=2 if cfg.get('leap_ring_pull') else 0)
    elif sid in EROSION:
        tile = anchors[center]
        if footprint_distance((caster,),areas[center])>8:
            reasons.append('peritya_erosion_center_outside_radius')
        ids = [i for i,a in areas.items() if states[i]['hp'] and any(max(abs(x-tile[0]),abs(y-tile[1]))<=1 for x,y in a)]
        receipt = dict(kind='erosion',center_id=center,center_tile=list(tile),square_width=3,
                       nominal_buff_dispel_count=1 if sid in (10210501,10210511) else 3,
                       buff_dispel_automatically_applied=False)
    else:
        radius = 1 if sid in (10210701,10210711) else 2
        tile = anchors[center] if center_tile is None else center_tile
        if center_tile is not None and (tile in cfg['geometry']['blocked_tiles'] or any(not 0<=v<n for v,n in zip(tile,cfg['geometry']['board_size']))):
            reasons.append('peritya_suppression_center_unavailable')
        if footprint_distance((caster,),(tile,))>8:
            reasons.append('peritya_suppression_center_outside_radius')
        ids = [i for i,a in areas.items() if states[i]['hp'] and footprint_distance((tile,),a)<=radius]
        receipt = dict(kind='suppression',center_id=center,center_tile=list(tile),radius=radius,nominal_pull_distance=1,
                       nominal_cooldown_reduction=len(ids))
        if center_tile is not None:
            receipt.update(center_id=None,operand_anchor_id=center,center_selection='automatic_tile',
                           center_occupied_by_target_ids=sorted(i for i,a in areas.items() if states[i]['hp'] and tile in a))
    if center not in ids:
        reasons.append('peritya_area_primary_not_hit')
    receipt.update(hit_target_ids=sorted(ids),actual_geometry_confirmed=False,
                   imprint_bonus_permille=70 if cfg.get('imprint') and len(ids)>=2 else 0)
    secondary = [cfg['casts'][ref['case_id']][i] for i in sorted(ids) if i!=center]
    return receipt,reasons,secondary


def finish_peritya_area(cfg, receipt, states, position):
    if receipt['kind']=='suppression':
        allies = dict(position[3])
        allies[1052] = position[0]
        pull = dict(geometry=cfg['geometry'],immune_target_ids=cfg['immune_target_ids'],ally_tiles=allies)
        receipt['pull'] = _pull_targets(pull,dict(position[1]),allies[1021],states,receipt['center_id'],receipt['hit_target_ids'],center_tile=tuple(receipt['center_tile']) if receipt.get('center_selection')=='automatic_tile' else None)
    elif receipt['kind']=='ring' and receipt.get('leap_pull_distance'):
        receipt['pull'] = _ring_pull(cfg,receipt,states,position)
    elif receipt['kind']=='erosion':
        receipt['surviving_dispel_candidate_ids'] = [i for i in receipt['hit_target_ids'] if states[i]['hp']]
        if 'enemy_buffs' in cfg:
            dispel_enemy_buffs(receipt,states)
    return receipt


def _ring_pull(cfg, receipt, states, position):
    tiles = dict(position[1])
    origin = tuple(receipt['origin'])
    offsets = cfg['geometry'].get('target_footprints',{})
    allies = set(dict(position[3]).values()) | {position[0]}
    blocked = set(cfg['geometry']['blocked_tiles']) | allies
    def area(i):
        return occupied_tiles(tiles[i],offsets.get(i,((0,0),)))
    events = []
    for tid in sorted(receipt['hit_target_ids'],key=lambda i:(footprint_distance((origin,),area(i)),i)):
        start = tiles[tid]
        if not states[tid]['hp']:
            reason = 'dead'
        elif tid in cfg['immune_target_ids'] or len(area(tid))>1:
            reason = 'immune'
        else:
            reason = 'blocked'
            for _ in range(2):
                occupied = blocked | {t for i in tiles if i!=tid and states[i]['hp'] for t in area(i)}
                current = tiles[tid]
                candidates = [tuple(v+(1 if origin[axis]>current[axis] else -1) if j==axis else v for j,v in enumerate(current))
                              for axis in (0,1) if origin[axis]!=current[axis]]
                end = next((t for t in candidates if t not in occupied),None)
                if end is None:
                    break
                tiles[tid] = end
                reason = 'moved'
        events.append(dict(target_id=tid,before=list(start),after=list(tiles[tid]),reason=reason))
    return dict(center_tile=list(origin),events=events,target_tiles_after={i:list(t) for i,t in sorted(tiles.items())},
                actual_movement_confirmed=False,movement_hypothesis='manhattan_nearest_first_x_then_y_damage_then_pull')


def apply_area_cooldown(resource, leaf):
    action = leaf['actions'][0]
    receipt = action.get('peritya_area')
    if not leaf['complete'] or not receipt or receipt['kind']!='suppression':
        return resource
    changed = dict(resource)
    points,raw = changed[1021]
    cds = dict(raw)
    sid = action['skill_id']
    previous = cds[sid]
    cds[sid] = max(0,previous-receipt['nominal_cooldown_reduction'])
    receipt['applied_cooldown_reduction'] = previous-cds[sid]
    changed[1021] = points,tuple(sorted(cds.items()))
    return changed
