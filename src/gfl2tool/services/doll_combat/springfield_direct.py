"""Explicit Springfield direct skill receipts; no automatic target/effect selection."""
from fractions import Fraction

from .receipts import _int, _shape, _bool
from .springfield_overflow import _amount
from .springfield_talis import _id, _delta


def stability_state(entries, allies):
    if not isinstance(entries, list) or len(entries) != len(allies):
        raise ValueError('아군별 안정 지수 초기 관측 필요')
    result = {}
    for entry in entries:
        _shape(entry, ('recipient_id', 'before', 'cap'))
        ident = _id(entry['recipient_id'])
        cap = _int(entry['cap'], 1, 1000000, '안정 상한')
        if ident not in allies or ident in result:
            raise ValueError('아군 안정 지수 대상 오류')
        result[ident] = (_int(entry['before'], 0, cap, '초기 안정'), cap)
    return result


def key_state(keys):
    if not isinstance(keys, list) or any(type(k) is not int or k not in (204701, 204702, 204703, 204704, 204705, 204706, 901047, 921047) for k in keys) or len(keys) != len(set(keys)):
        raise ValueError('스프링필드 장착 키 목록 오류')
    return set(keys)


def stability_row(stability):
    return {str(k): dict(value=v[0], cap=v[1]) for k,v in stability.items()}


def direct_receipt(e, rank, allowed, keys, hp, stability, insight):
    _shape(e, ('event', 'occurrence', 'action_id', 'skill_id', 'effective_attack', 'center_id', 'center_distance', 'hits', 'heals', 'isolated_observed'))
    sid = e['skill_id']
    ultimate = 10470401 if rank < 2 else 10470402 if rank < 5 else 10470403
    info = 10470501 if rank < 4 else 10470502
    heal = 10470701 if rank == 0 else 10470702
    if type(sid) is not int or sid not in allowed or sid not in (10470101, ultimate, info, heal) or e['isolated_observed'] is not True:
        raise ValueError('현재 돌파의 직접 스킬 관측 필요')
    attack = _amount(e['effective_attack'], '공격력', True)
    center = _id(e['center_id'])
    distance = _int(e['center_distance'], 0, 10 if sid == ultimate and insight else 9, '중심 거리')
    hits, heals = e['hits'], e['heals']
    if not isinstance(hits, list) or len(hits) > 64 or not isinstance(heals, list) or len(heals) > 12:
        raise ValueError('직접 스킬 대상 목록 오류')
    if sid == heal:
        if hits or center not in hp or not heals or (921047 not in keys and len(heals) != 1):
            raise ValueError('치료 대상 오류')
    elif center in hp or not hits or (sid != ultimate and len(hits) != 1) or (sid != ultimate and heals):
        raise ValueError('공격 대상 오류')
    rate = 800 if sid in (ultimate, 10470101) else 1300 if sid == 10470501 else 1500
    stable = 2 if sid in (ultimate, 10470101) else 4
    hit_rows, heal_rows, seen = [], [], set()
    for h in hits:
        _shape(h, ('target_id', 'distance_to_center', 'damage_basis_observed', 'stability_before', 'stability_after'))
        target = _id(h['target_id'])
        d = _int(h['distance_to_center'], 0, (4 if rank >= 5 else 3) if sid == ultimate else 0, '범위 거리')
        if target in hp or target in seen or (target == center and d != 0):
            raise ValueError('공격 대상 중복/거리 오류')
        seen.add(target)
        before = _int(h['stability_before'], 0, 1000000, '적 안정 전')
        after = _int(h['stability_after'], 0, before, '적 안정 후')
        basis = attack*Fraction(rate, 1000)
        observed = None if h['damage_basis_observed'] is None else _amount(h['damage_basis_observed'], '공격 기초값')
        hit_rows.append(dict(target_id=target, exact_nominal_damage_basis=str(basis), exact_damage_basis_error=None if observed is None else str(observed-basis), nominal_stability_damage=stable, observed_stability_damage=before-after, stability_candidate_error=before-after-min(before,stable)))
    if hits and center not in seen:
        raise ValueError('중심 공격 관측 누락')
    seen.clear()
    heal_rate = (1000 if rank < 2 else 1200) if sid == ultimate else (1000 if rank == 0 else 1300)
    recovery = (2 if rank < 2 else 6) if sid == ultimate else 3
    for h in heals:
        _shape(h, ('recipient_id', 'distance', 'hp_before', 'hp_after', 'max_hp', 'heal_offered', 'stability_before', 'stability_after', 'broken_before', 'isolated_observed'))
        recipient = _id(h['recipient_id'])
        if recipient not in hp or recipient in seen or h['isolated_observed'] is not True or recipient not in stability:
            raise ValueError('치료 수신자/안정 원장 오류')
        if sid == heal:
            d = _int(h['distance'], 0, 9, '치료 거리')
            if recipient == center and d != distance:
                raise ValueError('중심 치료 거리 불일치')
        elif h['distance'] is not None:
            raise ValueError('전원 회복 거리 제한 미적용')
        seen.add(recipient)
        before = _amount(h['hp_before'], '체력 전', True)
        maximum = _amount(h['max_hp'], '최대 체력', True)
        if hp[recipient] != (before, maximum):
            raise ValueError('치료 체력 원장 불연속')
        recovered, overflow = _delta(h['hp_before'], h['hp_after'], h['heal_offered'], h['max_hp'])
        offered = _amount(h['heal_offered'], '상한 전 회복')
        nominal = attack*Fraction(heal_rate, 1000)
        # The key's accept_heal command is a separate candidate, not a settled stacking rule.
        low_hp = 204704 in keys and before*5 < maximum*4
        key_heal = nominal*Fraction(115,100) if low_hp else nominal
        sb, cap = stability[recipient]
        if _int(h['stability_before'], 0, cap, '안정 전') != sb:
            raise ValueError('치료 안정 원장 불연속')
        sa = _int(h['stability_after'], sb, cap, '안정 후')
        broken = _bool(h['broken_before'])
        key_recovery = recovery + (2 if 204706 in keys and broken else 0)
        heal_rows.append(dict(recipient_id=recipient, exact_nominal_heal=str(nominal), exact_heal_error=str(offered-nominal), low_hp_key_active=low_hp, exact_key_heal_candidate=str(key_heal), exact_key_heal_error=str(offered-key_heal), exact_hp_recovered=str(recovered), exact_overflow=str(overflow), nominal_stability_recovery=recovery, key_stability_recovery_candidate=key_recovery, observed_stability_recovery=sa-sb, stability_candidate_error=sa-min(cap,sb+key_recovery)))
        hp[recipient] = (_amount(h['hp_after'], '체력 후', True), maximum)
        stability[recipient] = (sa, cap)
    if sid == ultimate and seen != {k for k,v in hp.items() if v[0] > 0}:
        raise ValueError('수호의 길 생존 아군 회복 관측 누락')
    if sid == heal and center not in seen:
        raise ValueError('중심 치료 관측 누락')
    return dict(skill_id=sid, hit_observations=hit_rows, heal_observations=heal_rows,
                element=None if sid == heal else 'physical' if sid == 10470101 else 'water',
                nominal_pull_distance=3 if sid == ultimate and 204701 in keys else 0,
                nominal_pre_attack_cleanse=1 if sid in (ultimate, info) and 204702 in keys else 0,
                nominal_water_weakness_buff=104709041 if sid in (ultimate, info) and 204705 in keys else None,
                nominal_dispel_count=(1 if rank < 2 else 2) if sid == ultimate else 0,
                target_completeness_confirmed=False, damage_formula_confirmed=False)
