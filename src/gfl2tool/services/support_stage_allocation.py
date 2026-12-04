"""Read-only joint support skill threshold planning, not combat simulation.

The objective is lexicographic: minimize the sum of six attribute shortages
(shared requirements use max), maximize total normal chip points, then minimize
slot changes. The optional integer solver certifies this objective; weighted
layout search is always available and never claims infeasibility or optimality.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from math import comb

from .support_allocation import _failure, _solve_weighted_layout, suggest_support_layout


def _layout(groups, owned, selected, position, limit):
    before = [0] * 6
    after = [0] * 6
    changes = []
    used = old_used = 0
    selected_groups = defaultdict(set)
    for uid in selected:
        selected_groups[owned[uid]['group']].add(uid)
    for (frame, tier, cost), slots in sorted(groups.items()):
        old_set = {uid for _, uid in slots if uid is not None}
        kept = old_set & selected
        eligible = selected_groups[frame, tier, cost]
        if len(eligible) > len(slots):
            raise ValueError('소자 슬롯 초과')
        remaining = iter(sorted(eligible - kept))
        for slot, old in sorted(slots, key=lambda pair: (pair[1] is None, pair[0])):
            new = old if old in kept else next(remaining, None)
            for uid, totals in ((old, before), (new, after)):
                if uid is not None:
                    for i, value in enumerate(owned[uid]['attributes']):
                        totals[i] += value
            used += cost if new is not None else 0
            old_used += cost if old is not None else 0
            if new != old:
                changes.append({'formation_position': position, 'frame_type': frame,
                                'slot_position': slot, 'old_uid': old, 'new_uid': new})
    if used > limit:
        raise ValueError('소자 부하량 초과')
    return {'status': 'ok', 'reason': '', 'changes': changes, 'current_total': sum(before),
            'suggested_total': sum(after), 'total_gain': sum(after)-sum(before),
            'current_capacity': old_used, 'suggested_capacity': used, 'capacity_limit': limit,
            'current_attributes': before, 'suggested_attributes': after}


def _metric(result, base, required):
    deficit = sum(max(0, r-b-v) for r,b,v in zip(required, base, result['suggested_attributes']))
    return (-deficit, result['suggested_total'], -len(result['changes']))


def _local_exchange(groups, owned, old, selected, base, required, limit, cancel):
    """Bounded single-chip exchanges repair nonlinear shortage trade-offs."""
    picked = set(selected)
    ordered = sorted(owned)
    costs = {uid: row['group'][2] for uid,row in owned.items()}
    attrs = {uid: row['attributes'] for uid,row in owned.items()}
    keys = {uid: row['group'] for uid,row in owned.items()}
    old_counts = Counter(keys[uid] for uid in old)
    for _ in range(16):
        if cancel and cancel():
            raise InterruptedError('작업이 취소되었습니다.')
        counts = Counter(keys[uid] for uid in picked)
        kept = Counter(keys[uid] for uid in picked & old)
        totals = [sum(attrs[uid][i] for uid in picked) for i in range(6)]
        load = sum(costs[uid] for uid in picked)
        edits = sum(max(counts[k],old_counts[k])-kept[k] for k in groups)
        score = sum(totals)
        short = sum(max(0,r-b-v) for r,b,v in zip(required,base,totals))
        best = (-short,score,-edits)
        move = None
        unused = [None, *(uid for uid in ordered if uid not in picked)]
        for remove in [None,*sorted(picked)]:
            if cancel and cancel():
                raise InterruptedError('작업이 취소되었습니다.')
            rg = keys.get(remove)
            reduced = [v-a for v,a in zip(totals,attrs.get(remove,(0,)*6))]
            remaining = load-costs.get(remove,0)
            for add in unused:
                if add is None and remove is None:
                    continue
                ag = keys.get(add)
                if remaining+costs.get(add,0)>limit:
                    continue
                if ag is not None and counts[ag]-int(ag==rg)>=len(groups[ag]):
                    continue
                new = [v+a for v,a in zip(reduced,attrs.get(add,(0,)*6))]
                deficit = sum(max(0,r-b-v) for r,b,v in zip(required,base,new))
                # Recompute edit delta only for groups affected by the swap.
                new_edits = edits
                for k in {rg,ag}-{None}:
                    count = counts[k]+int(ag==k)-int(rg==k)
                    retain = kept[k]+int(ag==k and add in old)-int(rg==k and remove in old)
                    new_edits += max(count,old_counts[k])-retain-(max(counts[k],old_counts[k])-kept[k])
                metric = (-deficit,sum(new),-new_edits)
                if metric>best:
                    best, move = metric,(remove,add)
        if move is None:
            break
        remove,add = move
        if remove is not None:
            picked.remove(remove)
        if add is not None:
            picked.add(add)
    return picked


def _integer_solution(groups, owned, old, base, required, limit, incumbent, cancel):
    """Optional existing OR-Tools dependency. No new runtime requirement."""
    try:
        from ortools.sat.python import cp_model
    except (ImportError, OSError):
        return None, False, 'solver_unavailable'
    max_score = sum(sum(row['attributes']) for row in owned.values())
    slots_count = sum(map(len,groups.values()))
    if (max_score+1)*(slots_count+1)*(sum(required)+1) >= 2**60:
        return None, False, 'model_too_large'
    model = cp_model.CpModel()
    variables = {uid: model.NewBoolVar(f'chip_{i}') for i,uid in enumerate(owned)}
    edit_terms = []
    for key, slots in groups.items():
        uids = [uid for uid,row in owned.items() if row['group'] == key]
        count = sum(variables[uid] for uid in uids)
        old_count = sum(uid is not None for _,uid in slots)
        model.Add(count <= len(slots))
        max_count = model.NewIntVar(old_count, len(slots), f'edit_{key}')
        model.AddMaxEquality(max_count, [count, old_count])
        edit_terms.append(max_count - sum(variables[uid] for uid in uids if uid in old))
    model.Add(sum(row['group'][2]*variables[uid] for uid,row in owned.items()) <= limit)
    deficits = []
    for i, (b,r) in enumerate(zip(base,required)):
        points = sum(row['attributes'][i]*variables[uid] for uid,row in owned.items())
        d = model.NewIntVar(0, max(0,r-b), f'deficit_{i}')
        model.AddMaxEquality(d, [0, r-b-points])
        deficits.append(d)
    score = sum(sum(row['attributes'])*variables[uid] for uid,row in owned.items())
    factor = slots_count+1
    model.Maximize(-sum(deficits)*(max_score+1)*factor + score*factor - sum(edit_terms))
    for uid,var in variables.items():
        model.AddHint(var, int(uid in incumbent))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5.0
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 1

    class Cancel(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            if cancel and cancel():
                self.StopSearch()

    status = solver.Solve(model, Cancel())
    if cancel and cancel():
        raise InterruptedError('작업이 취소되었습니다.')
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, False, 'solver_no_candidate'
    return {uid for uid,var in variables.items() if solver.Value(var)}, status == cp_model.OPTIMAL, 'integer_solver'


def suggest_support_stage_layout(document, reference, position, capacity_limit, *, base, required,
                                 should_cancel=None, use_solver=True, isolate_solver=False):
    """Find a candidate satisfying chosen thresholds under observed constraints.

    Exact small-pool exhaustive search is independent of OR-Tools. On larger
    pools use deterministic weighted layouts, then optional bounded CP-SAT.
    Never mark an unproven shortage as impossible.
    """
    if any(not isinstance(v, (tuple,list)) or len(v) != 6 or
           any(type(x) is not int or not 0 <= x <= 10**7 for x in v) for v in (base,required)):
        return _failure('invalid_thresholds', '능력치 기준 또는 요구 수치가 올바르지 않습니다.')
    if should_cancel and should_cancel():
        raise InterruptedError('작업이 취소되었습니다.')
    checked = suggest_support_layout(document,reference,position,capacity_limit)
    if checked['status'] != 'ok':
        return checked
    forms = document['sections']['support_formations']['formations']
    form = next(f for f in forms if f['position']==position)
    rules = {(r['frame_type'],r['slot_position']):r for r in reference['support_slots']}
    models = {r['id']:r for r in reference['support_normal']}
    groups = defaultdict(list)
    for frame in form['frames'].values():
        for i,uid in enumerate(frame['slots'],1):
            rule = rules[frame['frame_id'],i]
            groups[frame['frame_id'],rule['chip_tier'],rule['capacity_cost']].append((i,uid))
    old = {uid for slots in groups.values() for _,uid in slots if uid is not None}
    protected = {uid for f in forms if f['position'] != position for frame in f['frames'].values()
                 for uid in frame['slots'] if uid is not None}
    owned = {}
    by_group = defaultdict(list)
    for uid,row in document['sections']['support_chips']['normal'].items():
        if not isinstance(uid,str) or not uid or uid.strip()!=uid or uid in protected or not isinstance(row,dict):
            continue
        model_id = row.get('model_id')
        model = models.get(model_id) if type(model_id) is int else None
        attrs = row.get('attributes')
        if not model or not isinstance(attrs,list) or len(attrs)!=6 or any(type(a) is not int or a<0 for a in attrs):
            continue
        tier = model['chip_tier']
        if tier not in (1,2,3):
            continue
        key = (model['attribute_id'],tier,6*2**(tier-1))
        if key in groups:
            owned[uid] = {'group':key,'attributes':attrs}
            by_group[key].append(uid)
    if not old.issubset(owned):
        return _failure('unsupported_layout','장착 소자 참조를 확인할 수 없습니다.')
    # Identical attribute vectors in the same frame/tier/cost group are
    # interchangeable for this objective, except that retaining installed UIDs
    # minimizes edits. Keep at most the available slots, preferring those UIDs.
    # This only changes the search pool, never the captured inventory.
    original_count = len(owned)
    for key, uids in by_group.items():
        if should_cancel and should_cancel():
            raise InterruptedError('작업이 취소되었습니다.')
        equivalent = defaultdict(list)
        for uid in uids:
            equivalent[tuple(owned[uid]['attributes'])].append(uid)
        retained = []
        for same in equivalent.values():
            ranked = sorted(same, key=lambda uid: (uid not in old, uid))
            count = len(groups[key])
            retained.extend(ranked[:count])
            for uid in ranked[count:]:
                del owned[uid]
        by_group[key] = retained
    best = _layout(groups,owned,old,position,capacity_limit)
    selected = old.copy()

    def consider(candidate):
        nonlocal best, selected
        if not candidate.issubset(owned):
            raise ValueError('소자 참조 불일치')
        result = _layout(groups,owned,candidate,position,capacity_limit)
        if _metric(result,base,required) > _metric(best,base,required):
            best, selected = result, candidate

    # Small finite pools: exhaustive, with a hard bound on the search space.
    search_size = 1
    for key,slots in groups.items():
        n = len(by_group[key])
        search_size *= sum(comb(n,k) for k in range(min(n,len(slots))+1))
        if search_size > 4096:
            break
    optimal = search_size <= 4096
    if optimal:
        keys = sorted(groups)

        def visit(index,load,picked):
            if should_cancel and should_cancel():
                raise InterruptedError('작업이 취소되었습니다.')
            if index==len(keys):
                consider(picked)
                return
            key=keys[index]
            uids=sorted(by_group[key])
            for k in range(min(len(uids),len(groups[key]),(capacity_limit-load)//key[2])+1):
                for subset in combinations(uids,k):
                    visit(index+1,load+k*key[2],picked|set(subset))
        visit(0,0,set())
        method = 'exhaustive'
    else:
        # DP gives exact solutions for each linear weight vector, but not
        # necessarily for the nonlinear shortage objective. Keep incumbent.
        active = [i for i in range(6) if required[i]>base[i]]
        weights = [(1,)*6]
        for i in active:
            weights.append(tuple(100 if i==j else 1 for j in range(6)))
        weights.append(tuple(100 if i in active else 1 for i in range(6)))
        for i,j in combinations(active,2):
            weights.append(tuple(100 if k in (i,j) else 1 for k in range(6)))
        seen = set()
        for step in range(len(weights)+12):
            if should_cancel and should_cancel():
                raise InterruptedError('작업이 취소되었습니다.')
            if step < len(weights):
                w = weights[step]
            else:
                shortages = [max(0,r-b-v) for r,b,v in zip(required,base,best['suggested_attributes'])]
                peak = max(shortages)
                if not peak:
                    break
                w = tuple(1+99*x//peak for x in shortages)
            if w in seen:
                if step>=len(weights):
                    break
                continue
            seen.add(w)
            result = _solve_weighted_layout(groups, owned, position, capacity_limit,
                                            checked['current_capacity'], len(protected), w)
            if result['status'] != 'ok':
                return result
            candidate = old - {c['old_uid'] for c in result['changes'] if c['old_uid']}
            candidate |= {c['new_uid'] for c in result['changes'] if c['new_uid']}
            consider(candidate)
        consider(_local_exchange(groups,owned,old,selected,base,required,capacity_limit,should_cancel))
        method = 'weighted_search'
        if use_solver:
            if isolate_solver:
                from .solver_process import run_isolated
                try:
                    candidate, certified, solver_status = run_isolated(
                        _integer_solution, groups, owned, old, base, required,
                        capacity_limit, selected, should_cancel=should_cancel, cancel_keyword='cancel')
                except InterruptedError:
                    raise
                except Exception:
                    # Process creation, IPC, serialization and native execution can
                    # all fail before a SolverProcessError is received. The optional
                    # solver must never discard a validated weighted candidate.
                    if should_cancel and should_cancel():
                        raise InterruptedError('작업이 취소되었습니다.')
                    candidate, certified, solver_status = None, False, 'solver_process_failed'
                    method = 'weighted_search_solver_process_failed'
            else:
                candidate, certified, solver_status = _integer_solution(groups,owned,old,base,required,capacity_limit,selected,should_cancel)
            if candidate is not None:
                candidate_result = _layout(groups,owned,candidate,position,capacity_limit)
                if _metric(candidate_result,base,required) >= _metric(best,base,required):
                    consider(candidate)
                    optimal, method = certified, solver_status
    current = [b+x for b,x in zip(base,best['current_attributes'])]
    suggested = [b+x for b,x in zip(base,best['suggested_attributes'])]
    shortfalls = [max(0,r-a) for r,a in zip(required,suggested)]
    return dict(best, current_panel=current, suggested_panel=suggested, required=list(required),
                shortfalls=shortfalls, targets_met=not any(shortfalls), optimal=optimal, method=method,
                protected_uids=len(protected), equivalent_candidates_removed=original_count-len(owned))
