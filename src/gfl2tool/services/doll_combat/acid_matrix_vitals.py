"""Candidate-local observed enemy vitals, never a predicted battle outcome."""
from collections import defaultdict

from .acid_schedule_vitals import compile_target_vitals
from .receipts import _int, _shape


def compile_matrix_vitals(plan, contexts, mapping, specials):
    """Use one initial enemy scenario, but independent observations per pair."""
    _shape(plan, ('targets', 'pairs'))
    rows = plan['pairs']
    if type(rows) is not list or len(rows) != len(contexts) or not contexts:
        raise ValueError('실행 가능한 모든 행렬 조합 적 상태 관측 필요')
    indexed = {}
    for row in rows:
        _shape(row, ('pair_id', 'receipts'))
        pid = _int(row['pair_id'], 1, 256, '적 상태 조합 ID')
        if pid not in contexts or pid in indexed:
            raise ValueError('행렬 적 상태 조합 중복 또는 미등록')
        indexed[pid] = row
    by_pair = defaultdict(list)
    for hit in mapping:
        by_pair[hit['pair_id']].append(hit)
    summaries = []
    for pid, (vid, replay, _, _) in sorted(contexts.items()):
        cfg = dict(variants=[dict(variant_id=vid, targets=plan['targets'], receipts=indexed[pid]['receipts'])])
        result = compile_target_vitals(cfg, {vid: replay}, by_pair[pid], specials.get(pid))['variants'][0]
        totals = {kind: dict(hit_count=0, observed_damage=0, effective_hp_loss=0, overkill=0)
                  for kind in ('direct', 'support', 'special')}
        external = dict(hp_loss=0, hp_recovery=0)
        for receipt in result['receipts']:
            kind = receipt['kind']
            if kind == 'external':
                delta = receipt['before']['hp'] - receipt['after']['hp']
                external['hp_loss'] += max(0, delta)
                external['hp_recovery'] += max(0, -delta)
            elif kind in ('direct', 'special'):
                category = 'support' if kind == 'direct' and receipt['hit_source'] == 'nominal_support' else kind
                bucket = totals[category]
                bucket['hit_count'] += 1
                for key in ('observed_damage', 'effective_hp_loss', 'overkill'):
                    bucket[key] += receipt[key]
        combined = {key: sum(bucket[key] for bucket in totals.values()) for key in totals['direct']}
        summaries.append(dict(pair_id=pid, **result, observed_hit_totals=totals,
                              observed_combined_hit_totals=combined, external_hp_changes=external,
                              special_bases_available=pid in specials and specials[pid]['all_bases_available']))
    return dict(scope='independent_pair_observed_target_vitals_only', pairs=summaries,
                all_timelines_observed=all(v['complete'] for v in summaries),
                all_battle_damage_observed=False, automatic_death_inferred=False,
                stability_formula_confirmed=False, damage_scoring=False)
