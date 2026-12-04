"""Observed enemy HP/stability continuity for a resolved research schedule.

No expected damage is used as a real HP change or to infer a death.
"""
from .receipts import _bool, _int, _shape
from .acid_target_context import STABILITY_SOURCES

LIMIT = 10**12
# Reviewed nominal arguments from mechty_attacks and peritya_support.
OTHER_STABILITY = {10510101:3, 10510102:5, 10510501:3, 10510511:3,
                   10510502:5, 10510512:5, 102108011:1, 102108031:1, 102109081:2,
                   10210401:2, 10210402:2, 10210403:2,
                   10210701:3, 10210702:3, 10210711:3, 10210712:3,
                   10210501:1, 10210502:1, 10210511:5, 10210512:5}


def _nominal_stability(sid):
    return STABILITY_SOURCES[sid][1] if sid in STABILITY_SOURCES else OTHER_STABILITY.get(sid)


def _state(raw, maximum):
    _shape(raw, ('hp', 'stability', 'broken'))
    return dict(hp=_int(raw['hp'], 0, maximum['hp'], '적 체력'),
                stability=_int(raw['stability'], 0, maximum['stability'], '적 안정 지수'),
                broken=_bool(raw['broken']))


def _timeline(mapping, special, replay):
    ordered = []
    for row in mapping:
        if row['hit_source'] == 'declared_cast' and not row['cast_executed_under_rules']:
            continue
        ordered.append(((row['turn'], row['action_index'], 0, row['case_id'], 0),
                        dict(kind='direct', case_id=row['case_id'], target_id=row['target_id'],
                             skill_id=row['skill_id'], turn=row['turn'], action_index=row['action_index'],
                             hit_source=row['hit_source'])))
    if special is not None:
        for row in special['rows']:
            ordered.append(((row['turn'], row['after_action'], 2, row['occurrence'], row['target_id']),
                            dict(kind='special', occurrence=row['occurrence'], target_id=row['target_id'],
                                 special_kind=row['kind'], turn=row['turn'], action_index=row['after_action'])))
        for item in special['signature']:
            r = item['receipt']
            if r['event']=='toxic_burst' and r['trigger']=='death':
                ordered.append(((item['turn'], item['after_action'], 2, r['occurrence'], 0),
                                dict(kind='death', occurrence=r['occurrence'], target_id=r['target_id'],
                                     turn=item['turn'], action_index=item['after_action'])))
    for action in replay['actions']:
        if 'nominal_recast' in action:
            ordered.append(((action['turn'], action['action_index'], -1, 0, 0),
                            dict(kind='recast_check', turn=action['turn'], action_index=action['action_index'],
                                 killed_targets=sorted(action['nominal_recast']['killed_targets']))))
    return [r for _, r in sorted(ordered, key=lambda item:item[0])]


def _variant(row, mapping, special, replay):
    _shape(row, ('variant_id', 'targets', 'receipts'))
    targets = row['targets']
    if type(targets) is not list or not 1 <= len(targets) <= 64:
        raise ValueError('적 초기 상태 1~64개 필요')
    maxima, states = {}, {}
    for target in targets:
        _shape(target, ('target_id', 'max_hp', 'max_stability', 'initial'))
        tid = _int(target['target_id'], 1, 1000000, '적 ID')
        if tid in maxima:
            raise ValueError('중복 적 초기 상태')
        maxima[tid] = dict(hp=_int(target['max_hp'], 1, LIMIT, '최대 체력'),
                           stability=_int(target['max_stability'], 0, 1000000, '최대 안정 지수'))
        states[tid] = _state(target['initial'], maxima[tid])
    timeline = _timeline(mapping, special, replay)
    needed = {t['target_id'] for t in timeline if 'target_id' in t}
    if not needed <= states.keys():
        raise ValueError('전체 타격 대상의 초기 상태 필요')
    receipts = row['receipts']
    if type(receipts) is not list or len(receipts)>1024:
        raise ValueError('적 상태 관측 목록 0~1024개 필요')
    cursor, output, kills = 0, [], {}
    pending_deaths = {}
    deaths = []
    burst_origins = {}
    for r in receipts:
        if not isinstance(r, dict) or cursor >= len(timeline):
            raise ValueError('적 상태 관측 순서 또는 범위 오류')
        ref = timeline[cursor]
        kind = r.get('kind')
        if kind == 'external':
            _shape(r, ('kind', 'before_index', 'target_id', 'reason', 'before', 'after'))
            if _int(r['before_index'], 1, len(timeline), '외부 상태 변화 위치') != cursor+1:
                raise ValueError('외부 상태 변화 위치 불일치')
            if r['reason'] not in ('recovery', 'external_damage', 'stability_change'):
                raise ValueError('외부 상태 변화 원인 필요')
        elif kind == 'recast_check':
            _shape(r, ('kind', 'turn', 'action_index'))
            if ref['kind'] != kind or any(type(r[k]) is not int or r[k]!=ref[k] for k in ('turn','action_index')):
                raise ValueError('재시전 관측 위치 불일치')
            actual = sorted(kills.get((ref['turn'], ref['action_index']-1), set()))
            if actual != ref['killed_targets']:
                raise ValueError('결전기 처치 관측과 재시전 선언 불일치')
            output.append(dict(ref, observed_killed_targets=actual))
            cursor += 1
            continue
        elif kind == 'death':
            _shape(r, ('kind', 'occurrence', 'target_id'))
            tid = _int(r['target_id'], 1, 1000000, '사망 대상')
            if (ref['kind'] != kind or tid!=ref['target_id'] or type(r['occurrence']) is not int or
                    r['occurrence']!=ref['occurrence'] or states[tid]['hp']!=0 or tid not in pending_deaths):
                raise ValueError('사망 폭발은 관측 체력 0 필요')
            death = pending_deaths.pop(tid)
            death['linked_death_burst_occurrence'] = ref['occurrence']
            burst_origins[ref['occurrence']] = death['death_id']
            output.append(dict(ref, observed_hp=0))
            cursor += 1
            continue
        else:
            field = 'case_id' if kind=='direct' else 'occurrence'
            _shape(r, ('kind', field, 'target_id', 'before', 'after', 'damage'))
            if kind not in ('direct','special') or ref['kind']!=kind or any(
                    type(r[k]) is not int or r[k]!=ref[k] for k in (field,'target_id')):
                raise ValueError('타격 관측 참조 및 순서 불일치')
        tid = _int(r['target_id'], 1, 1000000, '적 ID')
        if tid not in states:
            raise ValueError('미등록 적 상태')
        before, after = (_state(r[k],maxima[tid]) for k in ('before','after'))
        if before != states[tid] or not before['hp']:
            raise ValueError('적 상태 불연속 또는 사망 대상 후속 변화')
        if kind == 'external':
            reason = r['reason']
            if ((reason=='recovery' and after['hp']<before['hp']) or
                    (reason=='external_damage' and after['hp']>before['hp']) or
                    (reason=='stability_change' and after['hp']!=before['hp'])):
                raise ValueError('외부 상태 변화 방향 불일치')
            output.append(dict(kind=kind, before_index=cursor+1, target_id=tid, reason=reason,
                               before=before, after=after))
        else:
            damage = _int(r['damage'], 0, LIMIT, '관측 체력 피해')
            if after['hp'] != max(0,before['hp']-damage):
                raise ValueError('관측 피해와 체력 감소 불일치')
            sid = ref.get('skill_id')
            nominal = _nominal_stability(sid)
            entry = dict(ref, before=before, after=after, observed_damage=damage,
                         effective_hp_loss=before['hp']-after['hp'], overkill=max(0,damage-before['hp']),
                         stability_net_loss=before['stability']-after['stability'],
                         crossed_zero_stability=before['stability']>0 and after['stability']==0,
                         entered_break=not before['broken'] and after['broken'], died=after['hp']==0,
                         nominal_stability_argument=nominal,
                         nominal_capped_stability_loss=None if nominal is None else min(nominal,before['stability']))
            if entry['died'] and kind=='direct' and ref['hit_source']=='declared_cast':
                kills.setdefault((ref['turn'],ref['action_index']),set()).add(tid)
            output.append(entry)
            cursor += 1
        if after['hp']==0:
            parent = burst_origins.get(ref.get('occurrence')) if kind=='special' and ref.get('special_kind')=='toxic_burst' else None
            cause = dict(kind=kind,turn=ref['turn'],action_index=ref['action_index'])
            if kind=='external':
                cause.update(before_index=cursor+1, reason=r['reason'])
            elif kind=='direct':
                cause.update(case_id=ref['case_id'],hit_source=ref['hit_source'])
            else:
                cause.update(occurrence=ref['occurrence'],special_kind=ref['special_kind'])
            death = dict(death_id=len(deaths)+1,target_id=tid,cause=cause,parent_death_id=parent,
                         linked_death_burst_occurrence=None, observed_hp_before=before['hp'], observed_hp_after=0)
            deaths.append(death)
            pending_deaths[tid] = death
        states[tid] = after
    return dict(variant_id=row['variant_id'], timeline=timeline, receipts=output,
                missing=timeline[cursor:], final_targets=states, observed_deaths=deaths,
                unlinked_death_ids=[d['death_id'] for d in deaths if d['linked_death_burst_occurrence'] is None],
                death_burst_eligibility_inferred=False, complete=cursor==len(timeline) and replay['status']=='legal_under_supplied_rules')


def compile_target_vitals(config, replays, mapping, special):
    """Bind explicit receipts to every resolved hit, in schedule order."""
    _shape(config, ('variants',))
    rows = config['variants']
    if type(rows) is not list or len(rows)!=len(replays):
        raise ValueError('조합별 적 상태 필요')
    indexed = {}
    for row in rows:
        if not isinstance(row,dict) or type(row.get('variant_id')) is not str or row['variant_id'] not in replays or row['variant_id'] in indexed:
            raise ValueError('적 상태 조합 중복 또는 미등록')
        indexed[row['variant_id']] = row
    special_index = {} if special is None else {v['variant_id']:v for v in special['variants']}
    variants = [_variant(indexed[vid], [m for m in mapping if m['variant_id']==vid], special_index.get(vid), replay)
                for vid,replay in replays.items()]
    return dict(scope='observed_target_vitals_only', variants=variants, all_complete=all(v['complete'] for v in variants),
                automatic_death_inferred=False, stability_formula_confirmed=False, damage_scoring=False)
