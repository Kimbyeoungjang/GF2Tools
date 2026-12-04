"""Report a validated Springfield clock without promoting basis values to damage."""
from fractions import Fraction

from .active_buffs import replay_team_buffs
from .mechanics import resolve_doll_mechanics
from .receipts import _shape
from .springfield_talis import _id
from .springfield_overflow import _amount


def _receipt_index(receipts):
    if type(receipts) is not list or len(receipts) > 4096:
        raise ValueError('피해 관측 목록 오류')
    indexed = {}
    for r in receipts:
        _shape(r, ('occurrence','target_id','hp_lost','shield_consumed','damage_offered','isolated_observed'))
        key = (_id(r['occurrence']), _id(r['target_id']))
        if key in indexed or r['isolated_observed'] is not True:
            raise ValueError('중복 또는 비격리 피해 관측')
        hp = _amount(r['hp_lost'], '체력 손실')
        shield = _amount(r['shield_consumed'], '보호막 손실')
        offered = None if r['damage_offered'] is None else _amount(r['damage_offered'], '상한 전 피해')
        if offered is not None and offered < hp+shield:
            raise ValueError('상한 전 피해보다 실제 손실이 큼')
        indexed[key] = (hp, shield, offered)
    return indexed


def _context(state, result):
    provider = state['provider_id']
    resources = dict(points=state['initial_points'], point_cap=state['point_cap'], extra_action_pending=False)
    effects = dict(keys=result.get('key_ids', []), allies={str(a['id']):dict(hp=str(_amount(a['hp'],'체력')), max_hp=str(_amount(a['max_hp'],'최대 체력'))) for a in state['allies']},
                   stability=None,
                   friendship=[], overflow={}, talis=None, eagle=None, insight=False, imprint=False)
    # Initial stability is the actual input, never the first event's post-state.
    if 'ally_stability' in state:
        effects['stability'] = {str(a['recipient_id']):dict(value=a['before'], cap=a['cap']) for a in state['ally_stability']}
    return provider, resources, effects


def _hit(provider, turn, occurrence, index, target, event, skill, detail, receipt, offered=None):
    hp, shield, observed = receipt if receipt is not None else (None,None,None)
    if offered is not None:
        known = Fraction(offered)
        if (observed is not None and observed != known) or (hp is not None and hp+shield > known):
            raise ValueError('고정 피해 관측 불일치')
        observed = known
    return dict(turn=turn, occurrence=occurrence, source_occurrence=occurrence, hit_index=index,
                unit_id=provider, target_id=target, skill_id=skill, event=event, kind='springfield_observed_hit',
                hit_status='observed' if receipt is not None else 'unconfirmed',
                exact_hp_lost=None if hp is None else str(hp), exact_shield_consumed=None if shield is None else str(shield),
                exact_applied_damage=None if hp is None else str(hp+shield), exact_observed_offered=None if observed is None else str(observed),
                target_continuity_confirmed=False, exact_expected_damage=None, exact_normal_hit=None, exact_critical_hit=None,
                conditional_critical=None, hypothetical_source_multi=False, scalar_projection=None, alva_support_candidate=None,
                research_comparison=dict(exact_nominal_damage_basis=detail.get('exact_nominal_damage_basis',detail.get('exact_nominal_fixed_damage')),
                    exact_damage_basis_error=detail.get('exact_damage_basis_error'), nominal_stability_damage=detail.get('nominal_stability_damage'),
                    observed_stability_damage=detail.get('observed_stability_damage'), fixed_damage_error=detail.get('exact_error'),
                    final_damage_formula_confirmed=False))


def springfield_report(revision, scenario):
    _shape(scenario, ('rank','members','state','damage_receipts'))
    state, members, rank = scenario['state'], scenario['members'], scenario['rank']
    result = resolve_doll_mechanics(revision=revision,doll_id=1047,rank=rank,mechanic='springfield_cycle_observations',state=state)['result']
    replay_team_buffs(revision=revision,members=members,summation_model='assume_additive',events=[])
    roster = {m['unit_id']:m for m in members}
    provider, resources, effects = _context(state,result)
    if set(roster) != {a['id'] for a in state['allies']} or roster[provider]['doll_id'] != 1047 or roster[provider]['rank'] != rank:
        raise ValueError('스프링필드 원장과 제대 명단 불일치')
    indexed = _receipt_index(scenario['damage_receipts'])
    raw = {e['occurrence']:e for e in state['events']}
    hits, transitions, heals, comparisons, turns = [], [], [], [], []
    checkpoints = [dict(occurrence=0,turn=0,event='initial',resources=resources,active_buffs=[],springfield_effects=effects)]
    turn = 0
    friendship, overflow = set(), {}
    talis = None
    for row in result['observations']:
        n, kind = row['occurrence'], row['event']
        e = raw[n]
        before = checkpoints[-1]['occurrence']
        entries = []
        if kind == 'direct_skill':
            d = row['direct']
            entries = [(h,d['skill_id'],'springfield_direct',None) for h in d['hit_observations']]
            heals.extend(dict(h,occurrence=n,source_kind=kind) for h in d['heal_observations'])
        elif kind == 'talis':
            d = row['receipt']
            turn = d['turn']
            if d['event']=='turn_start':
                turns.append(turn)
            if d['event']=='attack':
                # Parent cast ID is not the actual child attack ID.
                entries = [(d,None,'talis_'+d['trigger'],None)]
                heals.append(dict(d,source_kind='talis_'+d['trigger']))
            elif d['event']=='retarget':
                entries = [(h,None,'talis_fixed_splash',h['exact_offered']) for h in d['splash_observations']]
            talis = dict(tracked_target_id=d['tracked_target_id'],turn_counts=d['turn_counts']) if d['active_instance_id'] is not None else None
        elif kind == 'eagle_peck':
            entries = [(row['eagle'],None,'eagle_peck',None)]
        elif kind == 'overflow':
            d = row['receipt']
            recipient = e['recipient_id']
            overflow[str(recipient)] = dict(models={k:v['exact_percent'] for k,v in d['models'].items()},observed_bonus=d['exact_observed_bonus_percent'])
            heals.append(dict(d,recipient_id=recipient,source_kind=kind,exact_overflow=d['exact_heal_overflow']))
        elif kind in ('talis_self_heal','friendship_expire'):
            heals.append(dict(occurrence=n,recipient_id=row.get('recipient_id',provider),source_kind=kind,
                              exact_hp_recovered=row['exact_hp_recovered'],exact_overflow=row['exact_overflow']))
        if kind=='friendship_grant':
            friendship.add(e['recipient_id'])
        elif kind=='friendship_expire':
            friendship.remove(e['recipient_id'])
        elif kind=='overflow_grant':
            overflow[str(e['recipient_id'])] = None
        elif kind=='overflow_remove':
            del overflow[str(e['recipient_id'])]
        if kind=='overflow_damage':
            d = row['overflow_damage']
            comparisons.append(dict(d,occurrence=n,recipient_doll_id=roster[d['recipient_id']]['doll_id']))
        elif kind=='eagle_summon_bonus':
            comparisons.append(dict(row['eagle'],occurrence=n))
        for index,(detail,skill,event,offered) in enumerate(entries,1):
            target = detail['target_id']
            hit = _hit(provider,turn,n,index,target,event,skill,detail,indexed.pop((n,target),None),offered)
            hit['pre_event_context_occurrence'] = before
            if event=='talis_fixed_splash':
                hit.update(kind='springfield_fixed_damage_transition',direct_hit_confirmed=False)
                transitions.append(hit)
            else:
                hits.append(hit)
        eagle = row.get('eagle_state')
        eagle = None if eagle is None else dict(active=eagle['active_instance_id'] is not None,health=eagle['health'],wet_by_target=eagle['wet_by_target'])
        effects = dict(keys=result.get('key_ids',[]), allies=row['allies'], stability=row.get('ally_stability'), friendship=sorted(friendship),
                       overflow=dict(overflow),talis=talis,eagle=eagle,insight=row.get('insight_active',False),imprint=row.get('imprint_active_instance_id') is not None)
        resources = dict(points=row['points'],point_cap=state['point_cap'],extra_action_pending=row['extra_action_pending'])
        checkpoints.append(dict(occurrence=n,turn=turn,event=kind,resources=resources,active_buffs=[],springfield_effects=effects))
    hit_index = {(h['occurrence'],h['target_id']):h for h in hits}
    for comparison in comparisons:
        if comparison.get('source_kind')=='direct':
            hit = hit_index[(comparison['hit_id'],comparison['target_id'])]
            hit['springfield_support_candidate'] = comparison
    if indexed:
        raise ValueError('검증된 공격과 연결되지 않은 피해 관측')
    flags = ['manual_observation_only','partial_combat_coverage','springfield_only_damage_path','enemy_continuity_unavailable']
    if any(h['exact_applied_damage'] is None for h in hits+transitions):
        flags.append('missing_applied_damage')
    if any(h['exact_observed_offered'] is None for h in hits+transitions):
        flags.append('missing_offered_damage')
    if any(h['turn']==0 for h in hits+transitions):
        flags.append('turn_start_unobserved')
    if result['open_action'] is not None or result['extra_action_pending']:
        flags.append('pending_followup')
    heal_totals = {}
    for unit in roster:
        received = [h for h in heals if h['recipient_id']==unit]
        heal_totals[unit] = dict(record_count=len(received),
            exact_recorded_hp_recovered=str(sum(Fraction(h['exact_hp_recovered']) for h in received)) if received else None,
            exact_recorded_overflow=str(sum(Fraction(h['exact_overflow']) for h in received)) if received else None)
    return dict(source_model='springfield_cycle_observed', full_squad_damage_confirmed=False,
                damage_coverage_by_unit={u:'springfield_recorded_path_only' if u==provider else 'not_tracked' for u in roster},members=members,turns=sorted(set(turns)|{h['turn'] for h in hits}),hits=hits,non_hit_damage=transitions,
                quarantined=False,excluded_hypothetical_hits=[],coverage_flags=flags,enemy_survival_states={},
                ally_survival_by_unit={u:dict(final_survival=result['final_allies'][str(u)],final_stability=result.get('final_ally_stability',{}).get(str(u))) for u in roster},
                resource_by_unit={u:dict(dedicated=result['final_points'] if u==provider else None) for u in roster},
                support_observations=dict(heals=heals,heal_totals_by_recipient=heal_totals,springfield_damage_candidates=comparisons,damage_credit_assigned=False),
                observed_context=dict(available=True,checkpoints=checkpoints,final_context_occurrence=checkpoints[-1]['occurrence'],full_state_confirmed=False,automatic_tick=False,
                                      scope='Validated Springfield event clock only; other allies and enemy continuity not inferred.'))
