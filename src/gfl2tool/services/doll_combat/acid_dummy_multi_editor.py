"""Explicit fixed-target multi-enemy lifecycle editor; no retarget inference."""
from itertools import combinations, permutations
from .receipts import _bool, _int, _shape
from .acid_dummy_lifecycle_editor import lifecycle_template, build_lifecycle
from .acid_matrix_death_chain import _burst_formula
from copy import deepcopy


def burst_formula_template(count, *, dynamic=False):
    _int(count, 2, 3, '연구 대상 수')
    operands = dict(final_attack=None, target_defense=None, damage_bonus_percent=None,
                    weakness_count=None, cover_multiplier=None, critical=None,
                    crit_damage_percent=None, crit_rate_percent=None)
    formula = dict(rows=[dict(target_id=i, unbroken=dict(operands), broken=dict(operands))
                         for i in range(1,count+1)], assume_community_formula=False,
                   assume_static_effective_operands=False, assume_per_hit_ceiling=False,
                   assume_independent_death_hits=False)
    if dynamic:
        formula['dynamic_target'] = dict(defense_mode=None, assume_base_defense_excludes_strong_acid=False,
                                         assume_boundary_snapshot=False)
    return formula


def multi_template(turns, count):
    _int(count, 2, 3, '연구 대상 수')
    ids = range(1, count+1)
    return dict(confirmed_fixed_targets=False, confirmed_static_death_chain=False,
                action_target_ids=[None]*len(turns), spread_order=None,
                secondary=[dict(target_id=i, hp=None, stability=None, broken=None,
                                initial_stacks=None, lifecycle=lifecycle_template(turns)) for i in range(2,count+1)],
                distances=[dict(a=a,b=b,distance=None) for a,b in combinations(ids,2)],
                damage=[dict(origin=a,target_id=b,damage=None) for a,b in permutations(ids,2)], formula=None)


def apply_multi(scenario, ledger, profile, turns, rank, chain):
    """Modify only a freshly built scenario. All secondary boundaries are self ticks.

    Each gap processes target IDs in ascending order; per-target tick/step order
    is separately confirmed. Direct/support operands belong to their fixed target.
    """
    if not isinstance(profile,dict) or not isinstance(profile.get('secondary'),list):
        raise ValueError('다중 적 연구 설정 필요')
    count = len(profile['secondary'])+1
    template = multi_template(turns,count)
    _shape(profile,tuple(k for k in template if k != 'formula') + tuple(k for k in ('formula','fallback') if k in profile))
    for field in ('confirmed_fixed_targets','confirmed_static_death_chain'):
        if not _bool(profile[field]):
            raise ValueError('대상별 피해 보정, 고정 대상 및 정적 폭발 가정 확인 필요')
    targets = profile['action_target_ids']
    if type(targets) is not list or len(targets)!=len(turns):
        raise ValueError('행동별 고정 대상 필요')
    for i in targets:
        _int(i,1,count,'행동 대상')
    order = profile['spread_order']
    if order not in ('spread_before_damage','spread_after_damage'):
        raise ValueError('독성 전파 순서 선택 필요')
    for row, spec in zip(profile['secondary'],template['secondary']):
        _shape(row,spec)
        tid = _int(row['target_id'],2,count,'추가 대상')
        if tid!=spec['target_id']:
            raise ValueError('추가 대상 순서 불일치')
        scenario['states'][str(tid)] = dict(hp=_int(row['hp'],1,10**12,'적 체력'),
                stability=_int(row['stability'],0,1000000,'적 안정 지수'), broken=_bool(row['broken']))
        stacks = _int(row['initial_stacks'],0,15 if rank>=2 else 10,'초기 강산 중첩')
        part = build_lifecycle(row['lifecycle'],turns,stacks,target_id=tid)
        ledger['initial_stacks'].extend(part['initial_stacks'])
        ledger['toxic_lifecycle']['initial_durations'].extend(part['toxic_lifecycle']['initial_durations'])
        ledger['boundaries'].extend(part['boundaries'])
    ledger['boundaries'].sort(key=lambda r:(r['before_turn'],r['target_id']))
    for hit, tid in zip(scenario['timelines']['1'],targets):
        hit['target_id']=tid
    formula = profile.get('formula')
    if formula is not None and profile['damage'] != []:
        raise ValueError('사망 폭발 공식 사용 시 명시 피해 목록은 비워야 합니다.')
    for field, keys, value, lo, hi in (('distances',('a','b'),'distance',1,1000000),
                                      ('damage',('origin','target_id'),'damage',0,10**12)):
        rows=profile[field]
        if field == 'damage' and formula is not None:
            chain[field] = []
            continue
        if type(rows) is not list or len(rows)!=len(template[field]):
            raise ValueError('모든 대상 쌍 입력 필요')
        for row,spec in zip(rows,template[field]):
            _shape(row,spec)
            if any(type(row[k]) is not int or row[k]!=spec[k] for k in keys):
                raise ValueError('대상 쌍 순서 불일치')
            _int(row[value],lo,hi,value)
        chain[field]=[dict(r) for r in rows]
    if formula is not None:
        if not isinstance(formula,dict):
            raise ValueError('사망 폭발 공식 입력 필요')
        if 'dynamic_target' in formula:
            _shape(formula['dynamic_target'], ('defense_mode','assume_base_defense_excludes_strong_acid','assume_boundary_snapshot'))
            if rank < 2:
                raise ValueError('강산 폭발 방어 연구는 클루카이 2돌 이상 필요')
        _burst_formula(formula, {int(i):v for i,v in scenario['states'].items()}, rank)
        chain['formula'] = deepcopy(formula)
    chain['active_toxic_ids']=[r['target_id'] for r in ledger['toxic_lifecycle']['initial_durations']]
    chain['spread_order']=order
