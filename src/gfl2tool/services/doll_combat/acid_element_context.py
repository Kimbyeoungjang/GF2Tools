"""Reviewed element identity and explicit weakness/break observations; no damage multiplier."""
from .acid_target_context import _eligible
from .receipts import _bool, _int, _shape

# BattleSkillData field 6: absent = raw default 0 (physical), 4 = poison.
PHYSICAL_SKILLS = frozenset((10520101, 10510101, 102108011, 102108031,
                             10210701, 10210702, 10210711, 10210712))
ACID_SKILLS = frozenset((10520501, 10520502, 105205012, 105205022,
                         10520401, 10520402, 10520403, 10520411, 10520412, 10520413,
                         10520701, 10520702, 10520703, 105209081,
                         10510102, 10510501, 10510502, 10510511, 10510512,
                         10210401, 10210402, 10210403, 10210501, 10210502, 10210511, 10210512, 102109081))
ELEMENT_PROPERTIES = {0: (40, 48, 'physics'), 4: (39, 47, 'poison')}


def _optional_bool(value):
    return None if value is None else _bool(value)


def attach_element_context(observations, hits):
    """Only direct hits with a reviewed target-context receipt may be compared."""
    if type(observations) is not list or len(observations) > 4096:
        raise ValueError('타격별 속성 관측 목록 필요')
    eligible = {(h['occurrence'], h['hit_index']): h for h in hits if _eligible(h)}
    seen, unresolved = set(), []
    for row in observations:
        _shape(row, ('occurrence', 'hit_index', 'target_id', 'isolated_observed', 'element_id',
                     'element_weakness', 'weapon_weakness', 'resistance_raw', 'broken_before', 'broken_after'))
        key = (_int(row['occurrence'], 1, 1000000, '타격 발생 번호'), _int(row['hit_index'], 1, 128, '타격 순번'))
        if key not in eligible or key in seen or row['isolated_observed'] is not True:
            raise ValueError('고유 직접 타격 속성 관측 필요')
        hit = eligible[key]
        if _int(row['target_id'], 1, 1000000, '적 ID') != hit['target_id']:
            raise ValueError('타격 대상 불일치')
        ctx = hit.get('acid_target_context')
        if ctx is None:
            raise ValueError('동일 타격 적 상태 관측 필요')
        seen.add(key)
        sid = hit['skill_id']
        expected = 0 if sid in PHYSICAL_SKILLS else 4 if sid in ACID_SKILLS else None
        element = row['element_id']
        if element is not None:
            element = _int(element, 0, 7, '관측 속성')
        ew, ww, before, after = (_optional_bool(row[k]) for k in ('element_weakness','weapon_weakness','broken_before','broken_after'))
        resistance = row['resistance_raw']
        if resistance is not None:
            resistance = _int(resistance, -1000000000, 1000000000, '관측 원시 저항')
        reasons = []
        if expected is None or None in (element, ew, ww, before, after, resistance) or ctx['stability'] is None:
            reasons.append('missing_operand')
        if element is not None and expected is not None and element != expected:
            reasons.append('element_source_disagreement')
        weak = None if ew is None or ww is None else ew or ww
        weak_count = None if weak is None else int(ew)+int(ww)
        mechty = hit.get('mechty_candidate')
        key_debuff = None
        if mechty is not None:
            target = next(t for t in mechty['target_effects'] if t['target_id']==hit['target_id'])
            if weak is not None and weak != target['weakness']:
                reasons.append('mechty_weakness_disagreement')
            key_debuff = target['weakness_debuff_id']
        cover = ctx['cover_ignore']
        if cover['observed'] is True and weak is False:
            reasons.append('cover_ignore_without_observed_weakness')
        # Preserve the observed effective raw value; never subtract a listed buff again.
        modifiers = [dict(buff_id=b['buff_id'], raw_value=s['nominal_value']) for b in ctx['target_buffs']
                     for s in b['raw_scalars'] if s['name']=='element_against_poison']
        props = ELEMENT_PROPERTIES.get(expected)
        hit['acid_element_context'] = dict(source_element_id=expected, observed_element_id=element,
            source_attack_property_id=props[0] if props else None, source_resistance_property_id=props[1] if props else None,
            source_property_suffix=props[2] if props else None, observed_element_weakness=ew, observed_weapon_weakness=ww,
            observed_any_weakness=weak, observed_weakness_count=weak_count, observed_resistance_raw=resistance,
            target_poison_modifier_records=modifiers, relevant_to_source_element=expected==4 if expected is not None else None,
            mechty_weakness_debuff_candidate=key_debuff, observed_broken_before=before, observed_broken_after=after,
            observed_break_transition=None if before is None or after is None else not before and after,
            zero_before=ctx['stability']['zero_before'] if ctx['stability'] else None,
            zero_after=ctx['stability']['zero_after'] if ctx['stability'] else None,
            weakness_formula_confirmed=False, resistance_formula_confirmed=False, break_formula_confirmed=False)
        if reasons:
            unresolved.append(dict(occurrence=key[0],hit_index=key[1],reasons=reasons))
    # No implicit continuity across independent actions or turns. Within a single
    # multi-phase receipt expose gaps, but do not claim hidden effects are absent.
    last, gaps = {}, []
    for key, hit in sorted(eligible.items()):
        context = hit.get('acid_element_context')
        if context is None:
            continue
        target = (key[0], hit['target_id'])
        prior = last.get(target)
        stability = hit['acid_target_context']['stability']
        if prior is not None and stability is not None and prior['acid_target_context']['stability'] is not None:
            delta = stability['before']-prior['acid_target_context']['stability']['after']
            prior_break = prior['acid_element_context']['observed_broken_after']
            current_break = context['observed_broken_before']
            changed = None if prior_break is None or current_break is None else prior_break != current_break
            context['same_occurrence_gap'] = dict(stability_delta=delta,break_state_changed=changed,hidden_effects_excluded=False)
            if delta or changed:
                gaps.append(dict(occurrence=key[0],hit_index=key[1],stability_delta=delta,break_state_changed=changed))
        last[target] = hit
    missing = [dict(occurrence=n,hit_index=i) for n,i in sorted(eligible.keys()-seen)]
    return dict(eligible_hit_count=len(eligible),observed_hit_count=len(seen),missing_hits=missing,
                unresolved_hits=sorted(unresolved,key=lambda r:(r['occurrence'],r['hit_index'])),same_occurrence_gaps=gaps,
                incomplete=bool(missing or unresolved or gaps),automatic_break=False,damage_application_confirmed=False)
