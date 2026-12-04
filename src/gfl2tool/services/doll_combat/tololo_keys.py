"""Isolated Tololo key candidates; never add a second damage modifier."""
from .receipts import _shape, _int, _events, _bool


def tololo_key_observations(module, allowed, state, rank):
    _shape(state, ('keys','events'))
    keys = state['keys']
    if module.DOLL_ID != 1025 or type(keys) is not list or any(type(k) is not int or k not in (202501,202502,202503,202504,202505,202506,901025,921025,92102501) for k in keys) or len(keys)!=len(set(keys)):
        raise ValueError('토로로 키 목록 필요')
    if len(set(keys)&set(range(202501,202507)))>3 or (92102501 in keys and 921025 not in keys):
        raise ValueError('고유키 장착 상한 또는 도약 단계 오류')
    rows, seen = [], set()
    for e in _events(state['events']):
        common = ('event','occurrence','isolated_observed','source_id')
        if e.get('isolated_observed') is not True:
            raise ValueError('격리 관측 필요')
        source = _int(e.get('source_id'),1,1000000,'원인 번호')
        kind = e.get('event')
        if (kind,source) in seen:
            raise ValueError('동일 원인 중복 관측')
        seen.add((kind,source))
        if kind=='weakness_purify':
            _shape(e,common+('weakness_hit','target_purifiable_count','removed_count'))
            _bool(e['weakness_hit'])
            count = _int(e['target_purifiable_count'],0,64,'정화 가능 버프')
            actual = _int(e['removed_count'],0,count,'정화 수')
            nominal = min(2,count) if 202505 in keys and e['weakness_hit'] else 0
            d = dict(nominal_removed=nominal,observed_removed=actual,candidate_error=actual-nominal,raw_purification_selection_confirmed=False)
        elif kind=='cover_ignore':
            _shape(e,common+('full_hp','full_stability','cover_ignore_percent'))
            _bool(e['full_hp'])
            _bool(e['full_stability'])
            actual = _int(e['cover_ignore_percent'],0,100,'엄폐 무시율')
            nominal = 10 if 202506 in keys and e['full_hp'] and e['full_stability'] else 0
            d = dict(nominal_cover_ignore_percent=nominal,candidate_error=actual-nominal,already_supported_scalar=True)
        elif kind=='extra_action':
            _shape(e,common+('extra_action_observed','observed_buff_ids','observed_movement_bonus'))
            _bool(e['extra_action_observed'])
            actual = e['observed_buff_ids']
            if type(actual) is not list or any(type(x) is not int or x not in (201201,205201) for x in actual) or len(set(actual))!=len(actual):
                raise ValueError('관측 대상 버프 목록 오류')
            movement = _int(e['observed_movement_bonus'],0,1,'추가 이동력')
            buffs = [201201,205201] if 202503 in keys and e['extra_action_observed'] else []
            nominal_move = int(202501 in keys and e['extra_action_observed'])
            d = dict(nominal_buff_ids=buffs,nominal_attack_percent=15 if buffs else 0,nominal_damage_percent=20 if buffs else 0,
                     nominal_movement_bonus=nominal_move,nominal_buff_duration=1,missing_buff_ids=sorted(set(buffs)-set(actual)),
                     unexpected_buff_ids=sorted(set(actual)-set(buffs)),movement_candidate_error=movement-nominal_move)
        elif kind=='skill_debuff':
            _shape(e,common+('skill_id','prior_ally_support_observed','observed_buff_id','observed_duration'))
            sid = _int(e['skill_id'],1,1000000000,'스킬 ID')
            _bool(e['prior_ally_support_observed'])
            if sid not in allowed or sid not in (10250501,10250502,10250701,10250702):
                raise ValueError('현재 돌파 블랙홀 반전 또는 초신성 격돌 필요')
            nominal = 301201 if sid in (10250501,10250502) and 202502 in keys else 401041 if sid in (10250701,10250702) and 202504 in keys and e['prior_ally_support_observed'] else None
            duration = 2 if nominal==301201 else 1 if nominal==401041 else 0
            actual = e['observed_buff_id']
            if actual is not None and (type(actual) is not int or actual not in (301201,401041)):
                raise ValueError('관측 상태 ID 오류')
            observed_duration = _int(e['observed_duration'],0,64,'관측 지속시간')
            if (actual is None)!=(observed_duration==0):
                raise ValueError('상태 및 지속시간 불일치')
            d = dict(skill_id=sid,displayed_buff_candidate=nominal,displayed_duration=duration,
                     observed_buff_id=actual,observed_duration=observed_duration,candidate_matches=actual==nominal and duration==observed_duration,
                     raw_application_path_confirmed=False,immunity_confirmed=False)
        elif kind=='imprint_damage':
            _shape(e,common+('points','point_cap','observed_bonus_percent'))
            cap = _int(e['point_cap'],1,64,'지수 상한')
            points = _int(e['points'],0,cap,'지수')
            actual = _int(e['observed_bonus_percent'],0,100,'피해 증가')
            nominal = 7 if 901025 in keys and points<cap else 0
            d = dict(nominal_damage_percent=nominal,candidate_error=actual-nominal,already_supported_scalar=True)
        else:
            raise ValueError('검토되지 않은 토로로 키 관측')
        rows.append(dict(event=kind,occurrence=e['occurrence'],source_id=source,detail=d))
    return dict(events=rows,automatic_effects=False,damage_scoring=False,source_identity_verified=False)
