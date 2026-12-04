"""Opt-in per-hit enemy context. Raw scalar names are not a damage formula."""
from .receipts import _bool, _int, _shape
from .springfield_overflow import _amount

# cap, duration, (raw scalar, raw coefficient, stacking)
TARGET_RULES = {
    340601: (10, 2, ()),
    340602: (15, 2, (('shield_armor', -10, True),)),
    340603: (15, 2, (('shield_armor', -10, True),)),
    105207033: (1, 1, (('behit_damage', 300, False),)),
    102107112: (1, 1, (('behit_damage', 150, False),)),
    10520403: (1, 2, (('pow', -300, False), ('suppress_damage', -4, False))),
    340902: (1, 2, (('shield_armor', -300, False),)),
    341101: (1, 1, (('element_against_poison', -250, False),)),
}
COVER_RULE = (10520501, 'cover_resist_ignore', 150)
ACID_IDS = (340601, 340602, 340603)
# Active skill -> explicit raw stability command source and argument.
STABILITY_SOURCES = {sid: (sid, 3) for sid in (10520101, 10520501, 10520502)}
STABILITY_SOURCES.update({sid: (sid, 1) for sid in (10520701, 10520702, 10520703)})
STABILITY_SOURCES.update({sid: (sid*10+1, 2) for sid in (10520401, 10520402, 10520403, 10520411, 10520412, 10520413)})


def _eligible(hit):
    # Do not reinterpret observed periodic/forced/fixed damage as direct hits.
    return hit['event'] in ('direct_attack', 'basic_attack', 'precision_primary', 'precision_secondary', 'tusk_attack') or hit['event'].startswith('ally_')


def _amount_or_none(value):
    return None if value is None else str(_amount(value, '관측 방어력'))


def _stability_candidate(hit, provider, stability):
    source, nominal = None, None
    if hit['unit_id']==provider and hit['skill_id'] in STABILITY_SOURCES:
        source, nominal = STABILITY_SOURCES[hit['skill_id']]
    elif 'peritya_candidate' in hit:
        target = next(t for t in hit['peritya_candidate']['target_effects'] if t['target_id']==hit['target_id'])
        nominal = target['nominal_stability']
    elif 'mechty_candidate' in hit:
        nominal = hit['mechty_candidate']['nominal_stability']
    capped = None if nominal is None else min(nominal, stability['before'])
    return dict(raw_source_skill_id=source, nominal_argument=nominal, simple_cap_candidate=capped,
                observed_minus_simple_cap=None if capped is None else stability['observed_net_loss']-capped,
                stability_formula_confirmed=False)


def attach_target_context(observations, hits, roster, provider, checkpoints):
    """Snapshots describe reviewed IDs only. No automatic debuff propagation."""
    if type(observations) is not list or len(observations) > 4096:
        raise ValueError('타격별 적 상태 관측 목록 필요')
    eligible = {(h['occurrence'], h['hit_index']): h for h in hits if _eligible(h)}
    points = {p['occurrence']: p for p in checkpoints}
    rank = roster[provider]['rank']
    seen, unresolved = set(), []
    for row in observations:
        _shape(row, ('occurrence', 'hit_index', 'target_id', 'isolated_observed', 'defense', 'stability', 'cover', 'target_buffs', 'cover_ignore_observed'))
        key = (_int(row['occurrence'], 1, 1000000, '타격 번호'), _int(row['hit_index'], 1, 128, '타격 순번'))
        if key not in eligible or key in seen or row['isolated_observed'] is not True:
            raise ValueError('고유 직접 타격 적 상태 관측 필요')
        seen.add(key)
        hit = eligible[key]
        if _int(row['target_id'], 1, 1000000, '적 ID') != hit['target_id']:
            raise ValueError('타격 대상 불일치')
        defense = _amount_or_none(row['defense'])
        stability = row['stability']
        if stability is not None:
            _shape(stability, ('maximum', 'before', 'after'))
            maximum = _int(stability['maximum'], 0, 1000000, '최대 안정 지수')
            before = _int(stability['before'], 0, maximum, '이전 안정 지수')
            after = _int(stability['after'], 0, maximum, '이후 안정 지수')
            stability = dict(maximum=maximum, before=before, after=after, observed_net_loss=before-after,
                             zero_before=before==0, zero_after=after==0, crossed_zero=before>0 and after==0)
            stability['comparison'] = _stability_candidate(hit, provider, stability)
        cover = row['cover']
        if cover is not None:
            _shape(cover, ('applied', 'reduction_permille'))
            applied = _bool(cover['applied'])
            reduction = _int(cover['reduction_permille'], 0, 1000, '관측 엄폐 감소')
            if not applied and reduction:
                raise ValueError('엄폐 미적용 상태의 감소량 불일치')
            cover = dict(applied=applied, reduction_permille=reduction)
        buffs = row['target_buffs']
        if type(buffs) is not list or len(buffs) > len(TARGET_RULES):
            raise ValueError('검토된 적 버프 목록 필요')
        actual = {}
        for b in buffs:
            _shape(b, ('buff_id', 'source_unit_id', 'stacks'))
            bid = _int(b['buff_id'], 1, 10**10, '적 버프 ID')
            source = _int(b['source_unit_id'], 1, 1000000, '부여자 ID')
            if bid not in TARGET_RULES or bid in actual:
                raise ValueError('검토되지 않은 또는 중복 적 버프')
            if bid == 102107112:
                if roster.get(source, {}).get('doll_id') != 1021:
                    raise ValueError('페리티아 부여자 필요')
            elif bid in (340902, 341101):
                if roster.get(source, {}).get('doll_id') != 1051:
                    raise ValueError('미슈티 부여자 필요')
            elif source != provider:
                raise ValueError('클루카이 부여자 필요')
            if (bid == 340601 and rank >= 2) or (bid in (340602, 340603) and rank < 2) or (bid == 105207033 and rank < 5) or (bid == 10520403 and rank != 6):
                raise ValueError('적 버프 돌파 경로 불일치')
            cap, duration, scalars = TARGET_RULES[bid]
            stacks = _int(b['stacks'], 1, cap, '적 버프 스택')
            actual[bid] = dict(buff_id=bid, source_unit_id=source, stacks=stacks, nominal_duration=duration,
                               raw_scalars=[dict(name=name, coefficient=coef, nominal_value=coef*stacks if stacked else coef) for name, coef, stacked in scalars])
        acid = [b for bid,b in actual.items() if bid in ACID_IDS]
        if len(acid) > 1:
            raise ValueError('강산 주입 변형 중복')
        expected = hit.get('klukai_hit_conditions', {}).get('acid_stacks_before')
        if expected is None:
            expected = points[hit['pre_event_context_occurrence']]['klukai_effects']['passive']['targets'][hit['target_id']]['acid']
        observed = acid[0]['stacks'] if acid else 0
        ignore = row['cover_ignore_observed']
        if ignore is not None:
            ignore = _bool(ignore)
        candidate = hit['unit_id']==provider and rank>=4 and hit['skill_id'] in (10520502, 105205022)
        if ignore is True and not candidate:
            raise ValueError('검토된 정밀 폭진 엄폐 무시 경로 필요')
        reasons = []
        if defense is None or stability is None or cover is None or (candidate and ignore is None):
            reasons.append('missing_operand')
        if observed != expected:
            reasons.append('acid_stack_disagreement')
        if reasons:
            unresolved.append(dict(occurrence=key[0], hit_index=key[1], reasons=reasons))
        hit['acid_target_context'] = dict(exact_observed_defense=defense, stability=stability, cover=cover,
            target_buffs=[actual[b] for b in sorted(actual)], acid_stack_comparison=dict(ledger=expected, observed=observed, error=observed-expected),
            cover_ignore=dict(candidate=candidate, observed=ignore, buff_id=COVER_RULE[0] if candidate else None,
                              raw_coefficient=COVER_RULE[2] if ignore else None),
            full_target_state_confirmed=False, source_trigger_confirmed=False, damage_application_confirmed=False)
    missing = [dict(occurrence=n, hit_index=i) for n,i in sorted(eligible.keys()-seen)]
    return dict(eligible_hit_count=len(eligible), observed_hit_count=len(seen), missing_hits=missing,
                unresolved_hits=sorted(unresolved,key=lambda r:(r['occurrence'],r['hit_index'])), incomplete=bool(missing or unresolved),
                automatic_stability=False, automatic_debuff_lifetime=False, damage_application_confirmed=False)
