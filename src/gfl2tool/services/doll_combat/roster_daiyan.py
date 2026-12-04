"""Explicit Daiyan stack/action timing research for roster search."""
from copy import deepcopy
from .receipts import _int, _shape
from .profile import _rank_catalog
from .vanguard_daiyan import AFFINE_RECEIPTS, STACK_MECHANICS


def validate_daiyan(row, rank, account, reviewed_hit):
    _shape(row, ('doll_id', 'rank', 'resource', 'actions', 'daiyan'))
    cfg = row['daiyan']
    _shape(cfg, ('ordinary', 'permanent', 'assume_action_start_before_cast',
                 'ultimate_stack_timing', 'confirmed_partial_base_only'))
    if (cfg['assume_action_start_before_cast'] is not True or
            cfg['confirmed_partial_base_only'] is not True or
            cfg['ultimate_stack_timing'] not in ('before_hit', 'after_hit')):
        raise ValueError('대연 기본 부분 모델 및 스택 적용 시점 명시 필요')
    _int(cfg['ordinary'], 0, 10, '대연 일반 스택')
    _int(cfg['permanent'], 0, 3 if rank<3 else 6, '대연 영구 스택')
    resource = row['resource']
    _shape(resource, ('initial_points','point_cap','initial_cooldowns') + (() if account else ('key_ids',)))
    if not account and resource['key_ids'] != []:
        raise ValueError('대연 기본 부분 모델은 키 미장착만 지원')
    cap = _int(resource['point_cap'], 1, 64, '지수 상한')
    _int(resource['initial_points'], 0, cap, '초기 지수')
    allowed = {r['skill_id'] for r in _rank_catalog()[0][1032,rank]} & (AFFINE_RECEIPTS.keys() | STACK_MECHANICS['gain_skill'].keys())
    slots = resource['initial_cooldowns']
    if not isinstance(slots,list) or not 1<=len(slots)<=4:
        raise ValueError('대연 초기 쿨타임 슬롯 필요')
    tracked = set()
    for slot in slots:
        _shape(slot, ('skill_id','remaining'))
        sid = _int(slot['skill_id'],1,10**9,'대연 스킬')
        if sid not in allowed or sid in tracked:
            raise ValueError('현재 돌파의 고유 쿨타임 슬롯 필요')
        tracked.add(sid)
        _int(slot['remaining'],0,64,'초기 쿨타임')
    actions = row['actions']
    if not isinstance(actions,list) or not 1<=len(actions)<=4:
        raise ValueError('대연 행동 후보 1~4개 필요')
    names, candidates = set(), {}
    for a in actions:
        _shape(a, ('id','candidate','events'))
        name = a['id']
        if not isinstance(name,str) or not 1<=len(name)<=48 or name in names:
            raise ValueError('대연 고유 행동 이름 필요')
        names.add(name)
        c=a['candidate']
        _shape(c, ('skill_id','spent_points','cooldown_on_use','other_requirements_confirmed'))
        sid=_int(c['skill_id'],1,10**9,'대연 행동 스킬')
        if sid not in tracked or c['other_requirements_confirmed'] is not True or candidates.setdefault(sid,c)!=c:
            raise ValueError('대연 명시 시전 비용 및 공용 쿨타임 슬롯 필요')
        _int(c['spent_points'],0,cap,'대연 시전 비용')
        _int(c['cooldown_on_use'],0,64,'대연 시전 쿨타임')
        if sid==10320101 and (c['spent_points'] or c['cooldown_on_use']):
            raise ValueError('대연 일반 공격 무비용 무쿨타임 필요')
        es=a['events']
        if sid in STACK_MECHANICS['gain_skill']:
            if es != []:
                raise ValueError('대연 스택 획득은 명시 비공격 경로만 지원')
            continue
        if not isinstance(es,list) or len(es)!=1 or not isinstance(es[0],dict) or es[0].get('event')!='daiyan_attack':
            raise ValueError('대연 검토 단일 타격 필요')
        reviewed_hit(es[0],rank,sid,account,daiyan_affine=True)
        h=es[0]['hit']
        if h['element']!='physical' or h['attack_type']!='single' or type(h['component_index']) is not int or h['component_index']!=0:
            raise ValueError('대연 단일 물리 타격 필요')
    return 1032


def compile_daiyan(row, unit, target, support, support_unit):
    result=[]
    for a in row['actions']:
        sid=a['candidate']['skill_id']
        def stack(kind):
            return dict(event='daiyan_stack_event',stack_event=dict(event=kind,skill_id=sid))
        tail=[]
        if sid in STACK_MECHANICS['gain_skill']:
            tail.append(stack('confirmed_stack_skill'))
        else:
            ult=sid in STACK_MECHANICS['ultimate']
            before=row['daiyan']['ultimate_stack_timing']=='before_hit'
            if ult and before:
                tail.append(stack('confirmed_ultimate'))
            e=deepcopy(a['events'][0])
            e['hit'].update(attacker_id=unit,**target)
            tail.append(e)
            if ult and not before:
                tail.append(stack('confirmed_ultimate'))
            if support and sid in support['eligible_source_skill_ids']:
                f=dict(event='qiongjiu_support_if_available',unit_id=support_unit,trigger_hit_index=0,in_range=True,
                       hit=dict(deepcopy(support['hit']),attacker_id=support_unit,**target))
                if 'hit_observations' in support:
                    f['hit_observations']=deepcopy(support['hit_observations'])
                tail.append(f)
        result.append(dict(id=f"1032:{a['id']}",unit_id=unit,candidate=deepcopy(a['candidate']),events=tail,daiyan_action_start=True))
    return result
