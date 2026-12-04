"""Explicit Springfield shared HP/resource clock; no inferred healing or damage."""
from fractions import Fraction

from .receipts import _events, _int, _shape, _bool
from .springfield_overflow import _amount, overflow_observations
from .springfield_talis import _id, _delta, talis_observations
from .springfield_direct import direct_receipt, key_state, stability_state, stability_row
from .springfield_eagle import EagleLedger
from .springfield_extensions import ImprintLedger, OverflowDamageLedger


def _hp(hp, maximum):
    maximum = _amount(maximum, '최대 체력', True)
    hp = _amount(hp, '현재 체력')
    if hp > maximum:
        raise ValueError('최대 체력 초과')
    return hp, maximum


def _match(current, hp, maximum):
    if current != _hp(hp, maximum) or current[0] == 0:
        raise ValueError('아군 체력 원장 불연속 또는 사망')


def _row_hp(current):
    return dict(hp=str(current[0]), max_hp=str(current[1]))


def cycle_observations(module, allowed, state, rank):
    fields = ('provider_id', 'allies', 'point_cap', 'initial_points', 'events')
    extended = isinstance(state, dict) and ('ally_stability' in state or 'key_ids' in state)
    _shape(state, fields + ('ally_stability', 'key_ids') if extended else fields)
    provider = _id(state['provider_id'])
    cap = _int(state['point_cap'], 1, 1000000, '지수 상한')
    points = _int(state['initial_points'], 0, cap, '초기 지수')
    allies = state['allies']
    if not isinstance(allies, list) or not 1 <= len(allies) <= 12:
        raise ValueError('아군 목록 필요')
    hp = {}
    for ally in allies:
        _shape(ally, ('id', 'hp', 'max_hp'))
        ident = _id(ally['id'])
        if ident in hp:
            raise ValueError('아군 중복')
        hp[ident] = _hp(ally['hp'], ally['max_hp'])
    if provider not in hp or hp[provider][0] == 0:
        raise ValueError('생존 스프링필드 필요')
    stability = stability_state(state['ally_stability'], hp) if extended else {}
    keys = key_state(state['key_ids']) if extended else set()
    eagle = EagleLedger(keys, hp)
    talis_current = None
    events = list(_events(state['events']))
    sid = 10470401 if rank < 2 else 10470402 if rank < 5 else 10470403
    heal_sid = 10470701 if rank == 0 else 10470702
    bid = 104704012 if rank < 5 else 104704032
    duration = 2 if rank < 5 else 3
    talis_events = []
    overflow_streams = {}
    for e in events:
        if e.get('event') == 'talis':
            _shape(e, ('event', 'occurrence', 'receipt'))
            if not isinstance(e['receipt'], dict) or 'occurrence' in e['receipt']:
                raise ValueError('타리스 하위 발생 번호 중복')
            talis_events.append(dict(e['receipt'], occurrence=e['occurrence']))
        elif e.get('event') == 'overflow':
            _shape(e, ('event', 'occurrence', 'recipient_id', 'instance_id', 'receipt'))
            recipient, instance = _id(e['recipient_id']), _id(e['instance_id'])
            if recipient not in hp or not isinstance(e['receipt'], dict) or 'occurrence' in e['receipt']:
                raise ValueError('넘치는 보살핌 수신자/발생 번호 오류')
            overflow_streams.setdefault((recipient, instance), []).append(dict(e['receipt'], occurrence=e['occurrence']))
    talis = talis_observations(module, allowed, dict(provider_id=provider, ally_ids=list(hp), skill_id=sid, events=talis_events), rank)
    talis_rows = {r['occurrence']: r for r in talis['observations']}
    overflow_rows = {}
    for (recipient, instance), receipts in overflow_streams.items():
        result = overflow_observations(module, allowed, dict(skill_id=heal_sid, buff_id=module.OVERFLOW_OBSERVATIONS[heal_sid][0], provider_id=provider, recipient_id=recipient, instance_id=instance, events=receipts), rank)
        overflow_rows.update({r['occurrence']: r for r in result['observations']})
    friendship, seen_friend, overflow_active, seen_overflow = {}, set(), {}, set()
    imprint = ImprintLedger(provider, keys, hp, stability)
    overflow_damage = OverflowDamageLedger(provider, hp, overflow_active, rank)
    rows, action, pending, gained, talis_active = [], None, False, False, None
    last_action = 0
    direct_skill, gained_skill, turn, insight, insight_grant_turn = None, None, 0, False, 0
    direct_center, summon_center = None, None
    for e in events:
        kind = e['event']
        row = dict(event=kind, occurrence=e['occurrence'])
        if kind == 'action_start':
            _shape(e, ('event', 'occurrence', 'action_id', 'extra_action'))
            if action is not None or hp[provider][0] == 0 or _bool(e['extra_action']) != pending:
                raise ValueError('추가 행동 대기 또는 행동 상태 불일치')
            action = _int(e['action_id'], last_action+1, 1000000, '행동 ID')
            last_action, pending, gained = action, False, False
            direct_skill, gained_skill = None, None
            direct_center, summon_center = None, None
        elif kind == 'skill_gain':
            _shape(e, ('event', 'occurrence', 'action_id', 'skill_id', 'before', 'after'))
            skill = e['skill_id']
            if action is None or _id(e['action_id']) != action or gained or hp[provider][0] == 0 or type(skill) is not int or skill not in allowed or skill not in module.SKILL_GAINS:
                raise ValueError('현재 행동의 검토된 스킬 획득 필요')
            if direct_skill is not None and direct_skill != skill:
                raise ValueError('직접 스킬과 획득 스킬 불일치')
            gained_skill = skill
            nominal = module.SKILL_GAINS[skill][1]
            after = min(cap, points+nominal)
            if _int(e['before'], 0, cap, '획득 전') != points or _int(e['after'], 0, cap, '획득 후') != after:
                raise ValueError('지수 획득 관측 불일치')
            points, gained = after, True
            row['nominal_gain'] = nominal
        elif kind == 'action_end':
            _shape(e, ('event', 'occurrence', 'action_id', 'before', 'after', 'extra_action_granted'))
            if action is None or _id(e['action_id']) != action or hp[provider][0] == 0:
                raise ValueError('종료 행동 불일치')
            if direct_skill is not None and direct_skill in module.SKILL_GAINS and not gained:
                raise ValueError('직접 스킬 지수 획득 관측 누락')
            grant = points == cap
            after = 0 if grant else points
            if _bool(e['extra_action_granted']) != grant or _int(e['before'], 0, cap, '소비 전') != points or _int(e['after'], 0, cap, '소비 후') != after:
                raise ValueError('행동 종료 지수 소비 관측 불일치')
            row.update(consumed=points-after, extra_action_buff_id=503000 if grant else None)
            if 921047 in keys:
                row['action_id'] = action
            if extended and direct_skill is not None:
                row['direct_summon_link_observed'] = direct_skill == sid and summon_center is not None
            points, pending, action = after, grant, None
        elif kind in ('eagle_summon', 'eagle_remove', 'eagle_wet', 'eagle_wet_sync', 'eagle_peck', 'eagle_summon_bonus', 'eagle_hp_state'):
            if kind == 'eagle_summon' and hp[provider][0] == 0:
                raise ValueError('사망 제공자 소환 미지원')
            row['eagle'] = eagle.process(e, action, direct_skill, sid, last_action, rows, talis_current)
        elif kind in ('imprint_grant', 'imprint_recover', 'imprint_remove'):
            row['imprint'] = imprint.process(e, turn, action, rows)
        elif kind == 'overflow_damage':
            row['overflow_damage'] = overflow_damage.process(e, rows)
        elif kind == 'direct_skill':
            if not extended or action is None or hp[provider][0] == 0 or _id(e.get('action_id')) != action or direct_skill is not None:
                raise ValueError('현재 행동의 직접 스킬 관측 필요')
            if gained_skill is not None and gained_skill != e.get('skill_id'):
                raise ValueError('직접 스킬과 획득 스킬 불일치')
            row['direct'] = direct_receipt(e, rank, allowed, keys, hp, stability, insight)
            direct_skill = e['skill_id']
            direct_center = (e['center_id'], e['center_distance'])
            if summon_center is not None and (direct_skill != sid or direct_center != summon_center):
                raise ValueError('직접 결전기와 타리스 소환 대상 불일치')
        elif kind == 'insight_grant' or kind == 'insight_remove':
            _shape(e, ('event', 'occurrence', 'buff_id', 'isolated_observed'))
            if not extended or type(e['buff_id']) is not int or e['buff_id'] != 301502 or e['isolated_observed'] is not True:
                raise ValueError('통찰 효과 관측 필요')
            if kind == 'insight_grant':
                if not turn or insight_grant_turn == turn or hp[provider][0]*5 <= hp[provider][1]*4 or action is not None or not rows or not (rows[-1]['event'] == 'imprint_grant' or (rows[-1]['event'] == 'talis' and rows[-1]['receipt']['event'] == 'turn_start')):
                    raise ValueError('턴 시작 체력 80% 초과 통찰 조건 불일치')
                insight_grant_turn, insight = turn, True
                row['nominal_duration'] = 2
            else:
                if not insight:
                    raise ValueError('활성 통찰 제거 관측 필요')
                insight = False
        elif kind == 'external_stability':
            _shape(e, ('event', 'occurrence', 'recipient_id', 'before', 'after'))
            recipient = _id(e['recipient_id'])
            if recipient not in stability or hp[recipient][0] == 0:
                raise ValueError('안정 원장 대상 오류')
            before, maximum = stability[recipient]
            if _int(e['before'], 0, maximum, '안정 전') != before:
                raise ValueError('안정 원장 불연속')
            stability[recipient] = (_int(e['after'], 0, maximum, '안정 후'), maximum)
        elif kind == 'external_hp':
            _shape(e, ('event', 'occurrence', 'recipient_id', 'hp_before', 'hp_after', 'max_hp'))
            recipient = _id(e['recipient_id'])
            if recipient not in hp:
                raise ValueError('미등록 아군')
            _match(hp[recipient], e['hp_before'], e['max_hp'])
            hp[recipient] = _hp(e['hp_after'], e['max_hp'])
        elif kind == 'friendship_grant':
            _shape(e, ('event', 'occurrence', 'recipient_id', 'instance_id', 'buff_id', 'duration', 'hp_before', 'max_hp_before', 'hp_after', 'max_hp_after', 'isolated_observed'))
            recipient, instance = _id(e['recipient_id']), _id(e['instance_id'])
            if recipient not in hp or recipient in friendship or instance in seen_friend or hp[provider][0] == 0 or type(e['buff_id']) is not int or e['buff_id'] != bid or _int(e['duration'], 1, 3, '지속시간') != duration or e['isolated_observed'] is not True:
                raise ValueError('뿌리 깊은 우정 부여 관측 불일치')
            _match(hp[recipient], e['hp_before'], e['max_hp_before'])
            prior = hp[recipient]
            after = _hp(e['hp_after'], e['max_hp_after'])
            if after[0] == 0 or after[1] <= prior[1]:
                raise ValueError('최대 체력 증가 관측 필요')
            friendship[recipient] = (instance, prior[1])
            seen_friend.add(instance)
            hp[recipient] = after
            row.update(recipient_id=recipient, exact_nominal_max_hp=str(prior[1]*2), exact_max_hp_error=str(after[1]-prior[1]*2), damage_reduction_permille=150 if rank>=5 else 0)
        elif kind == 'friendship_expire':
            _shape(e, ('event', 'occurrence', 'recipient_id', 'instance_id', 'hp_before', 'max_hp_before', 'hp_after_removal', 'max_hp_after', 'hp_after_heal', 'heal_offered', 'provider_attack', 'isolated_observed'))
            recipient, instance = _id(e['recipient_id']), _id(e['instance_id'])
            if recipient not in friendship or friendship[recipient][0] != instance or e['isolated_observed'] is not True:
                raise ValueError('활성 우정 만료 관측 필요')
            _match(hp[recipient], e['hp_before'], e['max_hp_before'])
            if _amount(e['max_hp_after'], '제거 후 최대 체력', True) != friendship[recipient][1]:
                raise ValueError('외부 최대 체력 변경 미지원')
            removed = _hp(e['hp_after_removal'], e['max_hp_after'])
            if removed[0] > hp[recipient][0]:
                raise ValueError('제거와 회복 관측 분리 필요')
            recovered, overflow = _delta(e['hp_after_removal'], e['hp_after_heal'], e['heal_offered'], e['max_hp_after'])
            nominal = _amount(e['provider_attack'], '제공자 공격력', True)
            row.update(recipient_id=recipient, exact_nominal_heal=str(nominal), exact_heal_error=str(_amount(e['heal_offered'], '회복량')-nominal), exact_hp_recovered=str(recovered), exact_overflow=str(overflow))
            hp[recipient] = _hp(e['hp_after_heal'], e['max_hp_after'])
            del friendship[recipient]
        elif kind == 'overflow_grant' or kind == 'overflow_remove':
            _shape(e, ('event', 'occurrence', 'recipient_id', 'instance_id', 'isolated_observed'))
            recipient, instance = _id(e['recipient_id']), _id(e['instance_id'])
            if recipient not in hp or e['isolated_observed'] is not True:
                raise ValueError('넘치는 보살핌 인스턴스 관측 필요')
            if kind == 'overflow_grant':
                if recipient in overflow_active or instance in seen_overflow or hp[recipient][0] == 0 or hp[provider][0] == 0:
                    raise ValueError('넘치는 보살핌 중복 부여')
                overflow_active[recipient] = instance
                seen_overflow.add(instance)
            else:
                if overflow_active.get(recipient) != instance:
                    raise ValueError('넘치는 보살핌 제거 불일치')
                del overflow_active[recipient]
        elif kind in ('talis', 'overflow'):
            r = e['receipt']
            if kind == 'talis':
                detail = talis_rows[e['occurrence']]
                talis_active = detail['active_instance_id']
                talis_current = detail
                if r['event'] == 'turn_start':
                    turn = r['turn']
                if r['event'] == 'summon':
                    if r.get('insight_active', False) and (not extended or not insight):
                        raise ValueError('활성 통찰 없는 추가 사거리')
                    if action is not None and extended:
                        if summon_center is not None:
                            raise ValueError('동일 행동 타리스 소환 중복')
                        summon_center = (r['target_id'], r['distance'])
                        if direct_skill is not None and (direct_skill != sid or direct_center != summon_center):
                            raise ValueError('직접 결전기와 타리스 소환 대상 불일치')
                if r['event'] in ('summon', 'attack') and hp[provider][0] == 0:
                    raise ValueError('사망 제공자의 소환/공격 미지원')
                if r['event'] == 'attack':
                    if _amount(r['provider_max_hp'], '공격자 최대 체력', True) != hp[provider][1]:
                        raise ValueError('타리스 제공자 최대 체력 원장 불일치')
                    recipient = r['recipient_id']
                    _match(hp[recipient], r['hp_before'], r['max_hp'])
                    hp[recipient] = _hp(r['hp_after'], r['max_hp'])
            else:
                detail = overflow_rows[e['occurrence']]
                recipient = e['recipient_id']
                if overflow_active.get(recipient) != e['instance_id'] or hp[provider][0] == 0:
                    raise ValueError('활성 넘치는 보살핌 관측 필요')
                _match(hp[recipient], r['hp_before'], r['max_hp'])
                hp[recipient] = _hp(r['hp_after'], r['max_hp'])
                overflow_damage.remember(recipient, e['instance_id'], detail)
            row['receipt'] = detail
        elif kind == 'talis_self_heal':
            _shape(e, ('event', 'occurrence', 'action_id', 'instance_id', 'hp_before', 'hp_after', 'max_hp', 'heal_offered'))
            if action is None or _id(e['action_id']) != action or talis_active != _id(e['instance_id']) or any(r['event']=='talis_self_heal' and r.get('action_id')==action for r in rows):
                raise ValueError('행동 종료 타리스 자기 회복 관측 불일치')
            _match(hp[provider], e['hp_before'], e['max_hp'])
            recovered, overflow = _delta(e['hp_before'], e['hp_after'], e['heal_offered'], e['max_hp'])
            nominal = hp[provider][1]*Fraction(1, 5)
            row.update(action_id=action, exact_nominal_heal=str(nominal), exact_heal_error=str(_amount(e['heal_offered'], '회복량')-nominal), exact_hp_recovered=str(recovered), exact_overflow=str(overflow))
            hp[provider] = _hp(e['hp_after'], e['max_hp'])
        else:
            raise ValueError('검토되지 않은 스프링필드 이벤트')
        row.update(points=points, extra_action_pending=pending, allies={str(k): _row_hp(v) for k,v in hp.items()})
        if extended:
            row.update(ally_stability=stability_row(stability), insight_active=insight)
        if 921047 in keys:
            row['eagle_state'] = eagle.snapshot()
        if 901047 in keys:
            row['imprint_active_instance_id'] = imprint.active
        rows.append(row)
    result = dict(provider_id=provider, observations=rows, final_points=points, extra_action_pending=pending, open_action=action, final_allies={str(k): _row_hp(v) for k,v in hp.items()}, active_friendship={str(k): v[0] for k,v in friendship.items()}, active_overflow={str(k):v for k,v in overflow_active.items()}, automatic_activation=False, automatic_expiry=False, damage_scoring=False)
    if extended:
        result.update(final_ally_stability=stability_row(stability), insight_active=insight, key_ids=sorted(keys))
    if 921047 in keys:
        result['eagle'] = eagle.snapshot()
    if 901047 in keys:
        result['imprint_active_instance_id'] = imprint.active
    return result
