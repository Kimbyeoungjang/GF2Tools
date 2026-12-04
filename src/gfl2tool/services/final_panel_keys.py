"""Common-key assignment for exact, capture-bound static panel targets.

No combat, inferred slot unlock, hypothetical stat, or inventory mutation. Strict member
priority compares final stat tuples, not sums of incompatible stat units.
"""
from fractions import Fraction as F
from math import lcm
from .formation_attachment_optimizer import AssignmentCancelled, _maximum_assignment
from .panel_calculation import VALIDATED_PANEL_REFERENCE

FIELDS = {'attack': 29, 'defense': 32, 'hp': 30, 'crit_pp': 9, 'crit_damage_pp': 10}


def optimize_final_panel_keys(engine, panel, baseline, goals, order, *, should_cancel=None, progress=None, _prepare_only=False, fill_empty_keys=False):
    from .integrated_loadouts import _ProtectedPool

    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check()
    if type(fill_empty_keys) is not bool:
        raise ValueError('빈 공용키 슬롯 설정 오류')
    if (not engine.complete_key_owners or engine.identity != VALIDATED_PANEL_REFERENCE
            or panel.bundle_sha256 != engine.digest or panel.reference_data.get('sha256') != engine.identity):
        raise ValueError('공용키 소유권 및 능력치 원본 검증 필요')
    draft = engine.validate(baseline)
    if draft != engine.current():
        raise ValueError('현재 장비에서만 최종 능력치를 계산할 수 있습니다.')
    if (not isinstance(goals, dict) or set(goals) != set(draft)
            or any(g not in FIELDS for g in goals.values()) or len(order) != len(draft)
            or set(order) != set(draft)):
        raise ValueError('인형별 최종 능력치 목표 또는 우선순위 오류')
    pool = _ProtectedPool(engine, draft)
    cache = {}
    choices = {p: set(pool.choices(did, 'keys')) for p,did in engine.members.items()}

    def props(uid):
        if uid not in cache:
            cache[uid] = engine.key_contributions(uid, hypotheses=False)
        return cache[uid]

    def value(uid, pos):
        # Raw TalentKeyData: 911xxx are type 4, never common-slot candidates.
        # Derived type-2 keys remain eligible without a doll-owner inference.
        if uid not in choices[pos]:
            return None
        model = int(engine.keys[uid]['key_id'])
        if engine.keys[uid]['key_type'] != '2' or 911000 <= model <= 911999:
            return None
        p = props(uid)
        if any(p.get(f) != 0 for f in (2, 3, 5)):
            return None
        v = p.get(FIELDS[goals[pos]])
        return None if v is None else F(v)

    contexts, skipped, slots = {}, {}, []
    reserved = set()
    for pos in order:
        check()
        did = engine.members[pos]
        ids = draft[pos]['keys']
        occupied = [(i,u) for i,u in enumerate(ids) if u]
        empty = engine.observed_empty_key_slots(did)
        optional = [(i,u) for i,u in enumerate(ids) if not u and i in empty] if fill_empty_keys else []
        reason = None
        if any(not u and i not in empty for i,u in enumerate(ids)):
            reason = '공용키 슬롯 미확인'
        elif not occupied and not optional:
            reason = '장착된 공용키 없음'
        elif any(value(u,pos) is None for _,u in occupied):
            reason = '현재 공용키 목표 수치 또는 호환 미확인'
        elif int(did) not in panel.results:
            reason = '계정 능력치 없음'
        else:
            goal = goals[pos]
            calc = panel.calculated_combat_metric(int(did), goal)
            if calc['status'] != 'calculated' or calc['exact'] is None:
                reason = '최종 능력치 계산 제외: ' + calc['status']
            else:
                metric = panel.metric(int(did), goal, display_mode='detail')
                primary = goal in ('attack','defense','hp')
                section = 'bonus_pp' if primary else 'direct'
                key_term = next((r['value'] for r in metric['rows'] if r['key'] == (section,'keys')), None)
                old = sum((value(u,pos) for _,u in occupied), F(0))
                if key_term is None or key_term < old:
                    reason = '현재 공용키와 패널 구성요소 불일치'
                else:
                    factor = F(metric['groups']['base']['subtotal'], 100) if primary else F(1)
                    if factor <= 0:
                        reason = '고정 능력치 계산 불가'
                    else:
                        # The remaining panel includes the bond key and all
                        # non-common-key contributions, including emblem.
                        contexts[pos] = (F(calc['exact']), old, factor)
        if reason:
            skipped[pos] = reason
            reserved.update(u for _,u in occupied)
            # Also protect unresolved claims not visible in current().
            reserved.update(str(r['value']) for r in engine.key_slots.get(did, ())
                            if r['kind'] in ('common_uids','bond_uids') and r.get('value'))
        else:
            slots.extend((pos,i,u) for i,u in occupied + optional)
    if not slots:
        raise ValueError('계산 가능한 장착 공용키 없음: ' + ' / '.join(skipped.values()))
    eligible = sorted(set().union(*(choices[p] for p in contexts)) - reserved)
    if not {u for _,_,u in slots if u} <= set(eligible):
        raise ValueError('현재 공용키 소유권 불일치')
    # A candidate may be known for HP but unknown for critical rate. Forbid
    # only that destination; preserve every incumbent and each occupied slot.
    scores = {}
    for n, uid in enumerate(eligible, 1):
        check()
        for pos, (_,_,factor) in contexts.items():
            v = value(uid,pos)
            if v is not None:
                scores[pos,uid] = v*factor
        if progress and (n == len(eligible) or n % 32 == 0):
            progress(f'공용키 후보 평가 {n}/{len(eligible)}')
    candidates = [u for u in eligible if any((p,u) in scores for p in contexts)]
    if not all((p,u) in scores for p,_,u in slots if u):
        raise ValueError('현재 공용키 점수 불일치')
    if _prepare_only:
        return contexts, skipped, [(p,i,u,[(v,F(0),scores[p,v]/contexts[p][2]) if goals[p] in ('attack','hp','defense') else (v,scores[p,v],F(0)) for v in candidates if (p,v) in scores] + ([] if u else [(u,F(0),F(0))])) for p,i,u in slots]
    # Convert each destination independently to exact integer stat units.
    # Mixed-radix priorities dominate every possible lower-priority gain;
    # preservation of incumbents is the last tie-break, not a stat bonus.
    ints, multipliers, zero = {}, {}, {}
    span = len(slots) + 1
    for pos in reversed(order):
        if pos not in contexts:
            continue
        vals = {u:v for (p,u),v in scores.items() if p == pos}
        optional = any(p == pos and not u for p,_,u in slots)
        scale = lcm(*(v.denominator for v in vals.values()))
        units = [int(v*scale) for v in vals.values()] + ([0] if optional else [])
        lo = min(units)
        zero[pos] = -lo
        for u,v in vals.items():
            ints[pos,u] = int(v*scale)-lo
        multipliers[pos] = span
        span *= 1 + sum(p == pos for p,_,_ in slots)*(max(units)-lo)
    # All feasible edges are nonnegative and the total is < span.
    # Each optional slot gets a private empty column, never shared inventory.
    blanks = [j for j,(_,_,u) in enumerate(slots) if not u]
    matrix = [[ints[p,u]*multipliers[p]+int(u==old) if (p,u) in ints else -span
               for u in candidates] + [zero[p]*multipliers[p]+1 if j==i else -span for j in blanks]
              for i,(p,_,old) in enumerate(slots)]
    if progress:
        progress('최종 능력치 우선순위 공동 배분')
    for n,((pos,i,old), j) in enumerate(zip(slots, _maximum_assignment(matrix, check_cancel=check))):
        check()
        uid = candidates[j] if j < len(candidates) else old
        if (j >= len(candidates) and blanks[j-len(candidates)] != n) or (j < len(candidates) and (pos,uid) not in scores):
            raise RuntimeError('호환되지 않는 공용키 배정')
        draft[pos]['keys'][i] = uid
    draft = engine.validate(draft)
    result = {}
    for pos, (before,old,factor) in contexts.items():
        new = sum((value(u,pos) for u in draft[pos]['keys'] if u), F(0))
        result[pos] = (before, before+(new-old)*factor)
    if tuple(result[p][1] for p in order if p in result) < tuple(result[p][0] for p in order if p in result):
        raise RuntimeError('최종 능력치 우선순위 역전')
    check()
    return {'loadouts':draft, 'scores':result, 'goals':dict(goals), 'order':tuple(order),
            'skipped':skipped, 'changed':sum(a!=b for p in draft for a,b in zip(draft[p]['keys'],baseline[p]['keys'])),
            'binding':engine._binding(), 'candidate_count':len(candidates),
            'scope':'observed_empty_common_keys_optional' if fill_empty_keys else 'occupied_common_keys_only',
            'fill_empty_keys':fill_empty_keys, 'filled_empty_keys':sum(not a and bool(b) for p in draft for a,b in zip(baseline[p]['keys'],draft[p]['keys'])), 'confirmed':False}


def preview_final_panel_keys(repo, plan_id, baseline, goals, order, *, should_cancel=None, progress=None, fill_empty_keys=False):
    """Validate original CSV projection and full owner graph before optimization."""
    from .formation_loadouts import FormationLoadouts
    from .integrated_loadouts import _read_only_preview
    from .panel_part_baseline import _prepare_panel_inputs, panel_key_payload
    from .panel_calculation import AccountPanel
    from .tactic_equipment import ImportedEquipmentStore

    @_read_only_preview
    def run(repo):
        engine = FormationLoadouts.from_repo(repo, plan_id)
        imported = ImportedEquipmentStore(repo).load()
        payload, _, snapshot = _prepare_panel_inputs(repo, imported, [])
        panel_key_payload(payload, snapshot)  # validate supported field catalog
        if not payload['capture_complete_key_owners']:
            raise ValueError('공용키 전체 소유권 검증 필요')
        panel = AccountPanel.from_repo(repo)
        if panel is None:
            raise ValueError('계정 능력치 없음')
        from .final_panel_comparison import attach_panel_comparison
        result = optimize_final_panel_keys(engine, panel, baseline, goals, order,
                                         should_cancel=should_cancel, progress=progress, fill_empty_keys=fill_empty_keys)
        return attach_panel_comparison(engine, panel, baseline, result, should_cancel=should_cancel)
    return run(repo)
