"""Adapt the explicit Klukai clock to common independent-run reporting."""
from fractions import Fraction

from .active_buffs import replay_team_buffs
from .mechanics import resolve_doll_mechanics
from .receipts import _int, _shape
from .team_klukai_allies import ally_attack_links
from .mechty_cycle import cycle_events, replay_cycle
from .mechty_buffs import buff_events, replay_buffs
from .acid_attack_buffs import attach_attack_buffs
from .acid_target_context import attach_target_context
from .acid_element_context import attach_element_context
from .acid_formula_comparison import attach_formula_comparisons
from .acid_stacking_research import attach_stacking_research
from .acid_special_research import special_damage_report
from .acid_experiment_design import design_stacking_experiments


def _hit(provider, turn, n, index, event, skill, detail, basis, checkpoint):
    return dict(turn=turn,occurrence=n,source_occurrence=n,hit_index=index,unit_id=provider,
                target_id=detail['target_id'],skill_id=skill,event=event,kind='klukai_observed_hit',
                hit_status='observed',exact_hp_lost=detail['exact_hp_lost'],exact_shield_consumed=detail['exact_shield_consumed'],
                exact_applied_damage=detail['exact_applied_damage'],exact_observed_offered=detail['exact_observed_offered'],
                target_continuity_confirmed=True,exact_expected_damage=None,exact_normal_hit=None,exact_critical_hit=None,
                conditional_critical=None,hypothetical_source_multi=False,scalar_projection=None,alva_support_candidate=None,
                pre_event_context_occurrence=checkpoint,
                research_comparison=dict(exact_nominal_damage_basis=basis.get('exact_basis'),exact_permille=basis.get('exact_permille'),
                    exact_damage_basis_error=basis.get('exact_error'),final_damage_formula_confirmed=False))


def klukai_report(revision, scenario):
    _shape(scenario, ('rank','provider_id','members','state','event_turns')+ tuple(k for k in ('ally_attacks','peritya_observations','mechty_observations','mechty_cycle_observations','mechty_buff_observations','attack_buff_observations','target_context_observations','element_context_observations','formula_comparison_observations','stacking_research_observations','special_damage_research','intermediate_rounding_research') if k in scenario))
    if 'special_damage_research' in scenario and scenario['special_damage_research'] is not True:
        raise ValueError('특수 피해 연구 명시적 활성화 필요')
    if 'intermediate_rounding_research' in scenario and (scenario['intermediate_rounding_research'] is not True or 'stacking_research_observations' not in scenario):
        raise ValueError('중간 반올림 연구에는 중첩 관측과 명시적 활성화 필요')
    rank, provider, members, state = scenario['rank'],scenario['provider_id'],scenario['members'],scenario['state']
    replay_team_buffs(revision=revision,members=members,summation_model='assume_additive',events=[])
    roster = {m['unit_id']:m for m in members}
    provider = _int(provider,1,1000000,'부여자 ID')
    if provider not in roster or roster[provider]['doll_id']!=1052 or roster[provider]['rank']!=rank:
        raise ValueError('클루카이 명단 불일치')
    result = resolve_doll_mechanics(revision=revision,doll_id=1052,rank=rank,mechanic='klukai_key_cycle_observations',state=state)['result']
    chain = result['chain']
    if 'passive_initial' not in state['chain']:
        raise ValueError('통합 산성 원장 필요')
    cycle_units, cycle_rows = cycle_events(scenario, roster)
    buff_rows = buff_events(scenario)
    events = sorted(chain['events']+result['events']+cycle_rows+buff_rows,key=lambda r:r['occurrence'])
    if len({r['occurrence'] for r in events})!=len(events):
        raise ValueError('공통 원장 발생 번호 중복')
    turns = scenario['event_turns']
    if type(turns) is not list or len(turns)!=len(events):
        raise ValueError('전체 관측의 턴 연결 필요')
    last = 0
    for item,row in zip(turns,events):
        _shape(item, ('occurrence','turn'))
        if _int(item['occurrence'],1,1000000,'발생 번호')!=row['occurrence']:
            raise ValueError('관측 발생 번호 불일치')
        last = _int(item['turn'],max(1,last),1000000,'턴')
        if 'turn' in row and row['turn']!=last:
            raise ValueError('기존 키 원장 턴 불일치')
    turn_by_occurrence = {r['occurrence']:r['turn'] for r in turns}
    allies = ally_attack_links(scenario,roster,provider,chain,result['events'],turn_by_occurrence)
    mechty_cycle = replay_cycle(cycle_units,cycle_rows,allies,turn_by_occurrence,roster,{t['target_id'] for t in state['chain']['targets']},chain['events'])
    buff_enabled = 'mechty_buff_observations' in scenario
    if buff_enabled and not cycle_units:
        raise ValueError('미슈티 사이클 설정 필요')
    direct_actors = {r['occurrence']:provider for r in chain['events'] if r['event'] in ('direct_attack','precision_attack','basic_attack')}
    direct_actors.update({n:a['unit_id'] for n,a in allies['losses'].items()})
    buff_report = replay_buffs(buff_rows,mechty_cycle,roster,turn_by_occurrence,direct_actors) if buff_enabled else None
    active_buffs = []
    mechty_state = mechty_cycle['initial']
    for row in chain['events']:
        kind,d,n = row['event'],row['detail'],row['occurrence']
        source = None
        if kind in ('tusk_attack','zeal_gain','ally_zeal_gain','acid_grant'):
            source = d['source_occurrence']
        elif kind=='acid_tick' and d['trigger']=='fieldwide':
            source = d['source_id']
        elif kind=='burst' and d['trigger']=='forced' and d['skill_id'] in (10520403,10520413):
            source = d['source_id']
        if source is not None and turn_by_occurrence[source]!=turn_by_occurrence[n]:
            raise ValueError('동일 턴 공격 원인 필요')
    for link in result['linked_drift_direct_attacks']:
        if turn_by_occurrence[link['cast_occurrence']]!=turn_by_occurrence[link['attack_occurrence']]:
            raise ValueError('동일 턴 결전기 피해 필요')
    passive = dict(state['chain']['passive_initial'],targets={v['target_id']:dict(acid=v['acid_stacks'],toxic=v['toxic_active'],alive=True) for v in state['chain']['targets']})
    clock = dict(counter=state['initial_counter'],cooldown=state['initial_cooldown'],imprint_ready=False,recast_pending=False)
    keys = sorted(state['chain']['keys'])
    checkpoints = [dict(occurrence=0,turn=0,event='initial',resources=clock,active_buffs=[],klukai_effects=dict(passive=passive,keys=keys))]
    if cycle_units:
        checkpoints[0]['mechty_cycle'] = mechty_state
    hits, external, transitions = [], [], []
    for item,row in zip(turns,events):
        n, kind, d, turn = row['occurrence'],row['event'],row['detail'],item['turn']
        before = checkpoints[-1]['occurrence']
        entries = []
        if kind in ('direct_attack','basic_attack'):
            entries = [(kind,d['skill_id'],h,{}) for h in d['observed_hits']]
        elif kind=='precision_attack':
            entries = [('precision_'+h['phase'],d['skill_id'] if h['phase']=='primary' else d['child_skill_id'],h,h) for h in d['observed_hits']]
        elif kind=='acid_tick':
            entries = [(kind,None,d,d['leap_display_candidate'])]
        elif kind=='burst':
            entries = [('toxic_'+d['trigger'],None,h,h) for h in d['observed_hits']]
        elif kind=='tusk_attack':
            entries = [(kind,d['child_skill_id'],h,h) for h in d['hits']]
        elif kind=='external_loss':
            if n in allies['losses']:
                link = allies['losses'][n]
                hit = _hit(link['unit_id'],turn,n,1,'ally_'+link['attack_kind'],link['skill_id'],d,{},before)
                hit['kind'] = 'klukai_ally_observed_hit'
                hit['klukai_ally_conditions'] = dict(element=link['element'],attack_kind=link['attack_kind'],hit_list_complete=link['hit_list_complete'],
                                                     hit_count=len(link['loss_occurrences']),hit_index=link['loss_occurrences'].index(n)+1)
                if 'peritya_candidate' in link:
                    hit['peritya_candidate'] = link['peritya_candidate']
                if 'mechty_candidate' in link:
                    hit['mechty_candidate'] = link['mechty_candidate']
                hits.append(hit)
            elif n in allies['fixed']:
                f = allies['fixed'][n]
                transitions.append(dict(turn=turn,occurrence=n,unit_id=f['unit_id'],target_id=d['target_id'],kind='mechty_observed_fixed_damage',
                                        exact_hp_lost=d['exact_hp_lost'],exact_shield_consumed=d['exact_shield_consumed'],exact_applied_damage=d['exact_applied_damage'],
                                        exact_observed_offered=d['exact_observed_offered'],direct_hit_confirmed=False,pre_event_context_occurrence=before,research_comparison=f))
            elif n in mechty_cycle['leap_damage_links']:
                f=mechty_cycle['leap_damage_links'][n]
                # Attack described by the display path; no confirmed internal hit category.
                transitions.append(dict(turn=turn,occurrence=n,unit_id=f['unit_id'],target_id=d['target_id'],kind='mechty_leap_observed_damage',
                                        exact_hp_lost=d['exact_hp_lost'],exact_shield_consumed=d['exact_shield_consumed'],exact_applied_damage=d['exact_applied_damage'],
                                        exact_observed_offered=d['exact_observed_offered'],direct_hit_confirmed=False,pre_event_context_occurrence=before,research_comparison=f))
            else:
                external.append(dict(d,occurrence=n,turn=turn))
        for index,(event,skill,h,basis) in enumerate(entries,1):
            hit = _hit(provider,turn,n,index,event,skill,h,basis,before)
            hit['klukai_hit_conditions'] = {k:h[k] for k in ('acid_stacks_before','toxic_active_before','phase') if k in h}
            hits.append(hit)
        if 'passive_checkpoint_after' in row:
            passive = row['passive_checkpoint_after']
        if 'clock_after' in row:
            clock = row['clock_after']
        elif kind=='precision_attack':
            clock = dict(clock,cooldown=d['cooldown_after'])
        elif kind=='provider_death':
            clock = dict(clock,imprint_ready=False,recast_pending=False)
        if buff_enabled:
            active_buffs = buff_report['checkpoints'].get(n,active_buffs)
        checkpoints.append(dict(occurrence=n,turn=turn,event=kind,resources=clock,active_buffs=active_buffs,klukai_effects=dict(passive=passive,keys=keys)))
        if cycle_units:
            mechty_state = mechty_cycle['checkpoints'].get(n,mechty_state)
            checkpoints[-1]['mechty_cycle'] = mechty_state
    if sum(Fraction(h['exact_applied_damage']) for h in hits if h['unit_id']==provider)!=Fraction(chain['exact_own_observed_applied_total']):
        raise ValueError('클루카이 피해 집계 불일치')
    flags = ['manual_observation_only','partial_combat_coverage','klukai_ally_recorded_path' if allies['enabled'] else 'klukai_only_damage_path']
    if allies['enabled'] and (external or any(not a['hit_list_complete'] for a in allies['attacks'])):
        flags.append('ally_observation_incomplete')
    if any(a.get('peritya_candidate',{}).get('leap') and not a['peritya_candidate']['support_history_declared_complete'] for a in allies['attacks']):
        flags.append('peritya_support_history_incomplete')
    if allies['fixed_incomplete']:
        flags.append('mechty_fixed_damage_incomplete')
    if mechty_cycle['incomplete']:
        flags.append('mechty_extra_action_incomplete')
    if mechty_cycle['leap_incomplete']:
        flags.append('mechty_leap_observation_incomplete')
    if buff_enabled and buff_report['incomplete']:
        flags.append('mechty_buff_grant_observation_incomplete')
    attack_buff_report = None
    if 'attack_buff_observations' in scenario:
        attack_buff_report = attach_attack_buffs(scenario['attack_buff_observations'], hits, roster, keys, chain, result, checkpoints)
        if attack_buff_report['incomplete']:
            flags.append('acid_attack_buff_observation_incomplete')
    target_report = None
    if 'target_context_observations' in scenario:
        target_report = attach_target_context(scenario['target_context_observations'], hits, roster, provider, checkpoints)
        if target_report['incomplete']:
            flags.append('acid_target_context_incomplete')
    element_report = None
    if 'element_context_observations' in scenario:
        if target_report is None:
            raise ValueError('속성 관측에 적 상태 관측 필요')
        element_report = attach_element_context(scenario['element_context_observations'], hits)
        if element_report['incomplete']:
            flags.append('acid_element_context_incomplete')
    formula_report = None
    if 'formula_comparison_observations' in scenario:
        if element_report is None or target_report is None:
            raise ValueError('공식 비교에 적 상태 및 속성 관측 필요')
        formula_report = attach_formula_comparisons(scenario['formula_comparison_observations'], hits, target_report, element_report)
        if formula_report['incomplete']:
            flags.append('acid_formula_comparison_incomplete')
    stacking_report = None
    if 'stacking_research_observations' in scenario:
        if formula_report is None:
            raise ValueError('중첩 비교에 공식 관측 필요')
        stacking_report = attach_stacking_research(scenario['stacking_research_observations'], hits, checkpoints, roster, buff_report, scenario.get('intermediate_rounding_research', False))
        if stacking_report['incomplete']:
            flags.append('acid_stacking_research_incomplete')
    special_report = special_damage_report(hits, transitions, chain) if scenario.get('special_damage_research') else None
    if stacking_report is not None:
        stacking_report['experiment_design'] = design_stacking_experiments(hits)
    fieldwide = result['fieldwide_observation_comparison']
    if any(x['precast_acid_without_tick'] or x['precast_toxic_without_burst'] for x in fieldwide):
        flags.append('fieldwide_observation_incomplete')
    if any(r['event']=='precision_attack' and not r['detail']['candidate_completeness_confirmed'] for r in chain['events']):
        flags.append('precision_observation_incomplete')
    linked_casts = {x['cast_occurrence'] for x in result['linked_drift_direct_attacks'] if x['declared_hit_count_matches']}
    if any(r['event']=='drift_cast' and r['detail']['hit_count'] and r['occurrence'] not in linked_casts for r in result['events']):
        flags.append('drift_damage_observation_incomplete')
    if any(r['event']=='burst' and (r['detail']['missing_hit_ids'] or not r['detail']['candidate_list_declared_complete']) for r in chain['events']):
        flags.append('burst_observation_incomplete')
    if not chain['all_observed_deaths_resolved'] or result['pending_recast'] is not None or len(flags)>3:
        flags.append('pending_followup')
    return dict(source_model='klukai_unified_observed',members=members,turns=sorted({t['turn'] for t in turns}),hits=hits,non_hit_damage=transitions,
                quarantined=False,excluded_hypothetical_hits=[],coverage_flags=flags,enemy_survival_states=chain['targets'],
                ally_survival_by_unit={u:dict(provider_alive=chain['provider_alive'] if u==provider else None) for u in roster},
                resource_by_unit={u:dict(dedicated=clock if u==provider else mechty_cycle['final'].get(u)) for u in roster},
                full_squad_damage_confirmed=False,damage_coverage_by_unit={u:'klukai_recorded_path_only' if u==provider else 'ally_recorded_path_only' if any(h['unit_id']==u for h in hits) else 'not_tracked' for u in roster},
                support_observations=dict(fieldwide=fieldwide,external_losses=external,damage_credit_assigned=bool(allies['attacks']),
                    ally_attacks=allies['attacks'],ally_effect_links=allies['effects'],
                    **(dict(mechty_cycle={k:v for k,v in mechty_cycle.items() if k!='checkpoints'},heals=mechty_cycle['heals']) if cycle_units else {}),
                    **(dict(mechty_buffs={k:v for k,v in buff_report.items() if k!='checkpoints'}) if buff_enabled else {}),
                    **(dict(attack_buffs=attack_buff_report) if attack_buff_report is not None else {}),
                    **(dict(target_context=target_report) if target_report is not None else {}),
                    **(dict(element_context=element_report) if element_report is not None else {}),
                    **(dict(formula_comparison=formula_report) if formula_report is not None else {}),
                    **(dict(stacking_research=stacking_report) if stacking_report is not None else {}),
                    **(dict(special_damage_research=special_report) if special_report is not None else {}),
                    cast_observations=[r for r in result['events'] if r['event'] in ('drift_cast','imprint_attack')]),
                observed_context=dict(available=True,checkpoints=checkpoints,final_context_occurrence=checkpoints[-1]['occurrence'],
                    full_state_confirmed=False,automatic_tick=False,scope='Explicit joined Klukai event clock; intermediate precision effects and unobserved ally attacks not inferred.'))
