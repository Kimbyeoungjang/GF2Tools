"""Normalize validated team and pair replays without merging battle clocks.

The normalizer never invents damage or modifies the predictive ledger.
"""
from fractions import Fraction

from .damage_ledger import _ledger_from_replay
from .receipts import _int, _shape
from .team_observed_pair import _totals, replay_observed_pair_ledger
from .team_sequence import replay_team_sequence, _replay_team_sequence
from .team_observed_context import sequence_context, context_signature, _freeze
from .team_observed_springfield import springfield_report
from .team_observed_water import water_report
from .team_observed_klukai import klukai_report
from .acid_formula_comparison import summarize_formula_comparisons
from .acid_stacking_research import summarize_stacking, summarize_model_distinction
from .acid_special_research import summarize_special_damage
from .observed_support import scalar_projection, alva_candidate, summarize_support


def _exact(value):
    return None if value is None else str(Fraction(value))


def _comparison(rows):
    # Only compare offered damage to expectations; applied damage is capped.
    # Expected damage is a probability-weighted value, not a hit prediction.
    matched = [r for r in rows if r['exact_expected_damage'] is not None
               and r['exact_observed_offered'] is not None]
    expected = sum((Fraction(r['exact_expected_damage']) for r in matched), Fraction())
    offered = sum((Fraction(r['exact_observed_offered']) for r in matched), Fraction())
    return dict(matched_count=len(matched), recorded_count=len(rows),
                missing_expected_count=sum(r['exact_expected_damage'] is None for r in rows),
                missing_offered_count=sum(r['exact_observed_offered'] is None for r in rows),
                exact_matched_expected=_exact(expected) if matched else None,
                exact_matched_offered=_exact(offered) if matched else None,
                exact_matched_offered_minus_expected=_exact(offered-expected) if matched else None,
                all_recorded_matched=bool(rows) and len(matched)==len(rows),
                formula_accuracy_confirmed=False, scope='Descriptive expectation difference only; not a deterministic hit error.')


def _combined(rows, transitions):
    values = [r['exact_applied_damage'] for r in rows] + [r['exact_applied_damage'] for r in transitions]
    known = [Fraction(v) for v in values if v is not None]
    return dict(record_count=len(values), known_count=len(known), missing_count=len(values)-len(known),
                exact_known_subtotal=_exact(sum(known)) if known else None,
                exact_all_recorded=_exact(sum(known)) if values and len(known)==len(values) else None)


def _groups(members, turns, targets, rows, transitions):
    def group(hits, extra):
        return dict(hits=_totals(hits), non_hit_damage=extra,
                    applied_damage_including_transitions=_combined(hits, extra),
                    expectation_comparison=_comparison(hits))
    def select(key, value):
        return group([r for r in rows if r[key]==value], [r for r in transitions if r[key]==value])
    return dict(total=group(rows, transitions),
                by_unit={m['unit_id']:select('unit_id', m['unit_id']) for m in members},
                by_turn={t:select('turn',t) for t in turns},
                by_target={t:select('target_id',t) for t in targets})


def _sequence_report(revision, scenario, external_water=None):
    if external_water is None:
        state = replay_team_sequence(revision=revision, _observed_context=True, **scenario)
    else:
        state = _replay_team_sequence(revision=revision, _observed_context=True, external_water=external_water, **scenario)
    ledger = _ledger_from_replay(scenario, state)
    rows = []
    trace_events = {r['occurrence']:r['event'] for r in state['trace']}
    direct = {r['sequence_occurrence']:r for r in state['hits']}
    for hit in ledger['hits']:
        receipt = hit.get('enemy_hit_observation')
        hp = receipt['observed_hp_lost'] if receipt else None
        shield = receipt['observed_shield_consumed'] if receipt else None
        offered = receipt.get('observed_damage_offered') if receipt else None
        rows.append(dict(turn=hit['turn'], occurrence=hit['occurrence'], source_occurrence=hit['occurrence'], hit_index=1,
                         unit_id=hit['unit_id'], target_id=hit['target_id'], skill_id=hit['skill_id'], event=hit['event'] if 'event' in hit else trace_events[hit['occurrence']],
                         kind=hit['kind'], hit_status='observed' if receipt else 'unconfirmed',
                         exact_hp_lost=_exact(hp), exact_shield_consumed=_exact(shield),
                         exact_applied_damage=_exact(Fraction(hp)+Fraction(shield)) if receipt else None,
                         exact_observed_offered=_exact(offered), target_continuity_confirmed=receipt is not None,
                         exact_expected_damage=_exact(hit['expected_damage']),
                         exact_normal_hit=_exact(hit['normal_hit']), exact_critical_hit=_exact(hit['critical_hit']),
                         conditional_critical=hit['conditional_critical'], research_comparison=hit.get('research_comparison'),
                         hypothetical_source_multi=False))
        source = direct.get(hit['occurrence'])
        rows[-1]['scalar_projection'] = scalar_projection(rows[-1], source if source is not None else hit.get('buff_projection'), callback=source is None)
        rows[-1]['alva_support_candidate'] = alva_candidate(hit.get('alva_ally_ice_projection'))
    # A chain damage transition is actual loss, but not a physical hit or trigger.
    transitions = []
    turn = None
    for row in state['trace']:
        if row['event']=='confirmed_turn_start':
            turn=row['turn']
        if 'chain_damage_change' in row:
            c=row['chain_damage_change']
            transitions.append(dict(turn=turn, occurrence=c['occurrence'], unit_id=c['unit_id'], target_id=c['target_id'],
                                    kind='observed_chain_damage_transition', exact_hp_lost=_exact(c['observed_hp_lost']),
                                    exact_shield_consumed=_exact(c['observed_shield_consumed']),
                                    exact_applied_damage=_exact(Fraction(c['observed_hp_lost'])+Fraction(c['observed_shield_consumed'])),
                                    direct_hit_confirmed=False))
    flags = list(ledger['coverage_flags']) + ['manual_observation_only', 'partial_combat_coverage']
    if any(r['exact_applied_damage'] is None for r in rows):
        flags.append('missing_applied_damage')
    if any(r['exact_observed_offered'] is None for r in rows):
        flags.append('missing_offered_damage')
    survival = {}
    for m in ledger['members']:
        unit=m['unit_id']
        damage=[r for r in state['trace'] if r.get('unit_id')==unit and r['event'] in ('ally_damage_observed','ally_shield_instances_damage')]
        survival[unit]=dict(recorded_survival_hits=len(damage),
            exact_known_hp_lost=_exact(sum(Fraction(r['observed_hp_lost']) for r in damage)) if damage else None,
            exact_known_shield_lost=_exact(sum(Fraction(r['observed_shield_consumed']) for r in damage)) if damage else None,
            final_survival=state['ally_survival_states'].get(unit), final_stability=state['stability_states'].get(unit))
    context = sequence_context(state, rows + transitions)
    return dict(observed_context=context, source_model=ledger['model'], members=ledger['members'], turns=ledger['turns'], hits=rows,
                non_hit_damage=transitions, quarantined=False, excluded_hypothetical_hits=[], coverage_flags=flags,
                enemy_survival_states=ledger['enemy_survival_states'], ally_survival_by_unit=survival,
                support_observations=dict(shields=state['team_shield_receipts'], heals=state['team_heal_receipts'],
                    shield_instances=state.get('shield_instance_ledger'), chain_transitions=state['chain_transition_observations']),
                resource_by_unit={m['unit_id']:dict(dedicated=state['team_resource_states'].get(m['unit_id']),
                    tololo=state['tololo_states'].get(m['unit_id']), qiongjiu=state['qiongjiu_states'].get(m['unit_id'])) for m in ledger['members']})


def _pair_report(revision, scenario):
    raw = replay_observed_pair_ledger(revision=revision, observed_pair=scenario)
    return dict(observed_context=raw['observed_context'], source_model=raw['model'], members=raw['members'], turns=raw['turns'],
                hits=[dict(r, exact_expected_damage=None, exact_normal_hit=None, exact_critical_hit=None,
                           conditional_critical=None) for r in raw['hits']], non_hit_damage=[],
                quarantined=raw['hypothetical_replay'], excluded_hypothetical_hits=raw['excluded_hypothetical_hits'],
                coverage_flags=raw['coverage_flags'] + ([] if raw['observed_context']['available'] else ['pre_event_context_unavailable']), enemy_survival_states=raw['enemy_survival_states'],
                ally_survival_by_unit=raw['ally_survival_by_unit'], resource_by_unit=raw['resource_by_unit'],
                support_observations=dict(shields=raw['shield_conversion_observations'],
                    shield_support_by_recipient=raw['shield_support_by_recipient'], thorn=raw['thorn_conversion_observations'],
                    ally_hit_resolutions=raw['ally_hit_resolutions']))


def _water_link_signature(report):
    if report['source_model'] != 'springfield_tololo_shared_observed':
        return None
    positions = {h['occurrence']: i for i,h in enumerate(report['hits']) if h['event']=='tololo_attack'}
    links = tuple((i, positions[h['talis_trigger_link']['trigger_occurrence']]) for i,h in enumerate(report['hits']) if 'talis_trigger_link' in h)
    comparisons = tuple((i, _freeze({k:v['exact_applied_percent'] for k,v in h['springfield_support_candidate']['models'].items()}))
                        for i,h in enumerate(report['hits']) if 'springfield_support_candidate' in h)
    positions_by_hit = {(h['occurrence'],h['target_id']):i for i,h in enumerate(report['hits'])}
    stack_links = tuple((positions_by_hit[(x['trigger_occurrence'],x['target_id'])], x['stacks_before'], x['stacks_after'])
                        for x in report['support_observations'].get('tololo_water_stack_links', []))
    water = tuple((i, _freeze(h['springfield_water_candidate']['conditions'])) for i,h in enumerate(report['hits']) if 'springfield_water_candidate' in h)
    leap = tuple((i, key, _freeze({k:v for k,v in h[key]['detail'].items() if k not in ('cast_id','hit_id','source_unit_id')}))
                 for i,h in enumerate(report['hits']) for key in ('tololo_leap_gain_candidate','tololo_leap_cooldown_candidate') if key in h)
    summon = tuple((i,_freeze([{k:v for k,v in x.items() if k not in ('occurrence','trigger_occurrence','exact_candidate_error')} for x in h.get('springfield_summon_support_links',[])])) for i,h in enumerate(report['hits']) if 'springfield_summon_support_links' in h)
    cooldown = report['support_observations'].get('tololo_cooldown_clock')
    cooldown_path = None if cooldown is None else _freeze(dict(initial=cooldown['initial'],events=[{k:v for k,v in e.items() if k!='occurrence'} for e in cooldown['events']]))
    return links, comparisons, stack_links, water, leap, tuple(_freeze(h.get('tololo_starlight_candidate')) for h in report['hits']), summon, cooldown_path


def _klukai_ally_signature(report):
    indices = {h['occurrence']:i for i,h in enumerate(report['hits'])}
    support = report['support_observations']
    return (tuple((indices[a['anchor_occurrence']],indices.get(a['trigger_occurrence']),a['hit_list_complete']) for a in support.get('ally_attacks',[])),
            tuple((indices[e['source_occurrence']],e['trigger']) for e in support.get('ally_effect_links',[])))


def _mechty_signature(row):
    c = row.get('mechty_candidate')
    return None if c is None else _freeze({k:v for k,v in c.items() if k not in ('bonus_source','fixed_losses')})


def _mechty_links(report):
    indices = {h['occurrence']:i for i,h in enumerate(report['hits'])}
    transitions = {h['occurrence']:i for i,h in enumerate(report['non_hit_damage'])}
    return tuple((indices[a['anchor_occurrence']],indices.get(c['bonus_source']),tuple(transitions[n] for n in c['fixed_losses']))
                 for a in report['support_observations'].get('ally_attacks',[]) if (c:=a.get('mechty_candidate')) is not None)


def _mechty_cycle_signature(report):
    c=report['support_observations'].get('mechty_cycle')
    if c is None: return None
    # Healing observations are outcomes, not cohort conditions. Keep nominal
    # bases and recipients, not measured post-heal HP or rounding error.
    indices={e['occurrence']:i for i,e in enumerate(c['events'])}
    events=[]
    for e in c['events']:
        detail=dict(e['detail'])
        if 'action_occurrence' in detail:
            detail['action_occurrence']=indices[detail['action_occurrence']]
        events.append(dict(e,detail=detail))
    transitions={t['occurrence']:i for i,t in enumerate(report['non_hit_damage'])}
    links=tuple((transitions[n],indices[d['action_occurrence']],indices[d['receipt_occurrence']],d['attack_index'])
                for n,d in sorted(c.get('leap_damage_links',{}).items()))
    return _freeze(dict(initial=c['initial'],events=[{k:v for k,v in e.items() if k!='occurrence'} for e in events],leap_links=links,
                        heals=[{k:h[k] for k in ('recipient_id','source_unit_id','source_kind','max_hp','hp_before','stability_cap','stability_before','exact_nominal_hp','nominal_stability')} for h in c['heals']]))


def _mechty_buff_signature(report):
    b = report['support_observations'].get('mechty_buffs')
    if b is None:
        return None
    # Normalize lineage by position in the shared event clock, not raw IDs.
    positions = {e['occurrence']:i for i,e in enumerate(report['observed_context']['checkpoints'])}
    events = []
    for e in b['events']:
        detail = dict(e['detail'])
        for key in ('source_occurrence','attack_occurrence'):
            if key in detail:
                detail[key] = positions[detail[key]]
        events.append(dict({k:v for k,v in e.items() if k not in ('occurrence','detail')},detail=detail))
    return _freeze(dict(events=events,final=b['final']))

def _special_signature(report):
    special = report['support_observations'].get('special_damage_research')
    if special is None:
        return None
    return _freeze([dict(kind=r['kind'], bases={n:m['exact_nominal_basis'] for n,m in r['models'].items()},
        source={k:v for k,v in r['source'].items() if k not in ('source_id','source_occurrence','action_occurrence')}) for r in special['rows']])


def _signature(report):
    # A matching path is NOT proof of matching gear, buffs, or battle protocol.
    return (report['source_model'], _special_signature(report), tuple(sorted((m['unit_id'],m['doll_id'],m['rank']) for m in report['members'])),
            tuple(report['turns']), tuple((r['turn'],r['unit_id'],r['target_id'],r['skill_id'],r['event'],
                r['kind'],r['exact_expected_damage'],r['exact_normal_hit'],r['exact_critical_hit'],r['conditional_critical'], _freeze(r.get('scalar_projection')),
                _freeze(r.get('alva_support_candidate')), _freeze(r.get('klukai_hit_conditions')), _freeze(r.get('klukai_ally_conditions')), _freeze(r.get('peritya_candidate')), _freeze(r.get('acid_attack_buffs')), _freeze(r.get('acid_target_context')), _freeze(r.get('acid_element_context')), _freeze((r.get('acid_formula_comparison') or {}).get('inputs')), _freeze((r.get('acid_stacking_research') or {}).get('inputs')), _mechty_signature(r),
                (r.get('research_comparison') or {}).get('exact_nominal_damage_basis') if report['source_model'] in ('springfield_cycle_observed','springfield_tololo_shared_observed','klukai_unified_observed') else None) for r in report['hits']),
            tuple((r['turn'],r['unit_id'],r['target_id'],r['kind'],
                (r.get('research_comparison') or {}).get('exact_nominal_damage_basis') if report['source_model'] in ('springfield_cycle_observed','springfield_tololo_shared_observed','klukai_unified_observed') else None) for r in report['non_hit_damage']), context_signature(report), _water_link_signature(report), _klukai_ally_signature(report), _mechty_links(report), _mechty_cycle_signature(report), _mechty_buff_signature(report),
            tuple(_freeze({k:v for k,v in r['detail'].items() if k not in ('recast_of','action_id')}) for r in report['support_observations'].get('cast_observations',[])))


def _cohort(runs):
    def describe(metric):
        vals=[Fraction(v) for r in runs if (v:=metric(r)) is not None]
        return dict(complete_run_count=len(vals), missing_run_count=len(runs)-len(vals),
                    exact_mean=_exact(sum(vals)/len(vals)) if vals else None,
                    exact_min=_exact(min(vals)) if vals else None, exact_max=_exact(max(vals)) if vals else None)
    vals=[Fraction(v) for r in runs if (v:=r['total']['applied_damage_including_transitions']['exact_all_recorded']) is not None]
    mean=sum(vals)/len(vals) if vals else None
    variance=sum((v-mean)**2 for v in vals)/(len(vals)-1) if len(vals)>1 else None
    dispersion=dict(complete_run_count=len(vals), exact_sample_variance=_exact(variance),
                    scope='Descriptive sample variance across independent complete recorded runs; not uncertainty of the game formula.')
    formula_rows = [h['acid_formula_comparison'] for r in runs for h in r['hits']
                    if h.get('acid_formula_comparison', {}).get('status') == 'community_research_only']
    stacking_rows = [h['acid_stacking_research'] for r in runs for h in r['hits']
                     if h.get('acid_stacking_research', {}).get('status') == 'stacking_hypotheses_only']
    special_rows = [row for r in runs for row in r['support_observations'].get('special_damage_research', {}).get('rows', [])]
    return dict(**(dict(acid_special_damage=summarize_special_damage(special_rows)) if special_rows else {}),
                **(dict(acid_formula_comparison=summarize_formula_comparisons(formula_rows)) if formula_rows else {}),
                **(dict(acid_stacking_research=summarize_stacking(stacking_rows),
                        acid_stacking_model_distinction=summarize_model_distinction(stacking_rows)) if stacking_rows else {}),
                applied_damage_dispersion=dispersion, cohort_id=runs[0]['cohort_id'], run_ids=[r['run_id'] for r in runs], run_count=len(runs),
                applied_damage=describe(lambda r:r['total']['applied_damage_including_transitions']['exact_all_recorded']),
                offered_damage=describe(lambda r:r['total']['hits']['offered_damage']['exact_all_recorded']),
                matched_expectation_difference=describe(lambda r:r['total']['expectation_comparison']['exact_matched_offered_minus_expected']
                    if r['total']['expectation_comparison']['all_recorded_matched'] else None),
                by_unit={m['unit_id']:describe(lambda r,u=m['unit_id']:r['by_unit'][u]['applied_damage_including_transitions']['exact_all_recorded']) for m in runs[0]['members']},
                same_battle_conditions_confirmed=False,
                pre_event_context_compared=runs[0]['observed_context']['available'])


def replay_observed_team_ledger(*, revision, observed_team):
    """New opt-in path, independent validated runs (not stitched battle segments)."""
    _shape(observed_team, ('runs',))
    runs=observed_team['runs']
    if type(runs) is not list or not 1<=len(runs)<=32:
        raise ValueError('독립 제대 실험 1~32개 필요')
    reports, ids, groups = [], set(), {}
    for run in runs:
        _shape(run, ('run_id','cohort_id','mode','scenario'))
        cohort_id=_int(run['cohort_id'],1,1000000,'실험 조건 그룹 ID')
        rid=_int(run['run_id'],1,1000000,'실험 ID')
        if rid in ids:
            raise ValueError('실험 ID 중복')
        ids.add(rid)
        scenario=run['scenario']
        if run['mode']=='sequence':
            required=('members','model','tololo_initial','events')
            _shape(scenario, required+tuple(k for k in ('formula_observations','record_observations') if isinstance(scenario,dict) and k in scenario))
            report=_sequence_report(revision,scenario)
        elif run['mode']=='pair':
            report=_pair_report(revision,scenario)
        elif run['mode']=='springfield':
            report=springfield_report(revision,scenario)
        elif run['mode']=='springfield_tololo':
            report=water_report(revision,scenario,_sequence_report)
        elif run['mode']=='klukai':
            report=klukai_report(revision,scenario)
        else:
            raise ValueError('지원되는 제대 관측 모드 필요')
        targets=sorted(set(report['enemy_survival_states']) | {r['target_id'] for r in report['hits']+report['non_hit_damage']})
        report.update(run_id=rid, cohort_id=cohort_id, support_projection_summary=summarize_support(report['hits']), **_groups(report['members'], report['turns'], targets, report['hits'], report['non_hit_damage']))
        reports.append(report)
        if not report['quarantined'] and 'pending_followup' not in report['coverage_flags']:
            groups.setdefault((cohort_id,_signature(report)),[]).append(report)
    return dict(revision=revision, model='observed_team_common', runs=reports,
                path_cohorts=[_cohort(g) for g in groups.values()], quarantined_run_ids=[r['run_id'] for r in reports if r['quarantined']],
                pending_run_ids=[r['run_id'] for r in reports if 'pending_followup' in r['coverage_flags']],
                full_battle_confirmed=False, damage_scoring=False, automatic_activation=False,
                scope='Independent replays, grouped by declared cohort, recorded roster, ordered hit path, modeled values and available pre-event resource/buff context only; shared clocks only in explicitly joined modes, no automatic effect attribution, matched battle conditions or optimizer score.')
