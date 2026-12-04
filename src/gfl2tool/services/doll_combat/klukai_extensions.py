"""Explicit Klukai passive, Tusk and precision-attack research receipts."""
from .klukai_acid import acid_observations, _basis, _id, _unique
from .receipts import _shape, _int, _bool, _events
from .springfield_overflow import _amount


def _observed(value):
    return None if value is None else _amount(value, '관측 기초값')


def _candidates(items, excluded=()):
    if type(items) is not list or len(items)>64:
        raise ValueError('거리 후보 목록 필요')
    result = {}
    for item in items:
        _shape(item, ('target_id','distance'))
        target = _id(item['target_id'])
        if target in result or target in excluded:
            raise ValueError('중복 또는 사망 대상 후보')
        result[target] = _int(item['distance'],0,1000000,'거리')
    return result


def _tusk_hit(e, counter, sources, used, dead):
    _shape(e, ('event','occurrence','isolated_observed','source_occurrence','child_skill_id',
               'attack','counter_observed','candidates','hits'))
    source = _id(e['source_occurrence'])
    if source not in sources:
        raise ValueError('선행 액티브 공격 관측 필요')
    _unique(used, ('tusk',source))
    sid = _int(e['child_skill_id'],1,10**10,'터스크 자식 스킬')
    if sid!=105209081:
        raise ValueError('수식이 확인된 터스크 자식 스킬 필요')
    if _int(e['counter_observed'],0,99999,'터스크 누적 기록')!=counter:
        raise ValueError('터스크 누적 기록 불일치')
    candidates = _candidates(e['candidates'],dead)
    hits = e['hits']
    if type(hits) is not list or len(hits)!=min(3,len(candidates)) or not hits:
        raise ValueError('최근접 최대 3기 명중 관측 필요')
    attack = _amount(e['attack'],'참조 공격력',True)
    selected = {}
    for h in hits:
        _shape(h, ('target_id','observed_basis'))
        target = _id(h['target_id'])
        if target not in candidates or target in selected:
            raise ValueError('터스크 명중 대상 오류')
        selected[target] = _basis(attack,1000+counter*100,_observed(h['observed_basis']))
    if sorted(candidates[i] for i in selected)!=sorted(candidates.values())[:len(selected)]:
        raise ValueError('최근접 대상 조건 불일치')
    return dict(source_occurrence=source,child_skill_id=sid,counter=counter,
                hits=[dict(target_id=i,**v) for i,v in sorted(selected.items())],
                candidate_completeness_confirmed=False,cover_ignore_displayed=True,
                raw_dispatch_id=340700,automatic_debuff_grant=False)


def passive_observations(module, allowed, state, rank):
    """Merge validated acid receipts with explicit passive/Tusk observations."""
    _shape(state, ('acid','initial_zeal','initial_tusk_counter','events'))
    acid = acid_observations(module,allowed,state['acid'],rank)
    leap = 921052 in state['acid']['keys']
    cap = 8 if rank<2 else 12
    zeal = _int(state['initial_zeal'],0,cap,'초기 호승심')
    counter = _int(state['initial_tusk_counter'],0,99999,'초기 터스크 기록')
    if not leap and counter:
        raise ValueError('도약키 장착 필요')
    timeline = [(r['occurrence'],False,r) for r in acid['events']]
    timeline.extend((e['occurrence'],True,e) for e in _events(state['events']))
    if len({n for n,_,_ in timeline})!=len(timeline):
        raise ValueError('공통 이벤트 번호 중복')
    used, dead, sources, triggers = set(), set(), set(), set()
    rows, tick_projections = [], []
    acid_inputs = {r['occurrence']:r for r in state['acid']['events']}
    alive = True
    for n, extension, e in sorted(timeline,key=lambda r:r[0]):
        kind = e['event']
        if not extension:
            d = e['detail']
            if kind=='provider_death':
                alive = False
            if kind=='toxic_burst' and d['trigger']=='death':
                dead.add(d['target_id'])
                triggers.add(n)
            elif kind=='acid_tick':
                triggers.add(n)
                original = acid_inputs[n]
                attack = _amount(original['attack'],'참조 공격력',True)
                tick_projections.append(dict(occurrence=n,target_id=d['target_id'],zeal=zeal,
                    acid_stacks=d['stacks'],outgoing_acid_bonus_percent=zeal*5,
                    leap_display_candidate=_basis(attack,d['stacks']*(120+10*zeal*leap),
                                                 _observed(original['observed_basis'])),
                    outgoing_bonus_applied=False))
            continue
        if not alive or e.get('isolated_observed') is not True:
            raise ValueError('생존 부여자의 분리 관측 필요')
        common = ('event','occurrence','isolated_observed')
        if kind in ('skill_end','own_active_damage','ally_acid_damage','battle_start'):
            _shape(e,common+('source_id','skill_id','zeal_after'))
            source = _id(e['source_id'])
            _unique(used,('zeal',kind,source))
            sid = e['skill_id']
            if kind in ('skill_end','own_active_damage'):
                if type(sid) is not int or sid not in allowed or sid==10520101 and kind=='own_active_damage':
                    raise ValueError('현재 돌파의 스킬 관측 필요')
            elif sid is not None:
                raise ValueError('외부 원인에는 자신의 스킬 ID 불가')
            if kind=='battle_start':
                if rank<2 or n!=min(r[0] for r in timeline) or zeal!=0:
                    raise ValueError('2돌 이상 초기 호승심 부여 조건 필요')
                gain = 3
            else:
                gain = int(kind=='skill_end') if rank<2 else int(kind in ('own_active_damage','ally_acid_damage'))
            after = _int(e['zeal_after'],0,cap,'호승심 이후')
            if after!=min(cap,zeal+gain):
                raise ValueError('호승심 증가 불일치')
            d = dict(zeal_before=zeal,zeal_after=after,nominal_gain=gain,
                     acid_damage_bonus_percent=after*5,source_identity_confirmed=False)
            zeal = after
            if kind=='own_active_damage':
                sources.add(n)
        elif kind=='tusk_counter':
            _shape(e,common+('source_occurrence','counter_after'))
            source = _id(e['source_occurrence'])
            if not leap or source not in triggers:
                raise ValueError('도약키 및 선행 강산 주입/사망 효과 필요')
            _unique(used,('counter',source))
            after = _int(e['counter_after'],0,99999,'터스크 기록 이후')
            if after!=min(99999,counter+1):
                raise ValueError('터스크 누적 기록 불일치')
            d = dict(source_occurrence=source,counter_before=counter,counter_after=after)
            counter = after
        elif kind=='tusk_attack':
            if not leap:
                raise ValueError('도약키 장착 필요')
            d = _tusk_hit(e,counter,sources,used,dead)
        else:
            raise ValueError('검토되지 않은 패시브 관측')
        rows.append(dict(occurrence=n,event=kind,detail=d))
    return dict(acid=acid,events=rows,acid_tick_projections=tick_projections,zeal_cap=cap,final_zeal=zeal,
                final_tusk_counter=counter,acid_damage_bonus_percent=zeal*5,
                leap_acid_tick_bonus_permille_per_stack=10 if leap else 0,
                raw_operand_mapping_confirmed=False,automatic_activation=False,damage_scoring=False)


def precision_observations(module, allowed, state, rank):
    """Check explicit primary and secondary hit receipts, without automatic movement."""
    _shape(state, ('skill_id','target_id','cast_distance','attack','primary','candidates','candidate_list_complete','hits','cooldown_before','cooldown_after','observed_gain'))
    sid = _int(state['skill_id'],1,10**10,'정밀 폭진 스킬')
    if module.DOLL_ID!=1052 or sid not in allowed or sid!=(10520501 if rank<4 else 10520502):
        raise ValueError('현재 돌파 정밀 폭진 필요')
    target = _id(state['target_id'])
    _int(state['cast_distance'],0,8,'시전 거리')
    attack = _amount(state['attack'],'참조 공격력',True)
    primary = state['primary']
    _shape(primary, ('observed_basis','killed'))
    killed = _bool(primary['killed'])
    candidates = _candidates(state['candidates'])
    if candidates.get(target)!=0 or any(i!=target and v==0 for i,v in candidates.items()):
        raise ValueError('추가 공격 중심 대상 필요')
    if type(state['hits']) is not list or len(state['hits'])>64:
        raise ValueError('추가 공격 관측 필요')
    eligible = {i for i,v in candidates.items() if v<=3}
    if killed:
        eligible.discard(target)
    hits = {}
    any_kill = killed
    for h in state['hits']:
        _shape(h, ('target_id','acid_stacks','observed_basis','killed'))
        cid = _id(h['target_id'])
        if cid not in eligible or cid in hits:
            raise ValueError('추가 공격 범위/생존/중복 조건 오류')
        stacks = _int(h['acid_stacks'],0,10 if rank<2 else 15,'강산 주입')
        dead = _bool(h['killed'])
        any_kill = any_kill or dead
        hits[cid] = dict(target_id=cid,acid_stacks=stacks,killed=dead,
                         **_basis(attack,600+50*stacks*(rank>=4),_observed(h['observed_basis'])))
    before = _int(state['cooldown_before'],0,64,'결전기 쿨타임 이전')
    after = _int(state['cooldown_after'],0,64,'결전기 쿨타임 이후')
    gain = _int(state['observed_gain'],0,64,'관측 지수')
    complete = _bool(state['candidate_list_complete']) and eligible==set(hits)
    outcome_known = any_kill or complete
    expected_cd = max(0,before-int(any_kill)) if outcome_known else None
    expected_gain = 2*int(any_kill) if outcome_known else None
    return dict(skill_id=sid,child_skill_id=sid*10+2,target_id=target,
                primary=dict(killed=killed,**_basis(attack,800 if rank<4 else 1000,_observed(primary['observed_basis']))),
                secondary_hits=[hits[i] for i in sorted(hits)],missing_hit_ids=sorted(eligible-set(hits)),
                candidate_completeness_confirmed=complete,nominal_pull_distance=1,
                weakness_cover_ignore_percent=15 if rank>=4 else 0,
                nominal_cooldown_after=expected_cd,cooldown_error=None if expected_cd is None else after-expected_cd,
                nominal_gain=expected_gain,gain_error=None if expected_gain is None else gain-expected_gain,
                no_kill_acid_grant_candidate=complete and not any_kill,
                automatic_movement=False,damage_scoring=False)
