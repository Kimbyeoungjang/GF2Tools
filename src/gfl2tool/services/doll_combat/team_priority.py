"""Replay a declared priority policy against the bounded search tree.

This is a caller-confirmed policy, not an interpretation of the game's AI.
A blocked choice can be skipped; an unknown or inconsistent choice cannot.
"""
from copy import deepcopy
from decimal import localcontext

from .receipts import _shape, _int
from .team_round_search import expand_action_library, search_team_rounds
from .team_sequence import replay_team_sequence
from .team_target_policy import validate_target_group, choose_target


def plan_team_priority(*, scenario, round_priorities, once_only):
    return _plan_policy(scenario, round_priorities, once_only, timeline=False)


def plan_team_timeline(*, scenario, round_slots, once_only):
    """One explicit slot per actor and round; only listed fallbacks are allowed."""
    return _plan_policy(scenario, round_slots, once_only, timeline=True)


def _plan_policy(scenario, round_priorities, once_only, *, timeline):
    if not isinstance(scenario, dict) or set(scenario)-{'action_library'} != {
            'revision','members','model','tololo_initial','events','rounds'}:
        raise ValueError('제대 정책 시나리오 형식 오류')
    scenario = deepcopy(scenario)
    rounds = expand_action_library(scenario['rounds'], scenario.pop('action_library', None))
    scenario['rounds'] = rounds
    if not isinstance(round_priorities,list) or len(round_priorities)!=len(rounds):
        raise ValueError('턴별 우선순위 정책 필요')
    all_owners = {}
    target_groups = []
    roster_ids = {m['unit_id'] for m in scenario['members']}
    for plan, policy in zip(rounds,round_priorities):
        if not isinstance(policy,list) or len(policy)!=plan['action_count']:
            raise ValueError('턴별 지정 행동 인형 수 불일치')
        by_unit = {}
        actions = {a['id']:a for a in plan['actions']}
        for action in plan['actions']:
            by_unit.setdefault(action['unit_id'],set()).add(action['id'])
            all_owners.setdefault(action['id'],set()).add(action['unit_id'])
        used = set()
        for entry in policy:
            _shape(entry,('unit_id','choices' if timeline else 'action_ids'))
            unit = _int(entry['unit_id'],1,1000000,'정책 인형')
            if timeline:
                choices = entry['choices']
                if not isinstance(choices,list) or not 1 <= len(choices) <= 24:
                    raise ValueError('시간 순서 슬롯 후보 1~24개 필요')
                ids = []
                for choice in choices:
                    if isinstance(choice,str):
                        ids.append(choice)
                    else:
                        group_ids = validate_target_group(choice,actions,unit)
                        if any(r['target_id'] in roster_ids for r in choice['targets']):
                            raise ValueError('적 대상 정책에 아군 ID 사용 금지')
                        ids.extend(group_ids)
                        target_groups.append((unit,group_ids))
            else:
                ids = entry['action_ids']
            if (unit in used or unit not in by_unit or not isinstance(ids,list)
                    or not all(isinstance(i,str) for i in ids) or len(ids)!=len(set(ids))
                    or not ids or not set(ids)<=by_unit[unit]
                    or (not timeline and set(ids)!=by_unit[unit])):
                raise ValueError('지정 인형의 모든 후보를 중복 없이 우선순위로 제공')
            used.add(unit)
    if not isinstance(once_only,list) or len(once_only)>24:
        raise ValueError('확인된 1회 사용 그룹 목록 필요')
    group_by_action = {}
    for i,group in enumerate(once_only):
        _shape(group,('unit_id','action_ids'))
        unit = _int(group['unit_id'],1,1000000,'1회 사용 인형')
        ids = group['action_ids']
        if not isinstance(ids,list) or not ids or not all(isinstance(a,str) for a in ids):
            raise ValueError('1회 사용 그룹 행동 ID 필요')
        for aid in ids:
            key = (unit,aid)
            if all_owners.get(aid)!={unit} or key in group_by_action:
                raise ValueError('1회 사용 그룹의 소유자 또는 중복 불일치')
            group_by_action[key]=i
    for unit,ids in target_groups:
        if len({group_by_action.get((unit,aid)) for aid in ids})!=1:
            raise ValueError('동일 대상 그룹의 1회 사용 제한 일치 필요')
    result = search_team_rounds(**scenario)
    baseline = None
    if target_groups:
        baseline = replay_team_sequence(**{k:scenario[k] for k in ('revision','members','model','tololo_initial','events')})
    def path_key(path):
        return tuple((r['turn'],r['unit_id'],r['action_id']) for r in path)
    branches = {path_key(r['path']):r for r in result['branches']}
    leaves = {path_key(p) for p in result['ordered_paths']}
    path, decisions, consumed = [], [], set()
    first_turn = result['branches'][0]['path'][0]['turn'] if branches else None
    best = branches[path_key(result['best_orders'][0])]['modeled_delta']['after'] if result['best_orders'] else None
    def finish(status, reason):
        complete = status=='replayed'
        damage = branches[path_key(path)]['modeled_delta']['after'] if complete else None
        with localcontext() as ctx:
            ctx.prec=256
            gap = best-damage if best is not None and damage is not None else None
        return dict(status=status, reason=reason, selected_path=deepcopy(path), decisions=decisions,
                    policy_expected_damage=damage, unrestricted_best_expected_damage=best,
                    difference_from_unrestricted_best=gap, unrestricted_ranked_orders=result['ranked_orders'],
                    scope=('Explicit chronological slots, confirmed target candidates and once-only groups; not game AI.' if timeline else 'Explicit priority and once-only groups, supplied observations only; not game AI or target selection.'))
    for offset, policy in enumerate(round_priorities):
        for entry in policy:
            unit = entry['unit_id']
            decision = dict(turn=first_turn+offset if first_turn is not None else None,unit_id=unit,candidates=[])
            decisions.append(decision)
            chosen = False
            for choice in entry['choices'] if timeline else entry['action_ids']:
                if isinstance(choice,str):
                    aid = choice
                else:
                    ids = [r['action_id'] for r in choice['targets']]
                    if group_by_action.get((unit,ids[0])) in consumed:
                        decision['candidates'].append(dict(action_ids=ids,status='once_only_used'))
                        continue
                    # Turn boundaries in the current search only update resources,
                    # buffs and clocks, not enemy HP. The previous path snapshot
                    # is therefore sufficient for enemy HP freshness.
                    state = branches[path_key(path)]['snapshot'] if path else baseline
                    target = choose_target(choice,state)
                    decision['candidates'].append(dict(target_selection=target))
                    if target['status']=='blocked':
                        continue
                    if target['status']!='selected':
                        return finish('unresolved',target['reason'])
                    aid = target['action_id']
                group = group_by_action.get((unit,aid))
                if group in consumed:
                    decision['candidates'].append(dict(action_id=aid,status='once_only_used'))
                    continue
                item = dict(turn=decision['turn'],unit_id=unit,action_id=aid)
                row = branches.get(path_key(path+[item]))
                if row is None:
                    return finish('unresolved','missing_branch')
                candidate = dict(action_id=aid,status=row['status'])
                for key in ('readiness','error','boundary_error'):
                    if key in row:
                        candidate[key]=deepcopy(row[key])
                decision['candidates'].append(candidate)
                if row['status']=='blocked':
                    continue
                if row['status']!='replayed':
                    return finish('unresolved',row['status'])
                path.append(item)
                decision['selected_action_id']=aid
                if group is not None:
                    consumed.add(group)
                if 'boundary_error' in row:
                    return finish('unresolved','boundary_error')
                chosen = True
                break
            if not chosen:
                return finish('blocked','no_available_candidate')
    if path_key(path) not in leaves:
        return finish('unresolved','incomplete_path')
    return finish('replayed',None)
