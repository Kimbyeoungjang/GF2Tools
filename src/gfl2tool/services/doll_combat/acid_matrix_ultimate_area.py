"""Declared ultimate area or explicit cardinal-grid research hypothesis."""
from .acid_schedule_nominal import ULT
from .acid_matrix_movement import configure_movement
from .receipts import _int, _shape
from .acid_schedule_vitals import LIMIT


def configure_ultimate_area(cfg, states, rank, options):
    geometric = isinstance(cfg,dict) and 'geometry' in cfg
    auto = isinstance(cfg,dict) and 'assume_enumerate_all_landings' in cfg
    spatial_support = isinstance(cfg,dict) and 'assume_spatial_support' in cfg
    if auto and not geometric:
        raise ValueError('착지점 자동 열거에는 좌표 모드 필요')
    _shape(cfg, ('casts','boss_ids','bonus_mode',
                 'assume_base_excludes_ultimate_bonuses','assume_action_start_operands',
                 'assume_fixed_secondary_base_damage','assume_floor_after_base_damage',
                 ('assume_spatial_support' if spatial_support else 'assume_primary_only_support'),'assume_no_other_area_effects') +
                 (('geometry',) if geometric else ('assume_static_declared_area',)) +
                 (('assume_enumerate_all_landings',) if auto else ()))
    if any(v is not True for k,v in cfg.items() if k.startswith('assume_')):
        raise ValueError('결전기 범위 격리 가정 필요')
    if cfg['bonus_mode'] not in ('additive','multiplicative'):
        raise ValueError('결전기 피해 증가 결합 가정 필요')
    bosses = cfg['boss_ids']
    if type(bosses) is not list or any(type(i) is not int or i not in states for i in bosses) or len(set(bosses))!=len(bosses):
        raise ValueError('결전기 보스 대상 오류')
    expected = {r['case_id']:r['target_id'] for choices in options.values() for a,rs in choices
                if a['skill_id'] in ULT for r in rs}
    if not expected or type(cfg['casts']) is not list or len(cfg['casts'])!=len(expected):
        raise ValueError('결전기 모든 후보의 명시 범위 필요')
    geometry = _configure_geometry(cfg['geometry'],states) if geometric else None
    casts = {}
    for row in cfg['casts']:
        _shape(row, ('case_id','secondary_targets') + (() if auto else ('destination' if geometric else 'dash_distance',)))
        cid = _int(row['case_id'],1,256,'결전기 타격 ID')
        if cid not in expected or cid in casts:
            raise ValueError('결전기 후보 중복 또는 미등록')
        if auto:
            destination = None
        elif geometric:
            destination = _tile(row['destination'],geometry['board_size'])
        else:
            _int(row['dash_distance'],4,8,'결전기 돌진 거리')
        raw = row['secondary_targets']
        if type(raw) is not list or len(raw)>=len(states):
            raise ValueError('결전기 추가 대상 목록 오류')
        targets = {}
        for hit in raw:
            _shape(hit, ('target_id','base_damage'))
            tid = _int(hit['target_id'],1,1000000,'결전기 대상')
            if tid not in states or tid==expected[cid] or tid in targets:
                raise ValueError('결전기 추가 대상 중복 또는 미등록')
            targets[tid] = _int(hit['base_damage'],0,LIMIT,'결전기 기본 피해')
        if geometric:
            if set(targets)!=set(states)-{expected[cid]}:
                raise ValueError('좌표 모드 모든 비중심 대상 기본 피해 필요')
            casts[cid] = dict(destination=destination,secondary_targets=targets)
        else:
            casts[cid] = dict(dash_distance=row['dash_distance'],secondary_targets=targets)
    result = dict(rank=rank,casts=casts,boss_ids=frozenset(bosses),bonus_mode=cfg['bonus_mode'])
    if spatial_support:
        result['spatial_support'] = True
    if geometric:
        for choices in options.values():
            keys = [(a['skill_id'],r['target_id'],casts[r['case_id']]['destination'])
                    for a,rs in choices if a['skill_id'] in ULT for r in rs]
            if len(set(keys))!=len(keys):
                raise ValueError('결전기 동일 대상·도착 좌표 후보 중복')
        result['geometry'] = geometry
        if auto:
            result['enumerate_landings'] = True
    return result


def _tile(raw, size):
    if type(raw) is not list or len(raw)!=2:
        raise ValueError('격자 좌표 [x,y] 필요')
    return tuple(_int(v,0,n-1,'격자 좌표') for v,n in zip(raw,size))


def occupied_tiles(anchor, offsets=((0,0),)):
    return frozenset((anchor[0]+dx,anchor[1]+dy) for dx,dy in offsets)


def footprint_distance(a, b):
    return min(abs(x-u)+abs(y-v) for x,y in a for u,v in b)


def position_from_geometry(geometry):
    position = (geometry['initial_caster_tile'],tuple(sorted(geometry['target_tiles'].items())))
    if 'target_footprints' in geometry or 'allies' in geometry:
        position += (tuple(sorted(geometry.get('target_footprints',{}).items())),)
    if 'allies' in geometry:
        position += (tuple(sorted((i,r['tile']) for i,r in geometry['allies']['units'].items())),)
    return position


def position_areas(position):
    offsets = dict(position[2]) if len(position)>2 else {}
    return {i:occupied_tiles(t,offsets.get(i,((0,0),))) for i,t in position[1]}


def _configure_geometry(raw, states):
    walking = isinstance(raw,dict) and 'movement' in raw
    allied = isinstance(raw,dict) and 'allies' in raw
    multi = isinstance(raw,dict) and 'target_footprints' in raw
    moving = isinstance(raw,dict) and ('assume_branch_local_target_anchors' if multi else 'assume_branch_local_single_tile_targets') in raw
    _shape(raw, ('board_size','initial_caster_tile','target_tiles','blocked_tiles',
        'assume_cardinal_rectangle_excludes_origin',
        ('assume_branch_local_target_anchors' if moving else 'assume_static_target_anchors') if multi else
        ('assume_branch_local_single_tile_targets' if moving else 'assume_static_single_tile_targets'),
        ('movement' if walking else 'assume_only_ultimate_moves_caster'),'assume_blocked_tiles_stop_dash',
        'assume_enemies_traversable_but_not_destination') +
        (('target_footprints','assume_minimum_occupied_tile_distance','assume_multi_tile_targets_immovable') if multi else ()) + (('allies',) if allied else ()))
    if any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('결전기 좌표 연구 가정 필요')
    size = raw['board_size']
    if type(size) is not list or len(size)!=2:
        raise ValueError('격자 크기 [width,height] 필요')
    size = tuple(_int(n,1,128,'격자 크기') for n in size)
    start = _tile(raw['initial_caster_tile'],size)
    tiles = {}
    if type(raw['target_tiles']) is not list or len(raw['target_tiles'])!=len(states):
        raise ValueError('전체 적 좌표 필요')
    for row in raw['target_tiles']:
        _shape(row, ('target_id','tile'))
        tid = _int(row['target_id'],1,1000000,'적 ID')
        if tid not in states or tid in tiles:
            raise ValueError('적 좌표 중복 또는 미등록')
        tiles[tid] = _tile(row['tile'],size)
    offsets = {i:((0,0),) for i in tiles}
    if multi:
        rows = raw['target_footprints']
        if type(rows) is not list or not rows or len(rows)>len(tiles):
            raise ValueError('다중 타일 점유 목록 오류')
        seen = set()
        for row in rows:
            _shape(row, ('target_id','offsets'))
            i = _int(row['target_id'],1,1000000,'점유 대상 ID')
            if i not in tiles or i in seen:
                raise ValueError('점유 대상 중복 또는 미등록')
            seen.add(i)
            values = row['offsets']
            if type(values) is not list or not 2<=len(values)<=64:
                raise ValueError('다중 타일 2~64개 필요')
            parsed = []
            for value in values:
                if type(value) is not list or len(value)!=2:
                    raise ValueError('상대 좌표 [dx,dy] 필요')
                parsed.append(tuple(_int(v,-127,127,'상대 좌표') for v in value))
            if len(set(parsed))!=len(parsed) or (0,0) not in parsed:
                raise ValueError('기준 타일 누락 또는 점유 중복')
            offsets[i] = tuple(sorted(parsed))
    areas = {i:occupied_tiles(t,offsets[i]) for i,t in tiles.items()}
    all_tiles = set().union(*areas.values())
    if any(not (0<=x<size[0] and 0<=y<size[1]) for x,y in all_tiles):
        raise ValueError('점유 영역 격자 이탈')
    if len(all_tiles)!=sum(map(len,areas.values())):
        raise ValueError('적 점유 영역 중복')
    if type(raw['blocked_tiles']) is not list or len(raw['blocked_tiles'])>size[0]*size[1]:
        raise ValueError('장애물 좌표 목록 오류')
    blocked = [_tile(tile,size) for tile in raw['blocked_tiles']]
    if len(set(blocked))!=len(blocked) or set(blocked).intersection(all_tiles) or start in blocked:
        raise ValueError('장애물 중복 또는 점유 위치 충돌')
    if any(states[i]['hp'] and start in area for i,area in areas.items()):
        raise ValueError('초기 시전자와 생존 적 위치 충돌')
    result = dict(board_size=size,initial_caster_tile=start,target_tiles=tiles,blocked_tiles=frozenset(blocked),moving_targets=moving)
    if multi:
        result['target_footprints'] = offsets
    if walking:
        result['movement'] = configure_movement(raw['movement'],size,result['blocked_tiles'])
    if allied:
        cfg = raw['allies']
        spatial_support = isinstance(cfg,dict) and 'assume_spatial_support' in cfg
        _shape(cfg, ('units','support_radius','assume_single_tile_living_allies',
            'assume_allies_block_walk_dash_and_pull','assume_primary_only_walk',
            'assume_manhattan_active_and_support_range',('assume_spatial_support' if spatial_support else 'assume_support_primary_target_only')))
        if any(v is not True for k,v in cfg.items() if k.startswith('assume_')):
            raise ValueError('아군 좌표 연구 가정 필요')
        rows = cfg['units']
        if type(rows) is not list or not 1<=len(rows)<=11:
            raise ValueError('아군 좌표 목록 오류')
        allies = {}
        used = {start}|set(blocked)|{t for i,a in areas.items() if states[i]['hp'] for t in a}
        for row in rows:
            _shape(row, ('doll_id','tile','budget','skill_ranges'))
            did = _int(row['doll_id'],1,1000000,'아군 ID')
            tile = _tile(row['tile'],size)
            if did==1052 or did in allies or tile in used:
                raise ValueError('아군 ID 또는 위치 충돌')
            used.add(tile)
            ranges = {}
            skills = row['skill_ranges']
            if type(skills) is not list or len(skills)>32:
                raise ValueError('아군 사거리 목록 오류')
            for entry in skills:
                _shape(entry, ('skill_id','radius'))
                sid = _int(entry['skill_id'],1,10**9,'아군 스킬 ID')
                if sid in ranges:
                    raise ValueError('아군 스킬 사거리 중복')
                ranges[sid] = _int(entry['radius'],1,128,'아군 스킬 사거리')
            allies[did] = dict(tile=tile,budget=_int(row['budget'],0,8,'아군 이동력'),ranges=ranges)
        radius = cfg['support_radius']
        if radius is not None:
            radius = _int(radius,1,128,'페리티아 지원 반경')
        result['allies'] = dict(units=allies,support_radius=radius)
        if spatial_support:
            result['allies']['spatial_support'] = True
    return result


def ultimate_landing_contexts(cfg, action, ref):
    """Enumerate in-board cardinal endpoints for a supplied damage case, per state."""
    if not cfg or not cfg.get('enumerate_landings') or action['skill_id'] not in ULT:
        yield cfg
        return
    x,y = cfg['position']
    w,h = cfg['geometry']['board_size']
    cid = ref['case_id']
    endpoints = sorted((x+dx*n,y+dy*n) for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))
                       for n in range(4,9) if 0<=x+dx*n<w and 0<=y+dy*n<h)
    # Retain one diagnostic candidate even when no endpoint fits the board.
    for dest in endpoints or [(x,y)]:
        yield dict(cfg,casts=cfg['casts'] | {cid:dict(cfg['casts'][cid],destination=dest)})


def ultimate_geometry_candidate(cfg, action, ref, states, position):
    """Only candidate legality is inferred; damage operands remain explicit."""
    if not cfg or 'geometry' not in cfg or action['skill_id'] not in ULT:
        return None, []
    geometry = cfg['geometry']
    destination = cfg['casts'][ref['case_id']]['destination']
    dx,dy = (b-a for a,b in zip(position,destination))
    distance = abs(dx)+abs(dy)
    reasons = []
    if bool(dx)==bool(dy) or not 4<=distance<=8:
        reasons.append('ultimate_geometry_invalid_cardinal_distance')
    live = {i:area for i,area in position_areas(position_from_geometry(dict(geometry,initial_caster_tile=position))).items() if states[i]['hp']}
    if any(destination in area for area in live.values()):
        reasons.append('ultimate_geometry_destination_occupied')
    allies = set(geometry.get('ally_tiles',{}).values())
    if destination in allies:
        reasons.append('ultimate_geometry_ally_destination_occupied')
    width = 3 if action['skill_id'] in (10520411,10520412,10520413) else 7 if cfg['rank']==6 else 5
    path, footprint = [], set()
    if not reasons or reasons==['ultimate_geometry_destination_occupied']:
        ux,uy = dx//distance,dy//distance
        path = [(position[0]+ux*n,position[1]+uy*n) for n in range(1,distance+1)]
        if allies.intersection(path):
            reasons.append('ultimate_geometry_ally_blocked_path')
        if geometry['blocked_tiles'].intersection(path):
            reasons.append('ultimate_geometry_blocked_path')
        for x,y in path:
            for offset in range(-(width//2),width//2+1):
                tile = x-uy*offset,y+ux*offset
                if all(0<=v<n for v,n in zip(tile,geometry['board_size'])):
                    footprint.add(tile)
    hits = sorted(i for i,area in live.items() if area.intersection(footprint))
    if ref['target_id'] not in hits:
        reasons.append('ultimate_geometry_primary_outside_live_footprint')
    return dict(origin=list(position),destination=list(destination),dash_distance=distance,width=width,
        path=[list(tile) for tile in path],footprint=[list(tile) for tile in sorted(footprint)],
        hit_target_ids=hits,geometry_hypothesis='cardinal_rectangle_excludes_origin_includes_destination',
        actual_geometry_confirmed=False),reasons


def ultimate_area_plan(cfg, action, ref, states):
    sid = action['skill_id']
    if sid not in ULT:
        return None
    cast = cfg['casts'][ref['case_id']]
    primary = ref['target_id']
    geometry, reasons = ultimate_geometry_candidate(cfg,action,ref,states,cfg.get('position'))
    if reasons:
        raise ValueError('불법 좌표 결전기 후보 재생')
    secondary = {i:d for i,d in cast['secondary_targets'].items() if states[i]['hp'] and
                 (geometry is None or i in geometry['hit_target_ids'])}
    ids = sorted({primary}|secondary.keys())
    boss = bool(cfg['boss_ids'].intersection(ids))
    rank = cfg['rank']
    count = (50 if boss else min(50,10*len(ids))) if rank>=3 else 0
    narrow = (40 if rank==6 else 20) if sid in (10520411,10520412,10520413) else 0
    numerator = (100+count)*(100+narrow) if cfg['bonus_mode']=='multiplicative' else 100*(100+count+narrow)
    result = dict(skill_id=sid,rank=rank,dash_distance=geometry['dash_distance'] if geometry else cast['dash_distance'],width=3 if narrow else 7 if rank==6 else 5,
                hit_target_ids=ids,boss_hit=boss,count_bonus_percent=count,narrow_bonus_percent=narrow,
                multiplier_numerator=numerator,multiplier_denominator=10000,bonus_mode=cfg['bonus_mode'],
                primary_target_id=primary,secondary_base_damage=secondary,secondary_hits=[],direct_killed_target_ids=[],
                actual_damage_formula_confirmed=False,automatic_geometry=geometry is not None,automatic_recast=False)
    if cfg.get('acid_vulnerability'):
        result['acid_vulnerability_target_ids'] = sorted(i for i in secondary if dict(states[i].get('mechty_key_debuffs',())).get(341101,0)>0)
    if geometry is not None:
        result['geometry'] = geometry
    return result


def scale_ultimate_damage(plan, damage):
    return damage*plan['multiplier_numerator']//plan['multiplier_denominator']


def finish_ultimate_area(plan, primary):
    plan['primary_base_damage'] = primary['ultimate_base_damage']
    plan['primary_damage'] = primary['predicted_damage']
    if not primary['after']['hp']:
        plan['direct_killed_target_ids'].append(primary['target_id'])
    plan['direct_killed_target_ids'].sort()
    plan['nominal_recast_eligible'] = (len(plan['direct_killed_target_ids'])>=2 if plan['rank']<3
        else len(plan['hit_target_ids'])>=2 or plan['boss_hit'])
