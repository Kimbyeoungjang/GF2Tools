"""Damage accounting for an explicit replay, independent of optimizer scores."""
from decimal import Decimal, localcontext

from .team_round_search import _pending
from .critical_distribution import critical_only_hypothesis
from .team_sequence import replay_team_sequence
from .dummy_state_validation import resource_checkpoints


def replay_damage_ledger(**scenario):
    return _ledger_from_replay(scenario, replay_team_sequence(**scenario))


def _ledger_from_replay(scenario, state):
    roster = {m['unit_id']: m for m in scenario['members']}
    turns = [r['turn'] for r in state['trace'] if r['event'] == 'confirmed_turn_start']
    rows = []
    for hit in state['hits']:
        rows.append(dict(turn=hit['turn'], occurrence=hit['sequence_occurrence'], unit_id=hit['attacker_id'],
                         target_id=hit['target_id'], skill_id=hit['skill_id'], kind='engine_hit',
                         event=hit['sequence_kind'], expected_damage=hit['after']['expected_damage'],
                         normal_hit=hit['after']['normal_hit'], critical_hit=hit['after']['critical_hit'],
                         critical_probability=hit['critical_probability']['after'],
                         conditional_critical='conditional_critical_branches' in hit))
        if 'alva_ally_ice_projection' in hit:
            rows[-1]['alva_ally_ice_projection'] = hit['alva_ally_ice_projection']
            rows[-1]['alva_ally_ice_comparison'] = hit['alva_ally_ice_comparison']
        if 'makiatto_direct_projection' in hit:
            rows[-1]['makiatto_direct_projection'] = hit['makiatto_direct_projection']
            rows[-1]['makiatto_direct_comparison'] = hit['makiatto_direct_comparison']
        if 'replacement_reference' in hit:
            rows[-1]['replacement_reference'] = hit['replacement_reference']
        if rows[-1]['conditional_critical']:
            rows[-1]['critical_probability'] = None
            rows[-1]['first_hit'] = hit['mechanic_receipt']['first_hit']
            rows[-1]['critical_branches'] = hit['conditional_critical_branches']['after']
    for kind, records in (('callback', state['observed_callback_attacks']), ('summon', state['observed_summon_attacks'])):
        for hit in records:
            modeled = hit.get('modeled_damage', {})
            rows.append(dict(turn=hit['turn'], occurrence=hit['occurrence'], unit_id=hit['unit_id'],
                             target_id=hit['target_id'], skill_id=hit['skill_id'], kind=kind,
                             expected_damage=modeled.get('expected_damage'), normal_hit=modeled.get('normal_hit'),
                             critical_hit=modeled.get('critical_hit'), conditional_critical=False,
                             critical_probability=modeled.get('critical_probability_used'),
                             nominal_attack_component=hit.get('nominal_attack_component')))
            if hit.get('alva_counter'):
                rows[-1]['alva_counter_reference'] = {k:hit[k] for k in ('buff_id','callback_buff_id','enemy_action_id','distance','used_this_turn','turn_limit','nominal_stability_damage','conversion_formula_id')}
                if 'research_comparison' in hit:
                    rows[-1]['research_comparison'] = hit['research_comparison']
                if 'stability_comparison' in hit:
                    rows[-1]['stability_comparison'] = hit['stability_comparison']
            if hit.get('makiatto_ambush'):
                rows[-1]['makiatto_ambush_reference'] = {k:hit[k] for k in ('buff_id','enemy_action_id','distance','used_this_turn','turn_limit','nominal_stability_damage')}
                for field in ('research_comparison','stability_comparison','alva_ally_ice_projection','alva_ally_ice_comparison',
                              'makiatto_effect_proof','makiatto_effect_projection','makiatto_replacement_reference'):
                    if field in hit:
                        rows[-1][field] = hit[field]
            if 'nominal_basis_component' in hit:
                rows[-1].update(nominal_basis_component=hit['nominal_basis_component'], basis_reference=hit['basis_reference'],
                                observed_basis_value=hit['observed_basis_value'], observed_formula_inputs=hit['observed_formula_inputs'])
            if 'persona_component' in hit:
                rows[-1]['persona_component'] = hit['persona_component']
            if 'paired_stat_comparison' in hit:
                rows[-1]['paired_stat_comparison'] = hit['paired_stat_comparison']
            if kind == 'summon':
                rows[-1]['summon_instance_id'] = hit['summon_instance_id']
            if 'extra_slot_reference' in hit:
                rows[-1]['extra_slot_reference'] = hit['extra_slot_reference']
            if 'cast_command_reference' in hit:
                rows[-1]['cast_command_reference'] = hit['cast_command_reference']
            if 'cast_child_reference' in hit:
                rows[-1]['cast_child_reference'] = hit['cast_child_reference']
            if 'formula_observation' in hit:
                rows[-1]['formula_observation'] = hit['formula_observation']
            if 'callback_effect_receipt' in hit:
                rows[-1]['callback_effect_receipt'] = hit['callback_effect_receipt']
            if 'followup_state_receipt' in hit:
                rows[-1]['followup_state_receipt'] = hit['followup_state_receipt']
            if 'buff_projection' in hit:
                rows[-1]['buff_projection'] = hit['buff_projection']
    for hit in state['trace']:
        if hit['event'] == 'lainie_hit_observed' or (hit['event'] == 'mirage_observed' and hit['mirage_event'] in ('resonance', 'collapse', 'summon_basic')):
            rows.append(dict(turn=hit['turn'], occurrence=hit['occurrence'], unit_id=hit['unit_id'],
                             target_id=hit['target_id'], skill_id=hit['skill_id'], kind='observed_mirage_unmodeled' if hit['event']=='mirage_observed' else 'observed_direct_unmodeled',
                             event=hit['event'], expected_damage=None, normal_hit=None, critical_hit=None,
                             conditional_critical=False, critical_probability=None))
            if 'mirage_detail' in hit:
                rows[-1]['mirage_detail'] = hit['mirage_detail']
                if 'mirage_instance_id' in hit:
                    rows[-1]['mirage_instance_id'] = hit['mirage_instance_id']
            if 'compound_component' in hit:
                rows[-1]['compound_component'] = hit['compound_component']
    comparisons = {r['hit_occurrence']:r for r in state.get('mirage_damage_comparisons', ())}
    compound_comparisons = {r['hit_occurrence']:r for r in state.get('compound_damage_comparisons', ())}
    enemy_receipts = {r['trigger_hit']:r for r in state['enemy_hit_receipts']}
    for row in rows:
        if row['occurrence'] in enemy_receipts:
            row['enemy_hit_observation'] = enemy_receipts[row['occurrence']]
        if row['occurrence'] in comparisons:
            row['mirage_damage_comparison'] = comparisons[row['occurrence']]
        if row['occurrence'] in compound_comparisons:
            row['compound_damage_comparison'] = compound_comparisons[row['occurrence']]
    rows.sort(key=lambda r: r['occurrence'])

    def subtotal(subset):
        categories = {}
        kinds = ('engine_hit', 'callback', 'summon')
        if state.get('unmodeled_lainie_hit_occurrences'):
            kinds += ('observed_direct_unmodeled',)
        if state.get('unmodeled_mirage_hit_occurrences'):
            kinds += ('observed_mirage_unmodeled',)
        for kind in kinds:
            hits = [r for r in subset if r['kind'] == kind]
            modeled = [r['expected_damage'] for r in hits if r['expected_damage'] is not None]
            categories[kind] = dict(count=len(hits), modeled_count=len(modeled),
                                    expected_subtotal=sum(modeled, Decimal(0)) if modeled or not hits else None)
        missing = [r['occurrence'] for r in subset if r['expected_damage'] is None]
        modeled = [r['expected_damage'] for r in subset if r['expected_damage'] is not None]
        return dict(categories=categories, missing_occurrences=missing,
                    modeled_subtotal=sum(modeled, Decimal(0)) if modeled or not subset else None,
                    all_recorded_expected=sum(modeled, Decimal(0)) if not missing else None)

    with localcontext() as ctx:
        ctx.prec = 256
        total = subtotal(rows)
        by_turn = {t: subtotal([r for r in rows if r['turn'] == t]) for t in turns}
        by_unit = {u: subtotal([r for r in rows if r['unit_id'] == u]) for u in roster}
        by_target = {t: subtotal([r for r in rows if r['target_id']==t]) for t in sorted({r['target_id'] for r in rows} | set(state['enemy_survival_states']))}
        for target, group in by_target.items():
            recorded = [r for r in rows if r['target_id']==target]
            observed = [r['enemy_hit_observation'] for r in recorded if 'enemy_hit_observation' in r]
            group['linked_state_observations'] = dict(count=len(observed), recorded_hit_count=len(recorded),
                hp_lost=sum((r['observed_hp_lost'] for r in observed), Decimal(0)) if observed else None,
                shield_consumed=sum((r['observed_shield_consumed'] for r in observed), Decimal(0)) if observed else None,
                observed_kill=any(r['observed_killed'] for r in observed),
                missing_hit_occurrences=[r['occurrence'] for r in recorded if 'enemy_hit_observation' not in r])
        reflected = sum((s['nominal_totals']['reflected_fixed_damage']
                         for s in state['team_dynamic_remolding_states'].values()), Decimal(0))
        if total['categories']['engine_hit']['expected_subtotal'] != state['expected_total']['after']:
            raise RuntimeError('피해 원장과 기존 기대 피해 불일치')
    flags = []
    if state.get('makiatto_direct_comparisons'):
        flags.append('makiatto_direct_research_excluded')
    if state.get('alva_ally_ice_comparisons'):
        flags.append('alva_ally_ice_research_excluded')
    if state.get('unmodeled_lainie_hit_occurrences'):
        flags.append('unmodeled_direct_damage')
    if state.get('unmodeled_mirage_hit_occurrences'):
        flags.append('unmodeled_mirage_damage')
    if state.get('unmodeled_persona_hit_occurrences'):
        flags.append('unmodeled_persona_damage')
    if (any('replacement_reference' in r for r in rows)
            or any('replacement' in r for r in state['team_resource_casts'].values())):
        flags.append('replacement_skill_partial_component')
    if any('callback_effect_receipt' in r for r in rows):
        flags.append('callback_effects_partial_component')
    if any('followup_state_receipt' in r for r in rows):
        flags.append('followup_state_observation_not_predicted')
    if state['enemy_hit_receipts'] or any(r['event']=='enemy_state_observed' for r in state['trace']):
        flags.append('enemy_state_observation_not_predicted')
    if state['status_callback_forecasts']:
        flags.append('predicted_status_activation_not_observed')
    if _pending(state):
        flags.append('pending_followup')
    if total['missing_occurrences']:
        flags.append('missing_observed_damage')
    if state['vector_nominal_fixed_total']:
        flags.append('vector_nominal_fixed_excluded')
    if any(r['event'] == 'klukai_cast_result' and r['hit_count'] for r in scenario['events']):
        flags.append('klukai_parent_damage_excluded')
    if reflected:
        flags.append('remolding_reflection_excluded')
    partial_keys = {u:list(row['unmodeled_key_ids']) for u,row in state['team_key_loadouts'].items() if row['unmodeled_key_ids']}
    excluded_equipment = [dict(occurrence=r['sequence_occurrence'], effects=r['equipment_receipt']['excluded_active_effects'])
                          for r in state['hits'] if r.get('equipment_receipt',{}).get('excluded_active_effects')]
    if partial_keys:
        flags.append('partial_key_rules_present')
    if excluded_equipment:
        flags.append('excluded_active_equipment_effects')
    # No claim that the declared replay enumerates every in-game effect.
    return dict(revision=state['revision'], model=state['model'], members=list(roster.values()), turns=turns,
                hits=rows, total=total, by_turn=by_turn, by_unit=by_unit, by_target=by_target, coverage_flags=flags,
                enemy_survival_states=state['enemy_survival_states'], enemy_hit_receipts=state['enemy_hit_receipts'],
                resource_checkpoints=resource_checkpoints(state['trace']),
                status_callback_forecasts=state['status_callback_forecasts'],
                predicted_status_damage_summary=state['predicted_status_damage_summary'],
                nominal_excluded=dict(vector_fixed=state['vector_nominal_fixed_total'], remolding_reflection=reflected),
                partial_key_rules=partial_keys, excluded_active_equipment=excluded_equipment,
                critical_only_hypothesis={
                    'engine_hits': critical_only_hypothesis([r for r in rows if r['kind']=='engine_hit']),
                    'all_recorded': critical_only_hypothesis(rows)},
                full_battle_confirmed=False,
                scope='All explicitly replayed damage components, credited to attacker or summon owner; engine hits include integrated support attacks. Nominal damage, missing attacks and unmodeled triggers are not full battle damage.')
