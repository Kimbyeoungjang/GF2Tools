"""Explicit base-passive Tololo paths for the roster search (not a full AI)."""
from copy import deepcopy
from .receipts import _int, _shape
from .sentinel_tololo import POTENTIAL_REPLAY
from .profile import _rank_catalog
from .tololo_cooldowns import ATTACK_SKILLS, BASIC, validate_cooldown_plan
from .sentinel_tololo import SKILL_RECAST_RULES


def validate_tololo(row, rank, account, reviewed_hit):
    if row['resource'] is not None or 'tololo' not in row:
        raise ValueError('토로로는 일반 지수 대신 전용 초기 상태 필요')
    _shape(row, ('doll_id', 'rank', 'resource', 'actions', 'tololo'))
    config = row['tololo']
    _shape(config, ('initial_points', 'initial_stacks', 'battle_start',
                    'reviewed_ally_water_skill_ids', 'confirmed_base_passive_only') + (('cooldown_plan',) if 'cooldown_plan' in config else ()))
    _int(config['initial_points'], 0, 6, '토로로 초기 지수')
    _int(config['initial_stacks'], 0, 8, '토로로 초기 스택')
    if type(config['battle_start']) is not bool or config['confirmed_base_passive_only'] is not True:
        raise ValueError('전투 시작 여부 및 기본 패시브 한정 확인 필요')
    ids = config['reviewed_ally_water_skill_ids']
    if (not isinstance(ids, list) or len(ids)>128 or
            any(type(i) is not int or not 1<=i<=10**9 for i in ids) or len(set(ids))!=len(ids)):
        raise ValueError('검토된 아군 탁류 스킬 목록 필요')
    actions = row['actions']
    if not isinstance(actions, list) or not 1<=len(actions)<=4:
        raise ValueError('토로로 행동 후보 1~4개 필요')
    grades, _ = _rank_catalog()
    tracked = validate_cooldown_plan(config['cooldown_plan'],rank) if 'cooldown_plan' in config else None
    allowed = {r['skill_id'] for r in grades[1025,rank]} & (ATTACK_SKILLS if tracked is not None else POTENTIAL_REPLAY['skill_gains'].keys())
    names = set()
    for a in actions:
        _shape(a, ('id','candidate','events','tololo_state','tololo_extra_ids'))
        name = a['id']
        if not isinstance(name,str) or not 1<=len(name)<=48 or name in names:
            raise ValueError('토로로 고유 행동 이름 필요')
        names.add(name)
        c = a['candidate']
        _shape(c, ('skill_id','spent_points','cooldown_on_use','other_requirements_confirmed'))
        if (type(c['skill_id']) is not int or c['skill_id'] not in allowed or (tracked is not None and c['skill_id'] not in tracked) or
                type(c['spent_points']) is not int or c['spent_points']!=0 or
                type(c['cooldown_on_use']) is not int or c['cooldown_on_use']!=0 or
                c['other_requirements_confirmed'] is not True):
            raise ValueError('토로로 전용 검토 스킬 및 일반 원장 미사용 확인 필요')
        s = a['tololo_state']
        _shape(s, ('own_buff_count','weakness_hit','target_killed','other_confirmed_gain'))
        _int(s['own_buff_count'],0,64,'확인 버프 수')
        _int(s['other_confirmed_gain'],0,64,'별도 지수 획득')
        if type(s['weakness_hit']) is not bool or s['target_killed'] is not False:
            raise ValueError('토로로 고정 생존 대상 및 약점 확인 필요')
        if not isinstance(a['events'],list) or len(a['events'])!=1 or not isinstance(a['events'][0],dict) or a['events'][0].get('event')!='confirmed_hit':
            raise ValueError('토로로 단일 타격 필요')
        e = a['events'][0]
        reviewed_hit(e,rank,c['skill_id'],account)
        h=e['hit']
        sid = c['skill_id']
        if sid in SKILL_RECAST_RULES:
            element = 'water'
        elif sid == BASIC:
            element = 'physical'
        else:
            mode, _, upgraded = POTENTIAL_REPLAY['skill_gains'][sid]
            element = 'water' if mode=='weakness' or (upgraded and s['own_buff_count']>=3) else 'physical'
        if (h['attack_type']!='single' or h['element']!=element or
                s['weakness_hit']!=(_int(h['weakness_count'],0,2,'약점 수')>0)):
            raise ValueError('토로로 타격 속성/약점 불일치')
        extra=a['tololo_extra_ids']
        if not isinstance(extra,list) or len(extra)>3 or any(not isinstance(x,str) for x in extra):
            raise ValueError('토로로 추가 행동 후보 최대 3개 필요')
    if any(x not in names for a in actions for x in a['tololo_extra_ids']):
        raise ValueError('등록된 토로로 추가 행동 ID 필요')
    return 1025


def compile_tololo(row, unit, target, support, support_unit):
    def entry(a):
        e=a['events'][0]
        out=dict(deepcopy(a['tololo_state']), hit=dict(deepcopy(e['hit']),attacker_id=unit,**target),
                 other_requirements_confirmed=True, followups=[])
        if 'hit_observations' in e:
            out['hit_observations']=deepcopy(e['hit_observations'])
        if support and a['candidate']['skill_id'] in support['eligible_source_skill_ids']:
            f=dict(event='qiongjiu_support_if_available',unit_id=support_unit,in_range=True,
                   hit=dict(deepcopy(support['hit']),attacker_id=support_unit,**target))
            if 'hit_observations' in support:
                f['hit_observations']=deepcopy(support['hit_observations'])
            out['followups'].append(f)
        return out
    bank={a['id']:a for a in row['actions']}
    return [dict(id=f"1025:{a['id']}",unit_id=unit,
                 tololo_attacks=[entry(a),*(entry(bank[x]) for x in a['tololo_extra_ids'])]) for a in row['actions']]
