"""Opt-in nominal acid mechanics for a declared schedule, not game AI.

Positive hits and support eligibility are caller assertions. The optional
resolved schedule prices explicitly declared support targets separately.
"""
from .acid_element_context import ACID_SKILLS
from .receipts import _bool, _int, _shape
from .klukai_resources import nominal_resource_step, nominal_drift_recast
from .peritya_support import nominal_support_gain, nominal_support_skill

ULT = frozenset((10520401, 10520402, 10520403, 10520411, 10520412, 10520413))
DREAM = frozenset((10510401, 10510402, 10510403))
NIGHT = frozenset((10510701, 10510702, 10510711, 10510712))
BASIC = frozenset((10510101, 10510102))
# Precision's main/secondary phase is not available in this schedule.
AREA = ULT | frozenset((10510501, 10510502, 10510511, 10510512))


def configure_nominal(config, roster, units, actions, targets, *, resolve_hits=False):
    _shape(config, ('klukai_counter', 'mechty_dream_remaining', 'peritya_leap', 'facts')
           + (('klukai_recasts',) if resolve_hits and 'klukai_recasts' in config else ()))
    state = dict(resolve_hits=resolve_hits, counter=None, ultimate=None, dream=None, leap=None, support_count=0, supports=[], suppressed=[], events=[])
    for field, did, key, maximum in (('klukai_counter',1052,'counter',2), ('mechty_dream_remaining',1051,'dream',3)):
        value = config[field]
        if value is not None:
            if did not in units:
                raise ValueError('명목 규칙 인형 미등록')
            state[key] = _int(value,0,maximum,field)
    if config['peritya_leap'] is not None:
        if 1021 not in units:
            raise ValueError('페리티아 미등록')
        state['leap'] = _bool(config['peritya_leap'])
    if all(state[k] is None for k in ('counter','dream','leap')):
        raise ValueError('명목 규칙 한 종류 이상 필요')
    if state['counter'] is not None:
        ult = ULT & units[1052]['terms'].keys()
        if len(ult) != 1:
            raise ValueError('클루카이 결전기 규칙 필요')
        state['ultimate'] = next(iter(ult))
    if state['dream'] is not None:
        for sid, rule in units[1051]['terms'].items():
            if (sid in NIGHT and rule['extra_grants']) or (sid in BASIC and rule['gain']):
                raise ValueError('미슈티 자동 효과와 수동 규칙 중복')
    state['ranks'] = {did: _int(row['rank'],0,6,'돌파') for did,row in roster.items()}
    state['keys'] = set(roster.get(1052,{}).get('loadout',{}).get('other_key_ids',[]))
    valid = {(a['turn'],a['action_index']):a for a in actions if not a['utility']}
    facts = {}
    if type(config['facts']) is not list or len(config['facts'])>144:
        raise ValueError('명목 피해 조건 목록 오류')
    for f in config['facts']:
        _shape(f, ('turn','action_index','positive_targets','support_targets','support_positive_targets','peritya_moved')
               + (('support_hit_targets',) if resolve_hits else ()))
        key = (_int(f['turn'],1,12,'턴'),_int(f['action_index'],1,12,'행동'))
        if key not in valid or key in facts:
            raise ValueError('명목 타격 조건 중복 또는 미등록')
        allowed = set(targets[key])
        for name in ('positive_targets','support_targets','support_positive_targets'):
            v = f[name]
            if type(v) is not list or len(v)>16 or any(type(t) is not int or t not in allowed for t in v) or len(v)!=len(set(v)):
                raise ValueError('명목 타격 대상 오류')
            allowed = set(v)
        a = valid[key]
        if f['support_targets'] and (state['leap'] is None or a['doll_id']==1021 or a['skill_id'] not in AREA):
            raise ValueError('검토된 선행 범위 지원 조건 필요')
        if resolve_hits:
            hits = f['support_hit_targets']
            if type(hits) is not list or len(hits)!=len(f['support_targets']):
                raise ValueError('지원 공격별 전체 타격 대상 명시 필요')
            for primary, group in zip(f['support_targets'], hits, strict=True):
                if (type(group) is not list or not 1<=len(group)<=16 or group[0]!=primary or
                        any(type(t) is not int or not 1<=t<=1000000 for t in group) or len(set(group))!=len(group)):
                    raise ValueError('지원 주 대상 및 고유 전체 대상 필요')
        _bool(f['peritya_moved'])
        facts[key] = f
    if set(facts)!=set(valid):
        raise ValueError('모든 직접 행동의 명목 명중 조건 필요')
    state['facts'] = facts
    state['recasts'] = _recast_rules(config.get('klukai_recasts', []), state, units, actions, targets)
    return state


def _recast_rules(rows, state, units, actions, targets):
    expected = {(a['turn'],a['action_index']):a for a in actions if a['kind']=='recast'}
    if (type(rows) is not list or len(rows)!=len(expected) or
            (expected and (not state['resolve_hits'] or state['counter'] is None))):
        raise ValueError('클루카이 명시 재시전 규칙 필요')
    by_action = {(a['turn'],a['action_index']):a for a in actions}
    result = {}
    for r in rows:
        _shape(r, ('turn','action_index','confirmed_complete_hits','hit_targets','killed_targets','boss_targets',
                   'cost','gain','cooldown_after'))
        key = (_int(r['turn'],1,12,'턴'),_int(r['action_index'],2,12,'재시전 행동'))
        first = (key[0],key[1]-1)
        a = expected.get(key)
        parent = by_action.get(first)
        if (a is None or key in result or parent is None or parent['doll_id']!=1052 or
                a['doll_id']!=1052 or a['skill_id'] not in ULT or parent['skill_id']!=a['skill_id'] or
                parent['kind']=='recast' or not _bool(r['confirmed_complete_hits'])):
            raise ValueError('직전 결전기 1회 및 전체 명중 조건 필요')
        allowed = set(targets[first])
        for name in ('hit_targets','killed_targets','boss_targets'):
            values = r[name]
            if (type(values) is not list or len(values)>16 or any(type(t) is not int or t not in allowed for t in values)
                    or len(set(values))!=len(values)):
                raise ValueError('재시전 명중/처치/보스 대상 오류')
            if name=='hit_targets':
                allowed = set(values)
        positive = set(state['facts'][first]['positive_targets'])
        if not set(r['killed_targets'])<=positive<=allowed or set(r['killed_targets']) & set(targets[key]):
            raise ValueError('처치 대상 또는 명중 조건 불일치')
        if r['cost']!='all':
            _int(r['cost'],0,units[1052]['cap'],'재시전 비용')
        _int(r['gain'],0,1000,'재시전 획득')
        if r['cooldown_after']!='keep':
            _int(r['cooldown_after'],0,1000,'재시전 쿨다운')
        result[key] = dict(r, eligible=nominal_drift_recast(state['ranks'][1052],len(allowed),
                           len(r['killed_targets']),bool(r['boss_targets'])))
    return result


def nominal_turn(state, turn):
    if turn>1 and state['dream'] is not None:
        state['dream'] = max(0,state['dream']-1)
    state['support_count'] = 0


def nominal_snapshot(state):
    return dict(klukai_counter=state['counter'],mechty_dream_remaining=state['dream'],peritya_support_count=state['support_count'])


def nominal_cast_reasons(state, action):
    sid = action['skill_id']
    if state['dream'] is None or action['doll_id']!=1051:
        return []
    if sid in DREAM and state['dream']:
        return ['mechty_already_dreaming']
    if not state['resolve_hits'] and sid in BASIC and (sid==10510102)!=bool(state['dream']):
        return ['mechty_basic_variant_unresolved']
    return []


def _resource(state, units, cause, gain, action):
    if state['counter'] is None:
        return
    u = units[1052]
    sid = state['ultimate']
    before = state['counter']
    cd = u['cooldowns'][sid]
    remaining, after, thresholds = nominal_resource_step(before,cd,gain,state['ranks'][1052])
    state['counter'] = remaining
    u['cooldowns'][sid] = after
    state['events'].append(dict(turn=action['turn'],action_index=action['action_index'],cause=cause,gain=gain,
        counter_before=before,counter_after=remaining,cooldown_before=cd,cooldown_after=after,thresholds=thresholds,
        extra_acid_grant_candidate=state['ranks'][1052]>=2 and thresholds>0))


def nominal_after_cast(state, units, action):
    sid, did = action['skill_id'], action['doll_id']
    if state['dream'] is not None and did==1051:
        u = units[did]
        if sid in DREAM:
            state['dream'] = 3
        if sid in NIGHT and state['dream']:
            u['extras'] += 1
        if sid in BASIC and state['dream']:
            u['points'] = min(u['cap'],u['points']+(2 if state['ranks'][did]>=5 else 1))
    if action['utility']:
        return
    f = state['facts'][action['turn'],action['action_index']]
    if f['positive_targets']:
        if did==1052 and sid!=10520101:
            _resource(state,units,'own_active_damage',1,action)
        elif did!=1052 and sid in ACID_SKILLS:
            _resource(state,units,'ally_acid_damage',1,action)
    if state['leap'] is None:
        return
    rank = state['ranks'][1021]
    u = units[1021]
    for index, target in enumerate(f['support_targets']):
        if state['support_count'] >= (10 if rank==6 else 6):
            state['suppressed'].append(dict(turn=action['turn'],action_index=action['action_index'],target_id=target,reason='nominal_turn_cap'))
            continue
        state['support_count'] += 1
        n = state['support_count']
        support_sid = nominal_support_skill(rank,state['leap'],n)
        gain = nominal_support_gain(rank,f['peritya_moved'])
        before = u['points']
        u['points'] = min(u['cap'],before+gain)
        positive = target in f['support_positive_targets']
        state['supports'].append(dict(turn=action['turn'],action_index=action['action_index'],target_id=target,
            support_index=n,skill_id=support_sid,nominal_gain=gain,points_before=before,points_after=u['points'],
            positive_damage_declared=positive,damage_priced=False))
        if state['resolve_hits']:
            hits = f['support_hit_targets'][index]
            if support_sid==102109081 and len(hits)>9:
                raise ValueError('도약 지원 3x3 대상 상한 초과')
            state['supports'][-1]['hit_target_ids'] = list(hits)
        if positive and support_sid in ACID_SKILLS:
            _resource(state,units,'ally_acid_support_damage',1,action)
        if positive and 205204 in state['keys']:
            _resource(state,units,'ally_support_key',1,action)
