"""Joint bounded assignment on the reviewed static panel, not combat damage."""
from fractions import Fraction as F

from .final_panel_keys import FIELDS, optimize_final_panel_keys
from .final_panel_parts import FLAT, DEFAULT_NODE_BUDGET, optimize_final_panel_parts, set_change_report
from .final_panel_weapons import optimize_final_panel_weapons
from .final_panel_pruning import prune_panel_candidates, prune_multi_metric_candidates, PanelTradeoffBound, MultiMetricTradeoffBound
from .formation_attachment_optimizer import AssignmentCancelled
from .formation_key_optimizer import effect_key_requirements, is_effect_model_requirement, key_requirement_matches

KINDS = ('keys', 'weapon', 'parts')

def normalize_kinds(kinds):
    if not isinstance(kinds, (tuple, list)) or not kinds or any(k not in KINDS for k in kinds) or len(set(kinds)) != len(kinds):
        raise ValueError('최적화 장비 종류 오류')
    return tuple(k for k in KINDS if k in kinds)


def normalize_minimum_goals(value, members):
    """Ordered per-member minima: (metric, exact amount, ignore_if_unmet)."""
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - set(members):
        raise ValueError('최소 목표 인형 오류')
    out = {}
    for p, rows in value.items():
        if not isinstance(rows, (list, tuple)) or len(rows) > len(FIELDS):
            raise ValueError('최소 목표 형식 오류')
        parsed = []
        for row in rows:
            if not isinstance(row, (tuple, list)) or len(row) != 3:
                raise ValueError('최소 목표 형식 오류')
            metric, amount, ignore = row
            if metric not in FIELDS or type(ignore) is not bool or type(amount) not in (str, int, F):
                raise ValueError('최소 목표 값 오류')
            try:
                amount = F(amount)
            except (ValueError, ZeroDivisionError):
                raise ValueError('최소 목표 수치 오류') from None
            if not 0 < amount <= 100000 or metric in {m for m,_,_ in parsed}:
                raise ValueError('최소 목표 중복 또는 범위 오류')
            parsed.append((metric, amount, ignore))
        if parsed:
            out[p] = tuple(parsed)
    return out


def _resolved_requirements(engine, draft, requirements):
    concrete = {}
    for (p,k,slot), value in requirements.items():
        uid = draft[p][k] if k == 'weapon' else draft[p][k][slot]
        if not key_requirement_matches(engine, uid, value):
            raise ValueError('지정한 장착품 또는 파생키 효과가 배정되지 않았습니다.')
        concrete[p,k,slot] = uid
    return {'required_slots':concrete, 'required_effect_models':{a:v for a,v in requirements.items() if is_effect_model_requirement(v)}}


def _minimum_assignment(engine, panel, baseline, draft, goals, order, active, skipped,
                        slots, contexts, minima, prepare, requirements, mandatory, kinds, locked,
                        fill_empty_keys, allow_set_changes, node_budget, check, progress):
    """Multi-metric bounded assignment, without unsafe single-metric pruning.

    First all required minima, then optional minima, each in member/row order;
    then maximize each member's primary stat. An ignored unmet optional target
    is a binary 0, never a partial score. No unobserved metric is imputed.
    """
    unavailable = {}
    fixed_values = {}
    dims = {(p,goals[p]):contexts[p] for p in active}
    # Each slot carries contributions for all independently validated metrics.
    vectors = [{u:{(p,goals[p]):(x,y)} for u,x,y in entries}
               for p,_,_,_,entries in slots]
    # Process one secondary metric at a time. Holding all preparer outputs
    # simultaneously duplicated large inventories for up to five metrics.
    requests = {}
    for p in order:
        for metric, _, _ in minima.get(p, ()):
            if (p,metric) not in dims:
                requests.setdefault(metric, []).append(p)
    for metric, positions in requests.items():
        check()
        index = None
        preparation_error = None
        for p in positions:
            check()
            dim = (p,metric)
            if p not in active:
                # A verified current metric remains valid for locked dolls.
                try:
                    calc = panel.calculated_combat_metric(int(engine.members[p]), metric)
                    if calc['status'] == 'calculated' and calc['exact'] is not None:
                        fixed_values[dim] = F(calc['exact'])
                    else:
                        unavailable[dim] = '현재 능력치 검증 불가'
                except (ValueError, TypeError, KeyError, ZeroDivisionError):
                    unavailable[dim] = '현재 능력치 검증 불가'
                continue
            try:
                if preparation_error is not None:
                    raise ValueError(preparation_error)
                if index is None:
                    try:
                        other = prepare(dict.fromkeys(goals,metric))
                        index = {(kind,pp,ss,oo):entries for kind,(_,_,rows) in other.items()
                                 for pp,ss,oo,entries in rows if pp in positions}
                        del other
                    except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
                        preparation_error = str(exc)
                        raise
                exact = F(panel.calculated_combat_metric(int(engine.members[p]),metric)['exact'])
                changes = []
                x = y = F(0)
                for i,(pos,kind,slot,old,_) in enumerate(slots):
                    if pos != p:
                        continue
                    check()
                    match = index.get((kind,p,slot,old))
                    if match is None:
                        raise ValueError('최소 목표의 장착 상태 검증 불가')
                    vals = {u:(a,b) for u,a,b in match if a>=0 and b>=0}
                    if old not in vals:
                        raise ValueError('최소 목표의 현재 기여량 없음')
                    ox,oy = vals[old]
                    x+=ox
                    y+=oy
                    changes.append((i, vals))
                if metric in FLAT:
                    groups = panel.metric(int(engine.members[p]),metric,display_mode='detail')['groups']
                    a = F(groups['base']['subtotal'])-x
                    b = 1+(F(groups['bonus_pp']['subtotal'])-y)/100
                    c = F(groups['emblem']['subtotal'])
                else:
                    a,b,c = exact-x,F(1),F(0)
                if a<0 or b<0 or (a+x)*(b+y/100)+c!=exact:
                    raise ValueError('최소 목표 능력치 구성 불일치')
            except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
                unavailable[dim] = str(exc)
                continue
            dims[dim] = a,b,c,exact
            for i, vals in changes:
                vectors[i] = {u:{**v,dim:vals[u]} for u,v in vectors[i].items() if u in vals}
        # The vectors contain only validated contributions, not preparer lists.
        index = None
    targets = [(p,m,a,ignore) for ignore_type in (False,True) for p in order
               for m,a,ignore in minima.get(p,()) if ignore==ignore_type and (p,m) in dims]
    # Keep only compatible, observed candidates. Never let a mandatory UID be
    # consumed at a different slot, even when a secondary metric excludes it.
    for i,(p,k,slot,old,_) in enumerate(slots):
        required = requirements.get((p,k,slot))
        vectors[i] = {u:v for u,v in vectors[i].items()
                      if (key_requirement_matches(engine,u,required) and (u not in mandatory[k] or u==required) if required is not None else u not in mandatory[k])}
        if not vectors[i]:
            raise ValueError('최소 목표와 지정 장착품의 검증 범위 내 후보 없음')
    if progress:
        progress('다중 목표 후보 안전 축소 중…')
    vectors, pruning = prune_multi_metric_candidates(slots, vectors, check)
    def actual(totals):
        return {d:(a+totals[d][0])*(b+totals[d][1]/100)+c for d,(a,b,c,_) in dims.items()}
    def score(values, changed):
        return tuple(int(values[p,m]>=a) if ignore else min(values[p,m],a)
                     for p,m,a,ignore in targets)+tuple(values[p,goals[p]] for p in active)+(-changed,)
    def totals_for(ids):
        sums = {d:[F(0),F(0)] for d in dims}
        for v,u in zip(vectors,ids):
            for d,(x,y) in v[u].items():
                sums[d][0]+=x
                sums[d][1]+=y
        return sums
    # Feasible seed; keep incumbents unless a mandatory assignment requires a move.
    seed = [old for _,_,_,old,_ in slots]
    if not all(u in v for u,v in zip(seed,vectors)):
        owners = {k:{} for k in kinds}
        assigned = {}
        def augment(i,seen):
            check()
            _,k,_,old,_ = slots[i]
            for u in sorted(vectors[i], key=lambda u:(u!=old,u or '')):
                if not u:
                    assigned[i]=u
                    return True
                if u in seen: continue
                seen.add(u)
                other = owners[k].get(u)
                if other is None or augment(other,seen):
                    owners[k][u]=i
                    assigned[i]=u
                    return True
            return False
        for i in range(len(slots)):
            if not augment(i,set()):
                raise ValueError('최소 목표 범위 내 필수 장착 배정 없음')
        seed = [assigned[i] for i in range(len(slots))]
    best_ids = seed
    best = score(actual(totals_for(seed)),sum(u!=s[3] for u,s in zip(seed,slots)))
    suffix = [{d:(F(0),F(0)) for d in dims} for _ in range(len(slots)+1)]
    forced_changes = [0]*(len(slots)+1)
    for i in range(len(slots)-1,-1,-1):
        check()
        forced_changes[i] = forced_changes[i+1]+int(slots[i][3] not in vectors[i])
        suffix[i] = dict(suffix[i+1])
        for d in next(iter(vectors[i].values())):
            x,y = suffix[i][d]
            suffix[i][d] = x+max(v[d][0] for v in vectors[i].values()), y+max(v[d][1] for v in vectors[i].values())
    envelope = MultiMetricTradeoffBound(dims, vectors, suffix, check)
    sums = {d:[F(0),F(0)] for d in dims}
    used = {k:set() for k in kinds}
    selected=[]
    nodes=0
    exhausted=False
    choices = []
    seed_totals = totals_for(seed)
    seed_values = actual(seed_totals)
    for i,v in enumerate(vectors):
        check()
        # Prioritize locally valuable candidates, but do not discard tradeoffs.
        p,_,_,old,_ = slots[i]
        def rank(u):
            check()
            # Only dimensions affected by this slot can change. Reuse every
            # other member's exact seed value instead of recalculating it.
            optimistic = dict(seed_values)
            for d,(x,y) in v[u].items():
                a,b,c,_ = dims[d]
                ox,oy = v[seed[i]][d]
                sx,sy = seed_totals[d]
                optimistic[d] = (a+sx-ox+x)*(b+(sy-oy+y)/100)+c
            return score(optimistic,int(u!=old))
        choices.append(sorted(v, key=rank, reverse=True))
    envelope_prunes = 0
    def visit(i,changed):
        nonlocal nodes,exhausted,best,best_ids,envelope_prunes
        check()
        if nodes>=node_budget:
            exhausted=True
            return
        nodes+=1
        if progress and nodes%512==0:
            progress(f'최소 목표 통합 탐색 {nodes}/{node_budget}')
        optimistic = {d:(sums[d][0]+suffix[i][d][0],sums[d][1]+suffix[i][d][1]) for d in dims}
        upper_values = actual(optimistic)
        upper = score(upper_values,changed+forced_changes[i])
        if upper<=best: return
        if i==len(slots):
            best,best_ids=upper,list(selected)
            return
        if envelope.ratios and score(envelope.tighten(i,dims,sums,upper_values),changed+forced_changes[i])<=best:
            envelope_prunes += 1
            return
        _,k,_,old,_=slots[i]
        for u in choices[i]:
            if u and u in used[k]: continue
            if u: used[k].add(u)
            selected.append(u)
            for d,(x,y) in vectors[i][u].items():
                sums[d][0]+=x
                sums[d][1]+=y
            visit(i+1,changed+int(u!=old))
            for d,(x,y) in vectors[i][u].items():
                sums[d][0]-=x
                sums[d][1]-=y
            selected.pop()
            if u: used[k].remove(u)
            if exhausted: break
    if progress: progress('최소 목표 조건 및 공동 배분 탐색')
    visit(0,0)
    values = actual(totals_for(best_ids))
    changed = dict.fromkeys(KINDS,0)
    for (p,k,slot,old,_),u in zip(slots,best_ids):
        if k=='weapon': draft[p][k]=u
        else: draft[p][k][slot]=u
        changed[k]+=int(u!=old)
    draft=engine.validate(draft)
    reports={p:[] for p in minima}
    for p, rows in minima.items():
        for m,a,ignore in rows:
            v=values.get((p,m), fixed_values.get((p,m)))
            met=v is not None and v>=a
            reports[p].append(dict(metric=m,target=a,actual=v,met=met,ignore=ignore,
                                   reason=unavailable.get((p,m)), search_complete=(v is not None and (p not in active or not exhausted))))
    check()
    return {'loadouts':draft,'scores':{p:(contexts[p][3],values[p,goals[p]]) for p in active},
            'goals':dict(goals),'order':tuple(order),'skipped':{p:' / '.join(v) for p,v in skipped.items()},
            'changed':sum(changed.values()),'changed_by_kind':changed,'binding':engine._binding(),
            'nodes':nodes,'node_budget':node_budget,'optimal':not exhausted,'scope':'multi_metric_static_panel',
            'tradeoff_bound_prunes':envelope_prunes, **pruning,
            'confirmed':False,'selected_kinds':kinds,'locked_members':tuple(p for p in order if p in locked),
            **_resolved_requirements(engine,draft,requirements),'fill_empty_keys':fill_empty_keys,'allow_set_changes':allow_set_changes,
            'set_changes':set_change_report(engine,baseline,draft) if allow_set_changes else {},
            'filled_empty_keys':sum(not a and bool(b) for p in draft for a,b in zip(baseline[p]['keys'],draft[p]['keys'])),
            'minimum_goals':reports,'mandatory_met':all(r['met'] for rows in reports.values() for r in rows if not r['ignore'])}


def optimize_final_panel_joint(engine, panel, baseline, goals, order, *,
                               complete_part_owners=False, node_budget=DEFAULT_NODE_BUDGET,
                               kinds=KINDS, locked_members=(), required_slots=None, fill_empty_keys=False, allow_set_changes=False, preserve_effect_keys=False,
                               should_cancel=None, progress=None, minimum_goals=None):
    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check()
    if type(node_budget) is not int or not 1 <= node_budget <= 1_000_000:
        raise ValueError('탐색 예산 오류')
    draft = engine.validate(baseline)
    kinds = normalize_kinds(kinds)
    if type(fill_empty_keys) is not bool or (fill_empty_keys and 'keys' not in kinds):
        raise ValueError('빈 공용키 슬롯 설정 오류')
    if type(allow_set_changes) is not bool or (allow_set_changes and 'parts' not in kinds):
        raise ValueError('세트 변경 설정 오류')
    if draft != engine.current():
        raise ValueError('현재 장비에서만 최종 능력치를 계산할 수 있습니다.')
    if (not isinstance(goals, dict) or set(goals) != set(draft)
            or any(g not in FIELDS for g in goals.values()) or len(order) != len(draft)
            or set(order) != set(draft)):
        raise ValueError('인형별 최종 능력치 목표 또는 우선순위 오류')
    minimum_goals = normalize_minimum_goals(minimum_goals, draft)
    if (not isinstance(locked_members, (tuple, list))
            or any(not isinstance(p, str) or p not in draft for p in locked_members)
            or len(set(locked_members)) != len(locked_members)):
        raise ValueError('고정 인형 오류')
    locked = set(locked_members)
    if type(preserve_effect_keys) is not bool:
        raise ValueError('파생키 보호 설정 오류')
    if locked == set(draft):
        raise ValueError('모든 인형의 장비가 고정되었습니다.')
    # A requirement maps an existing occupied slot to an exact inventory UID.
    # Requiring its incumbent is a per-slot lock. Never infer empty/unlocked slots.
    requirements = {} if required_slots is None else required_slots
    if not isinstance(requirements, dict):
        raise ValueError('필수 장착품 형식 오류')
    requirements = dict(requirements)
    for address, uid in requirements.items():
        if not isinstance(address, tuple) or len(address) != 3:
            raise ValueError('필수 장착 슬롯 오류')
        p, kind, slot = address
        if not isinstance(p, str) or p not in draft or kind not in kinds or p in locked:
            raise ValueError('필수 장착 슬롯 범위 오류')
        row = draft[p][kind]
        if kind == 'weapon':
            valid = slot is None and bool(row)
        elif kind == 'keys':
            valid = type(slot) is int and 0 <= slot < len(row) and (bool(row[slot]) or (fill_empty_keys and slot in engine.observed_empty_key_slots(engine.members[p])))
        else:
            valid = isinstance(slot, str) and slot in row and bool(row[slot])
        if not valid or not isinstance(uid, str) or not uid:
            raise ValueError('필수 장착 슬롯 또는 UID 오류')
        if is_effect_model_requirement(uid) and (kind != 'keys' or not any(
                key_requirement_matches(engine, candidate, uid) for candidate in engine.choices(engine.members[p],kind,slot))):
            raise ValueError('보유한 특수효과 파생키 모델이 아닙니다.')
    mandatory = {k:set() for k in kinds}
    for (_,kind,_),uid in requirements.items():
        if is_effect_model_requirement(uid):
            continue
        if uid in mandatory[kind]:
            raise ValueError('필수 장착품 중복 지정')
        mandatory[kind].add(uid)
    common = dict(should_cancel=should_cancel, progress=progress, _prepare_only=True)
    preparers = {'keys': optimize_final_panel_keys, 'weapon': optimize_final_panel_weapons,
                 'parts': optimize_final_panel_parts}
    def prepare(metric_goals):
        prepared = {}
        for kind in kinds:
            check()
            if progress:
                progress({'keys':'공용키','weapon':'무기','parts':'부착물'}[kind] + ' 후보 준비 중…')
            options = dict(common)
            if kind != 'keys':
                options['complete_part_owners'] = complete_part_owners
            else:
                options['fill_empty_keys'] = fill_empty_keys
            if kind == 'parts':
                options['allow_set_changes'] = allow_set_changes
            prepared[kind] = preparers[kind](engine,panel,draft,metric_goals,order,**options)
            check()
        return prepared
    prepared = prepare(goals)
    skipped = {p:['사용자 장비 고정'] for p in order if p in locked}
    for kind,(_,reasons,_) in prepared.items():
        for p,reason in reasons.items():
            if p not in locked:
                skipped.setdefault(p,[]).append(f'{kind}: {reason}')
    # Only selected category validators must accept a member. Fixed and
    # excluded members' gear stays reserved even if another validator accepted it.
    active = [p for p in order if p not in skipped]
    if not active:
        raise ValueError('계산 가능한 통합 장비 없음')
    if preserve_effect_keys and 'keys' in kinds:
        requirements = effect_key_requirements(engine,draft,requirements,locked=tuple(skipped))
    reserved = {k:set() for k in KINDS}
    for p in skipped:
        row = draft[p]
        reserved['weapon'].add(row['weapon'])
        reserved['parts'].update(row['parts'].values())
        reserved['keys'].update(row['keys'])
        if 'keys' in kinds:
            reserved['keys'].update(str(r['value']) for r in engine.key_slots.get(engine.members[p],())
                                    if r['kind'] in ('common_uids','bond_uids') and r.get('value'))
    slots, original = [], {p:[F(0),F(0)] for p in active}
    for p in active:
        for kind,(_,_,entries) in prepared.items():
            for pos,slot,old,choices in entries:
                if pos != p:
                    continue
                candidates = [(u,x,y) for u,x,y in choices if (not u or u not in reserved[kind]) and x>=0 and y>=0]
                incumbent = next(((x,y) for u,x,y in candidates if u==old),None)
                if incumbent is None:
                    raise ValueError('현재 통합 장비 기여량 불일치')
                original[p][0] += incumbent[0]
                original[p][1] += incumbent[1]
                slots.append((p,kind,slot,old,candidates))
    del prepared
    # Compute baseline contributions before narrowing candidates. A forced
    # change must not alter the reference panel used for before/after scores.
    addresses = {(p,k,s) for p,k,s,_,_ in slots}
    if not set(requirements) <= addresses:
        raise ValueError('필수 장착 슬롯 계산 제외')
    contexts = {}
    for p in active:
        did,goal = int(engine.members[p]),goals[p]
        exact = F(panel.calculated_combat_metric(did,goal)['exact'])
        x,y = original[p]
        if goal in FLAT:
            groups = panel.metric(did,goal,display_mode='detail')['groups']
            a = F(groups['base']['subtotal'])-x
            b = 1+(F(groups['bonus_pp']['subtotal'])-y)/100
            c = F(groups['emblem']['subtotal'])
        else:
            a,b,c = exact-x,F(1),F(0)
        if a<0 or b<0 or (a+x)*(b+y/100)+c!=exact:
            raise ValueError('통합 패널 구성요소 불일치')
        contexts[p] = a,b,c,exact
    if minimum_goals:
        return _minimum_assignment(engine, panel, baseline, draft, goals, order, active, skipped,
            slots, contexts, minimum_goals, prepare, requirements, mandatory, kinds, locked,
            fill_empty_keys, allow_set_changes, node_budget, check, progress)
    # Sort candidates using the other incumbent contributions as a guide only.
    # The bound below ignores collisions and independently maximizes each term.
    for p,_,_,old,entries in slots:
        check()
        a,b,c,_ = contexts[p]
        ox,oy = next((x,y) for u,x,y in entries if u==old)
        x0,y0 = original[p][0]-ox,original[p][1]-oy
        entries.sort(key=lambda e:(-((a+x0+e[1])*(b+(y0+e[2])/100)+c),e[0]!=old,e[0] or ''))
    for p,kind,slot,old,entries in slots:
        required = requirements.get((p,kind,slot))
        if required is not None:
            entries[:] = [e for e in entries if key_requirement_matches(engine,e[0],required) and (e[0] not in mandatory[kind] or e[0]==required)]
        else:
            entries[:] = [e for e in entries if e[0] not in mandatory[kind]]
        if not entries:
            raise ValueError('필수 장착품 호환 또는 소유권 오류')
    if progress:
        progress('장비 후보 안전 축소 중…')
    reduced, pruning = prune_panel_candidates([(kind,old,entries) for _,kind,_,old,entries in slots], check)
    slots = [(p,kind,slot,old,entries) for (p,kind,slot,old,_),entries in zip(slots,reduced)]
    suffix = [{p:(F(0),F(0)) for p in active} for _ in range(len(slots)+1)]
    forced_changes = [0]*(len(slots)+1)
    for i in range(len(slots)-1,-1,-1):
        p,_,_,old,entries = slots[i]
        forced_changes[i] = forced_changes[i+1]+int(not any(u==old for u,_,_ in entries))
        suffix[i] = dict(suffix[i+1])
        x,y = suffix[i][p]
        suffix[i][p] = x+max(e[1] for e in entries),y+max(e[2] for e in entries)
    envelope = PanelTradeoffBound(contexts, [(p,e) for p,_,_,_,e in slots],suffix,check)
    sums = {p:[F(0),F(0)] for p in active}
    used = {k:set() for k in kinds}
    selected = []
    best = tuple(contexts[p][3] for p in active)+(0,)
    best_ids = [old for _,_,_,old,_ in slots]
    # If the incumbent violates a requirement, establish a feasible seed
    # independently of the bounded search. Per-kind bipartite matching is
    # sufficient because the preparers preserve slot/weapon/set compatibility.
    def incumbent(address):
        p,kind,slot = address
        return draft[p][kind] if kind == 'weapon' else draft[p][kind][slot]

    if any(not key_requirement_matches(engine,incumbent(address),uid) for address,uid in requirements.items()):
        owners = {k:{} for k in kinds}
        assigned = {}

        def augment(i, seen):
            check()
            _,kind,_,old,entries = slots[i]
            for uid,_,_ in sorted(entries, key=lambda e:e[0]!=old):
                if not uid:
                    assigned[i] = uid
                    return True
                if uid in seen:
                    continue
                seen.add(uid)
                other = owners[kind].get(uid)
                if other is None or augment(other,seen):
                    owners[kind][uid] = i
                    assigned[i] = uid
                    return True
            return False

        for i in range(len(slots)):
            if not augment(i,set()):
                raise ValueError('필수 장착 조건을 만족하는 배정 없음')
        best_ids = [assigned[i] for i in range(len(slots))]
        totals = {p:[F(0),F(0)] for p in active}
        changed = 0
        for (p,_,_,old,entries),uid in zip(slots,best_ids):
            x,y = next((x,y) for u,x,y in entries if u==uid)
            totals[p][0] += x
            totals[p][1] += y
            changed += int(uid!=old)
        best = tuple((contexts[p][0]+totals[p][0])*(contexts[p][1]+totals[p][1]/100)+contexts[p][2]
                     for p in active)+(-changed,)
    nodes,exhausted = 0,False

    def bound(i,changed):
        return tuple((contexts[p][0]+sums[p][0]+suffix[i][p][0])*
                     (contexts[p][1]+(sums[p][1]+suffix[i][p][1])/100)+contexts[p][2]
                     for p in active)+(-changed-forced_changes[i],)

    def visit(i,changed):
        nonlocal nodes,exhausted,best,best_ids
        check()
        if nodes >= node_budget:
            exhausted = True
            return
        nodes += 1
        if progress and nodes % 2048 == 0:
            progress(f'통합 장비 탐색 {nodes}/{node_budget}')
        upper = bound(i,changed)
        if upper <= best:
            return
        if i == len(slots):
            best,best_ids = upper,list(selected)
            return
        if envelope.ratios:
            tightened = tuple(envelope.tighten(i,p,contexts[p],sums[p],v) for p,v in zip(active,upper))+upper[-1:]
            if tightened <= best:
                return
        p,kind,_,old,entries = slots[i]
        for uid,x,y in entries:
            if uid and uid in used[kind]:
                continue
            if uid:
                used[kind].add(uid)
            selected.append(uid)
            sums[p][0] += x
            sums[p][1] += y
            visit(i+1,changed+int(uid!=old))
            sums[p][0] -= x
            sums[p][1] -= y
            selected.pop()
            if uid:
                used[kind].remove(uid)
            if exhausted:
                break

    visit(0,0)
    changed_by_kind = dict.fromkeys(KINDS,0)
    for (p,kind,slot,old,_),uid in zip(slots,best_ids):
        if kind=='weapon':
            draft[p][kind] = uid
        else:
            draft[p][kind][slot] = uid
        changed_by_kind[kind] += int(uid!=old)
    draft = engine.validate(draft)
    check()
    return {'loadouts':draft,'scores':{p:(contexts[p][3],v) for p,v in zip(active,best)},
            'goals':dict(goals),'order':tuple(order),'skipped':{p:' / '.join(v) for p,v in skipped.items()},
            'changed':sum(changed_by_kind.values()),'changed_by_kind':changed_by_kind,
            'binding':engine._binding(),**pruning,'nodes':nodes,'node_budget':node_budget,'optimal':not exhausted,
            'scope':('observed_empty_' if fill_empty_keys else 'occupied_') + ('joint_keys_weapons_compatible_parts_static_only' if allow_set_changes else 'joint_keys_weapons_same_model_set_parts'),'confirmed':False,
            'selected_kinds':kinds,'locked_members':tuple(p for p in order if p in locked),
            **_resolved_requirements(engine,draft,requirements),'fill_empty_keys':fill_empty_keys,
            'allow_set_changes':allow_set_changes,'set_changes':set_change_report(engine,baseline,draft) if allow_set_changes else {},
            'filled_empty_keys':sum(not a and bool(b) for p in draft for a,b in zip(baseline[p]['keys'],draft[p]['keys']))}


def preview_final_panel_joint(repo, plan_id, baseline, goals, order, *, kinds=KINDS, locked_members=(), required_slots=None, fill_empty_keys=False, allow_set_changes=False, preserve_effect_keys=False,
                              should_cancel=None, progress=None, minimum_goals=None, node_budget=DEFAULT_NODE_BUDGET):
    from .formation_loadouts import FormationLoadouts
    from .integrated_loadouts import _read_only_preview
    from .panel_part_baseline import _prepare_panel_inputs, panel_key_payload
    from .panel_calculation import AccountPanel
    from .tactic_equipment import ImportedEquipmentStore

    @_read_only_preview
    def run(repo):
        def check():
            if should_cancel and should_cancel():
                raise AssignmentCancelled('계산 취소')
        check()
        if progress:
            progress('계정 원본 및 참조 검증 중…')
        engine = FormationLoadouts.from_repo(repo,plan_id)
        check()
        payload,_,snapshot = _prepare_panel_inputs(repo,ImportedEquipmentStore(repo).load(),[])
        check()
        selected = normalize_kinds(kinds)
        if 'keys' in selected:
            panel_key_payload(payload,snapshot)
            if not payload['capture_complete_key_owners']:
                raise ValueError('공용키 전체 소유권 검증 필요')
        check()
        panel = AccountPanel.from_repo(repo)
        check()
        if panel is None:
            raise ValueError('계정 능력치 없음')
        from .final_panel_comparison import attach_panel_comparison
        result = optimize_final_panel_joint(engine,panel,baseline,goals,order,
            complete_part_owners=payload['capture_complete_part_owners'],kinds=selected,locked_members=locked_members,required_slots=required_slots,fill_empty_keys=fill_empty_keys,allow_set_changes=allow_set_changes,preserve_effect_keys=preserve_effect_keys,
            should_cancel=should_cancel,progress=progress,minimum_goals=minimum_goals,node_budget=node_budget)
        check()
        if progress:
            progress('추천 능력치 및 장착품 검증 중…')
        return attach_panel_comparison(engine, panel, baseline, result, should_cancel=should_cancel)
    return run(repo)
