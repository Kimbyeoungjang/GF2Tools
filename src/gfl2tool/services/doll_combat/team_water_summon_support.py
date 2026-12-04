"""Verify Springfield's isolated summon support against recorded Tololo summons."""
from fractions import Fraction


def summon_support_links(raw, sf_context, summon_hits, starlight, comparisons):
    sources = {h['occurrence']: h for h in summon_hits}
    instances = {r['detail']['instance_id'] for r in starlight['events']
                 if r['event']=='action_end' and r['detail']['instance_id'] is not None}
    attacks = {r['occurrence']:r['detail'] for r in starlight['events'] if r['event']=='star_call'}
    candidates = {r['occurrence']:r for r in comparisons if r.get('source_kind')=='allied_summon'}
    links = []
    for n, e in raw.items():
        kind = e['event']
        if kind not in ('eagle_wet','eagle_summon_bonus') or e['source_kind']!='allied_summon':
            continue
        source_id = e['hit_id']
        # Do not assert the identity of unrecognized external summons. Reject a
        # contradictory reference to any known Tololo instance or attack.
        if source_id not in sources and e['source_instance_id'] not in instances:
            continue
        hit = sources.get(source_id)
        if hit is None or source_id>=n or attacks[source_id]['instance_id']!=e['source_instance_id']:
            raise ValueError('토로로 소환물 공격 출처 불일치')
        previous = sf_context[max(k for k in sf_context if k<source_id)]
        current = sf_context[max(k for k in sf_context if k<n)]
        eagle = previous['springfield_effects']['eagle']
        lifecycle = [r for k,r in raw.items() if k<source_id and r['event'] in ('eagle_summon','eagle_remove')]
        if (hit['turn']!=current['turn'] or eagle is None or not eagle['active'] or
                (eagle['health'] is not None and Fraction(eagle['health']['hp'])<=0) or
                not lifecycle or lifecycle[-1]['event']!='eagle_summon' or lifecycle[-1]['instance_id']!=e['instance_id'] or
                any(source_id<k<n and r['event'] in ('eagle_summon','eagle_remove') for k,r in raw.items())):
            raise ValueError('타격 당시 동일 활성 스프링필드 소환물 필요')
        if kind=='eagle_wet':
            if hit['target_id']!=e['target_id']:
                raise ValueError('별빛 젖음 대상 불일치')
            detail = dict(wet_before=e['wet_before'],wet_after=e['wet_after'])
        else:
            if hit['exact_observed_offered'] is None or Fraction(hit['exact_observed_offered'])!=Fraction(str(e['observed_damage'])):
                raise ValueError('별빛 소환물 지원 상한 전 피해 불일치')
            candidate = candidates[n]
            candidate['source_identity_verified'] = True
            detail = {k:candidate[k] for k in ('exact_base_damage','exact_isolated_bonus_candidate','exact_candidate_error','nominal_summon_damage_bonus_permille')}
        link = dict(event=kind,occurrence=n,trigger_occurrence=source_id,target_id=hit['target_id'],
                    source_identity_verified=True,provider_instance_verified=True,damage_scoring=False,**detail)
        hit.setdefault('springfield_summon_support_links',[]).append(link)
        links.append(link)
    return links
