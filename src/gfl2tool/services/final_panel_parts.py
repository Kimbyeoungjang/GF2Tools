"""Bounded lexicographic static-panel attachment assignment, capture-bound.

Only occupied slots, unchanged weapon/key loadout. By default preserve model/set
signatures; opt-in comparison uses static affixes only, not combat set effects. An exhausted branch budget is never reported as an exact optimum.
"""
from fractions import Fraction as F
from .formation_attachment_optimizer import AssignmentCancelled
from .final_panel_keys import FIELDS
from .final_panel_pruning import prune_panel_candidates, PanelTradeoffBound
from .panel_calculation import VALIDATED_PANEL_REFERENCE

FLAT = {'attack': 2, 'hp': 3, 'defense': 5}
DEFAULT_NODE_BUDGET = 100_000


def set_change_report(engine, before, after):
    """Report changed set counts and activation candidates, not combat value."""
    report = {}
    for pos in before:
        if before[pos]['parts'] == after[pos]['parts']:
            continue
        old, new = (engine.set_summary(row) for row in (before[pos], after[pos]))
        if old[1] or new[1]:
            raise ValueError('세트 변경 결과 미확인')
        if old != new:
            active = lambda rows: {e:name for e,n,need,name in rows if n >= need}
            a,b = active(old[0]),active(new[0])
            report[pos] = {'before':old[0], 'after':new[0],
                           'removed':[a[e] for e in sorted(a.keys()-b.keys())],
                           'added':[b[e] for e in sorted(b.keys()-a.keys())]}
    return report


def optimize_final_panel_parts(engine, panel, baseline, goals, order, *,
                               complete_part_owners=False, node_budget=DEFAULT_NODE_BUDGET,
                               should_cancel=None, progress=None, _prepare_only=False, allow_set_changes=False):
    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check()
    if type(allow_set_changes) is not bool:
        raise ValueError('세트 변경 설정 오류')
    if (complete_part_owners is not True or engine.identity != VALIDATED_PANEL_REFERENCE
            or panel.bundle_sha256 != engine.digest or panel.reference_data.get('sha256') != engine.identity):
        raise ValueError('부착물 소유권 및 능력치 원본 검증 필요')
    if type(node_budget) is not int or not 1 <= node_budget <= 1_000_000:
        raise ValueError('탐색 예산 오류')
    draft = engine.validate(baseline)
    if draft != engine.current():
        raise ValueError('현재 장비에서만 최종 능력치를 계산할 수 있습니다.')
    if (not isinstance(goals, dict) or set(goals) != set(draft)
            or any(g not in FIELDS for g in goals.values()) or len(order) != len(draft)
            or set(order) != set(draft)):
        raise ValueError('인형별 최종 능력치 목표 또는 우선순위 오류')
    properties, signatures, vectors, pools = {}, {}, {}, {}
    effects = engine.set_effects() if allow_set_changes else None

    def vector(uid, goal):
        key = (uid,goal)
        if key in vectors:
            return vectors[key]
        if uid not in properties:
            properties[uid] = engine.part_contributions(uid, hypotheses=False)
        p = properties[uid]
        a, b = (p.get(FLAT[goal]), p.get(FIELDS[goal])) if goal in FLAT else (p.get(FIELDS[goal]), 0)
        vectors[key] = None if a is None or b is None or a < 0 or b < 0 else (F(a), F(b))
        return vectors[key]

    def signature(uid):
        if uid not in signatures:
            effect, status = engine.part_set(uid)
            signatures[uid] = (str(engine.parts[uid]['part_id']), effect, status) if (
                (status == 'no_static_set_plan' and effect is None) or (status == 'screen_corroborated_set_id_candidate' and effect is not None and (effects is None or effect in effects))) else None
        return signatures[uid]

    contexts, skipped, slots = {}, {}, []
    for pos in order:
        check()
        did, goal = int(engine.members[pos]), goals[pos]
        row = draft[pos]
        occupied = [(s,u) for s,u in row['parts'].items() if u]
        reason = None
        if not row['weapon'] or any(u is None for u in row['parts'].values()):
            reason = '무기 또는 부착물 슬롯 미확인'
        elif not occupied:
            reason = '장착된 부착물 없음'
        elif any(str(engine.parts[u].get('weapon_uid')) != row['weapon'] for _,u in occupied):
            reason = '현재 부착물 소유권 불일치'
        elif allow_set_changes and any(signature(u) is None for _,u in occupied):
            reason = '현재 세트 구성 미확인'
        elif any(vector(u,goal) is None for _,u in occupied):
            reason = '현재 부착물 목표 수치 미확인'
        elif did not in panel.results:
            reason = '계정 능력치 없음'
        else:
            calc = panel.calculated_combat_metric(did,goal)
            if calc['status'] != 'calculated' or calc['exact'] is None:
                reason = '최종 능력치 계산 제외: ' + calc['status']
            else:
                metric = panel.metric(did,goal,display_mode='detail')
                old = tuple(sum((vector(u,goal)[i] for _,u in occupied),F(0)) for i in (0,1))
                terms = {r['key']:r['value'] for r in metric['rows']}
                groups = metric['groups']
                if goal in FLAT:
                    agree = terms.get(('base','parts')) == old[0] and terms.get(('bonus_pp','parts')) == old[1]
                    a = F(groups['base']['subtotal'])-old[0]
                    b = 1+(F(groups['bonus_pp']['subtotal'])-old[1])/100
                    c = F(groups['emblem']['subtotal'])
                else:
                    agree = terms.get(('direct','parts')) == old[0]
                    a,b,c = F(calc['exact'])-old[0],F(1),F(0)
                if not agree or a < 0 or b < 0:
                    reason = '현재 부착물과 패널 구성요소 불일치'
                elif (a+old[0])*(b+old[1]/100)+c != calc['exact']:
                    reason = '최종 능력치 공식 불일치'
                else:
                    contexts[pos] = (a,b,c,F(calc['exact']))
        if reason:
            skipped[pos] = reason
        else:
            slots.extend((pos,s,u) for s,u in sorted(occupied))
    if not slots:
        raise ValueError('계산 가능한 장착 부착물 없음: ' + ' / '.join(skipped.values()))
    # Only positively detached rows and incumbents of eligible members may move.
    # Unresolved owner fields and skipped/external incumbents cannot enter the pool.
    movable = {u for _,_,u in slots}
    allowed = movable | {u for u,r in engine.parts.items() if r.get('weapon_uid') in ('0',0)}
    choices = []
    for n,(pos,slot,old) in enumerate(slots,1):
        check()
        goal = goals[pos]
        sig = signature(old)
        a,b,c,_ = contexts[pos]
        entries = []
        pool_key = (engine.catalog['dolls'][str(engine.members[pos])],slot)
        if pool_key not in pools:
            pools[pool_key] = [u for u in engine.choices(engine.members[pos],'parts',slot) if u in allowed]
        for uid in pools[pool_key]:
            check()
            if uid != old and (sig is None or signature(uid) is None or (not allow_set_changes and signature(uid) != sig)):
                continue
            v = vector(uid,goal)
            if v is not None:
                entries.append((uid,*v))
        if not any(u==old for u,_,_ in entries):
            raise ValueError('현재 부착물 후보 불일치')
        entries.sort(key=lambda e: (-((a+e[1])*(b+e[2]/100)+c), e[0]!=old,e[0]))
        choices.append(entries)
        if progress:
            progress(f'부착물 후보 평가 {n}/{len(slots)}')
    check()
    if _prepare_only:
        return contexts, skipped, [(*slot, entries) for slot,entries in zip(slots,choices)]
    candidate_count = len(set(u for c in choices for u,_,_ in c))
    choices, pruning = prune_panel_candidates(
        [('parts', old, entries) for (_,_,old),entries in zip(slots,choices)], check)
    active = [p for p in order if p in contexts]
    # Precompute an admissible upper bound: independently maximize both terms
    # for every unassigned slot, ignoring collisions. All factors are nonnegative.
    suffix = [{p:(F(0),F(0)) for p in active} for _ in range(len(slots)+1)]
    for i in range(len(slots)-1,-1,-1):
        p = slots[i][0]
        suffix[i] = dict(suffix[i+1])
        x,y = suffix[i][p]
        suffix[i][p] = x+max(e[1] for e in choices[i]), y+max(e[2] for e in choices[i])
    envelope = PanelTradeoffBound(contexts, [(p,e) for (p,_,_),e in zip(slots,choices)],suffix,check)
    sums = {p:[F(0),F(0)] for p in active}
    def score(i,changed):
        return tuple((contexts[p][0]+sums[p][0]+suffix[i][p][0])*
                     (contexts[p][1]+(sums[p][1]+suffix[i][p][1])/100)+contexts[p][2]
                     for p in active)+(-changed,)
    best = tuple(contexts[p][3] for p in active)+(0,)
    best_ids = [u for _,_,u in slots]
    selected, used = [], set()
    nodes, exhausted = 0, False

    def visit(i, changed):
        nonlocal nodes, exhausted, best, best_ids
        check()
        if nodes >= node_budget:
            exhausted = True
            return
        nodes += 1
        if progress and nodes % 2048 == 0:
            progress(f'부착물 최종 능력치 탐색 {nodes}/{node_budget}')
        bound = score(i,changed)
        if bound <= best:
            return
        if i == len(slots):
            best,best_ids = bound,list(selected)
            return
        if envelope.ratios:
            tightened = tuple(envelope.tighten(i,p,contexts[p],sums[p],v) for p,v in zip(active,bound))+bound[-1:]
            if tightened <= best:
                return
        p,_,old = slots[i]
        for uid,x,y in choices[i]:
            if uid in used:
                continue
            used.add(uid)
            selected.append(uid)
            sums[p][0] += x
            sums[p][1] += y
            visit(i+1,changed+int(uid!=old))
            sums[p][0] -= x
            sums[p][1] -= y
            selected.pop()
            used.remove(uid)
            if exhausted:
                break
    visit(0,0)
    for (p,s,_),uid in zip(slots,best_ids):
        draft[p]['parts'][s] = uid
    draft = engine.validate(draft)
    check()
    return {'loadouts':draft,'scores':{p:(contexts[p][3],v) for p,v in zip(active,best)},
            'goals':dict(goals),'order':tuple(order),'skipped':skipped,'changed':-best[-1],
            'binding':engine._binding(),'nodes':nodes,'node_budget':node_budget,
            'optimal':not exhausted,'candidate_count':candidate_count, **pruning,
            'scope':'occupied_compatible_parts_static_only' if allow_set_changes else 'occupied_same_model_set_parts_only','confirmed':False,
            'allow_set_changes':allow_set_changes, 'set_changes':set_change_report(engine,baseline,draft) if allow_set_changes else {}}


def preview_final_panel_parts(repo, plan_id, baseline, goals, order, *, should_cancel=None, progress=None, allow_set_changes=False):
    from .formation_loadouts import FormationLoadouts
    from .integrated_loadouts import _read_only_preview
    from .panel_part_baseline import _prepare_panel_inputs
    from .panel_calculation import AccountPanel
    from .tactic_equipment import ImportedEquipmentStore

    @_read_only_preview
    def run(repo):
        engine = FormationLoadouts.from_repo(repo,plan_id)
        imported = ImportedEquipmentStore(repo).load()
        payload,_,_ = _prepare_panel_inputs(repo,imported,[])
        panel = AccountPanel.from_repo(repo)
        if panel is None:
            raise ValueError('계정 능력치 없음')
        from .final_panel_comparison import attach_panel_comparison
        result = optimize_final_panel_parts(engine,panel,baseline,goals,order,
            complete_part_owners=payload['capture_complete_part_owners'],
            should_cancel=should_cancel,progress=progress,allow_set_changes=allow_set_changes)
        return attach_panel_comparison(engine, panel, baseline, result, should_cancel=should_cancel)
    return run(repo)
