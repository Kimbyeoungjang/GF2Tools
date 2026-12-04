"""Capture-bound static weapon assignment; keep each doll's parts and keys fixed."""
from collections import defaultdict
from fractions import Fraction as F
from math import lcm

from gf2_account_import import weapon_property_catalog as wp
from gf2_account_import.reference_data import use_snapshot
from .final_panel_keys import FIELDS
from .final_panel_parts import FLAT
from .formation_attachment_optimizer import AssignmentCancelled, _maximum_assignment
from .panel_calculation import VALIDATED_PANEL_REFERENCE
from .panel_expansion import allowed_weapon


def weapon_properties(engine, uid):
    """Same reviewed growth and correction rules as the static panel ledger."""
    row = engine.weapons[uid]
    with use_snapshot(engine.snapshot):
        try:
            model, level = int(row['item_id']), int(row['level'])
            props, scale = wp.base_properties(model), wp.panel_level_reference(level)
            if (not props or scale is None or not 1 <= level <= wp.limits()[model][0]
                    or row['level_reference_status'] != 'within_observed_positive_range'
                    or not wp.direct_panel_rank_known(row)):
                return None
            raw = {p.field_code:p.value_units for p in props}
            result = {f:F(wp.panel_flat_value(raw.get(f,0),scale[i])) for i,f in enumerate((2,5,3))}
            result.update({f:F(raw.get(f,0),10) for f in FIELDS.values()})
            return result if all(v >= 0 for v in result.values()) else None
        except (KeyError, ValueError, TypeError):
            return None


def optimize_final_panel_weapons(engine, panel, baseline, goals, order, *,
                                 complete_part_owners=False, should_cancel=None, progress=None, _prepare_only=False):
    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check()
    if (complete_part_owners is not True or engine.identity != VALIDATED_PANEL_REFERENCE
            or panel.bundle_sha256 != engine.digest or panel.reference_data.get('sha256') != engine.identity):
        raise ValueError('무기·부착물 소유권 및 능력치 원본 검증 필요')
    draft = engine.validate(baseline)
    if draft != engine.current():
        raise ValueError('현재 장비에서만 최종 능력치를 계산할 수 있습니다.')
    if (not isinstance(goals,dict) or set(goals)!=set(draft) or any(g not in FIELDS for g in goals.values())
            or len(order)!=len(draft) or set(order)!=set(draft)):
        raise ValueError('인형별 최종 능력치 목표 또는 우선순위 오류')
    cache = {}

    def vector(uid, goal):
        if uid not in cache:
            cache[uid] = weapon_properties(engine,uid)
        v = cache[uid]
        if v is None:
            return None
        a,b = (v.get(FLAT[goal]),v.get(FIELDS[goal])) if goal in FLAT else (v.get(FIELDS[goal]),F(0))
        return None if a is None or b is None or a < 0 or b < 0 else (F(a),F(b))

    # Index both ownership graphs once per read-only preview. Preserve all
    # claims, including external owners and malformed/nonempty links.
    part_links, doll_links = defaultdict(set), defaultdict(set)
    for uid, row in engine.parts.items():
        check()
        part_links[str(row.get('weapon_uid'))].add(uid)
    for did, row in engine.dolls.items():
        check()
        doll_links[str(row.get('weapon_uid'))].add(str(did))
    linked_weapon_uids = set(part_links) | set(doll_links)
    contexts, skipped = {}, {}
    for pos in order:
        check()
        row, goal, did = draft[pos],goals[pos],str(engine.members[pos])
        uid = row['weapon']
        w = engine.weapons.get(uid,{})
        parts = {u for u in row['parts'].values() if u}
        linked = part_links.get(uid,set())
        refs = [str(r['attachment_uid']) for r in engine.weapon_slots.get(uid,[]) if r.get('attachment_uid') not in ('','0',0,None)]
        claims = doll_links.get(uid,set())
        reason = None
        if (not uid or None in row['parts'].values() or w.get('owner_reference_status')!='verified'
                or str(w.get('equipped_doll_id'))!=did or claims!={did}
                or linked!=parts or set(refs)!=parts or len(refs)!=len(parts)):
            reason = '현재 무기 또는 부착물 소유권 미확인'
        elif (w.get('rank_reference_status')!='within_observed_positive_range' or w.get('rank') in ('',None)
              or vector(uid,goal) is None):
            reason = '현재 무기 성장 또는 교정 정보 미확인'
        elif int(did) not in panel.results:
            reason = '계정 능력치 없음'
        else:
            calc = panel.calculated_combat_metric(int(did),goal)
            if calc['status']!='calculated' or calc['exact'] is None:
                reason = '최종 능력치 계산 제외: '+calc['status']
            else:
                metric = panel.metric(int(did),goal,display_mode='detail')
                terms = {r['key']:r['value'] for r in metric['rows']}
                groups = metric['groups']
                x,y = vector(uid,goal)
                if goal in FLAT:
                    agree = terms.get(('base','weapon'))==x and terms.get(('bonus_pp','weapon'))==y
                    a = F(groups['base']['subtotal'])-x
                    b = 1+(F(groups['bonus_pp']['subtotal'])-y)/100
                    c = F(groups['emblem']['subtotal'])
                else:
                    agree = terms.get(('direct','weapon'))==x
                    a,b,c = F(calc['exact'])-x,F(1),F(0)
                if not agree or a<0 or b<0 or (a+x)*(b+y/100)+c!=calc['exact']:
                    reason = '현재 무기와 패널 구성요소 불일치'
                else:
                    contexts[pos]=(a,b,c,F(calc['exact']))
        if reason:
            skipped[pos]=reason
    if not contexts:
        raise ValueError('계산 가능한 장착 무기 없음: '+' / '.join(skipped.values()))
    active = [p for p in order if p in contexts]
    movable = {draft[p]['weapon'] for p in active}
    reserved = {draft[p]['weapon'] for p in skipped}
    choices = {}
    for n, p in enumerate(active, 1):
        check()
        old = draft[p]['weapon']
        a,b,c,_ = contexts[p]
        scores = {}
        for uid in engine.choices(engine.members[p],'weapon'):
            check()
            if uid in reserved or (uid not in movable and not allowed_weapon(engine,old,uid,static_only=True,linked_weapon_uids=linked_weapon_uids)):
                continue
            v = vector(uid,goals[p])
            if v is not None:
                scores[uid]=(a+v[0])*(b+v[1]/100)+c
        if scores.get(old)!=contexts[p][3]:
            raise ValueError('현재 무기 후보 불일치')
        choices[p]=scores
        if progress:
            progress(f'무기 후보 평가 {n}/{len(active)}')
    check()
    if _prepare_only:
        return contexts, skipped, [(p,None,draft[p]['weapon'],[(u,*vector(u,goals[p])) for u in choices[p]]) for p in active]
    # Exact integer lexicographic assignment, with global incumbent preservation
    # as the last tie-break. A lower-priority member may lose stats.
    ints, multipliers = {}, {}
    span = len(active)+1
    for p in reversed(active):
        vals = choices[p]
        scale = lcm(*(v.denominator for v in vals.values()))
        lo = min(int(v*scale) for v in vals.values())
        ints[p]={u:int(v*scale)-lo for u,v in vals.items()}
        multipliers[p]=span
        span *= 1+max(ints[p].values())
    candidates = sorted(set().union(*(set(v) for v in choices.values())))
    matrix = [[ints[p][u]*multipliers[p]+int(u==draft[p]['weapon']) if u in ints[p] else -span
               for u in candidates] for p in active]
    if progress:
        progress('무기 최종 능력치 우선순위 공동 배분')
    for p,j in zip(active,_maximum_assignment(matrix,check_cancel=check)):
        uid=candidates[j]
        if uid not in choices[p]:
            raise RuntimeError('호환되지 않는 무기 배정')
        draft[p]['weapon']=uid
    draft=engine.validate(draft)
    result={p:(contexts[p][3],choices[p][draft[p]['weapon']]) for p in active}
    if tuple(v[1] for v in result.values())<tuple(v[0] for v in result.values()):
        raise RuntimeError('최종 능력치 우선순위 역전')
    check()
    return {'loadouts':draft,'scores':result,'goals':dict(goals),'order':tuple(order),'skipped':skipped,
            'changed':sum(draft[p]['weapon']!=baseline[p]['weapon'] for p in draft),
            'binding':engine._binding(),'candidate_count':len(candidates),'optimal':True,
            'scope':'occupied_weapons_fixed_doll_parts_keys','confirmed':False}


def preview_final_panel_weapons(repo, plan_id, baseline, goals, order, *, should_cancel=None, progress=None):
    from .formation_loadouts import FormationLoadouts
    from .integrated_loadouts import _read_only_preview
    from .panel_part_baseline import _prepare_panel_inputs
    from .panel_calculation import AccountPanel
    from .tactic_equipment import ImportedEquipmentStore

    @_read_only_preview
    def run(repo):
        engine=FormationLoadouts.from_repo(repo,plan_id)
        payload,_,_=_prepare_panel_inputs(repo,ImportedEquipmentStore(repo).load(),[])
        panel=AccountPanel.from_repo(repo)
        if panel is None:
            raise ValueError('계정 능력치 없음')
        from .final_panel_comparison import attach_panel_comparison
        result = optimize_final_panel_weapons(engine,panel,baseline,goals,order,
            complete_part_owners=payload['capture_complete_part_owners'],should_cancel=should_cancel,progress=progress)
        return attach_panel_comparison(engine, panel, baseline, result, should_cancel=should_cancel)
    return run(repo)
