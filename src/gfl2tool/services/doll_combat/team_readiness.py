"""Read-only cast candidates on the existing confirmed team timeline.

A ready candidate is a valid resource receipt, not a claim about game legality.
No inferred costs, targets, action count, cooldown ticks or skill execution.
"""
from .profile import _rank_catalog, reviewed_cast_skills
from .skill_sources import raw_skill_source
from .skill_graph import resource_field_evidence
from .registry import BY_DOLL
from .receipts import _int, _shape
from .variant_casts import validate_variant_cast
from .team_resources import DEDICATED, matching_cast_terms
from .sentinel_qiongjiu import DOLL_ID as QIONGJIU
from .sentinel_tololo import DOLL_ID as TOLOLO


def review_team_actions(event, turn, resources, survival, q_states, t_states, open_actions,
                        maki_pending, klukai_casts):
    _shape(event, ('event', 'occurrence', 'unit_id', 'candidate_inputs')
           + (('include_registered_variants',) if 'include_registered_variants' in event else ()))
    variants = event.get('include_registered_variants', False)
    if type(variants) is not bool:
        raise ValueError('교체 후보 포함 true/false 필요')
    unit = _int(event['unit_id'], 1, 1000000, '행동 후보 인형')
    if unit not in resources.roster:
        raise ValueError('행동 후보는 등록 제대원 필요')
    member = resources.roster[unit]
    did, rank = member['doll_id'], member['rank']
    module = BY_DOLL[did]
    grades, _ = _rank_catalog()
    refs = grades[did, rank]
    allowed = {r['skill_id'] for r in refs}
    entries = event['candidate_inputs']
    if not isinstance(entries, list) or len(entries) > (128 if variants else len(allowed)):
        raise ValueError('현재 돌파 후보 입력 목록 필요')
    inputs = {}
    for item in entries:
        _shape(item, ('skill_id', 'spent_points', 'cooldown_on_use', 'other_requirements_confirmed') + (('replacement',) if 'replacement' in item else ()))
        sid = item['skill_id']
        if type(sid) is not int or sid not in allowed or (not variants and sid in inputs):
            raise ValueError('현재 돌파 후보 스킬 중복 또는 불일치')
        for field in ('spent_points', 'cooldown_on_use'):
            if item[field] is not None:
                _int(item[field], 0, 1000, field)
        if item['other_requirements_confirmed'] is not None and type(item['other_requirements_confirmed']) is not bool:
            raise ValueError('기타 시전 조건 true/false/null 필요')
        if 'replacement' in item:
            validate_variant_cast(resources.revision, did, rank, sid, item['replacement'])
        key = (sid, item['replacement']['selection']['replacement_record_id'],
               item['replacement']['selection']['skill_id']) if variants and 'replacement' in item else sid
        if key in inputs:
            raise ValueError('동일 시전 후보 중복')
        inputs[key] = item
    general = resources.states.get(unit)
    alive = survival.allies[unit]['hp'] > 0 if unit in survival.allies else None
    common_blocks = []
    if not turn:
        common_blocks.append('turn_not_started')
    if alive is False:
        common_blocks.append('unit_dead')
    if unit in maki_pending or (unit in klukai_casts and klukai_casts[unit]['targets'] and not klukai_casts[unit]['closed']):
        common_blocks.append('unfinished_followup')
    special = None
    if did == QIONGJIU:
        state = q_states[unit]
        special = dict(kind='qiongjiu', support_remaining=state['limit']-state['used'],
                       nominal_point_gain=state['nominal_point_gain'])
    elif did == TOLOLO:
        state = t_states[unit]
        special = dict(kind='tololo', points=state['points'], point_cap=state['point_cap'],
                       stacks=state['stacks'], extra_action_pending=state['extra_action_pending'],
                       action_open=unit in open_actions)
    elif did in DEDICATED:
        state = survival.lainie.get(unit)
        special = dict(kind='lainie', points=state['points'] if state else None,
                       summon_present=state['summon_present'] if state else None,
                       upkeep=state['upkeep'] if state else None)
    points = general['remaining_points'] if general is not None else None
    cooldowns = {r['skill_id']: r['remaining'] for r in general['cooldowns']} if general is not None else {}
    reviewed = reviewed_cast_skills(module)
    rows = []
    candidates = []
    for sid in dict.fromkeys(r['skill_id'] for r in sorted(refs, key=lambda r:r['position'])):
        candidates.append((sid, inputs.get(sid, {})))
        if variants:
            alternatives = {key: item for key, item in inputs.items()
                            if isinstance(key, tuple) and key[0] == sid}
            for term in resources.cast_terms.get(unit, ()):
                if term['skill_id'] != sid or 'replacement' not in term:
                    continue
                selection = term['replacement']['selection']
                key = (sid, selection['replacement_record_id'], selection['skill_id'])
                alternatives.setdefault(key, {'replacement': term['replacement']})
            candidates.extend((sid, item) for _, item in sorted(alternatives.items()))
    for sid, item in candidates:
        cost, on_use = item.get('spent_points'), item.get('cooldown_on_use')
        terms = matching_cast_terms(resources.cast_terms.get(unit, ()), dict(item, skill_id=sid))
        term_sources = {}
        conflicts = []
        for field, value in (('spent_points', cost), ('cooldown_on_use', on_use)):
            registered = terms.get(field) if terms else None
            if registered is not None:
                if value is not None and value != registered:
                    conflicts.append(field + '_invariant_conflict')
                elif value is None:
                    if field == 'spent_points':
                        cost = registered
                    else:
                        on_use = registered
                    term_sources[field] = 'caller_confirmed_invariant'
        other = item.get('other_requirements_confirmed')
        spend_all = module.SKILL_TERMS.get(sid, (None,))[0] == 'spend_all'
        if spend_all and cost is None and points is not None:
            cost = points
        blockers, missing = list(common_blocks) + conflicts, []
        remaining = cooldowns.get(sid)
        if other is False:
            blockers.append('other_requirements_failed')
        elif other is None:
            missing.append('other_requirements')
        if general is None:
            missing.append('resource_state')
        if remaining is None:
            missing.append('remaining_cooldown')
        elif remaining > 0:
            blockers.append('cooldown_active')
        if cost is None:
            missing.append('spent_points')
        elif points is not None and cost > points:
            blockers.append('insufficient_points')
        if spend_all and points is not None and (points == 0 or cost != points):
            blockers.append('spend_all_mismatch')
        if on_use is None:
            missing.append('cooldown_on_use')
        preview = None
        if did in DEDICATED:
            status = 'dedicated_path'
        elif sid not in reviewed:
            status = 'unreviewed_cast'
        elif blockers:
            status = 'blocked'
        elif missing:
            status = 'unknown'
        else:
            status = 'receipt_ready'
            preview = dict(event='confirmed_skill_cast', skill_id=sid, spent_points=cost,
                           cooldown_on_use=on_use, other_requirements_confirmed=True)
        if preview is not None and 'replacement' in item:
            preview['replacement'] = item['replacement']
        rows.append(dict(skill_id=sid, positions=[r['position'] for r in refs if r['skill_id']==sid],
                         status=status, blockers=blockers, missing=missing, remaining_cooldown=remaining,
                         source_fields=raw_skill_source(sid),
                         resource_field_evidence=resource_field_evidence(did,rank,sid),
                         spent_points=cost, spend_all=spend_all, cooldown_on_use=on_use,
                         receipt_preview=preview))
        if term_sources:
            rows[-1]['resource_term_sources'] = term_sources
        if variants:
            actual_id = item.get('replacement', {}).get('selection', {}).get('skill_id', sid)
            rows[-1].update(actual_skill_id=actual_id, replacement=item.get('replacement'),
                            actual_source_fields=raw_skill_source(actual_id))
    return dict(unit_id=unit, doll_id=did, name_ko=module.DOLL_NAME_KO, name_en=module.DOLL_NAME_EN,
                rank=rank, turn=turn, alive_observed=alive,
                remaining_points=points, point_cap=general['point_cap'] if general is not None else None,
                dedicated_state=special, candidates=rows,
                scope='Read-only independent resource receipt candidates; not legal action enumeration or game execution. Other requirements are caller confirmation. Recheck after any state change.')


def review_from_replayed_state(event, members, state):
    """Evaluate the same read-only checker without replaying the prefix twice.

    The caller supplies a successful full sequence replay, not arbitrary JSON.
    The generated review is still inserted into the final replay witness.
    """
    from types import SimpleNamespace
    turn = max((r['turn'] for r in state['trace'] if r['event']=='confirmed_turn_start'), default=0)
    resources = SimpleNamespace(revision=state['revision'], roster={m['unit_id']:m for m in members}, states=state['team_resource_states'],
                                cast_terms=state['team_resource_cast_terms'])
    survival = SimpleNamespace(allies=state['ally_survival_states'], lainie=state['lainie_states'])
    return review_team_actions(event, turn, resources, survival, state['qiongjiu_states'],
                               state['tololo_states'], state['open_action_ids'], state['makiatto_pending_first_hits'],
                               state['klukai_recast_states'])
