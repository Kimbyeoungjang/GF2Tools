"""Read-only team reporting from the validated Makiatto/Alva observation replay.

Unlike the predictive team ledger, this path reports actual observed losses and
conditional research comparisons. Never feed these totals to the optimizer.
"""
from fractions import Fraction

from .mechanics import resolve_doll_mechanics
from .makiatto_trials import _damage_sample
from .receipts import _shape
from .pair_observed_context import bind_pair_context
from .observed_support import alva_candidate


def _hit_rows(result):
    """Expand only physical hit observations, not casts or absorption receipts."""
    for row in result['observations']:
        kind = row['event']
        if kind in ('alva_echo', 'alva_ultimate_multi'):
            key = 'echo' if kind == 'alva_echo' else 'ultimate_multi'
            for hit in row[key]['hits']:
                yield dict(event='alva_echo_hit' if kind == 'alva_echo' else kind,
                           occurrence=row['occurrence'], turn=row['turn'], **hit)
        else:
            yield row


def _attack_rows(result, state, rank):
    owner = state['owner_id']
    bridge = result.get('alva_bridge', {})
    provider = bridge.get('provider_id')
    indexed = {r['occurrence']: r for r in result['observations']}
    linked = {r['counter_occurrence'] for r in indexed.values() if r['event']=='alva_counter_damage'}
    linked.update(r['ambush_occurrence'] for r in indexed.values() if r['event']=='ambush_hit_confirmed')
    for row in _hit_rows(result):
        event = row['event']
        source = row['occurrence']
        hit_index = row.get('hit_index', 1)
        hypothetical = event == 'alva_ultimate_multi'
        damage, missed, pending = None, False, False
        if event == 'alva_counter_damage':
            source = row['counter_occurrence']
            hit = indexed[source]['counter']
            damage = row['damage']
        elif event == 'ambush_hit_confirmed':
            source = row['ambush_occurrence']
            hit = indexed[source]['ambush']
            damage = row.get('damage_observation')
            missed = not row['hit_observed']
        elif event in ('alva_counter', 'makiatto_ambush_observed'):
            if source in linked:
                continue
            hit = row['counter' if event == 'alva_counter' else 'ambush']
            pending = True
        elif event in ('chain_first_hit', 'chain_second_hit'):
            hit = row['chain_hit']
            missed = not hit['hit_observed']
            projection = hit.get('alva_ally_ice_projection', {})
            damage = dict(hp_lost=hit['observed_hp_lost'], shield_consumed=hit['observed_shield_consumed'],
                          observed_damage_offered=projection.get('observed_damage_offered'))
        elif event in ('alva_ultimate', 'alva_ultimate_multi', 'alva_echo_hit', 'alva_direct_attack', 'alva_thorn_break_attack'):
            hit = row.get('ultimate', row.get('attack', row.get('thorn')))
            damage = hit['damage_observation']
        elif event == 'ice' and row.get('ice_receipt', {}).get('event') == 'pro_hit':
            hit = row['ice_receipt']
            damage = row.get('pro_damage_observation', dict(observed_damage_offered=hit['damage_offered']))
            event = 'pro_hit'
        elif event == 'imprint' and row.get('receipt', {}).get('event') == 'attack':
            hit = row['receipt']
            missed = not hit['hit']
            event = 'imprint_attack'
        else:
            continue
        unit = provider if event.startswith('alva_') else owner
        receipt = row.get('target_receipt')
        if receipt is not None:
            hp, shield = receipt['hp_lost'], receipt['shield_consumed']
        elif missed:
            hp, shield = 0, 0
        else:
            hp, shield = (damage or {}).get('hp_lost'), (damage or {}).get('shield_consumed')
        offered = (damage or {}).get('observed_damage_offered')
        sample = _damage_sample(row, indexed, 1, rank, state['key_ids'], bridge.get('provider_rank'))
        comparison = None if sample is None else dict(status=sample['status'], predictions=sample['predictions'],
                                                      critical_observed=sample['critical_observed'])
        yield dict(turn=row['turn'], occurrence=row['occurrence'], source_occurrence=source,
                   hit_index=hit_index, unit_id=unit, target_id=hit['target_id'], skill_id=hit['skill_id'],
                   event=event, kind='observed_pair_hit', hit_status='unconfirmed' if pending else 'missed' if missed else 'observed',
                   exact_hp_lost=None if hp is None else str(Fraction(hp)),
                   exact_shield_consumed=None if shield is None else str(Fraction(shield)),
                   exact_applied_damage=None if hp is None or shield is None else str(Fraction(hp)+Fraction(shield)),
                   exact_observed_offered=None if offered is None else str(Fraction(offered)),
                   target_continuity_confirmed=receipt is not None, research_comparison=comparison,
                   hypothetical_source_multi=hypothetical, scalar_projection=None,
                   alva_support_candidate=alva_candidate(hit.get('alva_ally_ice_projection')))


def _totals(rows):
    """Missing values are not zero, and no hypothetical hits enter primary totals."""
    def metric(field):
        known = [Fraction(r[field]) for r in rows if r[field] is not None]
        missing = [dict(occurrence=r['occurrence'], hit_index=r['hit_index']) for r in rows if r[field] is None]
        return dict(known_count=len(known), missing_count=len(missing), missing_hits=missing,
                    exact_known_subtotal=str(sum(known)) if known else None,
                    exact_all_recorded=str(sum(known)) if rows and not missing else None)
    return dict(recorded_hit_count=len(rows), observed_hit_count=sum(r['hit_status']=='observed' for r in rows),
                missed_count=sum(r['hit_status']=='missed' for r in rows),
                unconfirmed_count=sum(r['hit_status']=='unconfirmed' for r in rows),
                continuity_count=sum(r['target_continuity_confirmed'] for r in rows),
                hp_lost=metric('exact_hp_lost'), shield_consumed=metric('exact_shield_consumed'),
                applied_damage=metric('exact_applied_damage'), offered_damage=metric('exact_observed_offered'))


def _survival_totals(result, members):
    out = {}
    for unit in members:
        uid = unit['unit_id']
        hits = [r['ally_survival'] for r in result['observations']
                if r['event']=='ally_stability_damage' and 'ally_survival' in r and r['ally_survival']['recipient_id']==uid]
        stable = [r['ally_stability'] for r in result['observations']
                  if r['event']=='ally_stability_damage' and r['ally_stability']['recipient_id']==uid]
        final = result.get('ally_survival_ledger', {}).get('recipients', {}).get(uid)
        out[uid] = dict(recorded_stability_hits=len(stable), recorded_survival_hits=len(hits),
                        exact_known_hp_lost=str(sum(r['hp_lost'] for r in hits)) if hits else None,
                        exact_known_shield_lost=str(sum(r['shield_lost'] for r in hits)) if hits else None,
                        exact_known_applied_damage=str(sum(r['applied_damage'] for r in hits)) if hits else None,
                        final_survival=final, final_stability=result.get('ally_stability_ledger', {}).get('recipients', {}).get(uid))
    return out


def replay_observed_pair_ledger(*, revision, observed_pair):
    """Explicit alternative input to the team damage ledger CLI, not a forecast."""
    _shape(observed_pair, ('rank','state'))
    rank, state = observed_pair['rank'], observed_pair['state']
    result = resolve_doll_mechanics(revision=revision, doll_id=1034, rank=rank,
                                    mechanic='makiatto_sequence_observations', state=state)['result']
    if (result['open_action_ids'] or result['pending_chain_first_hit'] is not None
            or result.get('vitals', {}).get('pending_cast_occurrence') is not None):
        raise ValueError('종료된 관측 전투 구간 필요')
    members = [dict(unit_id=state['owner_id'], doll_id=1034, rank=rank)]
    bridge = result.get('alva_bridge')
    if bridge:
        members.append(dict(unit_id=bridge['provider_id'], doll_id=1065, rank=bridge['provider_rank']))
    rows = list(_attack_rows(result, state, rank))
    # A hypothetical cast can change later resources, shields, and target state.
    # Quarantine the entire dependent replay, not just its multi-target hits.
    hypothetical = any(r['hypothetical_source_multi'] for r in rows)
    primary = [] if hypothetical else rows
    excluded = rows if hypothetical else []
    turns = [r['turn'] for r in result['observations'] if r['event']=='turn_start']
    targets = [] if hypothetical else sorted({r['target_id'] for r in primary} | set(result.get('target_ledger', {}).get('targets', {})))
    flags = ['manual_observation_only', 'partial_combat_coverage']
    if hypothetical:
        flags.append('hypothetical_multi_ultimate_excluded')
        flags.append('dependent_replay_quarantined')
    if any(r['exact_applied_damage'] is None for r in primary):
        flags.append('missing_applied_damage')
    if any(r['exact_observed_offered'] is None for r in primary):
        flags.append('missing_offered_damage')
    if any(not r['target_continuity_confirmed'] for r in primary):
        flags.append('untracked_target_continuity')
    if any(r['event']=='alva_thorn_break_attack' for r in primary):
        flags.append('thorn_final_formula_unconfirmed')
    conversions = []
    for row in result['observations']:
        if row['event']=='alva_shield_conversion':
            conversions.append(dict(occurrence=row['occurrence'], recipient_id=row.get('recipient_id', state['owner_id']),
                                    source='counter', comparison=row['conversion_comparison']))
        elif row['event']=='alva_ultimate':
            for c in row['ultimate']['conversions']:
                conversions.append(dict(occurrence=row['occurrence'], recipient_id=c['recipient_id'],
                                        source='ultimate', comparison=c['comparison']))
    support = {m['unit_id']: dict(conversion_count=sum(c['recipient_id']==m['unit_id'] for c in conversions),
                exact_observed_shield_gain=str(sum(Fraction(c['comparison']['exact_observed_delta']) for c in conversions
                    if c['recipient_id']==m['unit_id'])) if any(c['recipient_id']==m['unit_id'] for c in conversions) else None)
               for m in members}
    context = (dict(available=False, full_state_confirmed=False, reason='hypothetical_replay_quarantined')
               if hypothetical else bind_pair_context(result['observed_context'], primary))
    return dict(observed_context=context, revision=revision, model='observed_makiatto_alva_pair', members=members, turns=turns,
                hits=primary, total=_totals(primary),
                by_turn={t:_totals([r for r in primary if r['turn']==t]) for t in turns},
                by_unit={m['unit_id']:_totals([r for r in primary if r['unit_id']==m['unit_id']]) for m in members},
                by_target={t:_totals([r for r in primary if r['target_id']==t]) for t in targets},
                excluded_hypothetical_hits=excluded, excluded_hypothetical_total=_totals(excluded),
                ally_survival_by_unit={} if hypothetical else _survival_totals(result, members),
                enemy_survival_states={} if hypothetical else result.get('target_ledger', {}).get('targets', {}),
                shield_conversion_observations=[] if hypothetical else conversions,
                shield_support_by_recipient={} if hypothetical else support,
                thorn_conversion_observations=[] if hypothetical else [r for r in result['observations'] if r['event']=='alva_thorn_convert'],
                ally_hit_resolutions=[] if hypothetical else [dict(occurrence=r['occurrence'], **r['ally_hit_resolution'])
                    for r in result['observations'] if 'ally_hit_resolution' in r],
                resource_by_unit={} if hypothetical else {m['unit_id']: (result.get('vitals', {}).get('current_points')
                    if m['doll_id']==1034 else result.get('alva_bridge', {}).get('resource', {}).get('current_points')) for m in members},
                hypothetical_replay=hypothetical,
                coverage_flags=flags, automatic_activation=False, damage_scoring=False, full_battle_confirmed=False,
                scope='Observed losses and offered damage are distinct. Research predictions are hit-local only; no full-battle forecast, optimizer score, or automatic effect attribution. Hypothetical multi-target ultimate replays are quarantined in full.')
