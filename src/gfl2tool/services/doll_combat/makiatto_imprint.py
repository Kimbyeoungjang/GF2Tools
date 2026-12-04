"""Makiatto imprint and key observations, not automatic game execution."""
from .receipts import _shape, _int, _bool, _events


def _id(value):
    return _int(value, 1, 1000000, '관측 ID')


def _ids(values):
    if not isinstance(values, list) or len(values) > 64:
        raise ValueError('관측 ID 목록 필요')
    result = [_id(v) for v in values]
    if len(set(result)) != len(result):
        raise ValueError('관측 ID 중복')
    return set(result)


def _distances(values, *, tiles=False):
    if not isinstance(values, list) or len(values) > 64:
        raise ValueError('거리 관측 목록 필요')
    result = {}
    for row in values:
        _shape(row, ('id', 'distance', 'empty') if tiles else ('id', 'distance'))
        identifier = _id(row['id'])
        if identifier in result:
            raise ValueError('거리 관측 ID 중복')
        distance = _int(row['distance'], 0, 1000, '관측 거리')
        if not tiles or _bool(row['empty']):
            result[identifier] = distance
        else:
            result[identifier] = None
    return result


def imprint_observations(module, allowed, state, rank, *, chain_variant=False):
    """Single-owner, bounded replay; distance metric and durations are observed, not inferred."""
    _shape(state, ('key_ids', 'events'))
    if (not isinstance(state['key_ids'], list) or len(state['key_ids']) != 2
            or any(type(k) is not int or k not in (921034, 92103401) for k in state['key_ids'])
            or len(set(state['key_ids'])) != 2):
        raise ValueError('도약키 및 각인 장착 관측 필요')
    turn = 0
    last_attack = None
    terrain, summons, taunts, rows = {}, {}, {}, []
    terrain_used, summon_used = set(), set()
    attack_ids = {10340101, 103404011, 103405021} | (allowed & {10340501, 10340502, 10340701, 10340702})
    if rank == 0:
        attack_ids.discard(103405021)
    if chain_variant:
        attack_ids -= {10340501,10340502,103405021}
        attack_ids |= {sid+10 for sid in allowed & {10340501,10340502}}
        if rank:
            attack_ids.add(103405121)
    for e in _events(state['events']):
        n, kind = e['occurrence'], e.get('event')
        common = ('event', 'occurrence')
        if kind == 'turn_start':
            _shape(e, common + ('turn',))
            turn = _int(e['turn'], turn+1, turn+1, '연속 관측 턴')
            last_attack = None
            continue
        if not turn:
            raise ValueError('턴 시작 관측 필요')
        row = dict(event=kind, occurrence=n, turn=turn)
        if kind == 'attack':
            _shape(e, common + ('skill_id', 'target_id', 'hit_observed'))
            sid = _int(e['skill_id'], 1, 10**10, '공격 스킬')
            if sid not in attack_ids:
                raise ValueError('현재 돌파의 검토된 공격 스킬 필요')
            last_attack = dict(occurrence=n, skill_id=sid, target_id=_id(e['target_id']), hit=_bool(e['hit_observed']))
            row.update(last_attack)
        elif kind == 'terrain_spawn':
            _shape(e, common + ('attack_occurrence', 'terrain_id', 'tile_id', 'candidates', 'complete_candidates_observed'))
            ref, instance, tile = (_id(e[k]) for k in ('attack_occurrence', 'terrain_id', 'tile_id'))
            if not last_attack or last_attack['occurrence'] != ref or ref in terrain_used or instance in terrain:
                raise ValueError('직전 공격당 미사용 고지대 생성 관측 필요')
            candidates = _distances(e['candidates'], tiles=True)
            if tile not in candidates or candidates[tile] is None or any(v['active'] and v['tile_id']==tile for v in terrain.values()):
                raise ValueError('관측 빈 타일 및 중복되지 않는 고지대 필요')
            complete = _bool(e['complete_candidates_observed'])
            nearest = min(v for v in candidates.values() if v is not None)
            ties = sorted(k for k,v in candidates.items() if v==nearest)
            terrain[instance] = dict(tile_id=tile, active=True, spawn_occurrence=n)
            terrain_used.add(ref)
            row.update(terrain_id=instance, tile_id=tile, nearest_observed_tiles=ties,
                       nearest_matches=(tile in ties if complete or tile not in ties else None),
                       complete_candidates_observed=complete, source_skill_id=10340909)
        elif kind == 'terrain_remove':
            _shape(e, common + ('terrain_id',))
            instance = _id(e['terrain_id'])
            if instance not in terrain or not terrain[instance]['active']:
                raise ValueError('활성 고지대 제거 관측 필요')
            terrain[instance].update(active=False, remove_occurrence=n)
            row['terrain_id'] = instance
        elif kind == 'terrain_occupancy':
            _shape(e, common + ('tile_id', 'high_ground_observed'))
            tile = _id(e['tile_id'])
            observed = _bool(e['high_ground_observed'])
            known = any(v['active'] and v['tile_id']==tile for v in terrain.values())
            row.update(tile_id=tile, generated_high_ground=known, high_ground_observed=observed,
                       generated_terrain_conflict=known and not observed,
                       nominal_damage_bonus_permille=800*observed, nominal_crit_damage_bonus_permille=300*observed)
        elif kind == 'summon_spawn':
            _shape(e, common + ('attack_occurrence', 'summon_id', 'model_id', 'tile_id'))
            ref, instance, tile = (_id(e[k]) for k in ('attack_occurrence', 'summon_id', 'tile_id'))
            if (not last_attack or last_attack['occurrence'] != ref or not last_attack['hit']
                    or last_attack['skill_id'] != 103404011 or ref in summon_used or instance in summons
                    or _id(e['model_id']) != 103409):
                raise ValueError('미사용 일반 매복 명중과 소환 모델 관측 필요')
            summons[instance] = dict(active=True, tile_id=tile, ambushed_target_id=last_attack['target_id'],
                                     spawn_occurrence=n, spawn_pulse_seen=False, action_ids=[])
            summon_used.add(ref)
            row.update(summon_id=instance, model_id=103409, source_skill_id=103409093)
        elif kind == 'taunt_status':
            _shape(e, common + ('summon_id','target_id','active_observed'))
            instance, target = _id(e['summon_id']), _id(e['target_id'])
            receipt = taunts.get((instance,target))
            if receipt is None:
                raise ValueError('동일 소환물의 이전 도발 부여 관측 필요')
            active = _bool(e['active_observed'])
            receipt.update(last_status_occurrence=n, active_observed=active)
            row.update(summon_id=instance,target_id=target,buff_id=401012,active_observed=active,
                       source_removed=not summons[instance]['active'],
                       defeat_cleanup_matches=(not active if not summons[instance]['active'] and summons[instance].get('hp')==0 else None))
        elif kind in ('summon_move', 'summon_remove', 'summon_pulse', 'summon_status'):
            extras = {'summon_move': ('tile_id',), 'summon_remove': (),
                      'summon_status': ('max_hp','hp','buff_received','displacement_received','control_received'), 'summon_pulse': (
                'phase','action_id','targets','complete_targets_observed','buff_targets','immediate_targets')}
            _shape(e, common + ('summon_id',) + extras[kind] + (('pre_cap_hp_observed',) if kind=='summon_status' and 'pre_cap_hp_observed' in e else ()))
            instance = _id(e['summon_id'])
            summon = summons.get(instance)
            if not summon or not summon['active']:
                raise ValueError('활성 소환물 관측 필요')
            row['summon_id'] = instance
            if summon.get('hp') == 0 and kind in ('summon_move','summon_pulse'):
                raise ValueError('체력 0으로 관측된 소환물의 행동 미지원')
            if kind == 'summon_move':
                summon['tile_id'] = _id(e['tile_id'])
                row['tile_id'] = summon['tile_id']
            elif kind == 'summon_remove':
                summon.update(active=False, remove_occurrence=n)
            elif kind == 'summon_status':
                max_hp = _int(e['max_hp'], 1, 10**9, '소환 최대 체력')
                hp = _int(e['hp'], 0, max_hp, '소환 현재 체력')
                buff, displacement, control = (_bool(e[k]) for k in ('buff_received','displacement_received','control_received'))
                summon.update(max_hp=max_hp, hp=hp)
                row.update(max_hp=max_hp, hp=hp, nominal_max_hp_cap=2000, hp_cap_matches=max_hp<=2000,
                           buff_immunity_matches=not buff, displacement_immunity_matches=not displacement,
                           control_immunity_matches=not control, source_skill_id=10340912)
                if 'pre_cap_hp_observed' in e:
                    pre = _int(e['pre_cap_hp_observed'],1,10**9,'상한 전 관측 최대 체력')
                    nominal = min(pre,2000)
                    row.update(pre_cap_hp_observed=pre, nominal_max_hp=nominal, hp_minus_nominal=max_hp-nominal, owner_inheritance_confirmed=False)
            else:
                phase = e['phase']
                if phase == 'spawn':
                    if summon['spawn_pulse_seen'] or summon['action_ids'] or e['action_id'] is not None or n <= summon['spawn_occurrence']:
                        raise ValueError('생성 시 1회 도발 관측 필요')
                    # No backdated pulse across any other observation or turn.
                    if not rows or rows[-1]['occurrence'] != summon['spawn_occurrence'] or rows[-1]['turn'] != turn:
                        raise ValueError('소환 직후 생성 도발 관측 필요')
                    summon['spawn_pulse_seen'] = True
                elif phase == 'action_end':
                    action = _id(e['action_id'])
                    if action in summon['action_ids']:
                        raise ValueError('소환물 행동 종료 중복')
                    summon['action_ids'].append(action)
                else:
                    raise ValueError('소환 생성 또는 행동 종료 관측 필요')
                targets = _distances(e['targets'])
                buffs, immediate = _ids(e['buff_targets']), _ids(e['immediate_targets'])
                if not immediate <= buffs <= set(targets):
                    raise ValueError('도발 대상 및 즉시 발동 대상 관측 관계 오류')
                complete = _bool(e['complete_targets_observed'])
                expected = {k for k,v in targets.items() if v<=3}
                excluded = summon['ambushed_target_id']
                for target in buffs:
                    taunts[instance,target] = dict(summon_id=instance,target_id=target,buff_id=401012,
                        last_grant_occurrence=n,last_status_occurrence=n,active_observed=True,nominal_duration_turns=2)
                row.update(phase=phase, action_id=e['action_id'], buff_id=401012, source_skill_id=103409111, nominal_duration_turns=2,
                           expected_observed_targets=sorted(expected), buff_targets=sorted(buffs), immediate_targets=sorted(immediate),
                           missing_observed_targets=sorted(expected-buffs), unexpected_targets=sorted(buffs-expected),
                           coverage_matches=(expected==buffs if complete or expected!=buffs else None),
                           complete_targets_observed=complete,
                           spawn_immediate_exception_matches=(excluded not in immediate if phase=='spawn' and excluded in buffs else None),
                           immediate_activation_rule_confirmed=False)
        else:
            raise ValueError('검토되지 않은 각인 관측 이벤트')
        rows.append(row)
    return dict(observations=rows, terrain=terrain, summons=summons, taunts=[taunts[k] for k in sorted(taunts)],
                automatic_target_selection=False,
                automatic_expiration=False, runtime_activation_confirmed=False, damage_scoring=False)


def key_observations(module, allowed, state, rank):
    """Isolated key receipts. No mutation of the damage or resource ledgers."""
    _shape(state, ('key_ids', 'events'))
    keys = _ids(state['key_ids'])
    if not keys or not keys <= {203401, 203403, 203404}:
        raise ValueError('검토된 고유키 장착 관측 필요')
    pro = 10340701 if rank < 4 else 10340702
    replacement = pro+10
    chain = 10340501 if rank == 0 else 10340502
    shield = 10340401 if rank < 2 else 10340403 if rank == 6 else 10340402
    valid = {shield, chain+10 if 203401 in keys else chain, replacement if 203403 in keys else pro}
    rows = []
    for e in _events(state['events']):
        kind, n = e.get('event'), e['occurrence']
        common = ('event', 'occurrence', 'skill_id')
        sid = _int(e.get('skill_id'), 1, 10**10, '관측 시전 스킬')
        if sid not in valid:
            raise ValueError('현재 돌파 및 고유키의 검토된 시전 필요')
        row = dict(event=kind, occurrence=n, skill_id=sid)
        if kind == 'ice_tile_cleanse':
            _shape(e, common + ('ice_tile_observed','debuffs_before','debuffs_after','extra_movement_observed'))
            if 203404 not in keys:
                raise ValueError('빙결계 정화 고유키 필요')
            on_tile = _bool(e['ice_tile_observed'])
            before, after = _ids(e['debuffs_before']), _ids(e['debuffs_after'])
            ice_ids = {330101,330102,330201,330202,330301}
            if not (before | after) <= ice_ids:
                raise ValueError('검토된 빙결계 디버프 ID만 필요')
            movement = _int(e['extra_movement_observed'], 0, 100, '관측 추가 이동')
            expected = set() if on_tile else before
            row.update(nominal_remaining=sorted(expected), observed_remaining=sorted(after),
                       cleanse_matches=expected==after, nominal_extra_movement=3*on_tile,
                       movement_minus_nominal=movement-3*on_tile, source_buff_id=1034090421)
        elif kind == 'pro_replacement':
            _shape(e, common + ('ally_distances','complete_allies_observed','isolation_stack_observed',
                                'defense_stacks_before','defense_stacks_after','point_cap','points_before','points_after'))
            if 203403 not in keys or sid != replacement:
                raise ValueError('프로의 수단 고유키 치환 시전 필요')
            allies = _distances(e['ally_distances'])
            complete = _bool(e['complete_allies_observed'])
            isolated = not any(v<=3 for v in allies.values())
            nominal = int(isolated) if complete or not isolated else None
            observed = _int(e['isolation_stack_observed'], 0, 1, '고립 스택 관측')
            before = _int(e['defense_stacks_before'],0,3,'방어 이전 스택')
            after = _int(e['defense_stacks_after'],0,3,'방어 이후 스택')
            cap = _int(e['point_cap'],1,1000,'지수 상한')
            pb, pa = (_int(e[k],0,cap,'지수 관측') for k in ('points_before','points_after'))
            row.update(base_skill_id=pro, coefficient_permille=1300, element='physical', nominal_stability_damage=2,
                       nominal_isolation_stack=nominal, observed_isolation_stack=observed,
                       isolation_matches=(nominal==observed if nominal is not None else None),
                       display_isolation_buff_id=103407111 if rank<4 else 103407121,
                       raw_grant_buff_id=10340711, isolation_callback_equivalence_confirmed=False,
                       defense_buff_id=pro, nominal_defense_after=min(3,before+2), defense_minus_nominal=after-min(3,before+2),
                       nominal_point_gain=4, nominal_points_after=min(cap,pb+4), points_minus_nominal=pa-min(cap,pb+4),
                       complete_allies_observed=complete)
        else:
            raise ValueError('검토되지 않은 고유키 관측 이벤트')
        rows.append(row)
    return dict(observations=rows, automatic_resource_mutation=False, runtime_activation_confirmed=False, damage_scoring=False)
