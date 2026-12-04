"""Explicit refraction status lifecycle; the bearer's allies are not Tololo's allies."""
from .receipts import _shape, _int


def refraction_grant(stacks, target, amount):
    before = stacks.get(target, 0)
    after = min(99, before+amount)
    stacks[target] = after
    return dict(target_id=target, stacks_before=before, nominal_grant=amount,
                stacks_after=after, raw_cap=99)


def refraction_action(event, stacks, seen):
    _shape(event, ('event','occurrence','isolated_observed','target_id','action_id',
                   'stacks_observed','same_side_candidates','stunned_ids'))
    target = _int(event['target_id'],1,1000000,'굴절 보유 적')
    action = _int(event['action_id'],1,1000000,'적 행동 번호')
    before = stacks.get(target,0)
    if action in seen or _int(event['stacks_observed'],0,99,'굴절 스택')!=before:
        raise ValueError('성광 굴절 행동 중복 또는 스택 불연속')
    seen.add(action)
    candidates = event['same_side_candidates']
    if not isinstance(candidates,list) or len(candidates)>64:
        raise ValueError('보유자와 같은 진영의 관측 후보 필요')
    distances = {}
    for c in candidates:
        _shape(c,('target_id','distance'))
        cid = _int(c['target_id'],1,1000000,'동일 진영 대상')
        if cid==target or cid in distances:
            raise ValueError('자기 자신 또는 중복 대상 미지원')
        distances[cid] = _int(c['distance'],1,1000000,'관측 거리')
    eligible = sorted(cid for cid,d in distances.items() if d<=3 and before>=3)
    actual = event['stunned_ids']
    if not isinstance(actual,list) or any(type(i) is not int for i in actual) or len(actual)!=len(set(actual)) or not set(actual)<=set(eligible):
        raise ValueError('조건 밖 기절 관측')
    return dict(target_id=target,stacks=before,threshold=3,nominal_stun_buff_id=401041,
                nominal_duration=1,eligible_observed_ids=eligible,observed_stunned_ids=sorted(actual),
                eligible_without_observed_stun=sorted(set(eligible)-set(actual)),
                radius=3,recipient_relation='same_side_as_bearer',self_targeting_unverified=True,
                immunity_and_candidate_completeness_unverified=True,automatic_control=False)


def refraction_end(event, stacks):
    _shape(event,('event','occurrence','isolated_observed','remaining'))
    remaining = event['remaining']
    if not isinstance(remaining,list) or len(remaining)>64:
        raise ValueError('전체턴 종료 굴절 관측 목록 필요')
    expected = {k:max(0,v-1) for k,v in stacks.items() if v}
    supplied = {}
    for r in remaining:
        _shape(r,('target_id','stacks_after'))
        t = _int(r['target_id'],1,1000000,'굴절 대상')
        if t in supplied:
            raise ValueError('중복 굴절 대상')
        supplied[t] = _int(r['stacks_after'],0,99,'굴절 잔여')
    if supplied!=expected:
        raise ValueError('전체턴 종료 굴절 감소 불일치 또는 누락')
    stacks.clear()
    stacks.update({k:v for k,v in supplied.items() if v})
    return dict(nominal_decay=1,remaining_by_target=dict(stacks),automatic_decay=False)
