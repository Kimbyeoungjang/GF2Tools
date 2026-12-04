"""Isolated water vulnerability candidates for a verified shared-clock hit."""
from fractions import Fraction

from .receipts import _shape, _bool, _int
from .springfield_talis import water_observations
from . import support_springfield, sentinel_tololo


def water_candidates(entries, hits, events, sf_context, rank):
    if not isinstance(entries,list) or len(entries)>64:
        raise ValueError('탁류 지원 관측 목록 오류')
    rows, seen = [], set()
    for e in entries:
        _shape(e, ('hit_id','target_id','false_info_active','broken_before','distance_to_tracked',
                   'talis_debuff_stacks','stability_before','stability_after','observed_water_vulnerability_percent',
                   'isolated_observed','baseline_excludes_springfield_water'))
        n = _int(e['hit_id'],1,1000000,'공격 번호')
        target = _int(e['target_id'],1,1000000,'공격 대상')
        hit = hits.get(n)
        if hit is None or n in seen or hit['target_id'] != target or not _bool(e['isolated_observed']) or not _bool(e['baseline_excludes_springfield_water']):
            raise ValueError('탁류 지원 공격 관측 불일치')
        seen.add(n)
        talis = sf_context[max(k for k in sf_context if k < n)]['springfield_effects']['talis']
        distance = e['distance_to_tracked']
        if talis is not None and distance is not None and ((distance == 0) != (talis['tracked_target_id'] == target)):
            raise ValueError('타리스 추적 대상 거리 불일치')
        sid = 10470501 if rank < 4 else 10470502
        conditions = {k:e[k] for k in ('false_info_active','broken_before','distance_to_tracked','talis_debuff_stacks')}
        conditions.update(element=events[n]['hit']['element'],talis_active=talis is not None,out_of_turn=False)
        stability = next(term[2] for term in sentinel_tololo.DIRECT_RECEIPTS[hit['skill_id']] if term[0]=='base_stability_argument')
        state = dict(skill_id=sid,events=[dict(conditions,occurrence=n,base_stability_damage=stability,
            stability_before=e['stability_before'],stability_after=e['stability_after'],
            observed_water_vulnerability_percent=e['observed_water_vulnerability_percent'],observed_out_of_turn_bonus_percent=None)])
        result = water_observations(support_springfield,{sid},state,rank)['observations'][0]
        percent = sum(result['vulnerability_components_percent'].values())
        # Separate multiplicative comparison on the existing normal/critical/expected model;
        # not an assertion that vulnerability uses this stacking order.
        factor = 1+Fraction(percent,100)
        models = {k: None if hit[k] is None else str(Fraction(hit[k])*factor) for k in
                  ('exact_normal_hit','exact_critical_hit','exact_expected_damage')}
        offered = hit['exact_observed_offered']
        differences = {k: None if offered is None or v is None else str(Fraction(offered)-Fraction(v)) for k,v in models.items()}
        row = dict(result,hit_id=n,target_id=target,conditions=conditions,
                   exact_observed_offered=offered,exact_offered_minus_candidate=differences,
                   isolated_multiplier_candidate=models,stacking_confirmed=False,
                   false_info_source_verified=False,baseline_exclusion_observed=True,damage_scoring=False)
        hit['springfield_water_candidate'] = row
        rows.append(row)
    return rows
