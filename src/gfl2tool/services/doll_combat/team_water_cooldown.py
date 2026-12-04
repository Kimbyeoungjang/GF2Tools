"""Optional continuous observations for Tololo's reviewed recast and leap rules."""
from .receipts import _int, _shape
from .profile import _rank_catalog
from .sentinel_tololo import SKILL_RECAST_RULES


def cooldown_clock(state, rank, other, turns, leap_links):
    _shape(state, ('initial','observations'))
    grades, _ = _rank_catalog()
    skills = {r['skill_id'] for r in grades[1025,rank] if r['skill_id'] in (10250501,10250502) or r['skill_id'] in SKILL_RECAST_RULES}
    initial = state['initial']
    _shape(initial, tuple(str(s) for s in skills))
    values = {s:_int(initial[str(s)],0,64,'초기 쿨타임') for s in skills}
    snapshots = {0:dict(initial)}
    expected = {}
    ordered_turns = sorted(turns)
    if any(turns[b]!=turns[a]+1 for a,b in zip(ordered_turns,ordered_turns[1:])):
        raise ValueError('연속 쿨타임 원장은 중간 턴 생략 불가')
    for n in ordered_turns[1:]:
        for s in skills:
            expected[n,s] = ('turn_tick',None)
    for n, e in other.items():
        if e['event']=='tololo_attack' and e['hit']['selection']['skill_id'] in skills:
            expected[n,e['hit']['selection']['skill_id']] = ('cast',e)
    for link in leap_links:
        if link['event']=='ally_water_cooldown':
            expected[link['occurrence'],link['detail']['skill_id']] = ('leap',link)
    observations = state['observations']
    if not isinstance(observations,list) or len(observations)>192:
        raise ValueError('쿨타임 관측 목록 오류')
    last, rows = (0,0), []
    for e in observations:
        _shape(e, ('occurrence','skill_id','event','before','after','after_cast','isolated_observed'))
        n = _int(e['occurrence'],1,1000000,'쿨타임 발생 번호')
        sid = _int(e['skill_id'],1,1000000000,'쿨타임 스킬 ID')
        key = n,sid
        if key<=last or key not in expected or e['isolated_observed'] is not True:
            raise ValueError('쿨타임 관측 순서/출처 불일치')
        last = key
        kind, source = expected.pop(key)
        before = _int(e['before'],0,64,'쿨타임 전')
        after = _int(e['after'],0,64,'쿨타임 후')
        if kind!=e['event'] or before!=values[sid]:
            raise ValueError('쿨타임 연속성 오류')
        if kind=='cast':
            if before!=0:
                raise ValueError('쿨타임이 남은 스킬 시전 미지원')
            base = _int(e['after_cast'],0,64,'시전 직후 쿨타임')
            reduction = 0
            if sid in SKILL_RECAST_RULES:
                _, r, threshold, _, _, _ = SKILL_RECAST_RULES[sid]
                reduction = r if source['own_buff_count']>=threshold else 0
            nominal = max(0,base-reduction)
            if after>base:
                raise ValueError('시전 이후 쿨타임 증가 미지원')
        else:
            if e['after_cast'] is not None or after>before:
                raise ValueError('비시전 쿨타임 관측 오류')
            nominal = max(0,before-1)
            if kind=='leap':
                if any(source['trigger_occurrence']<k<n and row['event']=='tololo_attack' for k,row in other.items()):
                    raise ValueError('다음 토로로 공격 전 도약키 쿨타임 관측 필요')
                detail = source['detail']
                # Raw leap receipts retain the pre-effect value in the input.
                if detail['nominal_after']!=nominal or detail['observed_after']!=after or detail['observed_before']!=before:
                    raise ValueError('도약키 쿨타임 원장 불일치')
                source['cooldown_continuity_confirmed'] = True
        values[sid] = after
        snapshots[n] = {str(k):v for k,v in sorted(values.items())}
        rows.append(dict(occurrence=n,skill_id=sid,event=kind,before=before,after=after,
                         after_cast=e['after_cast'],nominal_after=nominal,candidate_error=after-nominal))
    if expected:
        raise ValueError('필수 시전/턴/도약 쿨타임 관측 누락')
    return dict(initial=dict(initial),events=rows,final={str(k):v for k,v in sorted(values.items())},
                observed_continuity=True,automatic_tick=False,automatic_recast=False,base_cast_cooldown_verified=False), snapshots
