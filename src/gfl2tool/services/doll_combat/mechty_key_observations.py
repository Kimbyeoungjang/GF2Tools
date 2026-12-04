"""Independent explicit fixed-key observations, not simulated or scored effects."""
from .receipts import _shape, _int


def _ids(raw):
    if type(raw) is not list or len(raw)>64:
        raise ValueError('관측 버프 목록 오류')
    ids = [_int(i,1,10**10,'관측 버프 ID') for i in raw]
    if len(ids)!=len(set(ids)):
        raise ValueError('관측 버프 ID 중복')
    return set(ids)


def compile_key_observations(keys, raw):
    if not isinstance(raw,dict):
        raise ValueError("고유키 관측 객체 필요")
    _shape(raw, tuple(k for k in ('random_buffs','incoming_hits') if k in raw))
    if not raw:
        raise ValueError('고유키 관측 목록 필요')
    result = dict(scope='independent_explicit_observations',damage_scoring=False,
                  automatic_buff_application=False,actual_trigger_confirmed=False)
    for field,key in (('random_buffs',205101),('incoming_hits',205106)):
        if field not in raw:
            continue
        if key not in keys:
            raise ValueError('관측 고유키 장착 필요')
        rows = raw[field]
        if type(rows) is not list or not 1<=len(rows)<=256:
            raise ValueError('고유키 관측 1~256개 필요')
        seen = set()
        receipts = []
        for row in rows:
            fields = ('observation_id','before_buff_ids','after_buff_ids','observed_granted_buff_id') if key==205101 else ('observation_id','positive_buff_ids','hit_kind')
            _shape(row, fields)
            oid = _int(row['observation_id'],1,10**6,'관측 ID')
            if oid in seen:
                raise ValueError('관측 ID 중복')
            seen.add(oid)
            if key==205101:
                before,after = _ids(row['before_buff_ids']),_ids(row['after_buff_ids'])
                grant = row['observed_granted_buff_id']
                if grant is not None:
                    grant = _int(grant,1,10**10,'관측 부여 버프')
                    if grant not in after:
                        raise ValueError('부여 관측 버프가 이후 목록에 없음')
                receipts.append(dict(observation_id=oid,observed_granted_buff_id=grant,
                    before_buff_ids=sorted(before),after_buff_ids=sorted(after),new_buff_ids=sorted(after-before),
                    removed_buff_ids=sorted(before-after),grant_already_present_before=grant in before,
                    nominal_duration_turns=1,actual_duration_confirmed=False,
                    probability_confirmed=False,grant_attribution_confirmed=False))
            else:
                ids = _ids(row['positive_buff_ids'])
                kind = row['hit_kind']
                if kind not in ('single','area','other','unknown'):
                    raise ValueError('관측 피격 종류 오류')
                eligible = False if len(ids)<2 or kind in ('area','other') else True if kind=='single' else None
                receipts.append(dict(observation_id=oid,positive_buff_ids=sorted(ids),positive_buff_count=len(ids),
                    hit_kind=kind,nominal_condition_met=eligible,nominal_received_damage_modifier_permille=None if eligible is None else -200 if eligible else 0,
                    actual_final_damage_confirmed=False,hit_classification_confirmed=False))
        result[field] = receipts
    return result
