"""Read-only projection of *current* remolding from a validated CSV snapshot.

No local suggested remolding is substituted for observed equipment. Unknown
core/roll/owner data stays unavailable, not an empty set of traits.
"""
from collections import Counter, defaultdict
from .combat_remolding_effects import aggregate_remolding_option_ids


def current_remolding_levels(bundle, doll_ids, *, include_raw=False):
    from gf2_account_import.equipment_graph_audit import audit_equipment_graph
    from gf2_account_import.remolding_catalog import options
    rows = bundle.rows
    graph = audit_equipment_graph(bundle)['current_doll_remoldings']
    counts = graph['counts']
    if (not bundle.complete_capture or not graph['source_ready'] or not graph['target_ready']
            or counts.get('positive_claims',0) != counts.get('matching_owner',0)
            or any(counts.get(k,0) for k in ('repeated_same_owner_positions','multiple_owner_items','reverse_without_matching_claim'))):
        return {}
    progress = {int(r['doll_id']):r for r in rows['doll_progress.csv']}
    pieces = {r['uid']:r for r in rows['remolding_details.csv']}
    claims = defaultdict(list)
    rolls = defaultdict(list)
    for row in rows['doll_core_slots.csv']:
        claims[int(row['doll_id'])].append(row)
    for row in rows['remolding_options.csv']:
        rolls[row['uid']].append(row)
    catalog = options()
    output = {}
    for did in doll_ids:
        p = progress.get(did,{})
        slots = claims[did]
        if p.get('core_slots_present') != '1' or p.get('core_model_reference_status')!='catalog_consistent':
            # A core absent from the observation is not proof of no traits.
            continue
        if Counter(int(s['slot']) for s in slots) != Counter(range(1,7)):
            continue
        ids = []
        for s in slots:
            uid = s['uid']
            if uid in ('','0',None):
                continue
            piece = pieces.get(uid,{})
            rr = rolls[uid]
            if (piece.get('model_reference_status')!='catalog_consistent' or not 1<=len(rr)<=3
                    or sorted(int(r['position']) for r in rr)!=list(range(1,len(rr)+1))
                    or any(r.get('option_reference_status')!='catalog_consistent'
                           or catalog.get(int(r['option_id']))!=(int(r['feature_group_id']),int(r['option_level'])) for r in rr)):
                break
            ids.extend(int(r['option_id']) for r in rr)
        else:
            try:
                levels = aggregate_remolding_option_ids(ids)
                output[did] = {'levels': levels, 'rolled_option_ids': ids} if include_raw else levels
            except ValueError:
                continue
    return output


def _factor_totals(rows):
    # 60 known groups: 11xxx/21xxx bulwark, 12/22 vanguard,
    # 13/23 support, 14/24 sentinel. Use raw, never capped levels.
    names = {1:'bulwark',2:'vanguard',3:'support',4:'sentinel'}
    totals = dict.fromkeys(names.values(),0)
    for row in rows:
        factor = (row['option_id']//100)//1000 % 10
        if factor not in names:
            raise ValueError('미확인 특성 인자 그룹')
        totals[names[factor]] += row['raw_level']
    return totals


def preview_single_remolding_replacement(bundle, *, doll_id, slot, replacement_uid):
    """Read-only same-model, detached-piece replacement projection.

    Explicit observed slot only, never modify or authorize a plan. A changed
    unmodeled trait or changed raw phenomenon factor vector blocks conditional
    comparison. Matching vectors preserve gate inputs, not game activation proof.
    """
    from gf2_account_import.remolding_catalog import options
    from .combat_remolding_effects import plan_remolding_ids
    if (type(doll_id) is not int or type(slot) is not int or not 1<=slot<=6
            or not isinstance(replacement_uid,str) or not replacement_uid.isdecimal() or int(replacement_uid)<=0):
        raise ValueError('리몰딩 교체 인형·슬롯·UID 입력 오류')
    current = current_remolding_levels(bundle,[doll_id])
    if doll_id not in current:
        raise ValueError('현재 리몰딩 장착 기록 미확인')
    rows = bundle.rows
    slots = {int(r['slot']):r['uid'] for r in rows['doll_core_slots.csv'] if int(r['doll_id'])==doll_id}
    old = slots[slot]
    if old in ('','0',None) or old==replacement_uid:
        raise ValueError('기존 장착 슬롯의 다른 리몰딩만 교체 가능')
    pieces = {r['uid']:r for r in rows['remolding_details.csv']}
    new = pieces.get(replacement_uid,{})
    if new.get('model_reference_status')!='catalog_consistent' or new.get('model_id')!=pieces[old]['model_id']:
        raise ValueError('동일 모델의 확인된 리몰딩만 교체 가능')
    owner = [r for r in rows.get('equipment_owner_links.csv',[]) if r['kind']=='remolding' and r['uid']==replacement_uid]
    if (len(owner)!=1 or owner[0].get('owner_field_present')!='0'
            or owner[0].get('owner_doll_id') not in ('','0',None) or owner[0].get('reference_status')!='detached'
            or any(r['uid']==replacement_uid for r in rows['doll_core_slots.csv'])):
        raise ValueError('미장착 소유권이 확인된 리몰딩만 교체 가능')
    roll_map = defaultdict(list)
    for r in rows['remolding_options.csv']:
        roll_map[r['uid']].append(r)
    new_rolls = roll_map[replacement_uid]
    catalog = options()
    if (not 1<=len(new_rolls)<=3 or sorted(int(r['position']) for r in new_rolls)!=list(range(1,len(new_rolls)+1))
            or any(r.get('option_reference_status')!='catalog_consistent'
                   or catalog.get(int(r['option_id']))!=(int(r['feature_group_id']),int(r['option_level'])) for r in new_rolls)):
        raise ValueError('교체 리몰딩의 특성 참조 미확인')
    after_rolls = [int(r['option_id']) for uid in slots.values() if uid not in ('','0',None,old) for r in roll_map[uid]]
    after_rolls.extend(int(r['option_id']) for r in new_rolls)
    before, after = current[doll_id], aggregate_remolding_option_ids(after_rolls)
    before_ids, after_ids = ([r['option_id'] for r in t] for t in (before,after))
    before_unmodeled, after_unmodeled = (set(plan_remolding_ids(ids)[1]) for ids in (before_ids,after_ids))
    factors = {'before':_factor_totals(before),'after':_factor_totals(after)}
    reasons = []
    if factors['before']!=factors['after']:
        reasons.append('phenomenon_factors_changed')
    if before_unmodeled!=after_unmodeled:
        reasons.append('unmodeled_traits_changed')
    return {'before':before,'after':after,'factor_levels':factors,'blocking_reasons':reasons,
            'conditional_comparison_eligible':not reasons,
            'scope':'one observed slot, same model and detached owned replacement; no panel rebasing, actual phenotype activation, gear save or full combat evaluation'}
