"""Peritya explicit attack snapshots; nominal effects, never extra applied damage."""
from .receipts import _bool, _int, _shape
from .peritya_keys import validate_keys, key_event

KEYS = {202101,202102,202103,202104,202105,202106}
ENHANCED = 102109081
ROSTER_SUPPORT_EVENT = "peritya_support_if_available"


def nominal_support_gain(rank, moved):
    return 1+2*int(rank>=5 and not moved)


def nominal_support_skill(rank, leap, support_index):
    return ENHANCED if leap and support_index%3==0 else 102108031 if rank==6 else 102108011


def prepare_peritya(scenario, roster):
    values = scenario.get('peritya_observations', [])
    if type(values) is not list or len(values)>4:
        raise ValueError('페리티아 관측 목록 오류')
    configs = {}
    for v in values:
        _shape(v, ('unit_id','keys','leap','imprint','point_cap','complete_support_history','attacks'))
        u = _int(v['unit_id'],1,1000000,'페리티아 ID')
        if u in configs or roster.get(u,{}).get('doll_id')!=1021:
            raise ValueError('고유 페리티아 명단 필요')
        keys = v['keys']
        validate_keys(keys)
        attacks = v['attacks']
        if type(attacks) is not list or len(attacks)>64:
            raise ValueError('페리티아 공격 관측 목록 오류')
        by_anchor = {}
        previous = 0
        for a in attacks:
            _shape(a, ('anchor_occurrence','primary_target_id','remaining_movement','moved_before','targets','support_points') + (('key_state',) if isinstance(a,dict) and 'key_state' in a else ()))
            n = _int(a['anchor_occurrence'],previous+1,1000000,'공격 발생 번호')
            previous = n
            by_anchor[n] = a
        configs[u] = dict(keys=sorted(keys),leap=_bool(v['leap']),imprint=_bool(v['imprint']),
                          point_cap=_int(v['point_cap'],1,64,'지수 상한'),complete_support_history=_bool(v['complete_support_history']),
                          attacks=by_anchor)
    return configs


def attack_candidate(config, link, details, rank, support_index):
    a = config['attacks'].get(link['anchor_occurrence'])
    if a is None:
        raise ValueError('페리티아 공격 상태 관측 필요')
    keys = config['keys']
    sid = link['skill_id']
    support = link['attack_kind']=='support'
    enhanced = sid==ENHANCED
    primary = _int(a['primary_target_id'],1,1000000,'주 대상')
    if primary not in {d['target_id'] for d in details}:
        raise ValueError('주 대상 피해 관측 필요')
    movement = _int(a['remaining_movement'],0,64,'잔여 이동력')
    moved = _bool(a['moved_before'])
    if support and config['leap'] and config['complete_support_history'] and sid!=nominal_support_skill(rank,config['leap'],support_index):
        raise ValueError('도약키 지원 변형 순서 오류')
    if enhanced and (not config['leap'] or not config['complete_support_history']):
        raise ValueError('도약키 변형의 완전한 지원 기록 필요')
    targets = a['targets']
    if type(targets) is not list or len(targets)!=len(details):
        raise ValueError('대상별 관측 필요')
    out = []
    for t,d in zip(targets,details):
        _shape(t, ('target_id','debuff_count','displacement_immune','distance_to_primary'))
        if _int(t['target_id'],1,1000000,'대상')!=d['target_id']:
            raise ValueError('대상 순서 불일치')
        debuffs = _int(t['debuff_count'],0,64,'디버프 수')
        immune = _bool(t['displacement_immune'])
        distance = _int(t['distance_to_primary'],0,1000,'주 대상 거리')
        if (t['target_id']==primary)!=(distance==0):
            raise ValueError('도약 지원 범위 또는 주 대상 거리 오류')
        # 3x3 uses explicitly supplied Chebyshev distance, not map inference.
        if enhanced and distance>1:
            raise ValueError('도약 지원 3x3 범위 밖')
        stability = 2 if enhanced else 1 if support else 2 if sid in (10210401,10210402,10210403) else 3 if sid in (10210701,10210702,10210711,10210712) else 1
        if sid in (10210511,10210512) and t['target_id']==primary:
            stability += 4
        out.append(dict(target_id=t['target_id'],debuff_count=debuffs,displacement_immune=immune,distance_to_primary=distance,
                        nominal_stability=stability,acid_debuff_damage_percent=min(debuffs,5)*5 if config['leap'] and link['element']=='acid' else 0,
                        displacement_damage_percent=15 if sid in (10210711,10210712) and immune else 0))
    points = a['support_points']
    gain = None
    if support:
        _shape(points, ('before','after'))
        cap = config['point_cap']
        before = _int(points['before'],0,cap,'이전 지수')
        after = _int(points['after'],0,cap,'이후 지수')
        nominal = nominal_support_gain(rank,moved)
        expected = min(cap,before+nominal)
        gain = dict(before=before,after=after,nominal_gain=nominal,expected_after=expected,error=after-expected,overflow=max(0,before+nominal-cap))
    elif points is not None:
        raise ValueError('지원 지수는 지원 공격에만 입력')
    key_state = None
    if 'key_state' in a:
        raw = a['key_state']
        _shape(raw, ('remainder','stability_damage','action_end','self_debuff_ids'))
        key_state = key_event(keys,remainder=raw['remainder'],stability_damage=raw['stability_damage'],
            remaining_movement=movement,moved_before=moved,action_end=raw['action_end'],self_debuff_ids=raw['self_debuff_ids'])
    result = dict(keys=keys,leap=config['leap'],imprint=config['imprint'],primary_target_id=primary,
                remaining_movement=movement,moved_before=moved,support_index=support_index if support else None,
                support_history_declared_complete=config['complete_support_history'],nominal_coefficient_permille=500 if support else 1000 if sid in (10210401,10210402,10210403) else 900 if sid in (10210701,10210702,10210711,10210712) else 850,
                movement_damage_percent=min(movement,3)*10 if support else 0,
                imprint_damage_percent=7 if config['imprint'] and not support and link['hit_list_complete'] and len(details)>=2 else 0,
                ultimate_target_damage_percent=min(len(details),3 if sid==10210401 else 5)*5 if sid in (10210401,10210402,10210403) and link['hit_list_complete'] else None,
                cleanse_self_max=2 if 202103 in keys and not moved else 0,
                movement_buff_candidate=202102 in keys and movement>0,
                ultimate_pull_candidate=config['leap'] and sid in (10210401,10210402,10210403),
                ultimate_pull_nominal_tiles=2 if config['leap'] and sid in (10210401,10210402,10210403) else 0,
                target_effects=out,support_gain=gain,final_damage_confirmed=False)
    if key_state is not None:
        result['key_state_receipt'] = key_state
    return result
