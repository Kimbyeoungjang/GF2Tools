"""First leap-key isolated observations, not a second resource gain engine."""
from .receipts import _shape, _int, _events


def leap_one_observations(module, allowed, state, rank):
    _shape(state,('keys','owner_id','events'))
    keys = state['keys']
    if module.DOLL_ID!=1025 or not isinstance(keys,list) or any(type(k) is not int for k in keys) or len(keys)!=len(set(keys)) or 921025 not in keys:
        raise ValueError('토로로 도약키 1단계 장착 필요')
    owner = _int(state['owner_id'],1,1000000,'토로로 ID')
    hits, casts = set(), set()
    rows = []
    for e in _events(state['events']):
        common = ('event','occurrence','isolated_observed')
        if e.get('isolated_observed') is not True:
            raise ValueError('격리 관측 필요')
        kind = e['event']
        if kind=='active_skill_gain':
            _shape(e,common+('cast_id','skill_id','points_before','points_after_gain'))
            cast = _int(e['cast_id'],1,1000000,'시전 번호')
            sid = _int(e['skill_id'],1,1000000000,'스킬 ID')
            if cast in casts or sid not in allowed or sid not in module.DIRECT_RECEIPTS or sid==10250101:
                raise ValueError('현재 돌파 액티브 스킬 및 고유 시전 필요')
            casts.add(cast)
            before = _int(e['points_before'],0,6,'지수 전')
            after = _int(e['points_after_gain'],before,6,'지수 후')
            candidate = min(6,before+2)
            detail = dict(skill_id=sid,cast_id=cast,nominal_gain=2,nominal_after=candidate,
                          observed_after=after,candidate_error=after-candidate,
                          extra_action_consumption_included=False)
        elif kind=='ally_water_cooldown':
            _shape(e,common+('hit_id','source_unit_id','same_side_observed','element','positive_damage_observed','skill_id','cooldown_before','cooldown_after'))
            hit = _int(e['hit_id'],1,1000000,'원인 공격 번호')
            source = _int(e['source_unit_id'],1,1000000,'아군 공격자')
            sid = _int(e['skill_id'],1,1000000000,'스킬 ID')
            if hit in hits or source==owner or e['same_side_observed'] is not True or e['element']!='water' or e['positive_damage_observed'] is not True or sid not in allowed or sid not in (10250501,10250502):
                raise ValueError('다른 아군의 탁류 실피해와 현재 돌파 블랙홀 반전 필요')
            hits.add(hit)
            before = _int(e['cooldown_before'],0,64,'쿨타임 전')
            after = _int(e['cooldown_after'],0,before,'쿨타임 후')
            candidate = max(0,before-1)
            detail = dict(skill_id=sid,hit_id=hit,source_unit_id=source,nominal_reduction=1,
                          nominal_after=candidate,observed_after=after,candidate_error=after-candidate,
                          source_identity_verified=False,trigger_cardinality_confirmed=False)
        else:
            raise ValueError('검토되지 않은 1단계 도약키 이벤트')
        rows.append(dict(event=kind,occurrence=e['occurrence'],detail=detail))
    return dict(events=rows,automatic_gain=False,automatic_cooldown=False,automatic_recast=False,
                continuous_resource_state=False,raw_trigger_marker_runtime_confirmed=False)
