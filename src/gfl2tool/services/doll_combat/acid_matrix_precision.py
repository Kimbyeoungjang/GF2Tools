"""Opt-in precision child with declared distances or a branch-local pull hypothesis.

Stacks are snapshotted at action start; child HP factors remain explicit.
The pull hypothesis affects only spatial state, not the damage formula.
"""
from fractions import Fraction

from .receipts import _int, _shape
from .acid_matrix_ultimate_area import _configure_geometry, occupied_tiles, footprint_distance
from .acid_schedule_nominal import ULT

PRECISION = frozenset((10520501, 10520502))


def configure_precision(cfg, states, rank, units, effects, options, ultimate_area=None, *, spatial=False):
    moving = isinstance(cfg,dict) and 'pull' in cfg
    support = isinstance(cfg,dict) and 'assume_precision_child_support_after_pull' in cfg
    _shape(cfg, ('attack','centers','no_kill_grant_scope',
                 'assume_action_start_acid_snapshot','assume_child_before_tusk_and_death_chain',
                 'assume_one_active_occurrence_per_cast',
                 'assume_child_factor_includes_all_damage_modifiers','assume_no_other_precision_effects',
                 'assume_child_hit_grants_and_no_kill_additive',('assume_precision_child_support_after_pull' if support else 'assume_no_precision_support')) +
                 (('pull','assume_no_child_stability') if moving else ('assume_static_distances','assume_no_child_stability_or_movement')))
    if any(v is not True for k,v in cfg.items() if k.startswith('assume_')):
        raise ValueError('정밀 폭진 격리 가정 필요')
    if support and not moving:
        raise ValueError('정밀 폭진 공간 지원에는 분기별 이동 좌표 필요')
    scope = cfg['no_kill_grant_scope']
    if scope not in ('primary_only','all_hit_survivors'):
        raise ValueError('정밀 폭진 비처치 강산 대상 가정 필요')
    sid = 10520501 if rank<4 else 10520502
    rules = units[1052]['rules']
    if (PRECISION & rules.keys()) != {sid} or rules[sid]['gain']:
        raise ValueError('정밀 폭진 돌파 규칙 및 자동 지수와 중복 없는 기본 획득 필요')
    if any(e['source_skill_id'] in PRECISION and e['recipient_doll_id']==1052 for e in effects):
        raise ValueError('정밀 폭진 자동 처치 보상과 수동 효과 중복 가능')
    centers = {r['target_id'] for choices in options.values() for a,rs in choices
               for r in rs if a['skill_id'] in PRECISION}
    if not centers or type(cfg['centers']) is not list or len(cfg['centers'])!=len(centers):
        raise ValueError('정밀 폭진 모든 후보 중심 거리 필요')
    pull = None
    if moving:
        raw = cfg['pull']
        shared = ultimate_area.get('geometry') if ultimate_area else None
        _shape(raw, ('immune_target_ids','assume_manhattan_radius','assume_damage_then_pull',
            'assume_nearest_first_target_id_ties','assume_x_then_y_free_step','assume_dead_tiles_free','assume_other_effect_distances_follow_geometry' if spatial else 'assume_other_effect_distances_remain_declared') +
            (() if shared else ('geometry',)))
        if any(v is not True for k,v in raw.items() if k.startswith('assume_')):
            raise ValueError('정밀 폭진 이동 연구 가정 필요')
        if not shared and (ultimate_area or any(a['skill_id'] in ULT for choices in options.values() for a,_ in choices)):
            raise ValueError('정밀 폭진 이동과 결전기에는 공유 좌표 필요')
        board = shared if shared else _configure_geometry(raw['geometry'],states)
        if not board['moving_targets']:
            raise ValueError('적 위치 분기 갱신 가정 필요')
        immune = raw['immune_target_ids']
        if type(immune) is not list or any(type(i) is not int or i not in states for i in immune) or len(set(immune))!=len(immune):
            raise ValueError('정밀 폭진 이동 면역 목록 오류')
        pull = dict(geometry=board,immune_target_ids=frozenset(immune))
    indexed = {}
    for center in cfg['centers']:
        _shape(center, ('target_id','targets') if moving else ('target_id','cast_distance','targets'))
        tid = _int(center['target_id'],1,1000000,'정밀 폭진 중심')
        if tid not in centers or tid in indexed:
            raise ValueError('정밀 폭진 중심 중복 또는 미등록')
        if not moving:
            _int(center['cast_distance'],0,8,'정밀 폭진 시전 거리')
        if type(center['targets']) is not list or len(center['targets'])!=len(states):
            raise ValueError('정밀 폭진 전체 대상 거리 필요')
        targets = {}
        for row in center['targets']:
            _shape(row, ('target_id','factor_permille') if moving else ('target_id','distance','factor_permille'))
            i = _int(row['target_id'],1,1000000,'정밀 폭진 대상')
            distance = None if moving else _int(row['distance'],0,1000000,'정밀 폭진 거리')
            if i not in states or i in targets or (not moving and (distance==0)!=(i==tid)):
                raise ValueError('정밀 폭진 대상 중복/중심 거리 오류')
            _int(row['factor_permille'],0,10000,'정밀 폭진 추가 피해 배율')
            targets[i] = dict(row)
        indexed[tid] = targets
    return dict(cfg,attack=_int(cfg['attack'],1,10**9,'정밀 폭진 참조 공격력'),
                skill_id=sid,centers=indexed,rank=rank,pull=pull)


def _distance(a,b):
    return sum(abs(x-y) for x,y in zip(a,b))


def precision_geometry_candidate(cfg, action, ref, states, caster, tiles):
    if not cfg or not cfg.get('pull') or action['skill_id']!=cfg['skill_id']:
        return None, []
    center = tiles[ref['target_id']]
    offsets = cfg['pull']['geometry'].get('target_footprints',{})
    areas = {i:occupied_tiles(t,offsets.get(i,((0,0),))) for i,t in tiles.items()}
    center_area = areas[ref['target_id']]
    distance = footprint_distance((caster,),center_area)
    reasons = [] if 1<=distance<=8 else ['precision_geometry_cast_outside_radius']
    return dict(center=list(center),cast_distance=distance,
        hit_target_ids=sorted(i for i,tile in tiles.items() if states[i]['hp'] and footprint_distance(areas[i],center_area)<=3),
        actual_geometry_confirmed=False),reasons


def _pull_targets(pull, tiles, caster, states, center, hit_ids, *, center_tile=None):
    tiles = dict(tiles)
    origin = tiles[center] if center_tile is None else center_tile
    offsets = pull['geometry'].get('target_footprints',{})
    def area(i):
        return occupied_tiles(tiles[i],offsets.get(i,((0,0),)))
    center_area = area(center) if center_tile is None else (origin,)
    events = []
    blocked = pull['geometry']['blocked_tiles']
    for tid in sorted(hit_ids,key=lambda i:(footprint_distance(area(i),center_area),i)):
        start = tiles[tid]
        if not states[tid]['hp']:
            reason = 'dead'
        elif tid==center or (center_tile is not None and start==origin):
            reason = 'center'
        elif tid in pull['immune_target_ids'] or len(area(tid))>1:
            reason = 'immune'
        else:
            occupied = {tile for i in tiles if i!=tid and states[i]['hp'] for tile in area(i)}|{caster}|set(blocked)|set(pull.get('ally_tiles',{}).values())
            nearest = min(center_area,key=lambda t:(_distance(start,t),t))
            candidates = []
            for axis in (0,1):
                delta = nearest[axis]-start[axis]
                if delta:
                    candidates.append(tuple(v+(1 if delta>0 else -1) if j==axis else v for j,v in enumerate(start)))
            end = next((tile for tile in candidates if tile not in occupied),None)
            reason = 'blocked' if end is None else 'moved'
            if end is not None:
                tiles[tid] = end
        events.append(dict(target_id=tid,before=list(start),after=list(tiles[tid]),reason=reason))
    return dict(center_tile=list(origin),events=events,target_tiles_after={i:list(t) for i,t in sorted(tiles.items())},
        actual_movement_confirmed=False,movement_hypothesis='manhattan_nearest_first_x_then_y_damage_then_pull')


def apply_precision(cfg, stacks, states, action, hits):
    if action['skill_id']!=cfg['skill_id']:
        return None
    primary = hits[0]
    center = primary['target_id']
    receipt = dict(child_skill_id=cfg['skill_id']*10+2,center_id=center,hits=[],
                   killed_target_ids=[center] if not primary['after']['hp'] else [],
                   weakness_cover_ignore_percent=15 if cfg['rank']>=4 else 0,
                   nominal_pull_distance=1,automatic_movement=False,
                   actual_damage_formula_confirmed=False,stack_snapshot='action_start',
                   no_kill_grant_scope=cfg['no_kill_grant_scope'])
    pull = cfg.get('pull')
    tiles = cfg.get('target_tiles')
    offsets = pull['geometry'].get('target_footprints',{}) if pull else {}
    areas = {i:occupied_tiles(t,offsets.get(i,((0,0),))) for i,t in tiles.items()} if pull else {}
    for tid,row in sorted(cfg['centers'][center].items()):
        distance = footprint_distance(areas[tid],areas[center]) if pull else row['distance']
        if distance>3 or not states[tid]['hp']:
            continue
        n = stacks.get(tid,0)
        coefficient = 600+50*n*(cfg['rank']>=4)
        basis = Fraction(cfg['attack']*coefficient,1000)
        exact = basis*row['factor_permille']/1000
        vulnerable = bool(cfg.get('acid_vulnerability') and dict(states[tid].get('mechty_key_debuffs',())).get(341101,0)>0)
        if vulnerable:
            exact *= Fraction(5,4)
        damage = int(exact)
        before = states[tid]['hp']
        after = max(0,before-damage)
        states[tid]['hp'] = after
        receipt['hits'].append(dict(target_id=tid,distance=distance,acid_stacks=n,
            coefficient_permille=coefficient,nominal_basis=str(basis),factor_permille=row['factor_permille'],
            exact_damage_before_floor=str(exact),assumed_damage=damage,hp_before=before,hp_after=after,
            effective_hp_loss=before-after,overkill=damage-before+after))
        if vulnerable:
            receipt['hits'][-1]['acid_vulnerability'] = dict(buff_id=341101,factor='5/4',snapshot='action_start',actual_application_confirmed=False)
        if not after:
            receipt['killed_target_ids'].append(tid)
    if pull:
        receipt['automatic_movement'] = True
        receipt['pull'] = _pull_targets(pull,tiles,cfg['caster'],states,center,[h['target_id'] for h in receipt['hits']])
    receipt['nominal_point_gain'] = 2 if receipt['killed_target_ids'] else 0
    receipt['nominal_cooldown_reduction'] = int(bool(receipt['killed_target_ids']))
    receipt['no_kill_grant_target_ids'] = ([] if receipt['killed_target_ids'] else
        [center] if cfg['no_kill_grant_scope']=='primary_only' else
        sorted({center}|{h['target_id'] for h in receipt['hits']}))
    return receipt


def apply_precision_reward(policy, resource, leaf):
    receipt = leaf['actions'][0].get('precision')
    if not receipt or not leaf['complete']:
        return resource
    changed = dict(resource)
    points,raw = changed[1052]
    cds = dict(raw)
    sid = policy['klukai']['ultimate']
    new_points = min(policy['units'][1052]['cap'],points+receipt['nominal_point_gain'])
    new_cd = max(0,cds[sid]-receipt['nominal_cooldown_reduction'])
    receipt.update(applied_point_gain=new_points-points,applied_cooldown_reduction=cds[sid]-new_cd)
    cds[sid] = new_cd
    changed[1052] = new_points,tuple(sorted(cds.items()))
    return changed
