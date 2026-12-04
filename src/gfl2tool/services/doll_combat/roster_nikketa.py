"""Opt-in Nikketa direct-hit and fixed resource gain research.

No summon, extra action, mark, key, passive or ultimate formula is inferred.
"""
from .receipts import _shape, _int
from .sentinel_nikketa import SKILL_GAINS

FIELD = 'nikketa_resource_cycle'
FLAGS = ('assume_fixed_gain_after_cast', 'assume_omit_summon_passive_and_other_effects')
BASIC = 10550101


def gain_skill(rank):
    return 10550701 if rank == 0 else 10550702


def validate_template(row, rank, account):
    cfg = row[FIELD]
    _shape(cfg, FLAGS)
    if row['doll_id'] != 1055 or account or row['resource']['key_ids'] or any(cfg[k] is not True for k in FLAGS):
        raise ValueError('니키타 지수 연구는 키 없는 합성 인형 및 명시 가설 필요')
    cap = _int(row['resource']['point_cap'], 1, 1000, '니키타 지수 상한')
    _int(row['resource']['initial_points'], 0, cap, '니키타 초기 지수')
    allowed = {BASIC: 'physical', gain_skill(rank): 'water'}
    slots = row['resource']['initial_cooldowns']
    if not isinstance(slots, list) or not 1 <= len(slots) <= len(allowed):
        raise ValueError('니키타 검토 쿨타임 슬롯 필요')
    tracked = set()
    for slot in slots:
        _shape(slot, ('skill_id', 'remaining'))
        sid = _int(slot['skill_id'], 1, 10**9, '니키타 스킬')
        if sid not in allowed or sid in tracked:
            raise ValueError('니키타 현재 돌파의 고유 쿨타임 슬롯 필요')
        tracked.add(sid)
        _int(slot['remaining'], 0, 1000, '니키타 초기 쿨타임')
    candidates = {}
    for action in row['actions']:
        c = action['candidate']
        sid = c['skill_id']
        if sid not in tracked or candidates.setdefault(sid, c) != c:
            raise ValueError('니키타 현재 돌파 및 동일 스킬 자원 조건 필요')
        _int(c['spent_points'], 0, cap, '니키타 명시 시전 비용')
        _int(c['cooldown_on_use'], 0, 1000, '니키타 명시 쿨타임')
        if sid == BASIC and (c['spent_points'] or c['cooldown_on_use']):
            raise ValueError('니키타 일반 공격 무비용 무쿨타임 필요')
        events = action['events']
        if len(events) != 1 or events[0]['event'] != 'confirmed_hit' or events[0].get('hit_observations'):
            raise ValueError('니키타 연구는 키 없는 단일 직접 타격만 지원')
        h = events[0]['hit']
        if h['element'] != allowed[sid] or h['attack_type'] != 'single' or type(h['component_index']) is not int or h['component_index'] != 0:
            raise ValueError('니키타 검토 속성/단일 타격 필요')
    if gain_skill(rank) not in candidates:
        raise ValueError('니키타 모진 질책 후보 필요')


def append_gain(tail, skill_id):
    # The existing linked cast receipt owns arithmetic, cap, and duplicate
    # checks. This is a generated research receipt, not a live observation.
    if skill_id in SKILL_GAINS:
        tail.append(dict(event='team_resource_cast_gain'))
