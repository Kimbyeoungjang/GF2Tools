"""Compare explicitly matched direct-hit schedules, never a simulated battle or recommendation."""
from collections import defaultdict
from fractions import Fraction

from .receipts import _bool, _int, _shape


def evaluate_joint_schedules(result, cases, request, *, allow_unmatched_unconfirmed=False):
    """Evaluate only caller-confirmed, matched schedules within generated variants."""
    _shape(request, ('confirmed_comparable_schedule', 'variants'))
    confirmed = _bool(request['confirmed_comparable_schedule'])
    schedules = request['variants']
    available = {v['variant_id'] for v in result['templates']['joint_variants']}
    if type(schedules) is not list or not 2 <= len(schedules) <= min(256, len(available)):
        raise ValueError('비교 장비 조합 2~256개 필요')
    source = {c['case_id']: c for c in cases}
    report = result['research']
    predictions = {} if report is None else {c['case_id']: c for c in report['cases']}
    selected = {}
    used = set()
    for row in schedules:
        _shape(row, ('variant_id', 'case_ids'))
        vid, ids = row['variant_id'], row['case_ids']
        if type(vid) is not str or vid not in available or vid in selected:
            raise ValueError('고유 장비 조합 필요')
        if type(ids) is not list or not 1 <= len(ids) <= 256:
            raise ValueError('명시적 타격 순서 1~256개 필요')
        for cid in ids:
            _int(cid, 1, 1000000, '실험 ID')
            if cid in used or cid not in source or source[cid]['variant_id'] != vid:
                raise ValueError('타격 중복 또는 조합 불일치')
            used.add(cid)
        selected[vid] = ids
    if 'current' not in selected:
        raise ValueError('현재 장착 기준 조합 필요')
    baseline = selected['current']
    # Effective target operands must match. Gear-dependent attacker state may differ,
    # and the caller must attest that the chosen schedule is actually comparable.
    def signature(cid):
        c = source[cid]
        o = c['operands']
        return (c['doll_id'], c['skill_id'], *(None if o[k] is None else Fraction(str(o[k])) for k in (
            'target_defense', 'effective_resistance_raw', 'weakness_count', 'cover_reduction_permille')),
            *(c['state'].get(k) for k in ('target_stability_broken', 'damage_kind', 'out_of_turn', 'melee')))
    if (confirmed or not allow_unmatched_unconfirmed) and any(len(ids) != len(baseline) for ids in selected.values()):
        raise ValueError('조합별 타격 횟수 불일치')
    missing = {vid: [cid for cid in ids if cid not in predictions] for vid, ids in selected.items()}
    missing = {vid: ids for vid, ids in missing.items() if ids}
    output = dict(scope='explicit_matched_direct_hit_schedule_only',
                  confirmed_comparable_schedule=confirmed, missing_cases=missing,
                  unevaluated_variant_ids=sorted(available-set(selected)),
                  hits_per_variant=len(baseline), global_damage_optimality_confirmed=False,
                  final_damage_formula_confirmed=False, automatic_battle_simulated=False,
                  recommendation_changed=False, models={}, variants=[], equal_total_prediction_groups=[],
                  nondominated_variant_ids=[], unanimous_best_variant_ids=[])
    if not confirmed or missing:
        output['status'] = 'blocked_unconfirmed_schedule' if not confirmed else 'blocked_missing_predictions'
        return output
    baseline_signature = [signature(cid) for cid in baseline]
    if any([signature(cid) for cid in ids] != baseline_signature for ids in selected.values()):
        raise ValueError('타격 순서 또는 유효 피격 대상 조건 불일치')
    model_names = sorted(predictions[baseline[0]]['models'])
    if not model_names or any(sorted(predictions[cid]['models']) != model_names for cid in used):
        raise ValueError('피해 모델 집합 불일치')
    totals = {}
    for vid, ids in sorted(selected.items()):
        totals[vid] = tuple(sum((Fraction(predictions[cid]['models'][m]['exact_expected_damage'])
                                for cid in ids), Fraction()) for m in model_names)
    groups = defaultdict(list)
    for vid, vector in totals.items():
        groups[vector].append(vid)
        output['variants'].append(dict(variant_id=vid, case_ids=selected[vid],
            exact_expected_totals={m:str(v) for m,v in zip(model_names, vector, strict=True)},
            exact_delta_from_current={m:str(v-b) for m,v,b in zip(model_names, vector, totals['current'], strict=True)}))
    output['equal_total_prediction_groups'] = [ids for ids in groups.values() if len(ids) > 1]
    winners = set(totals)
    for i, model in enumerate(model_names):
        best = max(v[i] for v in totals.values())
        tied = sorted(vid for vid,v in totals.items() if v[i] == best)
        winners.intersection_update(tied)
        output['models'][model] = dict(exact_best_total=str(best), best_variant_ids=tied)
    # Compare unique total vectors, not physical equipment identities. Equal vectors
    # remain distinct variants because future schedules can distinguish them.
    nondominated = []
    for vector, ids in groups.items():
        if not any(other != vector and all(a >= b for a,b in zip(other, vector, strict=True)) for other in groups):
            nondominated.extend(ids)
    output.update(status='evaluated_research_models', nondominated_variant_ids=sorted(nondominated),
                  unanimous_best_variant_ids=sorted(winners))
    return output
