"""Conditional HP and stability continuation, not actual battle simulation.

Every operand belongs to a pair-local hit and its pre-hit break state. Never
turn expected damage into a death, or feed predicted states into observations.
"""
from copy import deepcopy
from fractions import Fraction

from .acid_matrix_death_chain import _chain, spatial_chain_config, death_chain_snapshot, normalize_death_snapshot_mode
from .acid_matrix_ultimate_area import position_from_geometry, position_areas, footprint_distance
from .acid_matrix_movement import reachable_walks
from .peritya_support import nominal_support_gain
from .peritya_area import area_center_candidates, area_candidate, finish_peritya_area, apply_area_cooldown
from .mechty_grenade import grenade_sequence
from .mechty_night import night_cast, night_tick, night_receipt, night_damage_terms, sleepwalking_turn_start, sleepwalking_active, sleepwalking_recovery, sleepwalking_awaken
from .mechty_area import mechty_area_candidate, BASIC as MECHTY_BASIC, dream_tick, dream_receipt, dream_advance, dream_fixed_hits, dream_entry, dream_basic_gain, acid_tile_tick, acid_tile_receipt, acid_tile_cast, acid_tile_weakness_targets, acid_tile_contact, acid_tile_contact_change, mechty_key_tick, mechty_key_pre, mechty_key_post
from .peritya_keys import key_attack_terms, advance_key_state, key_state_receipt, key_turn
from .acid_schedule_nominal import ULT
from .acid_matrix_target_modifiers import resolve_target_condition, NOMINAL_DEFENSE_MODES
from .acid_matrix_tick_damage import attach_tick_totals, path_tick_boundaries
from .acid_matrix_zeal import advance_zeal
from .acid_matrix_tusk import apply_tusk, count_action_bursts, count_boundaries
from .acid_matrix_lifecycle import (advance_lifecycle, stack_counts, durations, refresh_lifecycle,
    advance_combined_lifecycle, validate_combined_lifecycle, refresh_toxic_after_action, provider_alive_at)
from .acid_matrix_precision import apply_precision, apply_precision_reward, precision_geometry_candidate
from .acid_matrix_ultimate_area import ultimate_area_plan, scale_ultimate_damage, finish_ultimate_area, ultimate_geometry_candidate, ultimate_landing_contexts
from .acid_matrix_toxic_cast import toxic_cast_plan
from .acid_matrix_global_ultimate import apply_global_ultimate, global_ultimate_totals
from .acid_matrix_skill_policy import configure_skill_policy, tick_resources, cast_resources, resource_receipt, apply_resource_effects, apply_klukai_resource, _strong_acid_step, _strong_acid_direct_prefix, _strong_acid_threshold_grants, _grenade_resource_causes, _advance_klukai_causes
from .acid_element_context import ACID_SKILLS, PHYSICAL_SKILLS
from .acid_formula_comparison import LITERAL
from .acid_prospective_research import plan_acid_experiments
from .acid_schedule_vitals import _nominal_stability
from .acid_terrain import instability_targets, instability_stability, advance_terrain_instability, action_end_probe, apply_scheduled_action_end
from .acid_stacking_research import _prediction_models
from .receipts import _bool, _int, _shape


OPERANDS = ('final_attack', 'target_defense', 'weakness_count', 'cover_reduction_permille',
            'base_bonus_percent', 'terms', 'effective_resistance_raw', 'crit_rate_percent',
            'crit_damage_percent')


def _paths(alternatives, timelines, checkpoint, future_actions, limit):
    paths, references = {}, {}
    for alt in alternatives:
        pid = alt['pair_id']
        previous = checkpoint
        steps = []
        for action in future_actions[pid][:limit]:
            boundary = action['turn'], action['action_index']
            refs = [r for r in timelines[pid] if previous < (r['turn'],r['action_index']) <= boundary]
            steps.append((action,refs))
            for ref in refs:
                if ref['kind']=='direct' and (ref['turn'],ref['action_index'])==boundary:
                    cid = ref['case_id']
                    if cid in references and references[cid]!=ref:
                        raise ValueError('동적 가설 타격 ID 충돌')
                    references[cid] = ref
            previous = boundary
        paths[pid] = steps
    return paths,references


def _conditions(rows, refs, intermediate, branching=False, retarget=None, modifiers=False):
    if type(rows) is not list or len(rows)>512:
        raise ValueError('동적 가설 붕괴별 입력 0~512개 필요')
    raw, indexed, output = [], {}, {}
    for row in rows:
        extra = ('target_id',) if retarget is not None and isinstance(row,dict) and 'target_id' in row else ()
        _shape(row, ('case_id','broken','critical','operands')+extra)
        cid = _int(row['case_id'],1,256,'동적 가설 타격 ID')
        broken = _bool(row['broken'])
        critical = None if branching and row['critical'] is None else _bool(row['critical'])
        key = cid,broken
        if extra:
            tid = _int(row['target_id'],1,1000000,'대체 대상 ID')
            if tid not in retarget.get(cid,()):
                raise ValueError('대체 대상 입력 미등록')
            key = cid,tid,broken
        if cid not in refs or key in indexed:
            raise ValueError('동적 가설 타격 중복 또는 경계 불일치')
        sid = refs[cid]['skill_id']
        if sid not in LITERAL or sid not in ACID_SKILLS|PHYSICAL_SKILLS or _nominal_stability(sid) is None:
            raise ValueError('동적 가설 검토된 스킬 필요')
        _shape(row['operands'], OPERANDS)
        oid = len(raw)+1
        raw.append(dict(case_id=oid,element='acid' if sid in ACID_SKILLS else 'physical',
                        coefficient_permille=LITERAL[sid][1],**row['operands']))
        indexed[key] = oid,critical
    predictions = {}
    for start in range(0,len(raw),256):
        batch = plan_acid_experiments(dict(compare_intermediate=intermediate,cases=raw[start:start+256]))
        predictions.update((r['case_id'],r) for r in batch['cases'])
    for key,(oid,critical) in indexed.items():
        row = predictions[oid]
        rate = Fraction(row['exact_operands']['crit_rate_percent'])
        if (critical is True and rate==0) or (critical is False and rate>=100):
            raise ValueError('동적 가설 치명타 조건과 확률 불일치')
        if critical is None:
            if rate>100:
                raise ValueError('치명타 분기 확률 0~100 필요')
            output[key] = dict(critical=None,rate=rate/100,
                outcomes={c:{name:int(model[field]) for name,model in row['models'].items()}
                          for c,field in ((False,'exact_normal_hit'),(True,'exact_critical_hit'))})
        else:
            field = 'exact_critical_hit' if critical else 'exact_normal_hit'
            output[key] = dict(critical=critical,rate=rate/100,damage={name:int(model[field]) for name,model in row['models'].items()})
        if modifiers:
            output[key]['base_prediction'] = row
    return output


def _model_names(intermediate):
    # Use the actual hypothesis registry rather than duplicating its names.
    one = Fraction(1)
    zero = Fraction(0)
    return sorted(_prediction_models(attack=one,defense=zero,coefficient=one,weakness=one,
        cover=one,base=zero,terms=[],resistance=one,crit_rate=zero,crit_damage=one,
        compare_intermediate=intermediate))


def _spatial_support_plan(cfg, area, primary, states, precision=None, mechty_hits=None):
    """One post-direct support per cast; leap square is anchored at selected target."""
    origin = cfg['origin']
    areas = cfg['areas']
    anchors = cfg['anchors']
    radius = cfg['radius']
    if precision is not None:
        # Only positive child area hits qualify; the initial single hit does not.
        positive = {h['target_id'] for h in precision['hits'] if h['assumed_damage']>0}
        anchors = {tid:tuple(t) for tid,t in precision['pull']['target_tiles_after'].items()}
        areas = {tid:tuple((x+anchors[tid][0]-cfg['anchors'][tid][0],y+anchors[tid][1]-cfg['anchors'][tid][1]) for x,y in tiles) for tid,tiles in areas.items()}
    elif mechty_hits is not None:
        positive = {h['target_id'] for h in mechty_hits if h['predicted_damage']>0}
    else:
        positive = {primary['target_id']} if primary['predicted_damage']>0 else set()
        positive.update(h['target_id'] for h in area['secondary_hits'] if h['assumed_damage']>0)
    distances = {tid:footprint_distance((origin,),areas[tid]) for tid in sorted(positive) if states[tid]['hp']}
    eligible = sorted((tid for tid,d in distances.items() if d<=radius),key=lambda tid:(tid!=primary['target_id'],distances[tid],tid))
    receipt = dict(origin=list(origin),radius=radius,positive_hit_ids=sorted(positive),distances=distances,
                   eligible_target_ids=eligible,selected_target_id=None,leap=cfg['leap'],area_target_ids=[],actual_geometry_confirmed=False)
    if precision is not None:
        receipt.update(source_phase='precision_child',range_snapshot='after_pull')
    if mechty_hits is not None:
        receipt.update(source_phase='mechty_area',range_snapshot='after_all_direct_hits')
    if not eligible:
        return (),(),receipt
    center = eligible[0]
    receipt['selected_target_id'] = center
    hit_ids = [center]
    if cfg['leap']:
        x,y = anchors[center]
        hit_ids.extend(tid for tid,tiles in sorted(areas.items()) if tid!=center and states[tid]['hp'] and
                       any(max(abs(u-x),abs(v-y))<=1 for u,v in tiles))
    receipt['area_target_ids'] = hit_ids
    refs = [dict(cfg['refs'][tid],action_index=cfg['action_index']) for tid in hit_ids]
    return refs[:1],refs[1:],receipt


def _replay(states, steps, conditions, name, timing, *, decisions=None, chain=None, chain_rank=None, retarget=None, forced_target=None, support_ref=None, support_area=(), support_spatial=None, tusk_context=None, precision_context=None, toxic_cast_context=None, ultimate_area_context=None, spatial_position=None, peritya_context=None, mechty_context=None, grenade_context=None, instability=frozenset(), direct_death_context=None):
    states = _copy_transition(states)
    actions, deaths = [], []
    total = effective = overkill = completed = 0
    blocker = None
    toxic = set(chain['active_toxic_ids']) if chain is not None else set()
    chain_reports = []
    for action,refs in steps:
        refs = list(refs)
        direct_count = len(refs) if mechty_context is not None else 1
        death_start = len(deaths)
        boundary = action['turn'],action['action_index']
        hits, pending = [], set()
        support_recomputed = 0
        breaks_applied = False
        cast_receipt = None
        spatial_support_receipt = None
        precision_receipt = None
        mechty_fixed = []
        if toxic_cast_context is not None:
            cast_cfg,acid_snapshot = toxic_cast_context
            cast_receipt = toxic_cast_plan(cast_cfg,acid_snapshot,toxic,action,refs[0]['target_id'])
        area = ultimate_area_plan(ultimate_area_context,action,refs[0],states) if ultimate_area_context else None
        # Reject a whole unsupported action before any of its hits are applied.
        for ref in refs:
            if ref['kind']!='direct' or (ref['turn'],ref['action_index'])!=boundary:
                blocker = dict(reason='unreviewed_special_or_recast_boundary',reference=deepcopy(ref))
                break
            sid = ref['skill_id']
            if sid not in LITERAL or sid not in ACID_SKILLS|PHYSICAL_SKILLS or _nominal_stability(sid) is None:
                blocker = dict(reason='unknown_nominal_hit',reference=deepcopy(ref))
                break
        if blocker is None:
            for ref in refs:
                cid,tid,sid = (ref[k] for k in ('case_id','target_id','skill_id'))
                original = tid
                before = states.get(tid)
                if forced_target is not None:
                    tid = forced_target
                    before = states[tid]
                elif before is not None and not before['hp'] and cid in (retarget or {}):
                    tid = next((i for i in retarget[cid] if states[i]['hp']),tid)
                    before = states[tid]
                if before is None or not before['hp']:
                    blocker = dict(reason='dead_or_unknown_target',case_id=cid,target_id=tid)
                    break
                condition = conditions.get((cid,tid,before['broken']) if tid!=original else (cid,before['broken']))
                if condition is None:
                    blocker = dict(reason='missing_break_specific_operands',case_id=cid,broken=before['broken'])
                    if tid!=original:
                        blocker['target_id'] = tid
                    break
                direct_threshold_receipt = None
                if (grenade_context is not None and grenade_context[0].get('recompute_existing_support')
                        and ref['hit_source']=='hypothetical_peritya_support'):
                    snapshot = grenade_context[4]
                    provider_rank = snapshot['rank']
                    counts, _ = _strong_acid_direct_prefix(
                        dict(cap=10 if provider_rank<2 else 15,existing_hit_gain=1 if provider_rank<2 else 2,nominal_duration=2),
                        snapshot['counts'],dict(doll_id=action['doll_id'],hits=hits),{i for i,v in states.items() if v['hp']})
                    if grenade_context[0].get('direct_threshold_support'):
                        resource_policy, resource_state, resource_counter, provider_alive = grenade_context[7]
                        direct_hits = [h for h in hits if h['hit_source']!='hypothetical_peritya_support']
                        events = []
                        if provider_alive and direct_hits:
                            _, _, events = apply_klukai_resource(resource_policy,resource_state,resource_counter,
                                dict(complete=True,actions=[dict(doll_id=action['doll_id'],hits=direct_hits)]))
                        counts, grants = _strong_acid_threshold_grants(
                            dict(cap=10 if provider_rank<2 else 15,nominal_duration=2,threshold_grants=provider_rank>=2),counts,events)
                        direct_threshold_receipt = dict(resource_events=events,threshold_events=grants,
                            stacks_after=dict(counts),actual_application_confirmed=False)
                    refreshed = grenade_context[6](ref,counts)[cid,before['broken']]
                    condition = dict(refreshed,target_modifier_hypothesis=dict(
                        refreshed['target_modifier_hypothesis'],snapshot='before_existing_support_hit'))
                    support_recomputed += 1
                critical = condition['critical']
                if critical is None:
                    rate = condition['rate']
                    if rate in (0,1):
                        critical = bool(rate)
                    elif (cid,before['broken']) in (decisions or {}):
                        critical = decisions[cid,before['broken']]
                    else:
                        blocker = dict(reason='critical_branch_required',case_id=cid,broken=before['broken'],rate=str(rate))
                        break
                    damage = condition['outcomes'][critical][name]
                else:
                    damage = condition['damage'][name]
                base_damage = damage
                if area is not None and not hits:
                    damage = scale_ultimate_damage(area,damage)
                nominal = _nominal_stability(sid)+condition.get('target_modifier_hypothesis',{}).get('peritya_key_stability_bonus',0)
                if sid in (10210511,10210512) and ref['hit_source']=='hypothetical_peritya_area':
                    nominal -= 4
                base_nominal = nominal
                nominal = instability_stability(base_nominal,tid,instability)
                after = dict(before,hp=max(0,before['hp']-damage),stability=max(0,before['stability']-nominal))
                if before['stability']>0 and after['stability']==0 and not before['broken']:
                    if timing=='immediate_zero':
                        after['broken'] = True
                    else:
                        pending.add(tid)
                loss = before['hp']-after['hp']
                excess = damage-loss
                total += damage
                effective += loss
                overkill += excess
                if not after['hp']:
                    deaths.append(dict(case_id=cid,target_id=tid,turn=boundary[0],action_index=boundary[1]))
                hits.append(dict(case_id=cid,target_id=tid,skill_id=sid,hit_source=ref['hit_source'],
                    before=dict(before),after=dict(after),assumed_critical=critical,
                    predicted_damage=damage,effective_hp_loss=loss,overkill=excess,nominal_stability_argument=nominal))
                if nominal!=base_nominal:
                    hits[-1]['instability_research'] = dict(buff_id=262102,base_stability=base_nominal,bonus=1,actual_application_confirmed=False)
                if 'target_modifier_hypothesis' in condition:
                    hits[-1]['target_modifier_hypothesis'] = dict(condition['target_modifier_hypothesis'])
                if direct_threshold_receipt is not None:
                    hits[-1]['direct_threshold_before_support_research'] = direct_threshold_receipt
                if tid!=original:
                    hits[-1]['retargeted_from'] = original
                states[tid] = after
                if cast_receipt is not None and len(hits)==1:
                    # Apply the declared pre-grant even if the primary hit kills.
                    # A post-grant only reaches a surviving direct target.
                    if cast_receipt['pregrant'] or after['hp']:
                        toxic.add(tid)
                        cast_receipt['granted_target_ids'].append(tid)
                    if cast_receipt['force'] and after['hp']:
                        cast_receipt['forced_candidate_ids'].append(tid)
                if area is not None and len(hits)==1:
                    hits[0]['ultimate_base_damage'] = base_damage
                    for aid,base in sorted(area['secondary_base_damage'].items()):
                        old = states[aid]
                        vulnerable = aid in area.get('acid_vulnerability_target_ids',())
                        adjusted_base = base*5//4 if vulnerable else base
                        dmg = scale_ultimate_damage(area,adjusted_base)
                        secondary_nominal = instability_stability(base_nominal,aid,instability)
                        new = dict(old,hp=max(0,old['hp']-dmg),stability=max(0,old['stability']-secondary_nominal))
                        if old['stability']>0 and new['stability']==0 and not old['broken']:
                            if timing=='immediate_zero':
                                new['broken'] = True
                            else:
                                pending.add(aid)
                        lost = old['hp']-new['hp']
                        extra = dmg-lost
                        total += dmg
                        effective += lost
                        overkill += extra
                        states[aid] = new
                        area['secondary_hits'].append(dict(target_id=aid,base_damage=base,assumed_damage=dmg,
                            before=dict(old),after=dict(new),effective_hp_loss=lost,overkill=extra,nominal_stability_argument=secondary_nominal))
                        if secondary_nominal!=base_nominal:
                            area['secondary_hits'][-1]['instability_research'] = dict(buff_id=262102,base_stability=base_nominal,bonus=1,actual_application_confirmed=False)
                        if vulnerable:
                            area['secondary_hits'][-1]['acid_vulnerability'] = dict(buff_id=341101,factor='5/4',snapshot='action_start',adjusted_base_damage=adjusted_base,actual_application_confirmed=False)
                        if cast_receipt is not None:
                            toxic.add(aid)
                            cast_receipt['granted_target_ids'].append(aid)
                        if not new['hp']:
                            area['direct_killed_target_ids'].append(aid)
                            deaths.append(dict(target_id=aid,turn=boundary[0],action_index=boundary[1],source='ultimate_area'))
                    finish_ultimate_area(area,hits[0])
                if mechty_context is not None and len(hits)==direct_count and 'fixed_attack' in mechty_context:
                    mechty_fixed = dream_fixed_hits(mechty_context,states,hits)
                    for child in mechty_fixed:
                        total += child['assumed_damage']
                        effective += child['effective_hp_loss']
                        overkill += child['overkill']
                        if not child['hp_after']:
                            deaths.append(dict(target_id=child['target_id'],turn=boundary[0],action_index=boundary[1],source='mechty_fixed'))
                # Only the one declared direct hit can trigger a support. The
                # support uses the post-hit state and cannot recursively trigger.
                if support_spatial is not None and len(hits)==direct_count:
                    if precision_context is not None and action['skill_id']==precision_context[0]['skill_id']:
                        precision_receipt = apply_precision(*precision_context,states,action,hits)
                        for child in precision_receipt['hits']:
                            total += child['assumed_damage']
                            effective += child['effective_hp_loss']
                            overkill += child['overkill']
                            if not child['hp_after']:
                                deaths.append(dict(target_id=child['target_id'],turn=boundary[0],action_index=boundary[1],source='precision_secondary'))
                    support_refs, support_hits, spatial_support_receipt = _spatial_support_plan(support_spatial,area,hits[0],states,precision_receipt,hits if mechty_context is not None else None)
                    refs.extend(support_refs)
                    refs.extend(support_hits)
                elif support_ref is not None and len(hits)==1 and damage>0 and after['hp']:
                    refs.append(support_ref)
                    refs.extend(r for r in support_area if states[r['target_id']]['hp'])
        if blocker is None and precision_context is not None and precision_receipt is None:
            precision_receipt = apply_precision(*precision_context,states,action,hits)
            if precision_receipt is not None:
                for hit in precision_receipt['hits']:
                    total += hit['assumed_damage']
                    effective += hit['effective_hp_loss']
                    overkill += hit['overkill']
                    if not hit['hp_after']:
                        deaths.append(dict(target_id=hit['target_id'],turn=boundary[0],action_index=boundary[1],source='precision_secondary'))
        peritya_receipt = None
        if blocker is None and peritya_context is not None:
            pcfg,plan,pos = peritya_context
            peritya_receipt = finish_peritya_area(pcfg,deepcopy(plan),states,pos)
        if spatial_position is not None:
            spatial_position = _action_position(spatial_position,area,precision_receipt or peritya_receipt)
            chain = spatial_chain_config(chain,spatial_position)
        tusk_receipt = None
        if blocker is None and tusk_context is not None:
            tusk_receipt = apply_tusk(*tusk_context,states,action,hits,area_positive=bool(area and any(h['assumed_damage'] for h in area['secondary_hits'])),position=spatial_position)
            if tusk_receipt['mode']=='conditional_hp':
                for hit in tusk_receipt['hits']:
                    total += hit['assumed_damage']
                    effective += hit['effective_hp_loss']
                    overkill += hit['overkill']
                    if not hit['hp_after']:
                        deaths.append(dict(target_id=hit['target_id'],turn=boundary[0],action_index=boundary[1],source='tusk'))
        grenade_receipt = None
        if blocker is None:
            for tid in pending:
                states[tid]['broken'] = True
            breaks_applied = True
            if chain is not None:
                seeds = [d['target_id'] for d in deaths[death_start:]]
                forced = cast_receipt['forced_candidate_ids'] if cast_receipt else []
                if seeds or forced:
                    eligible = {i for i,v in states.items() if v['hp']}|set(seeds)
                    cfg = dict(chain,active_toxic_ids=sorted(toxic & eligible))
                    synthetic = dict(final_targets=states,observed_deaths=[dict(target_id=i,
                        cause=dict(turn=boundary[0],action_index=boundary[1]),linked_death_burst_occurrence=None) for i in seeds])
                    direct_death_receipt = None
                    if cfg.get('formula',{}).get('dynamic_target',{}).get('assume_direct_occurrence_snapshot') and cfg['provider_alive']:
                        if direct_death_context is None:
                            raise ValueError('직접 공격 사망 폭발 즉시 보정에 강산/자원 원장 필요')
                        direct_policy, direct_resource, direct_counter, direct_acid = direct_death_context
                        # Reuse the committed grant rules on the completed prefix only.
                        # Do not include any death burst or later grenade in this preview.
                        prefix_action = dict(doll_id=action['doll_id'],hits=hits,
                            ultimate_area=area,precision=precision_receipt)
                        prefix_leaf = dict(complete=True,actions=[prefix_action],projected_targets=states)
                        _, next_counter, resource_events = apply_klukai_resource(direct_policy,direct_resource,direct_counter,prefix_leaf)
                        counts, grants = _strong_acid_step(direct_policy['klukai']['strong_acid'],stack_counts(direct_acid),prefix_leaf,resource_events)
                        cfg = dict(cfg,death_formula_snapshot=dict(counts=counts,phase='after_direct_and_support_grants'))
                        direct_death_receipt = dict(stacks_after=dict(counts),events=grants,resource_events=resource_events,
                            counter_before=direct_counter,counter_after=next_counter,actual_application_confirmed=False)
                    burst = _chain(cfg,synthetic,boundary,chain_rank,allow_unused=True,
                        forced_origins=forced,forced_damage=cast_cfg['forced_damage'] if forced else (),decisions=decisions)
                    if direct_death_receipt is not None:
                        burst['direct_prefix_research'] = direct_death_receipt
                    # The burst engine keeps unused damage rows for other possible paths.
                    for event in burst['bursts']:
                        for hit in event['hits']:
                            tid = hit['target_id']
                            states[tid]['hp'] = hit['hp_after']
                            total += hit['assumed_damage']
                            effective += hit['effective_hp_loss']
                            overkill += hit['overkill']
                            if not hit['hp_after']:
                                deaths.append(dict(target_id=tid,turn=boundary[0],action_index=boundary[1],
                                    death_burst_origin=event['origin']))
                    toxic = set(burst['projected_active_toxic_ids'])
                    burst['projected_death_seeds'] = burst.pop('observed_death_seeds')
                    burst['queue_order'] = 'projected_seed_order_then_target_id_fifo'
                    chain_reports.append(dict(turn=boundary[0],action_index=boundary[1],**burst))
                    if not burst['complete']:
                        blocker = burst.get('blocking') or dict(reason='missing_death_burst_damage',missing=burst['missing_damage'])
            if blocker is None and grenade_context is not None:
                grenade_cfg, grenade_count, grenade_position, grenade_support, grenade_acid_snapshot, grenade_enemy_defense, _, threshold_context, grenade_terrain_targets, grenade_terrain_context = grenade_context
                if grenade_support is not None:
                    grenade_support = dict(grenade_support,used=grenade_support['used']+int(any(h['hit_source']=='hypothetical_peritya_support' for h in hits)))
                prefix = None
                threshold_advance = None
                if grenade_cfg.get('direct_acid_prefix'):
                    provider_rank = grenade_acid_snapshot['rank']
                    start_counts = grenade_acid_snapshot['counts']
                    counts, grants = _strong_acid_direct_prefix(
                        dict(cap=10 if provider_rank<2 else 15,existing_hit_gain=1 if provider_rank<2 else 2,nominal_duration=2),
                        start_counts,dict(doll_id=action['doll_id'],hits=hits),{tid for tid,v in states.items() if v['hp']})
                    prefix = dict(action_start_stacks=dict(start_counts),before_grenades=dict(counts),events=grants,
                                  direct_hit_damage_recomputed=False,threshold_grants_deferred=True,actual_application_confirmed=False)
                    if grenade_cfg.get('recompute_existing_support'):
                        prefix['existing_support_hits_recomputed'] = support_recomputed
                    if grenade_cfg.get('threshold_prefix'):
                        resource_policy, resource_state, resource_counter, provider_alive = threshold_context
                        resource_events = []
                        if provider_alive:
                            resource_state, resource_counter, resource_events = apply_klukai_resource(resource_policy,resource_state,resource_counter,
                                dict(complete=True,actions=[dict(doll_id=action['doll_id'],hits=hits)]))
                        counts, threshold_grants = _strong_acid_threshold_grants(
                            dict(cap=10 if provider_rank<2 else 15,nominal_duration=2,threshold_grants=provider_rank>=2),counts,resource_events)
                        prefix.update(before_grenades=dict(counts),threshold_grants_deferred=False,
                            grenade_threshold_grants_deferred=not grenade_cfg.get('occurrence_threshold',False),prefix_resource_events=resource_events,prefix_threshold_events=threshold_grants)
                        if grenade_cfg.get('occurrence_threshold'):
                            def threshold_advance(current, targets, event, stage):
                                nonlocal resource_state, resource_counter
                                causes = _grenade_resource_causes(resource_policy['klukai'],event,stage) if provider_alive else []
                                before = resource_counter
                                resource_state, resource_counter, gains = _advance_klukai_causes(resource_policy['klukai'],resource_state,resource_counter,causes,[event['index']]*len(causes))
                                living = {tid:n for tid,n in current.items() if targets[tid]['hp']}
                                updated, grants = _strong_acid_threshold_grants(
                                    dict(cap=10 if provider_rank<2 else 15,nominal_duration=2,threshold_grants=provider_rank>=2),living,gains)
                                return updated,dict(counter_before=before,counter_after=resource_counter,resource_events=gains,threshold_events=grants,stacks_after=dict(updated),actual_application_confirmed=False)
                    grenade_acid_snapshot = dict(grenade_acid_snapshot,counts=counts)
                if grenade_terrain_context is not None and grenade_position[6][0] and mechty_context is not None:
                    tiles, direct_tile_receipt = acid_tile_cast(grenade_position[7],mechty_context['center_tile'],grenade_terrain_context['geometry'],ownership=grenade_terrain_context['ownership'],source_skill_id=action['skill_id'])
                    grenade_terrain_context = dict(grenade_terrain_context,tiles=tiles,direct_receipt=direct_tile_receipt)
                grenade_receipt, new_deaths, new_reports, toxic, dmg, lost, excess, blocker = grenade_sequence(
                    grenade_cfg,grenade_count,grenade_position,states,timing,chain,toxic,boundary,chain_rank,grenade_support,
                    next_kind=grenade_position[8][8] if grenade_cfg.get('carry_alternation') else None,
                    dream_state=dream_advance(grenade_position[6],action['skill_id'],grenade_cfg['rank']) if grenade_cfg.get('basic_bonus') is not None else None,
                    decisions=decisions,acid_snapshot=grenade_acid_snapshot,
                    night_snapshot=dict(sleep_stacks=grenade_position[8][3],excitement_stacks=grenade_position[8][6])
                    if grenade_cfg.get('night_damage_buffs') else None,enemy_defense_snapshot=grenade_enemy_defense,direct_prefix=prefix,threshold_advance=threshold_advance,terrain_targets=grenade_terrain_targets,terrain_context=grenade_terrain_context,instability=instability)
                total += dmg
                effective += lost
                overkill += excess
                deaths.extend(new_deaths)
                chain_reports.extend(new_reports)
            if blocker is None:
                completed += 1
        actions.append(dict(turn=boundary[0],action_index=boundary[1],doll_id=action['doll_id'],
            skill_id=action['skill_id'],hits=hits,complete=blocker is None,
            action_end_break_target_ids=sorted(pending) if breaks_applied else [],
            pending_break_target_ids=sorted(pending) if not breaks_applied else [],blocking=blocker))
        if grenade_receipt is not None:
            actions[-1]['mechty_grenades'] = grenade_receipt
        if spatial_support_receipt is not None:
            actions[-1]['spatial_support_selection'] = spatial_support_receipt
        if cast_receipt is not None:
            actions[-1]['toxic_cast'] = cast_receipt
        if area is not None:
            actions[-1]['ultimate_area'] = area
        if precision_receipt is not None:
            actions[-1]['precision'] = precision_receipt
        if peritya_receipt is not None:
            actions[-1]['peritya_area'] = peritya_receipt
        if mechty_context is not None:
            actions[-1]['mechty_area'] = deepcopy(mechty_context)
            if 'fixed_attack' in mechty_context:
                actions[-1]['mechty_area']['fixed_hits'] = mechty_fixed
        if tusk_receipt is not None:
            actions[-1]['tusk'] = tusk_receipt
        if blocker is not None:
            break
    result = dict(model=name,break_timing=timing,requested_actions=len(steps),completed_actions=completed,
        complete=blocker is None,actions=actions,projected_targets=states,projected_deaths=deaths,
        predicted_damage=total,effective_hp_loss=effective,overkill=overkill,blocking=blocker)
    if chain is not None:
        result.update(death_chains=chain_reports,projected_active_toxic_ids=sorted(i for i in toxic if states[i]['hp']))
    return result


def _branches(states, steps, conditions, name, timing, limit, budget, chain, rank, retarget=None, forced_target=None, support_ref=None, support_area=(), support_spatial=None, tusk_context=None, precision_context=None, toxic_cast_context=None, ultimate_area_context=None, spatial_position=None, peritya_context=None, mechty_context=None, grenade_context=None, instability=frozenset(), direct_death_context=None):
    queue = [({},Fraction(1))]
    leaves = []
    while queue:
        if budget[0]<=0:
            raise ValueError('치명타 분기 전체 재생 상한 초과')
        budget[0] -= 1
        decisions,weight = queue.pop()
        row = _replay(states,steps,conditions,name,timing,decisions=decisions,chain=chain,chain_rank=rank,retarget=retarget,forced_target=forced_target,support_ref=support_ref,support_area=support_area,support_spatial=support_spatial,tusk_context=tusk_context,precision_context=precision_context,toxic_cast_context=toxic_cast_context,ultimate_area_context=ultimate_area_context,spatial_position=spatial_position,peritya_context=peritya_context,mechty_context=mechty_context,grenade_context=grenade_context,instability=instability,direct_death_context=direct_death_context)
        block = row['blocking']
        if block and block['reason']=='critical_branch_required':
            if len(leaves)+len(queue)+2>limit:
                raise ValueError('치명타 분기 경로 상한 초과')
            key = tuple(block['decision_key']) if 'decision_key' in block else (block['case_id'],block['broken'])
            rate = Fraction(block['rate'])
            for critical,p in ((True,rate),(False,1-rate)):
                child = dict(decisions)
                child[key] = critical
                queue.append((child,weight*p))
        else:
            row['probability'] = str(weight)
            leaves.append(row)
    return _summarize_branches(leaves,name,timing)



def _transition_key(value):
    """Exact ordered key, with unambiguous tags only where needed."""
    kind = type(value)
    if kind is int or kind is str or value is None:
        return value
    if kind is bool or kind is Fraction:
        return kind, value
    if kind is dict:
        return dict, tuple((_transition_key(k), _transition_key(v)) for k,v in value.items())
    if kind is list or kind is tuple or kind is set or kind is frozenset:
        return kind, tuple(_transition_key(v) for v in value)
    raise TypeError('unsupported transition cache operand')


def _copy_transition(value, memo=None):
    """Copy internal receipts; immutable scalar leaves require no deepcopy dispatch.

    Preserve aliases and mutable isolation. Other types use normal deepcopy.
    """
    kind = type(value)
    if value is None or kind is int or kind is str or kind is bool or kind is Fraction:
        return value
    if memo is None:
        memo = {}
    identity = id(value)
    if identity in memo:
        return memo[identity]
    if kind is dict:
        result = {}
        memo[identity] = result
        for k,v in value.items():
            result[_copy_transition(k,memo)] = _copy_transition(v,memo)
    elif kind is list:
        result = []
        memo[identity] = result
        result.extend(_copy_transition(v,memo) for v in value)
    elif kind is tuple:
        items = tuple(_copy_transition(v,memo) for v in value)
        # A tuple may participate in a cycle through a list or dict.
        if identity in memo:
            return memo[identity]
        result = value if all(a is b for a,b in zip(value,items)) else items
        memo[identity] = result
    else:
        result = deepcopy(value,memo)
    return result


def _comparison_transition(cache, read, states, steps, conditions, name, timing, limit, budget, chain, rank, **kwargs):
    # A grenade context may hold a closure over branch-local state. Do not
    # cache it, even if some of its visible operands happen to match.
    key = None
    if (cache is not None and kwargs.get('grenade_context') is None
            and (bool(cache['entries']) if read else len(cache['entries'])<128)):
        try:
            key = _transition_key((states,steps,conditions,name,timing,limit,chain,rank,kwargs))
        except TypeError:
            key = None
    if key is not None and read and key in cache['entries']:
        result,cost = cache['entries'][key]
        # Preserve the original logical replay limit, even for a cache hit.
        if budget[0]>=cost:
            budget[0] -= cost
            cache['saved'] += cost
            cache['hits'] += 1
            return _copy_transition(result)
    before = budget[0]
    result = _branches(states,steps,conditions,name,timing,limit,budget,chain,rank,**kwargs)
    if key is not None and not read and len(cache['entries'])<128 and result['complete'] and len(result['paths'])<=16:
        cache['entries'][key] = _copy_transition(result),before-budget[0]
    return result

def _summarize_branches(leaves,name,timing):
    complete = sum((Fraction(r['probability']) for r in leaves if r['complete']),Fraction(0))
    expectations = None
    if complete==1:
        expectations = {field:str(sum((Fraction(r['probability'])*r[field] for r in leaves),Fraction(0)))
                        for field in ('predicted_damage','effective_hp_loss','overkill')}
    return dict(model=name,break_timing=timing,complete=complete==1,paths=leaves,
        path_count=len(leaves),complete_probability=str(complete),blocked_probability=str(1-complete),
        total_probability=str(sum((Fraction(r['probability']) for r in leaves),Fraction(0))),
        conditional_expectations=expectations)


def _retarget_config(config, states, paths, refs):
    _shape(config, ('assume_declared_single_hit_retarget_legal','assume_no_retarget_trigger_changes','choices')+
           (('selection',) if isinstance(config,dict) and 'selection' in config else ()))
    if any(config[k] is not True for k in ('assume_declared_single_hit_retarget_legal','assume_no_retarget_trigger_changes')):
        raise ValueError('대체 대상 행동 가능 가정 필요')
    rows = config['choices']
    if type(rows) is not list or not 1<=len(rows)<=256:
        raise ValueError('대체 대상 목록 1~256개 필요')
    # A changed target may change support/area triggers. Never rewrite those actions.
    eligible = {r['case_id'] for steps in paths.values() for action,rs in steps
                if len(rs)==1 for r in rs if r['kind']=='direct' and r['hit_source']=='declared_cast'
                and r['skill_id']==action['skill_id'] and (r['turn'],r['action_index'])==(action['turn'],action['action_index'])}
    ineligible = {r['case_id'] for steps in paths.values() for action,rs in steps for r in rs
                  if r['kind']=='direct' and (len(rs)!=1 or r['hit_source']!='declared_cast'
                  or r['skill_id']!=action['skill_id'] or (r['turn'],r['action_index'])!=(action['turn'],action['action_index']))}
    output = {}
    for row in rows:
        _shape(row, ('case_id','target_ids'))
        cid = _int(row['case_id'],1,256,'대체 타격 ID')
        if cid not in eligible or cid in ineligible or cid in output:
            raise ValueError('대체 대상은 단일 직접 타격만 허용')
        ids = row['target_ids']
        if type(ids) is not list or not 1<=len(ids)<=len(states):
            raise ValueError('대체 대상 목록 필요')
        if any(type(i) is not int or i not in states or i==refs[cid]['target_id'] for i in ids) or len(set(ids))!=len(ids):
            raise ValueError('대체 대상 중복 또는 미등록')
        output[cid] = tuple(ids)
    return output


def _selection_config(config, conditions, retarget, share):
    """Explicit one-action policy; no future random outcome is known at selection."""
    horizon = isinstance(config,dict) and 'horizon' in config
    _shape(config, ('objective','assume_all_declared_alive_targets_legal')+ (('horizon',) if horizon else ()))
    if horizon and config['horizon']!='remaining_actions':
        raise ValueError('다중 행동 탐색 범위 오류')
    if config['assume_all_declared_alive_targets_legal'] is not True or not share:
        raise ValueError('확률 대상 선택에는 전체 대상 행동 가능 및 상태 공유 가정 필요')
    objective = config['objective']
    allowed = (('expected_kills_then_effective_hp_loss','effective_hp_loss_then_expected_kills') if horizon else
               ('kill_probability_then_effective_hp_loss','effective_hp_loss_then_kill_probability'))
    if objective not in allowed:
        raise ValueError('확률 대상 선택 목적 오류')
    for key,condition in conditions.items():
        if (horizon or key[0] in retarget) and condition['critical'] is not None and condition['rate']!=int(condition['critical']):
            raise ValueError('대상 선택에 불확실한 고정 치명타 결과 사용 불가')
    return objective


def _choose_action_target(states, step, conditions, name, timing, limit, budget, chain, rank, retarget, objective):
    """Compare full conditional distributions before committing one action.

    Only invoked for validated single declared hits. A missing candidate is
    not evidence of inferiority. Never average across damage hypotheses.
    """
    action,refs = step
    ref = refs[0] if len(refs)==1 else None
    if (ref is None or ref['kind']!='direct' or ref['case_id'] not in retarget
            or ref['hit_source']!='declared_cast' or ref['skill_id']!=action['skill_id']
            or (ref['turn'],ref['action_index'])!=(action['turn'],action['action_index'])):
        return _branches(states,[step],conditions,name,timing,limit,budget,chain,rank,retarget)['paths']
    cid,original = ref['case_id'],ref['target_id']
    alive = [i for i in (original,*retarget[cid]) if i in states and states[i]['hp']]
    if not alive:
        return _branches(states,[step],conditions,name,timing,limit,budget,chain,rank,retarget)['paths']
    summaries, options = [], []
    for tid in alive:
        result = _branches(states,[step],conditions,name,timing,limit,budget,chain,rank,retarget,forced_target=tid)
        leaves = result['paths']
        row = dict(target_id=tid,complete=result['complete'],complete_probability=result['complete_probability'],
                   target_kill_probability=None,expected_effective_hp_loss=None,expected_kills=None)
        if result['complete']:
            kill = sum((Fraction(p['probability']) for p in leaves if not p['projected_targets'][tid]['hp']),Fraction(0))
            loss = Fraction(result['conditional_expectations']['effective_hp_loss'])
            kills = sum((Fraction(p['probability'])*len(p['projected_deaths']) for p in leaves),Fraction(0))
            row.update(target_kill_probability=str(kill),expected_effective_hp_loss=str(loss),expected_kills=str(kills))
            key = (kill,loss) if objective.startswith('kill_probability') else (loss,kill)
            options.append((key,tid,leaves))
        else:
            row['blocking_reasons'] = sorted({p['blocking']['reason'] for p in leaves if not p['complete']})
        summaries.append(row)
    receipt = dict(case_id=cid,objective=objective,original_target_id=original,selected_target_id=None,
                   candidates=summaries,scope='one_action_conditional',tie_break='original_then_declared_order',
                   future_optimality_confirmed=False)
    if len(options)!=len(alive):
        # Atomic selection failure: none of the hypothetical trials happened.
        leaf = _replay(states,[],conditions,name,timing,chain=chain,chain_rank=rank,retarget=retarget)
        blocker = dict(reason='incomplete_target_comparison',case_id=cid,
                       target_ids=[r['target_id'] for r in summaries if not r['complete']])
        leaf.update(requested_actions=1,complete=False,blocking=blocker,probability='1',actions=[dict(
            turn=action['turn'],action_index=action['action_index'],doll_id=action['doll_id'],skill_id=action['skill_id'],
            hits=[],complete=False,action_end_break_target_ids=[],pending_break_target_ids=[],blocking=blocker,
            target_selection=receipt)])
        return [leaf]
    _,tid,leaves = max(options,key=lambda option:option[0])
    receipt['selected_target_id'] = tid
    for leaf in leaves:
        leaf['actions'][0]['target_selection'] = deepcopy(receipt)
    return leaves


def _shared_branches(states, steps, conditions, name, timing, limit, budget, chain, rank, retarget, objective=None):
    # At an action boundary there are no pending breaks or unresolved bursts.
    # Only share a transition within this fixed model, timing, pair and step.
    # Preserve each history and weight; no probabilistic path is discarded.
    initial = _replay(states,[],conditions,name,timing,chain=chain,chain_rank=rank,retarget=retarget)
    initial.update(requested_actions=len(steps),probability='1')
    frontier = [initial]
    hits = misses = 0
    for step in steps:
        cache = {}
        next_frontier = []
        for prefix in frontier:
            if not prefix['complete']:
                next_frontier.append(prefix)
                continue
            current = prefix['projected_targets']
            toxic = tuple(prefix.get('projected_active_toxic_ids',()))
            key = (tuple((i,tuple(sorted(v.items()))) for i,v in sorted(current.items())),toxic)
            if key in cache:
                hits += 1
            else:
                misses += 1
                cfg = dict(chain,active_toxic_ids=list(toxic)) if chain is not None else None
                cache[key] = (_choose_action_target(current,step,conditions,name,timing,limit,budget,cfg,rank,retarget,objective)
                              if objective is not None else _branches(current,[step],conditions,name,timing,limit,budget,cfg,rank,retarget)['paths'])
            for suffix in cache[key]:
                joined = deepcopy(suffix)
                for field in ('actions','projected_deaths','death_chains'):
                    if field in joined:
                        joined[field] = deepcopy(prefix[field])+joined[field]
                for field in ('completed_actions','predicted_damage','effective_hp_loss','overkill'):
                    joined[field] += prefix[field]
                joined['requested_actions'] = len(steps)
                joined['probability'] = str(Fraction(prefix['probability'])*Fraction(suffix['probability']))
                next_frontier.append(joined)
                if len(next_frontier)>limit:
                    raise ValueError('치명타 분기 경로 상한 초과')
        if len(next_frontier)>limit:
            raise ValueError('치명타 분기 경로 상한 초과')
        frontier = next_frontier
    result = _summarize_branches(frontier,name,timing)
    result['action_state_sharing'] = dict(cache_hits=hits,unique_transitions=misses,paths_removed=0)
    return result


def _lookahead_branches(states, steps, conditions, name, timing, limit, budget, chain, rank, retarget, objective):
    """Finite-horizon feedback policy over declared actions and explicit targets.

    Solve before sampling the current action. Memoize values and chosen local
    transitions, not complete trial histories. Reconstruct only the chosen policy.
    Every competing reachable distribution must be complete to certify a choice.
    """
    cache = {}
    hits = misses = terminal_calls = 0
    zero, one = Fraction(0), Fraction(1)
    terminal = dict(leaves=[],count=1,probability=one,loss=zero,kills=zero)

    def key_for(index, current, toxic):
        return index,tuple((i,tuple(sorted(v.items()))) for i,v in sorted(current.items())),toxic

    def empty(current,toxic):
        cfg = dict(chain,active_toxic_ids=list(toxic)) if chain is not None else None
        leaf = _replay(current,[],conditions,name,timing,chain=cfg,chain_rank=rank,retarget=retarget)
        leaf['probability'] = '1'
        return leaf

    def combine(leaves,index):
        probability = loss = kills = zero
        count = 0
        for leaf in leaves:
            weight = Fraction(leaf['probability'])
            if not leaf['complete']:
                count += 1
                continue
            child = solve(index+1,leaf['projected_targets'],tuple(leaf.get('projected_active_toxic_ids',())))
            count += child['count']
            probability += weight*child['probability']
            if child['probability']==one:
                loss += weight*(leaf['effective_hp_loss']+child['loss'])
                kills += weight*(len(leaf['projected_deaths'])+child['kills'])
        if count>limit:
            raise ValueError('다중 행동 치명타 분기 경로 상한 초과')
        return dict(leaves=leaves,count=count,probability=probability,
                    loss=loss if probability==one else None,kills=kills if probability==one else None)

    def solve(index,current,toxic):
        nonlocal hits,misses,terminal_calls
        if index==len(steps) or not any(v['hp'] for v in current.values()):
            terminal_calls += 1
            return terminal
        else:
            key = key_for(index,current,toxic)
            if key in cache:
                hits += 1
                return cache[key]
            misses += 1
            step = steps[index]
            action,refs = step
            cfg = dict(chain,active_toxic_ids=list(toxic)) if chain is not None else None
            ref = refs[0] if len(refs)==1 else None
            # _retarget_config already validates eligibility in every pair.
            alive = ([i for i in (ref['target_id'],*retarget[ref['case_id']]) if i in current and current[i]['hp']]
                     if ref is not None and ref['kind']=='direct' and ref['case_id'] in retarget else [])
            if not alive:
                node = combine(_branches(current,[step],conditions,name,timing,limit,budget,cfg,rank,retarget)['paths'],index)
            else:
                candidates, options = [], []
                for tid in alive:
                    trial = _branches(current,[step],conditions,name,timing,limit,budget,cfg,rank,retarget,forced_target=tid)
                    value = combine(trial['paths'],index)
                    complete = value['probability']==one
                    candidates.append(dict(target_id=tid,complete=complete,complete_probability=str(value['probability']),
                        expected_effective_hp_loss=str(value['loss']) if complete else None,
                        expected_kills=str(value['kills']) if complete else None))
                    if complete:
                        score = (value['kills'],value['loss']) if objective.startswith('expected_kills') else (value['loss'],value['kills'])
                        options.append((score,tid,value))
                receipt = dict(case_id=ref['case_id'],objective=objective,original_target_id=ref['target_id'],
                    selected_target_id=None,candidates=candidates,scope='remaining_declared_actions',
                    remaining_actions=len(steps)-index,tie_break='original_then_declared_order',
                    finite_horizon_optimality_confirmed=False,future_optimality_confirmed=False)
                if len(options)!=len(alive):
                    # No trial history may leak into the committed path.
                    leaf = empty(current,toxic)
                    blocker = dict(reason='incomplete_horizon_comparison',case_id=ref['case_id'],
                        target_ids=[r['target_id'] for r in candidates if not r['complete']])
                    leaf.update(complete=False,blocking=blocker,requested_actions=1,actions=[dict(
                        turn=action['turn'],action_index=action['action_index'],doll_id=action['doll_id'],skill_id=action['skill_id'],
                        hits=[],complete=False,action_end_break_target_ids=[],pending_break_target_ids=[],blocking=blocker,
                        target_selection=receipt)])
                    node = dict(leaves=[leaf],count=1,probability=zero,loss=None,kills=None)
                else:
                    _,tid,node = max(options,key=lambda option:option[0])
                    receipt.update(selected_target_id=tid,finite_horizon_optimality_confirmed=True)
                    for leaf in node['leaves']:
                        leaf['actions'][0]['target_selection'] = deepcopy(receipt)
        cache[key] = node
        return node

    def expand(index,current,toxic):
        node = terminal if index==len(steps) or not any(v['hp'] for v in current.values()) else cache[key_for(index,current,toxic)]
        if not node['leaves']:
            leaf = empty(current,toxic)
            leaf['requested_actions'] = len(steps)-index
            if index<len(steps):
                leaf['terminal_reason'] = 'all_declared_targets_dead'
            return [leaf]
        output = []
        for prefix in node['leaves']:
            if not prefix['complete']:
                joined = deepcopy(prefix)
                joined['requested_actions'] = len(steps)-index
                output.append(joined)
                continue
            for suffix in expand(index+1,prefix['projected_targets'],tuple(prefix.get('projected_active_toxic_ids',()))):
                for field in ('actions','projected_deaths','death_chains'):
                    if field in suffix:
                        suffix[field] = deepcopy(prefix[field])+suffix[field]
                for field in ('completed_actions','predicted_damage','effective_hp_loss','overkill'):
                    suffix[field] += prefix[field]
                suffix['requested_actions'] = len(steps)-index
                suffix['probability'] = str(Fraction(prefix['probability'])*Fraction(suffix['probability']))
                output.append(suffix)
        return output

    toxic = tuple(sorted(chain['active_toxic_ids'])) if chain is not None else ()
    root = solve(0,states,toxic)
    leaves = expand(0,states,toxic)
    result = _summarize_branches(leaves,name,timing)
    result['horizon_policy'] = dict(objective=objective,scope='remaining_declared_actions',
        finite_horizon_optimality_confirmed=result['complete'],expected_kills=str(root['kills']) if result['complete'] else None,
        terminal_on_all_declared_targets_dead=True,cache_hits=hits,unique_states=misses,terminal_calls_elided=terminal_calls,
        actual_battle_optimality_confirmed=False)
    return result


def _action_position(position, area, precision):
    caster,tiles = position[:2]
    if area and area.get('geometry'):
        caster = tuple(area['geometry']['destination'])
    movement = (precision or {}).get('pull')
    if movement:
        tiles = tuple((i,tuple(t)) for i,t in sorted(movement['target_tiles_after'].items()))
    return (caster,tiles)+position[2:]


def _skill_branches(states, steps, conditions, name, timing, limit, budget, chain, rank, policy, modifier_cache=None, intermediate=False, transition_cache=None, read_transitions=False):
    """Finite-horizon choices over declared primary slots and resource states."""
    cache = {}
    hits = misses = terminal_calls = 0
    zero, one = Fraction(0), Fraction(1)
    terminal = dict(leaves=[],count=1,probability=one,loss=zero,kills=zero)
    objective = policy['objective']
    reorder = policy.get('reorder',False)
    fixed_primary_order = policy.get('fixed_primary_order',False)
    has_effects = 'effects' in policy
    scope = 'within_turn_primary_slots_explicit_skill_target_choices' if reorder else 'fixed_primary_slots_explicit_skill_target_choices'

    extras = policy.get('extras',())
    support = policy.get('support')
    movement_state = support.get('movement_state') if support else None
    debuff_state = support.get('debuff_state') if support else None
    peritya_area = policy.get('peritya_area')
    mechty_area = policy.get('mechty_area')
    dream_state = mechty_area.get('dream_state') if mechty_area else None
    mechty_keys = mechty_area.get('fixed_keys') if mechty_area else None
    dream_cycle = dream_state.get('cycle') if dream_state is not None else None
    night = dream_state.get('night') if dream_state is not None else None
    grenade_vulnerability = bool(night and (night.get('grenades') or {}).get('pre_attack_acid_vulnerability'))
    direct_vulnerability = policy.get('acid_vulnerability',False)
    dream_crit = dream_state is not None and dream_state.get('critical_bonus',False)
    acid_tiles = dream_state is not None and 'acid_tiles' in dream_state
    tile_contact = acid_tiles and dream_state.get('acid_tile_contact',False)
    tile_ownership = dream_state.get('acid_tile_ownership') if acid_tiles else None
    tile_weakness = dream_state.get('acid_tile_weakness') if acid_tiles else None
    terrain_schedule = (dream_state or {}).get('acid_tile_action_end_schedule')
    instability_cleanses = (dream_state or {}).get('acid_tile_instability_cleanse',())
    terrain_interleaved = bool(terrain_schedule and terrain_schedule.get('interleaved'))
    if terrain_interleaved:
        projected = terrain_schedule.get('projected_boundary',False)
        if (reorder or extras) and not projected:
            raise ValueError('독장 교차 예약은 고정 아군 행동 순서에만 가능')
        allowed_boundaries = {(a['turn'],a['action_index']) for a,_ in steps}
        if projected and extras:
            # Extras share their source turn but receive a fresh execution ordinal.
            # This is an upper bound: conditional grants need not occur on every path.
            for turn in {a['turn'] for a,_ in steps}:
                last = max(i for t,i in allowed_boundaries if t==turn)
                count = sum(e['template'][0]['turn']==turn for e in extras)
                allowed_boundaries.update((turn,i) for i in range(last+1,last+count+1))
        if not set(terrain_schedule['events']) <= allowed_boundaries:
            raise ValueError('독장 교차 예약은 선언된 아군 행동 번호에만 가능')
    elif terrain_schedule and not set(terrain_schedule['events']) <= {a['turn'] for a,_ in steps}:
        raise ValueError('독장 예약은 선언된 아군 행동 턴에만 가능')
    peritya_keys = policy.get('peritya_keys')
    key_state = peritya_keys.get('state') if peritya_keys else None
    klukai = policy.get('klukai')
    strong_acid = klukai.get('strong_acid') if klukai else None
    lifecycle = bool(strong_acid and strong_acid.get('lifecycle'))
    combined = bool(lifecycle and 'toxic_lifecycle' in strong_acid)
    removal = bool(combined and 'effect_removal' in strong_acid)
    death_turn = next((e['before_turn'] for e in strong_acid['boundaries'] if e['event']=='provider_death'),None) if removal else None
    if night is not None and death_turn is not None:
        raise ValueError('밤 생존 원장과 아군 사망 관측 동시 사용 불가')
    nominal_defense = (strong_acid or {}).get('defense_research')
    modifiers = nominal_defense or (strong_acid.get('target_modifiers') if combined else None)
    defense_mode = modifiers['defense_mode'] if modifiers else None
    if defense_mode == 'none':
        defense_mode = None
    tick_damage = bool(combined and 'tick_damage' in strong_acid)
    tusk = klukai.get('tusk') if klukai else None

    zeal_cfg = klukai.get('zeal') if klukai else None
    precision = klukai.get('precision') if klukai else None
    toxic_cast = klukai.get('toxic_cast') if klukai else None
    global_ultimate = toxic_cast.get('global_ultimate') if toxic_cast else None
    ultimate_area = klukai.get('ultimate_area') if klukai else None
    pull = precision.get('pull') if precision else None
    ultimate_geometry = ultimate_area.get('geometry') if ultimate_area else None
    geometry = ultimate_geometry or (pull['geometry'] if pull else None)
    spatial = bool(klukai and klukai.get('spatial_effect_distances'))

    def chain_context(position):
        return spatial_chain_config(chain,position) if spatial else chain

    def provider_alive(turn):
        return not removal or provider_alive_at(strong_acid,turn)

    def area_context(position):
        if not ultimate_geometry:
            return ultimate_area
        return dict(ultimate_area,position=position[0],geometry=dict(ultimate_geometry,target_tiles=dict(position[1]),ally_tiles=dict(position[3]) if len(position)>3 else {}))

    def cast_positions(position, current, action, slot):
        if not geometry or slot>=primary_count:
            yield position,None
            return
        did = action['doll_id']
        allies = dict(position[3]) if len(position)>3 else {}
        occupied = frozenset(t for i,area in position_areas(position).items() if current[i]['hp'] for t in area)
        if did==1052 and 'movement' in geometry and (action['skill_id'] in ULT and ultimate_geometry or
                pull and action['skill_id']==precision['skill_id']):
            for tile,walk in reachable_walks(position[0],geometry['board_size'],geometry['blocked_tiles'],occupied|set(allies.values()),geometry['movement']):
                yield (tile,)+position[1:],walk
        elif did in allies:
            movement = dict(budget=geometry['allies']['units'][did]['budget'],costs=geometry.get('movement',{}).get('costs',{}))
            if movement_state is not None and did==1021:
                movement['budget'] = movement_receipt(position)['remaining']
            if dream_cycle is not None and did==1051 and mechty_area['rank']>=5 and position[6][0]:
                movement['budget'] += 2
            forbidden = occupied|{t for i,t in allies.items() if i!=did}
            if provider_alive(action['turn']):
                forbidden = forbidden|{position[0]}
            for tile,walk in reachable_walks(allies[did],geometry['board_size'],geometry['blocked_tiles'],forbidden,movement):
                updated = dict(allies)
                updated[did] = tile
                updated_position = position[:3]+(tuple(sorted(updated.items())),)+position[4:]
                if movement_state is not None and did==1021:
                    updated_position = updated_position[:4]+(position[4]+walk['cost'],)+position[5:]
                yield updated_position,dict(walk,doll_id=did)
        else:
            yield position,None

    def precision_context(position):
        return dict(precision,caster=position[0],target_tiles=dict(position[1]),
            pull=dict(pull,ally_tiles=dict(position[3]) if len(position)>3 else {})) if pull else precision

    def spatial_receipt(leaf,position):
        if geometry:
            leaf['projected_klukai_position'] = list(position[0]) if leaf['complete'] else None
        if geometry and 'target_footprints' in geometry:
            leaf['projected_target_footprints'] = {i:[list(t) for t in sorted(area)] for i,area in position_areas(position).items()} if leaf['complete'] else None
        if geometry and 'allies' in geometry:
            leaf['projected_ally_tiles'] = {1052:list(position[0]),**{i:list(t) for i,t in position[3]}} if leaf['complete'] else None
        if movement_state is not None:
            leaf['projected_peritya_movement'] = movement_receipt(position) if leaf['complete'] else None
        if key_state is not None:
            leaf['projected_peritya_key_state'] = key_state_receipt(position[5]) if leaf['complete'] else None
        if dream_state is not None:
            leaf['projected_mechty_dream'] = dream_receipt(position[6]) if leaf['complete'] else None
        if acid_tiles:
            leaf['projected_mechty_acid_tiles'] = acid_tile_receipt(position[7]) if leaf['complete'] else None
        if tile_contact:
            leaf['projected_mechty_acid_contact'] = acid_tile_contact(position,leaf['projected_targets']) if leaf['complete'] else None
        if night is not None:
            leaf['projected_mechty_night'] = night_receipt(position[8]) if leaf['complete'] else None
        if pull:
            leaf['projected_target_tiles'] = {i:list(t) for i,t in position[1]} if leaf['complete'] else None

    def movement_receipt(position):
        total = geometry['allies']['units'][1021]['budget']+(2 if key_state is not None and position[5][1] else 0)
        spent = position[4]
        return dict(budget=total,spent=spent,remaining=total-spent,moved_before=spent>0,
                    damage_bonus_percent=min(total-spent,3)*10,actual_application_confirmed=False)

    def action_conditions(refs, acid, toxic, zeal, current, support_movement=None, ring_bonus=0, imprint_bonus=0, mechty_bonus=0, mechty_crit=0, night_state=None, terrain_targets=frozenset()):
        if not (mechty_area and mechty_area.get('imprint')) and night_state is None and not mechty_crit and not mechty_bonus and not modifiers and not zeal_cfg and support_movement is None and debuff_state is None and not peritya_keys and not ring_bonus and not imprint_bonus and not (peritya_area and 'enemy_buffs' in peritya_area) and not mechty_keys and not direct_vulnerability and not terrain_targets:
            return conditions
        selected = {}
        for ref in refs:
            tid = ref['target_id']
            buff_defense = sum(b[2] for b in current[tid]['enemy_buffs']) if 'enemy_buffs' in current[tid] else None
            stacks = acid.get(tid,(0,0))[0] if lifecycle else acid.get(tid,0) if nominal_defense else 0
            infected = tid in dict(toxic) if combined else False
            bonus = 50*zeal if zeal_cfg and ref['skill_id']//10000==1052 and ref['skill_id'] in ACID_SKILLS else 0
            movement_bonus = support_movement['damage_bonus_percent']*10 if support_movement is not None and ref['hit_source']=='hypothetical_peritya_support' else 0
            debuff_count = (debuff_state[tid]+int(bool(stacks))+int(infected)
                if debuff_state is not None and ref.get('doll_id',ref['skill_id']//10000)==1021 and ref['skill_id'] in ACID_SKILLS else None)
            key_bonus, stability_bonus = key_attack_terms(peritya_keys['keys'],ref['skill_id'],tid in peritya_keys['immune'],ref['hit_source']!='hypothetical_peritya_area') if peritya_keys else (0,0)
            # The keyed Erosion variant already carries +4 in its raw stability argument.
            if ref['skill_id'] in (10210511,10210512):
                stability_bonus = 0
            basic_bonus = mechty_bonus if ref['skill_id'] in MECHTY_BASIC else 0
            crit_bonus = mechty_crit if ref['skill_id']==10510102 else 0
            sleep_bonus,guardian_bonus = night_damage_terms(night_state,ref) if night_state is not None else (0,0)
            mechty_imprint = 200 if mechty_area and mechty_area.get('imprint') and ref['skill_id'] in MECHTY_BASIC else 0
            excitement = 50*night_state[6] if night_state is not None and len(night_state)>6 and ref['skill_id'] in ACID_SKILLS else 0
            own_area = ref.get('doll_id',ref['skill_id']//10000)==1021 and ref['hit_source']!='hypothetical_peritya_support'
            ring_term = ring_bonus if own_area else 0
            imprint_term = imprint_bonus if own_area else 0
            vulnerability = bool(direct_vulnerability and ref['skill_id'] in ACID_SKILLS and dict(current[tid].get('mechty_key_debuffs',())).get(341101,0)>0)
            terrain_bonus = tid in terrain_targets and ref['skill_id'] in ACID_SKILLS
            for broken in (False,True):
                key = ref['case_id'],broken
                if key not in conditions:
                    continue
                if not mechty_imprint and not excitement and not sleep_bonus and not guardian_bonus and not crit_bonus and not basic_bonus and not modifiers and not bonus and not movement_bonus and debuff_count is None and not key_bonus and not stability_bonus and not ring_term and not imprint_term and buff_defense is None and not vulnerability and not terrain_bonus:
                    selected[key] = conditions[key]
                    continue
                cache_key = key,stacks,infected,bonus,movement_bonus,debuff_count,key_bonus,stability_bonus,ring_term,imprint_term,buff_defense,basic_bonus,crit_bonus,sleep_bonus,guardian_bonus,mechty_imprint,excitement,vulnerability,terrain_bonus,defense_mode
                if cache_key not in modifier_cache:
                    modifier_cache[cache_key] = resolve_target_condition(conditions[key],ref,stacks,infected,(klukai or {}).get("rank",0),
                        defense_mode,intermediate,bonus,movement_bonus,debuff_count,key_bonus,stability_bonus,ring_term,imprint_term,buff_defense,basic_bonus,crit_bonus,sleep_bonus,guardian_bonus,mechty_imprint,excitement,vulnerability,terrain_bonus,
                        include_toxic_bonus=not bool(nominal_defense))
                selected[key] = modifier_cache[cache_key]
                if mechty_keys:
                    selected[key] = dict(selected[key],base_prediction=conditions[key]['base_prediction'])
        return selected

    def toxic_ids(toxic):
        return list(dict(toxic)) if combined else list(toxic)
    def next_toxic(leaf):
        return tuple(sorted(leaf['projected_toxic_durations'].items())) if combined else tuple(leaf.get('projected_active_toxic_ids',()))
    primary_count = len(steps)
    recast_slots = {i:e for i,e in enumerate(extras,primary_count) if e['trigger']=='ultimate_recast'}
    steps = list(steps)+[e['template'] for e in extras]
    if extras:
        scope = 'within_turn_primary_and_granted_extra_slots'

    def key_for(remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position):
        return (remaining,tuple((i,tuple(sorted(v.items()))) for i,v in sorted(current.items())),toxic,
                tuple(sorted(resources.items())),cursor if extras else None,used if support else None,counter if klukai else None,tuple(sorted(acid.items())) if strong_acid else None,tusk_counter if tusk else None,zeal if zeal_cfg else None,position)

    def empty(current,toxic,resources,used,counter,acid,tusk_counter,zeal,position):
        cfg = dict(chain,active_toxic_ids=toxic_ids(toxic)) if chain is not None else None
        leaf = _replay(current,[],conditions,name,timing,chain=cfg,chain_rank=rank)
        leaf.update(probability='1',projected_resources=resource_receipt(resources))
        spatial_receipt(leaf,position)
        if combined:
            leaf['projected_toxic_durations'] = dict(toxic)
        if support:
            leaf['projected_support_used'] = used
        if klukai:
            leaf['projected_klukai_counter'] = counter
        if zeal_cfg:
            leaf['projected_zeal_stacks'] = zeal
        if tusk:
            leaf['projected_tusk_counter'] = tusk_counter
        if strong_acid:
            leaf['projected_strong_acid_stacks'] = stack_counts(acid) if lifecycle else dict(acid)
            if lifecycle:
                leaf['projected_strong_acid_durations'] = durations(acid)
        return leaf

    def combine(leaves,remaining,after,slot,cursor,used,support_rule,counter,acid,boundary_receipts,toxic,tusk_counter,zeal,position,current):
        probability = loss = kills = zero
        count = 0
        next_resources = []
        next_remaining = []
        next_used = []
        next_counter = []
        next_acid = []
        next_tusk = []
        next_zeal = []
        next_position = []
        infeasible = False
        alive = provider_alive(cursor[0])
        # Re-run only the post-action transaction when a new critical decision
        # is needed. The already resolved direct action is never replayed.
        pending = [(leaf, {}, Fraction(leaf['probability'])) for leaf in reversed(leaves)]
        leaves = []
        can_branch = bool((chain or {}).get('formula', {}).get('assume_independent_death_hits'))

        def split(block, original, decisions, weight):
            if not block or block.get('reason') != 'critical_branch_required':
                return False
            if len(leaves)+len(pending)+2 > limit:
                raise ValueError('동적 스킬 치명타 경로 상한 초과')
            key = tuple(block['decision_key'])
            rate = Fraction(block['rate'])
            if key in decisions or not 0 < rate < 1:
                raise ValueError('잘못된 후처리 치명타 분기')
            for critical,p in ((True,rate),(False,1-rate)):
                pending.append((original,dict(decisions) | {key:critical},weight*p))
            return True

        while pending:
            original, decisions, weight = pending.pop()
            if decisions:
                if budget[0] <= 0:
                    raise ValueError('치명타 분기 전체 재생 상한 초과')
                budget[0] -= 1
            leaf = _copy_transition(original) if can_branch else original
            leaf['probability'] = str(weight)
            position_after = position
            if removal:
                leaf['actions'][0]['klukai_provider_alive'] = alive
            if geometry and leaf['complete']:
                a = leaf['actions'][0]
                position_after = _action_position(position,a.get('ultimate_area'),a.get('precision') or a.get('peritya_area'))
            if combined:
                leaf['projected_toxic_durations'] = dict(refresh_toxic_after_action(toxic,leaf))
            changed = apply_area_cooldown(after,leaf) if peritya_area else after
            if has_effects:
                effect_policy = policy if alive else dict(policy,effects=[e for e in policy['effects'] if e['recipient_doll_id']!=1052])
                changed,effects = apply_resource_effects(effect_policy,changed,leaf)
                leaf['actions'][0]['resource_effects'] = effects
            used_after = used
            if support:
                action_receipt = leaf['actions'][0]
                fired = any(h['hit_source']=='hypothetical_peritya_support' for h in action_receipt['hits'])
                receipt = dict(used_before=used,used_after=used,cap=support['cap'],fired=fired,
                               case_id=support_rule['ref']['case_id'] if support_rule else None,
                               nominal_gain=0,applied_point_gain=0)
                if fired and (not (support.get('multi') or support.get('spatial')) or leaf['complete']):
                    used_after += 1
                    points,cds = changed[1021]
                    gain = support_rule['gain']
                    updated = min(policy['units'][1021]['cap'],points+gain)
                    changed = dict(changed)
                    changed[1021] = (updated,cds)
                    receipt.update(used_after=used_after,nominal_gain=gain,applied_point_gain=updated-points)
                elif not fired:
                    hit = action_receipt['hits'][0] if action_receipt['hits'] else None
                    receipt['reason'] = ('not_declared' if support_rule is None else 'nominal_turn_cap' if used>=support['cap']
                                         else 'direct_hit_incomplete' if hit is None else 'nonpositive_direct_damage' if not hit['predicted_damage']
                                         else 'direct_target_dead' if not hit['after']['hp'] else 'support_incomplete')
                if support_rule and 'movement_state' in support_rule:
                    receipt['movement_state'] = support_rule['movement_state']
                if support_rule and 'range_check' in support_rule:
                    receipt['range_check'] = support_rule['range_check']
                    if not fired and receipt['reason']=='support_incomplete' and not support_rule['range_check']['in_range']:
                        receipt['reason'] = 'support_outside_declared_range'
                if support.get('spatial') and 'spatial_support_selection' in action_receipt:
                    selection = action_receipt['spatial_support_selection']
                    receipt['selection'] = selection
                    receipt['case_id'] = next((h['case_id'] for h in action_receipt['hits'] if h['hit_source']=='hypothetical_peritya_support'),None)
                    if not fired:
                        receipt['reason'] = 'support_incomplete' if selection['selected_target_id'] is not None else 'no_eligible_surviving_positive_hit'
                if support.get('multi') or support.get('spatial'):
                    receipt['hit_case_ids'] = [h['case_id'] for h in action_receipt['hits'] if h['hit_source']=='hypothetical_peritya_support']
                    receipt['complete'] = leaf['complete']
                grenade = action_receipt.get('mechty_grenades',{})
                if 'support_used_after' in grenade and leaf['complete']:
                    receipt['used_after_direct'] = used_after
                    used_after = grenade['support_used_after']
                    receipt.update(used_after=used_after,grenade_support_count=used_after-receipt['used_after_direct'],
                                   grenade_applied_point_gain=0)
                action_receipt['peritya_support'] = receipt
                leaf['projected_support_used'] = used_after
            if key_state is not None and leaf['complete']:
                updated,receipt = advance_key_state(peritya_keys['keys'],position_after[5],leaf['actions'][0],
                    movement_receipt(position) if movement_state is not None else None,slot<primary_count)
                position_after = position_after[:5]+(updated,)+position_after[6:]
                if receipt is not None:
                    points,cds = changed[1021]
                    gain = min(policy['units'][1021]['cap']-points,receipt['nominal_point_gain'])
                    changed = dict(changed)
                    changed[1021] = (points+gain,cds)
                    receipt['applied_point_gain'] = gain
                    leaf['actions'][0]['peritya_key_state'] = receipt
            if leaf['complete']:
                for event in leaf['actions'][0].get('mechty_grenades',{}).get('events',()):
                    extra = event.get('support')
                    if extra is None:
                        continue
                    if not extra['fired']:
                        extra['applied_point_gain'] = 0
                        continue
                    points,cds = changed[1021]
                    gain = min(policy['units'][1021]['cap']-points,extra['nominal_gain'])
                    changed = dict(changed)
                    changed[1021] = (points+gain,cds)
                    extra['applied_point_gain'] = gain
                    leaf['actions'][0]['peritya_support']['grenade_applied_point_gain'] += gain
                    if key_state is None:
                        continue
                    key_action = dict(doll_id=1051,hits=[dict(h,hit_source='hypothetical_peritya_support') for h in extra['hits']])
                    updated,key_report = advance_key_state(peritya_keys['keys'],position_after[5],key_action,movement_receipt(position),False)
                    position_after = position_after[:5]+(updated,)+position_after[6:]
                    if key_report is not None:
                        points,cds = changed[1021]
                        gain = min(policy['units'][1021]['cap']-points,key_report['nominal_point_gain'])
                        changed[1021] = (points+gain,cds)
                        key_report['applied_point_gain'] = gain
                        extra['peritya_key_state'] = key_report
            if dream_state is not None and leaf['complete']:
                a = leaf['actions'][0]
                old = position_after[6]
                new = dream_advance(old,a['skill_id'],mechty_area['rank'])
                position_after = position_after[:6]+(new,)+position_after[7:]
                if acid_tiles and old[0] and a.get('mechty_area'):
                    tiles,receipt = acid_tile_cast(position_after[7],a['mechty_area']['center_tile'],geometry,ownership=tile_ownership,source_skill_id=a['skill_id'])
                    position_after = position_after[:7]+(tiles,)+position_after[8:]
                    a['mechty_acid_tiles'] = receipt
                if acid_tiles:
                    for event in a.get('mechty_grenades',{}).get('events',()):
                        if 'acid_tile_candidate_skill_id' in event:
                            tiles,receipt = acid_tile_cast(position_after[7],event['center_tile'],geometry,ownership=tile_ownership,source_skill_id=event['acid_tile_candidate_skill_id'])
                            position_after = position_after[:7]+(tiles,)+position_after[8:]
                            event['acid_tiles'] = receipt
                if a['doll_id']==1051:
                    a['mechty_dream'] = dict(before=dream_receipt(old),after=dream_receipt(new),
                        basic_bonus_consumed=bool(old[1] and a['skill_id'] in MECHTY_BASIC))
                    if dream_cycle is not None:
                        gain = dream_basic_gain(old,a['skill_id'],mechty_area['rank'])
                        points,cds = changed[1051]
                        updated = min(policy['units'][1051]['cap'],points+gain)
                        changed = dict(changed)
                        changed[1051] = (updated,cds)
                        a['mechty_dream'].update(nominal_basic_point_gain=gain,applied_basic_point_gain=updated-points)
            if night is not None and leaf['complete'] and 'mechty_grenades' in leaf['actions'][0]:
                grenade = leaf['actions'][0]['mechty_grenades']
                if night['grenades'].get('basic_bonus') is not None:
                    new = (position_after[6][0],grenade['basic_bonus']['after_remaining'])
                    position_after = position_after[:6]+(new,)+position_after[7:]
                    leaf['actions'][0]['mechty_dream']['after_grenades'] = dream_receipt(new)
                if night['grenades']['carry_alternation']:
                    ns = position_after[8]
                    position_after = position_after[:8]+(ns[:8]+(grenade['next_kind'],),)
                if night['grenades']['basic_resource']:
                    points,cds = changed[1051]
                    cap = policy['units'][1051]['cap']
                    dream_active = bool(position[6][0])
                    grants = []
                    for event in grenade['events']:
                        if event['kind'] != 'basic':
                            continue
                        nominal = (2 if mechty_area['rank']>=5 else 1) if dream_active else 0
                        gain = min(cap-points,nominal)
                        grants.append(dict(grenade_index=event['index'],nominal_gain=nominal,
                                           applied_gain=gain,points_before=points,points_after=points+gain))
                        points += gain
                    changed = dict(changed)
                    changed[1051] = (points,cds)
                    grenade['basic_resource'] = dict(dream_active=dream_active,events=grants,
                        applied_gain=sum(e['applied_gain'] for e in grants),actual_trigger_confirmed=False)
            if night is not None and night['damage_buffs'] and leaf['complete']:
                action_receipt = leaf['actions'][0]
                boosted = [h['case_id'] for h in action_receipt['hits'] if h.get('target_modifier_hypothesis',{}).get('mechty_guardian_bonus_permille')]
                if boosted:
                    action_receipt['mechty_guardian_activation'] = dict(parent_buff_id=105107,temporary_child_buff_id=1051072,
                        hit_case_ids=boosted,activation_count=1,child_consumed_after_support=True,parent_consumed=False,
                        actual_trigger_confirmed=False)
            if night is not None and night['action_end_recovery'] is not None and leaf['complete'] and sleepwalking_active(position_after[8]) and leaf['actions'][0]['doll_id']==1051:
                updated,receipt = sleepwalking_recovery(position_after[8],night['action_end_recovery'])
                position_after = position_after[:8]+(updated,)
                receipt['grenade_damage_omitted'] = night.get('grenades') is None
                leaf['actions'][0]['mechty_sleepwalking_recovery'] = receipt
            counter_after = counter
            events = []
            if klukai:
                if alive:
                    changed,counter_after,events = apply_klukai_resource(policy,changed,counter,leaf)
                leaf['actions'][0]['klukai_resource'] = dict(counter_before=counter,counter_after=counter_after,events=events)
                leaf['projected_klukai_counter'] = counter_after
            if precision and alive:
                changed = apply_precision_reward(policy,changed,leaf)
            zeal_after = zeal
            if zeal_cfg and alive:
                zeal_after,receipt = advance_zeal(zeal_cfg,klukai['rank'],zeal,leaf,events)
                leaf['actions'][0]['zeal'] = receipt
                leaf['projected_zeal_stacks'] = zeal_after
            elif zeal_cfg:
                leaf['projected_zeal_stacks'] = zeal
            acid_after = acid
            if strong_acid:
                counts = stack_counts(acid) if lifecycle else acid
                counts_after, grants = _strong_acid_step(strong_acid,counts,leaf,events)
                receipt = dict(stacks_before=dict(counts),stacks_after=dict(counts_after),events=grants)
                acid_after = counts_after
                if lifecycle:
                    acid_after = refresh_lifecycle(strong_acid,acid,counts_after,grants)
                    receipt.update(durations_before=durations(acid),durations_after=durations(acid_after),
                                   preceding_boundaries=deepcopy(boundary_receipts))
                    leaf['projected_strong_acid_durations'] = durations(acid_after)
                leaf['actions'][0]['strong_acid'] = receipt
                leaf['projected_strong_acid_stacks'] = dict(counts_after)
            if global_ultimate and alive:
                acid_after = apply_global_ultimate(global_ultimate,toxic_cast,leaf,acid_after,death_chain_snapshot(chain_context(position_after),acid_after,'post_action_grants'),
                    10*zeal if zeal_cfg and zeal_cfg['leap_key'] else 0,decisions=decisions)
                if can_branch and split((leaf.get('blocking') or {}).get('detail'),original,decisions,weight):
                    continue
                leaf['projected_strong_acid_stacks'] = stack_counts(acid_after)
                leaf['projected_strong_acid_durations'] = durations(acid_after)
                leaf['actions'][0]['strong_acid'].update(stacks_after=stack_counts(acid_after),durations_after=durations(acid_after))
            tusk_after = tusk_counter
            if tusk:
                tusk_after,tusk_receipt = count_action_bursts(tusk_counter,leaf,count_forced=bool(toxic_cast and toxic_cast['count_forced_for_tusk']))
                leaf['actions'][0]['tusk_counter'] = tusk_receipt
                leaf['projected_tusk_counter'] = tusk_after
            rest = remaining
            if extras:
                grants = []
                action_receipt = leaf['actions'][0]
                action_receipt['action_kind'] = 'primary' if slot<primary_count else 'extra'
                action_receipt['consumed_extra_slot_case_id'] = steps[slot][1][0]['case_id'] if leaf['complete'] and slot>=primary_count else None
                if leaf['complete'] and slot<primary_count:
                    hit = action_receipt['hits'][0]
                    killed = hit['before']['hp']>0 and hit['after']['hp']==0
                    source = steps[slot][1][0]['case_id']
                    for i,e in enumerate(extras,primary_count):
                        if (e['source_base_case_id'],e['source_skill_id'])!=(source,action_receipt['skill_id']):
                            continue
                        if e['trigger']=='direct_target_killed' and not killed:
                            continue
                        if e['trigger']=='ultimate_recast' and not action_receipt.get('ultimate_area',{}).get('nominal_recast_eligible'):
                            continue
                        grants.append(i)
                    rest = tuple(sorted(remaining+tuple(grants)))
                action_receipt['granted_extra_slot_case_ids'] = [steps[i][1][0]['case_id'] for i in grants]
                area = action_receipt.get('ultimate_area')
                if area and recast_slots:
                    area['automatic_recast'] = slot in recast_slots or any(i in recast_slots for i in grants)
                    area['recast_executed'] = slot in recast_slots
                    area['recast_granted'] = any(i in recast_slots for i in grants)
                    if slot in recast_slots:
                        area['recast_resource_mode'] = recast_slots[slot]['recast_resource_mode']
            if (terrain_schedule and leaf['complete'] and
                    (cursor in terrain_schedule['events'] if terrain_interleaved else
                     cursor[0] in terrain_schedule['events'] and not any(steps[i][0]['turn']==cursor[0] for i in rest))):
                updated,report = apply_scheduled_action_end(terrain_schedule,cursor[0],
                    acid_tile_contact(position_after,leaf['projected_targets']),leaf['projected_targets'],
                    set(leaf.get('projected_active_toxic_ids',())) if alive else set(),
                    chain=death_chain_snapshot(chain_context(position_after),acid_after,'scheduled_enemy_action_end') if chain is not None and alive else None,rank=rank,boundary=cursor,decisions=decisions)
                if can_branch and split((report.get('death_chain') or {}).get('blocking'),original,decisions,weight):
                    continue
                leaf['actions'][0]['scheduled_terrain_action_end'] = report
                if not report['complete']:
                    leaf.update(complete=False,blocking=dict(reason=report['blocking_reason']))
                else:
                    leaf['projected_targets'] = updated
                    dead = set()
                    for row in report['targets']:
                        leaf['predicted_damage'] += row['assumed_damage']
                        leaf['effective_hp_loss'] += row['effective_hp_loss']
                        leaf['overkill'] += row['overkill']
                        if row['hp_before']>0 and row['hp_after']==0:
                            tid = row['target_id']
                            dead.add(tid)
                            leaf['projected_deaths'].append(dict(target_id=tid,turn=cursor[0],action_index=cursor[1],source='scheduled_terrain_action_end'))
                    burst = report.get('death_chain')
                    if burst is not None:
                        leaf['death_chains'].append(dict(turn=cursor[0],action_index=cursor[1],**burst))
                        for event in burst['bursts']:
                            for hit in event['hits']:
                                leaf['predicted_damage'] += hit['assumed_damage']
                                leaf['effective_hp_loss'] += hit['effective_hp_loss']
                                leaf['overkill'] += hit['overkill']
                                if not hit['hp_after']:
                                    tid = hit['target_id']
                                    dead.add(tid)
                                    leaf['projected_deaths'].append(dict(target_id=tid,turn=cursor[0],action_index=cursor[1],source='scheduled_terrain_death_burst',death_burst_origin=event['origin']))
                        leaf['projected_active_toxic_ids'] = burst['projected_active_toxic_ids']
                        if combined:
                            leaf['projected_toxic_durations'] = dict(refresh_toxic_after_action(
                                leaf['projected_toxic_durations'].items(),dict(actions=[],death_chains=[burst],projected_active_toxic_ids=burst['projected_active_toxic_ids'])))
                    if 'projected_active_toxic_ids' in leaf:
                        leaf['projected_active_toxic_ids'] = [i for i in leaf['projected_active_toxic_ids'] if i not in dead]
                    if combined:
                        for tid in dead:
                            leaf['projected_toxic_durations'].pop(tid,None)
                    if strong_acid:
                        acid_after = {i:v for i,v in acid_after.items() if i not in dead}
                        leaf['projected_strong_acid_stacks'] = stack_counts(acid_after) if lifecycle else dict(acid_after)
                        if lifecycle:
                            leaf['projected_strong_acid_durations'] = durations(acid_after)
                        leaf['actions'][0]['strong_acid'].update(stacks_after=leaf['projected_strong_acid_stacks'])
                        if lifecycle:
                            leaf['actions'][0]['strong_acid'].update(durations_after=durations(acid_after))
            leaves.append(leaf)
            next_used.append(used_after)
            next_counter.append(counter_after)
            next_zeal.append(zeal_after)
            next_tusk.append(tusk_after)
            next_acid.append(acid_after)
            next_position.append(position_after)
            spatial_receipt(leaf,position_after)
            if tile_contact and leaf['complete']:
                leaf['actions'][0]['mechty_acid_contact'] = acid_tile_contact_change(
                    acid_tile_contact(position,current),leaf['projected_mechty_acid_contact'])
            next_remaining.append(rest)
            next_resources.append(changed)
            leaf['projected_resources'] = resource_receipt(changed)
            if tick_damage:
                attach_tick_totals(leaf,boundary_receipts)
            if not leaf['complete']:
                count += 1
                continue
            child = solve(rest,leaf['projected_targets'],next_toxic(leaf),changed,cursor,used_after,counter_after,acid_after,tusk_after,zeal_after,position_after)
            count += child['count']
            if (extras or geometry) and child.get('infeasible'):
                infeasible = True
            probability += Fraction(leaf['probability'])*child['probability']
            if child['probability']==one:
                weight = Fraction(leaf['probability'])
                loss += weight*(leaf['effective_hp_loss']+child['loss'])
                kills += weight*(len(leaf['projected_deaths'])+child['kills'])
        if count>limit:
            raise ValueError('동적 스킬 치명타 경로 상한 초과')
        return dict(leaves=leaves,count=count,probability=probability,
                    loss=loss if probability==one else None,kills=kills if probability==one else None,
                    after=after,next_resources=next_resources,next_remaining=next_remaining,cursor=cursor,infeasible=infeasible,next_used=next_used,next_counter=next_counter,next_acid=next_acid,next_tusk=next_tusk,next_zeal=next_zeal,next_position=next_position)

    def solve(remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position, *, boundary_decisions=None):
        nonlocal hits,misses,terminal_calls
        if not remaining or not any(v['hp'] for v in current.values()):
            terminal_calls += 1
            return terminal
        else:
            key = key_for(remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position)
            if boundary_decisions:
                key += (tuple(sorted(boundary_decisions.items())),)
            if key in cache:
                hits += 1
                return cache[key]
            misses += 1
            original_args = (remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position)
            if extras:
                turn = min(steps[i][0]['turn'] for i in remaining)
                first = next(a for a,_ in steps[:primary_count] if a['turn']==turn)
                action = dict(first,action_index=cursor[1]+1 if turn==cursor[0] else first['action_index'])
                previous_turn = cursor[0]
            else:
                index = len(steps)-len(remaining)
                action,refs = steps[index]
                previous_turn = steps[index-1][0]['turn'] if index else policy['checkpoint_turn']
            first_slot = next(i for i in remaining if steps[i][0]['turn']==action['turn']) if extras else remaining[0]
            base = steps[first_slot][1][0]['case_id']
            boundary = action['turn'],action['action_index']
            alive = provider_alive(action['turn'])
            boundary_receipts = []
            if tick_damage:
                current = deepcopy(current)
            if terrain_schedule and (action['turn']>previous_turn or instability_cleanses):
                current = advance_terrain_instability(current,action['turn'],instability_cleanses,interleaved=terrain_interleaved)
            if (mechty_keys is not None or grenade_vulnerability) and action['turn']>previous_turn:
                current = mechty_key_tick(current,action['turn']-previous_turn)
            if combined:
                acid,toxic,boundary_receipts = advance_combined_lifecycle(strong_acid,acid,toxic,current,previous_turn,action['turn'],chain_context(position),rank,10*zeal if zeal_cfg and zeal_cfg['leap_key'] else 0,decisions=boundary_decisions)
            elif lifecycle:
                acid,boundary_receipts = advance_lifecycle(strong_acid,acid,current,previous_turn,action['turn'])
            if tusk:
                tusk_counter = count_boundaries(tusk_counter,boundary_receipts)
            before = tick_resources(policy,resources,action['turn']-previous_turn)
            if not alive:
                elapsed_alive = max(0,death_turn-1-previous_turn)
                before[1052] = tick_resources(policy,resources,elapsed_alive)[1052]
            turn_used = 0 if action['turn']>previous_turn else used
            if movement_state is not None and action['turn']>previous_turn:
                position = position[:4]+(0,)+position[5:]
            if key_state is not None and action['turn']>previous_turn:
                position = position[:5]+(key_turn(position[5],action['turn']-previous_turn),)+position[6:]
            if dream_state is not None and action['turn']>previous_turn:
                position = position[:6]+(dream_tick(position[6],action['turn']-previous_turn),)+position[7:]
            if acid_tiles and action['turn']>previous_turn:
                position = position[:7]+(acid_tile_tick(position[7],action['turn']-previous_turn),)+position[8:]
            if night is not None and action['turn']>previous_turn:
                position = position[:8]+(night_tick(position[8],action['turn']-previous_turn,policy['units'][1051]['tick']),)
            if tick_damage:
                blocked = next((e for e in boundary_receipts if not e.get('conditional_tick_complete',True)),None)
                critical_block = (blocked['conditional_tick_chain'].get('blocking') if blocked else None)
                if critical_block and critical_block['reason']=='critical_branch_required':
                    # The enemy boundary precedes the next allied choice. Replay
                    # from its unchanged inputs, then optimize each observed outcome.
                    decision_key = tuple(critical_block['decision_key'])
                    rate = Fraction(critical_block['rate'])
                    if decision_key in (boundary_decisions or {}) or not 0 < rate < 1:
                        raise ValueError('잘못된 턴 경계 치명타 분기')
                    variants = []
                    count = 0
                    probability = loss = kills = zero
                    infeasible = False
                    for critical, weight in ((False,1-rate),(True,rate)):
                        if budget[0] <= 0:
                            raise ValueError('치명타 분기 전체 재생 상한 초과')
                        budget[0] -= 1
                        decisions = dict(boundary_decisions or {}) | {decision_key:critical}
                        child = solve(*original_args,boundary_decisions=decisions)
                        variants.append((decisions,weight))
                        count += child['count']
                        if count>limit:
                            raise ValueError('동적 스킬 치명타 경로 상한 초과')
                        probability += weight*child['probability']
                        infeasible = infeasible or child.get('infeasible',False)
                        if child['probability']==one:
                            loss += weight*child['loss']
                            kills += weight*child['kills']
                    node = dict(boundary_variants=variants,count=count,probability=probability,
                                loss=loss if probability==one else None,kills=kills if probability==one else None,
                                infeasible=infeasible)
                    cache[key] = node
                    return node
                if blocked is not None or not any(v['hp'] for v in current.values()):
                    leaf = empty(current,toxic,before,turn_used,counter,acid,tusk_counter,zeal,position)
                    leaf['terminal_strong_acid_boundaries'] = deepcopy(boundary_receipts)
                    leaf['requested_actions'] = len(remaining)
                    leaf['terminal_reason'] = 'incomplete_tick_death_chain' if blocked is not None else 'all_declared_targets_dead'
                    if extras:
                        leaf['unspent_extra_slot_case_ids'] = [steps[j][1][0]['case_id'] for j in remaining if j>=primary_count]
                    attach_tick_totals(leaf,boundary_receipts)
                    if blocked is not None:
                        report = blocked['conditional_tick_chain']
                        leaf.update(complete=False,blocking=dict(reason='unresolved_tick_death_critical',detail=report['blocking']) if report.get('blocking') else dict(reason='missing_tick_death_burst_damage',missing=report['missing_damage']))
                    node = dict(leaves=[],terminal_leaf=leaf,count=1,probability=zero if blocked is not None else one,
                                loss=None if blocked is not None else Fraction(leaf['effective_hp_loss']),
                                kills=None if blocked is not None else Fraction(len(leaf['projected_deaths'])))
                    cache[key] = node
                    return node
            entry = None
            if dream_cycle is not None and action['turn']>previous_turn and action['turn'] in dream_cycle and any(v['hp'] for v in current.values()):
                updated,before,entry = dream_entry(position[6],before,dream_cycle[action['turn']],action['turn'],mechty_area['rank'])
                position = position[:6]+(updated,)+position[7:]
                if not entry['complete']:
                    leaf = empty(current,toxic,before,turn_used,counter,acid,tusk_counter,zeal,position)
                    leaf.update(complete=False,blocking=dict(reason='mechty_dream_cast_infeasible',detail=entry),requested_actions=len(remaining))
                    if tick_damage:
                        attach_tick_totals(leaf,boundary_receipts)
                    node = dict(leaves=[],terminal_leaf=leaf,count=1,probability=zero,loss=None,kills=None,infeasible=True)
                    cache[key] = node
                    return node
            awaken_entry = None
            if night is not None and night['awakening'] is not None and action['turn']>previous_turn and action['turn']==night['awakening']['turn'] and any(v['hp'] for v in current.values()):
                position,awaken_entry = sleepwalking_awaken(position[8],position,current,geometry,night['awakening'])
                if not awaken_entry['complete']:
                    leaf = empty(current,toxic,before,turn_used,counter,acid,tusk_counter,zeal,position)
                    leaf.update(complete=False,blocking=dict(reason='mechty_awakening_infeasible',detail=awaken_entry),requested_actions=len(remaining))
                    if tick_damage:
                        attach_tick_totals(leaf,boundary_receipts)
                    node = dict(leaves=[],terminal_leaf=leaf,count=1,probability=zero,loss=None,kills=None,infeasible=True)
                    cache[key] = node
                    return node
            leap_entry = None
            if night is not None and night['sleepwalking'] and sleepwalking_active(position[8]) and action['turn']>previous_turn and any(v['hp'] for v in current.values()):
                updated,before,leap_entry = sleepwalking_turn_start(night,position[8],before,action['turn'])
                position = position[:8]+(updated,)
            night_entry = None
            if night is not None and action['turn']>previous_turn and action['turn'] in night['casts'] and any(v['hp'] for v in current.values()):
                updated,before,tiles,night_entry = night_cast(night,position[8],position[6],before,night['casts'][action['turn']],position,current,geometry,action['turn'],ownership=tile_ownership)
                position = position[:7]+(tiles,updated)
                if not night_entry['complete']:
                    leaf = empty(current,toxic,before,turn_used,counter,acid,tusk_counter,zeal,position)
                    leaf.update(complete=False,blocking=dict(reason='mechty_night_cast_infeasible',detail=night_entry),requested_actions=len(remaining))
                    if tick_damage:
                        attach_tick_totals(leaf,boundary_receipts)
                    node = dict(leaves=[],terminal_leaf=leaf,count=1,probability=zero,loss=None,kills=None,infeasible=True)
                    cache[key] = node
                    return node
            cfg = dict(chain,active_toxic_ids=toxic_ids(toxic),provider_alive=chain['provider_alive'] and alive) if chain is not None else None
            cfg = death_chain_snapshot(cfg,acid,'allied_action_start')
            candidates, options = [], []
            incomplete = False
            slots = tuple(i for i in remaining if steps[i][0]['turn']==action['turn']) if reorder else remaining[:1]
            if fixed_primary_order:
                # Keep the original primary order, but allow the same granted
                # extras and recast precedence as the adaptive search.
                first_primary = next((i for i in slots if i<primary_count),None)
                slots = tuple(i for i in slots if i>=primary_count or i==first_primary)
            pending_recasts = tuple(i for i in slots if i in recast_slots)
            if pending_recasts:
                slots = pending_recasts
                first_slot = slots[0]
                base = steps[first_slot][1][0]['case_id']
            for slot in slots:
                slot_base = steps[slot][1][0]['case_id']
                rest = tuple(i for i in remaining if i!=slot)
                declared_options = policy['options'][slot_base]
                if policy.get('first_alive_fallback'):
                    # Never skip a living candidate because its operands or
                    # resources are missing. Such a path must remain blocked.
                    declared_options = [next((c for c in declared_options if current[c[1][0]['target_id']]['hp']),declared_options[0])]
                for choice, candidate_area, cast_position, walk, center_tile in ((c,ctx,pos,w,tile) for c in declared_options
                        for pos,w in cast_positions(position,current,c[0],slot)
                        for ctx in ultimate_landing_contexts(area_context(pos),c[0],c[1][0])
                        for tile in area_center_candidates(peritya_area,c[0],c[1][0],current,pos)):
                    a,rows = choice
                    ref = rows[0]
                    after,reasons = cast_resources(policy,before,a,ignore_cooldown=slot in recast_slots and recast_slots[slot]['recast_resource_mode']=='normal_cost_ignore_cooldown')
                    if not current[ref['target_id']]['hp']:
                        reasons.append('dead_target')
                    if not alive and a['doll_id']==1052:
                        reasons.append('klukai_provider_dead')
                    footprint, geometry_reasons = ultimate_geometry_candidate(candidate_area,a,ref,current,cast_position[0] if geometry else None)
                    reasons.extend(geometry_reasons)
                    if pull:
                        precision_footprint, precision_reasons = precision_geometry_candidate(precision,a,ref,current,cast_position[0],dict(cast_position[1]))
                        reasons.extend(precision_reasons)
                        if precision_footprint is not None:
                            footprint = precision_footprint
                    peritya_plan, peritya_reasons, peritya_refs = area_candidate(peritya_area,a,ref,current,cast_position,center_tile)
                    reasons.extend(peritya_reasons)
                    if peritya_plan is not None:
                        footprint = peritya_plan
                    mechty_plan, mechty_reasons, mechty_refs = mechty_area_candidate(mechty_area,ref,current,cast_position)
                    reasons.extend(mechty_reasons)
                    if dream_state is not None:
                        dreaming, basic_bonus_remaining = cast_position[6]
                        if a['skill_id'] in MECHTY_BASIC and (a['skill_id']==10510102)!=bool(dreaming):
                            reasons.append('mechty_basic_dream_variant_mismatch')
                        if mechty_plan is not None:
                            mechty_plan['dream_effects_mode'] = 'checkpoint_remaining_turns'
                            if dreaming and mechty_area['rank']>=4:
                                mechty_plan.update(fixed_damage_mode='floor_explicit_attack_half',fixed_attack=dream_state['attacks'][ref['case_id']])
                    if mechty_plan is not None:
                        footprint = mechty_plan
                    if geometry and 'allies' in geometry and a['doll_id']!=1052 and peritya_plan is None:
                        radius = geometry['allies']['units'][a['doll_id']]['ranges'][a['skill_id']]
                        distance = footprint_distance((dict(cast_position[3])[a['doll_id']],),position_areas(cast_position)[ref['target_id']])
                        if distance>radius:
                            reasons.append('ally_active_outside_declared_range')
                    rec = dict(case_id=ref['case_id'],skill_id=ref['skill_id'],target_id=ref['target_id'],
                               legal_under_supplied_rules=not reasons,blocking_reasons=reasons)
                    if reorder:
                        rec.update(base_case_id=slot_base,doll_id=a['doll_id'],declared_action_index=a['action_index'])
                    if extras:
                        rec['action_kind'] = 'primary' if slot<primary_count else 'extra'
                    if slot in recast_slots:
                        rec['recast_resource_mode'] = recast_slots[slot]['recast_resource_mode']
                    if footprint is not None:
                        rec['geometry'] = footprint
                    if walk is not None:
                        rec['movement'] = walk
                    candidates.append(rec)
                    if reasons:
                        continue
                    # The hit ID stays bound to its operands; only the projected
                    # execution boundary changes. No observed event is relocated.
                    actual = (dict(a,action_index=action['action_index']),[dict(ref,action_index=action['action_index'])]) if reorder else choice
                    if peritya_plan is not None:
                        actual = (actual[0],actual[1]+[dict(r,action_index=action['action_index']) for r in peritya_refs])
                    if mechty_plan is not None:
                        actual = (actual[0],actual[1]+[dict(r,action_index=action['action_index']) for r in mechty_refs])
                    support_rule = support['rules'].get(ref['case_id']) if support else None
                    if support_rule and movement_state is not None:
                        snapshot = movement_receipt(cast_position)
                        support_rule = dict(support_rule,movement_state=snapshot,
                            gain=nominal_support_gain(support['rank'],snapshot['moved_before']))
                    if support_rule and support['leap'] and (turn_used+1)%3==0:
                        support_rule = dict(support_rule,ref=support_rule['leap_ref'],area=support_rule.get('leap_area_refs',()))
                    support_spatial = None
                    if support_rule and support.get('spatial') and turn_used<support['cap']:
                        enhanced = support['leap'] and (turn_used+1)%3==0
                        support_spatial = dict(origin=dict(cast_position[3])[1021],areas=position_areas(cast_position),
                            anchors=dict(cast_position[1]),radius=geometry['allies']['support_radius'],leap=enhanced,
                            refs=support_rule['spatial_leap_refs' if enhanced else 'spatial_refs'],action_index=action['action_index'])
                    if support_rule and not support.get('spatial') and geometry and 'allies' in geometry:
                        source_tile = dict(cast_position[3])[1021]
                        distance = footprint_distance((source_tile,),position_areas(cast_position)[ref['target_id']])
                        radius = geometry['allies']['support_radius']
                        support_rule = dict(support_rule,range_check=dict(origin=list(source_tile),distance=distance,radius=radius,in_range=distance<=radius,actual_range_confirmed=False))
                    support_ref = dict(support_rule['ref'],action_index=action['action_index']) if support_rule and not support.get('spatial') and turn_used<support['cap'] and support_rule.get('range_check',{}).get('in_range',True) else None
                    support_area = tuple(dict(r,action_index=action['action_index']) for r in support_rule.get('area',())) if support_ref is not None else ()
                    spatial_refs = list(support_spatial['refs'].values()) if support_spatial is not None else []
                    hit_states,key_receipt = mechty_key_pre(mechty_keys,current,actual[1])
                    terrain_targets = frozenset()
                    if tile_weakness is not None:
                        terrain_targets = acid_tile_weakness_targets(cast_position[7],position_areas(cast_position),hit_states,tile_weakness)
                    condition_kwargs = dict(toxic=toxic,zeal=zeal,current=hit_states,terrain_targets=terrain_targets,
                        support_movement=support_rule.get('movement_state') if support_ref is not None or support_spatial is not None else None,
                        ring_bonus=(peritya_plan or {}).get('ring_bonus_permille',0),imprint_bonus=(peritya_plan or {}).get('imprint_bonus_permille',0),
                        mechty_bonus=1000 if dream_state is not None and cast_position[6][1] and a['skill_id'] in MECHTY_BASIC else 0,
                        mechty_crit=30 if dream_crit and mechty_area['rank']>=1 and cast_position[6][0] and a['skill_id']==10510102 else 0,
                        night_state=cast_position[8] if night is not None and night['damage_buffs'] else None)
                    current_conditions = action_conditions([*actual[1], *([support_ref] if support_ref is not None else []), *support_area, *spatial_refs],acid,**condition_kwargs)
                    # Synchronous, branch-local lookup; never mutate the action-start state.
                    def refresh_support(ref, counts):
                        provisional = {tid:(n,acid[tid][1]) for tid,n in counts.items()}
                        return action_conditions([ref],provisional,**condition_kwargs)
                    grenade_support = None
                    if night is not None and night.get('grenades') is not None and night['grenades'].get('extra_effects') is not None:
                        grenade_support = dict(used=turn_used,cap=support['cap'],rank=support['rank'],leap=support['leap'],
                            radius=geometry['allies']['support_radius'],gain=nominal_support_gain(support['rank'],movement_receipt(cast_position)['moved_before']))
                        if night['grenades'].get('support_movement'):
                            grenade_support['movement_remaining'] = movement_receipt(cast_position)['remaining']
                        if night['grenades'].get('support_debuff'):
                            grenade_support['debuff_counts'] = {tid: count+int(bool(acid.get(tid,(0,0))[0] if lifecycle else 0))+int(combined and tid in dict(toxic)) for tid,count in debuff_state.items()}
                        if night['grenades'].get('support_mechty_keys'):
                            grenade_support['mechty_key_counts'] = {tid:len({bid for bid,remaining in st['mechty_key_debuffs'] if remaining>0}) for tid,st in hit_states.items()}
                        if night['grenades'].get('support_enemy_defense'):
                            grenade_support['enemy_buff_defense'] = {tid:sum(b[2] for b in st['enemy_buffs']) for tid,st in hit_states.items()}
                        if night['grenades'].get('support_guardian'):
                            grenade_support['guardian_remaining'] = dict(cast_position[8][5]).get(1021,0)
                    grenade_acid_snapshot = None
                    if night is not None and any((night.get('grenades') or {}).get(k) for k in ('strong_acid_defense','support_strong_acid_defense')):
                        grenade_acid_snapshot = dict(counts=stack_counts(acid),rank=klukai['rank'],mode=modifiers['defense_mode'])
                    grenade_enemy_defense = None
                    if night is not None and (night.get('grenades') or {}).get('enemy_buff_defense'):
                        grenade_enemy_defense = {tid:sum(b[2] for b in st['enemy_buffs']) for tid,st in hit_states.items()}
                    unstable = instability_targets((dream_state or {}).get('acid_tile_instability',()),a['turn'],instability_cleanses)
                    if terrain_schedule:
                        unstable |= frozenset(tid for tid,st in hit_states.items() if st.get('terrain_instability_until',0)>a['turn'])
                    trial = _comparison_transition(transition_cache,read_transitions,hit_states,[actual],current_conditions,name,timing,limit,budget,cfg,rank,support_ref=support_ref,support_area=support_area,support_spatial=support_spatial,tusk_context=(tusk,tusk_counter) if tusk and alive else None,precision_context=(precision_context(cast_position),stack_counts(acid) if lifecycle else acid) if precision else None,toxic_cast_context=(toxic_cast,acid) if toxic_cast and alive else None,ultimate_area_context=candidate_area,spatial_position=cast_position if spatial else None,peritya_context=(peritya_area,peritya_plan,cast_position) if peritya_plan else None,mechty_context=mechty_plan,grenade_context=(night['grenades'],cast_position[8][3],cast_position,grenade_support,grenade_acid_snapshot,grenade_enemy_defense,refresh_support,(policy,after,counter,alive),terrain_targets if dream_state.get('acid_tile_grenade_weakness') else None,dict(tiles=cast_position[7],geometry=geometry,ownership=tile_ownership,native=tile_weakness) if dream_state.get('acid_tile_intra_grenade') else None) if night is not None and night.get('grenades') is not None and a['doll_id']==1051 and sleepwalking_active(cast_position[8]) else None,instability=unstable,direct_death_context=(policy,after,counter,acid) if combined and cfg is not None and cfg.get('formula',{}).get('dynamic_target',{}).get('assume_direct_occurrence_snapshot') else None)
                    if key_receipt is not None:
                        for leaf in trial['paths']:
                            if leaf['complete']:
                                mechty_key_post(mechty_keys,leaf['projected_targets'],leaf['actions'][0],current_conditions,deepcopy(key_receipt))
                    if walk is not None:
                        for leaf in trial['paths']:
                            leaf['actions'][0]['movement'] = walk
                    value = combine(trial['paths'],rest,after,slot,boundary,turn_used,support_rule,counter,acid,boundary_receipts,toxic,tusk_counter,zeal,cast_position,current)
                    complete = value['probability']==one
                    rec.update(complete=complete,complete_probability=str(value['probability']),
                               expected_effective_hp_loss=str(value['loss']) if complete else None,
                               expected_kills=str(value['kills']) if complete else None)
                    if extras or geometry:
                        rec['proven_infeasible_continuation'] = value['infeasible']
                    if not complete:
                        if not value['infeasible']:
                            incomplete = True
                    else:
                        score = (value['kills'],value['loss']) if objective.startswith('expected_kills') else (value['loss'],value['kills'])
                        options.append((score,ref['case_id'],value,slot_base,footprint))
            receipt = dict(base_case_id=base,objective=objective,candidates=candidates,selected_case_id=None,
                           remaining_actions=len(remaining),finite_horizon_optimality_confirmed=False,
                           tie_break='base_then_declared_order',resources_before=resource_receipt(before))
            if policy.get('first_alive_fallback'):
                receipt.update(target_policy='original_then_declared_alive_order',
                               declared_target_ids=[rs[0]['target_id'] for _,rs in policy['options'][base]],
                               actual_target_policy_confirmed=False)
            if reorder:
                receipt.update(tie_break='declared_slot_then_base_then_declared_order',selected_base_case_id=None,
                               available_slot_case_ids=[steps[i][1][0]['case_id'] for i in slots])
            if incomplete or not options:
                leaf = empty(current,toxic,before,turn_used,counter,acid,tusk_counter,zeal,position)
                blocker = dict(reason='incomplete_skill_policy_comparison' if incomplete else 'no_legal_declared_skill_target',case_id=base)
                blocked_action = steps[first_slot][0]
                leaf.update(complete=False,blocking=blocker,requested_actions=1,actions=[dict(
                    turn=action['turn'],action_index=action['action_index'],doll_id=blocked_action['doll_id'],skill_id=blocked_action['skill_id'],
                    hits=[],complete=False,action_end_break_target_ids=[],pending_break_target_ids=[],blocking=blocker,
                    skill_selection=receipt)])
                if tile_contact:
                    leaf['projected_mechty_acid_contact'] = None
                if entry is not None:
                    leaf['actions'][0]['preceding_mechty_dream_cast'] = deepcopy(entry)
                if night_entry is not None:
                    leaf['actions'][0]['preceding_mechty_night_cast'] = deepcopy(night_entry)
                if leap_entry is not None:
                    leaf['actions'][0]['preceding_mechty_sleepwalking'] = deepcopy(leap_entry)
                if awaken_entry is not None:
                    leaf['actions'][0]['preceding_mechty_awakening'] = deepcopy(awaken_entry)
                if removal:
                    leaf['actions'][0]['klukai_provider_alive'] = alive
                if lifecycle:
                    leaf['actions'][0]['strong_acid'] = dict(stacks_before=stack_counts(acid),stacks_after=stack_counts(acid),
                        durations_before=durations(acid),durations_after=durations(acid),events=[],preceding_boundaries=deepcopy(boundary_receipts))
                if tick_damage:
                    attach_tick_totals(leaf,boundary_receipts)
                node = dict(leaves=[leaf],count=1,probability=zero,loss=None,kills=None,infeasible=bool((extras or geometry) and not incomplete))
            else:
                _,cid,node,slot_base,selected_geometry = max(options,key=lambda option:option[0])
                receipt.update(selected_case_id=cid,finite_horizon_optimality_confirmed=not policy.get('first_alive_fallback',False),
                               resources_after_cast=resource_receipt(node['after']))
                if ultimate_area and ultimate_area.get('enumerate_landings') and selected_geometry and 'destination' in selected_geometry:
                    receipt['selected_destination'] = selected_geometry['destination']
                    receipt['landing_tie_break'] = 'lexicographic_within_declared_case'
                if selected_geometry and selected_geometry.get('center_selection')=='automatic_tile':
                    receipt['selected_center_tile'] = selected_geometry['center_tile']
                    receipt['center_tie_break'] = 'lexicographic_within_declared_case_and_movement'
                if reorder:
                    receipt.update(base_case_id=slot_base,selected_base_case_id=slot_base)
                    if policy.get('first_alive_fallback'):
                        receipt['declared_target_ids'] = [rs[0]['target_id'] for _,rs in policy['options'][slot_base]]
                for leaf in node['leaves']:
                    leaf['actions'][0]['skill_selection'] = deepcopy(receipt)
                    if entry is not None:
                        leaf['actions'][0]['preceding_mechty_dream_cast'] = deepcopy(entry)
                    if night_entry is not None:
                        leaf['actions'][0]['preceding_mechty_night_cast'] = deepcopy(night_entry)
                    if leap_entry is not None:
                        leaf['actions'][0]['preceding_mechty_sleepwalking'] = deepcopy(leap_entry)
                    if awaken_entry is not None:
                        leaf['actions'][0]['preceding_mechty_awakening'] = deepcopy(awaken_entry)
        cache[key] = node
        return node

    def expand(remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position, *, boundary_decisions=None):
        if not remaining or not any(v['hp'] for v in current.values()):
            node = terminal
        else:
            key = key_for(remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position)
            if boundary_decisions:
                key += (tuple(sorted(boundary_decisions.items())),)
            node = cache[key]
        if 'boundary_variants' in node:
            output = []
            for decisions,weight in node['boundary_variants']:
                for leaf in expand(remaining,current,toxic,resources,cursor,used,counter,acid,tusk_counter,zeal,position,boundary_decisions=decisions):
                    leaf['probability'] = str(weight*Fraction(leaf['probability']))
                    output.append(leaf)
            return output
        if 'terminal_leaf' in node:
            return [_copy_transition(node['terminal_leaf'])]
        if not node['leaves']:
            leaf = empty(current,toxic,resources,used,counter,acid,tusk_counter,zeal,position)
            leaf['requested_actions'] = len(remaining)
            if extras:
                leaf['unspent_extra_slot_case_ids'] = [steps[i][1][0]['case_id'] for i in remaining if i>=primary_count]
            if remaining:
                leaf['terminal_reason'] = 'all_declared_targets_dead'
            return [leaf]
        output = []
        for i,prefix in enumerate(node['leaves']):
            if not prefix['complete']:
                joined = _copy_transition(prefix)
                joined['requested_actions'] = len(remaining)
                if extras:
                    joined['unspent_extra_slot_case_ids'] = [steps[j][1][0]['case_id'] for j in remaining if j>=primary_count]
                output.append(joined)
                continue
            for suffix in expand(node['next_remaining'][i],prefix['projected_targets'],next_toxic(prefix),node['next_resources'][i],node['cursor'],node['next_used'][i],node['next_counter'][i],node['next_acid'][i],node['next_tusk'][i],node['next_zeal'][i],node['next_position'][i]):
                for field in ('actions','projected_deaths','death_chains'):
                    if field in suffix:
                        suffix[field] = _copy_transition(prefix[field])+suffix[field]
                for field in ('completed_actions','predicted_damage','effective_hp_loss','overkill'):
                    suffix[field] += prefix[field]
                suffix['requested_actions'] = suffix['requested_actions']+1 if extras else len(remaining)
                suffix['probability'] = str(Fraction(prefix['probability'])*Fraction(suffix['probability']))
                output.append(suffix)
        return output

    toxic = (tuple(sorted(strong_acid['toxic_lifecycle']['initial_durations'].items())) if combined
             else tuple(sorted(chain['active_toxic_ids'])) if chain is not None else ())
    remaining = tuple(range(primary_count))
    cursor = policy.get('checkpoint', (policy['checkpoint_turn'],0))
    used = support['initial_used'] if support else 0
    counter = klukai['initial_counter'] if klukai else None
    acid = strong_acid['initial_stacks'] if strong_acid else {}
    tusk_counter = tusk['initial_counter'] if tusk else None
    zeal = zeal_cfg['initial_stacks'] if zeal_cfg else None
    position = position_from_geometry(geometry) if geometry else None
    if movement_state is not None:
        position += (movement_state['initial_spent'],)
    if key_state is not None:
        position = position or (None,())
        position += ((),(),0)[len(position)-2:]+(key_state,)
    if dream_state is not None:
        position += (0,None)[len(position)-4:]+(dream_state['initial'],)
    if acid_tiles:
        position += (dream_state['acid_tiles'],)
    if night is not None:
        if not acid_tiles:
            position += ((),)
        position += (night['initial'],)
    root = solve(remaining,states,toxic,policy['initial'],cursor,used,counter,acid,tusk_counter,zeal,position)
    result = _summarize_branches(expand(remaining,states,toxic,policy['initial'],cursor,used,counter,acid,tusk_counter,zeal,position),name,timing)
    result['skill_policy'] = dict(objective=objective,scope=scope,
        finite_horizon_optimality_confirmed=result['complete'],expected_kills=str(root['kills']) if result['complete'] else None,
        cache_hits=hits,unique_states=misses,terminal_calls_elided=terminal_calls,actual_battle_optimality_confirmed=False)
    if policy.get('first_alive_fallback'):
        result['skill_policy'].update(scope=('within_turn_primary_and_extra_first_alive_fallback' if policy.get('extra_first_alive_fallback') else 'fixed_primary_slots_first_alive_fallback'),
                                     finite_horizon_optimality_confirmed=False, target_policy_replay_complete=result['complete'])
    if terrain_interleaved and terrain_schedule.get('projected_boundary'):
        for path in result['paths']:
            reached = {(a['turn'],a['action_index']):a['scheduled_terrain_action_end']['complete']
                       for a in path['actions'] if 'scheduled_terrain_action_end' in a}
            path['terrain_projected_schedule'] = dict(
                executed=[dict(turn=t,after_action_index=i) for (t,i),ok in sorted(reached.items()) if ok],
                blocked=[dict(turn=t,after_action_index=i) for (t,i),ok in sorted(reached.items()) if not ok],
                not_reached=[dict(turn=t,after_action_index=i) for t,i in sorted(set(terrain_schedule['events'])-reached.keys())],
                complete_path=path['complete'])
    probe = (dream_state or {}).get('acid_tile_action_end_probe')
    if probe is not None:
        for path in result['paths']:
            path['acid_tile_action_end_probe'] = action_end_probe(probe,path['projected_mechty_acid_contact'],path['projected_targets']) if path['complete'] else None
    if zeal_cfg:
        result['zeal_final_expectation'] = str(sum((Fraction(path['probability'])*path['projected_zeal_stacks'] for path in result['paths']),zero)) if result['complete'] else None
    if removal:
        for path in result['paths']:
            path['projected_klukai_provider_alive'] = not any(e['event']=='provider_death' for e in path_tick_boundaries(path))
    if lifecycle:
        expected = zero
        for path in result['paths']:
            total = sum((Fraction(e['nominal_tick_basis']) for e in path_tick_boundaries(path)
                         if e['nominal_tick_basis'] is not None),zero)
            path['strong_acid_nominal_tick_basis_total'] = str(total)
            expected += Fraction(path['probability'])*total
        result['strong_acid_nominal_tick_basis_expectation'] = str(expected) if result['complete'] else None
        if combined:
            area_complete = True
            area_expected = {}
            for path in result['paths']:
                by_target = {}
                known = True
                for e in path_tick_boundaries(path):
                    targets = e['nominal_tick_target_bases']
                    if targets is None:
                        known = False
                        continue
                    for hit in targets:
                        tid = hit['target_id']
                        by_target[tid] = by_target.get(tid,zero)+Fraction(hit['basis'])
                path['strong_acid_area_basis_by_target'] = {i:str(v) for i,v in sorted(by_target.items())} if known else None
                area_complete &= known
                for i,v in by_target.items():
                    area_expected[i] = area_expected.get(i,zero)+Fraction(path['probability'])*v
            result['strong_acid_area_basis_expectation_by_target'] = ({i:str(v) for i,v in sorted(area_expected.items())}
                if result['complete'] and area_complete else None)

    if tusk:
        expected = {}
        for path in result['paths']:
            receipts = [a['tusk'] for a in path['actions'] if 'tusk' in a]
            all_hits = [h for r in receipts for h in r['hits']]
            totals = dict(nominal_basis=sum((Fraction(h['nominal_basis']) for h in all_hits),zero),
                          activations=sum(r['fired'] for r in receipts))
            if tusk['mode']=='conditional_hp':
                totals.update({field:sum(h[field] for h in all_hits) for field in ('assumed_damage','effective_hp_loss','overkill')})
            path['tusk_totals'] = {k:str(v) for k,v in totals.items()}
            for k,v in totals.items():
                expected[k] = expected.get(k,zero)+Fraction(path['probability'])*v
        result['tusk_expectations'] = {k:str(v) if result['complete'] else None for k,v in expected.items()}
    if precision:
        expected = {k:zero for k in ('nominal_basis','assumed_damage','effective_hp_loss','overkill','nominal_point_gain')}
        if pull:
            expected['moved_targets'] = zero
        for path in result['paths']:
            receipts = [a['precision'] for a in path['actions'] if 'precision' in a]
            all_hits = [h for r in receipts for h in r['hits']]
            totals = dict(nominal_basis=sum((Fraction(h['nominal_basis']) for h in all_hits),zero),
                          nominal_point_gain=sum(r['nominal_point_gain'] for r in receipts),
                          **{k:sum(h[k] for h in all_hits) for k in ('assumed_damage','effective_hp_loss','overkill')})
            if pull:
                totals['moved_targets'] = sum(e['reason']=='moved' for r in receipts for e in r['pull']['events'])
            path['precision_totals'] = {k:str(v) for k,v in totals.items()}
            for k,v in totals.items():
                expected[k] += Fraction(path['probability'])*v
        result['precision_expectations'] = {k:str(v) if result['complete'] else None for k,v in expected.items()}
    if toxic_cast:
        expected = {k:zero for k in ('activations','assumed_damage','effective_hp_loss','overkill')}
        for path in result['paths']:
            bursts = [b for report in path['death_chains'] for b in report['bursts'] if b.get('trigger')=='forced']
            totals = dict(activations=len(bursts),**{k:sum(h[k] for b in bursts for h in b['hits'])
                for k in ('assumed_damage','effective_hp_loss','overkill')})
            path['forced_toxic_totals'] = totals
            for k,v in totals.items():
                expected[k] += Fraction(path['probability'])*v
        result['forced_toxic_expectations'] = {k:str(v) if result['complete'] else None for k,v in expected.items()}
    if ultimate_area:
        expected = {k:zero for k in ('casts','hit_count','direct_kills','recast_eligible','assumed_damage','effective_hp_loss','overkill')}
        if recast_slots:
            expected.update(recast_granted=zero,recast_executed=zero)
        for path in result['paths']:
            totals = dict.fromkeys(expected,0)
            for action in path['actions']:
                area = action.get('ultimate_area')
                if not area or 'primary_damage' not in area:
                    continue
                totals['casts'] += 1
                totals['hit_count'] += len(area['hit_target_ids'])
                totals['direct_kills'] += len(area['direct_killed_target_ids'])
                totals['recast_eligible'] += int(area['nominal_recast_eligible'])
                if recast_slots:
                    for k in ('recast_granted','recast_executed'):
                        totals[k] += int(area.get(k,False))
                totals['assumed_damage'] += area['primary_damage']+sum(h['assumed_damage'] for h in area['secondary_hits'])
                for k in ('effective_hp_loss','overkill'):
                    totals[k] += action['hits'][0][k]+sum(h[k] for h in area['secondary_hits'])
            path['ultimate_area_totals'] = {k:str(v) for k,v in totals.items()}
            for k,v in totals.items():
                expected[k] += Fraction(path['probability'])*v
        result['ultimate_area_expectations'] = {k:str(v) if result['complete'] else None for k,v in expected.items()}
    if global_ultimate:
        expected = {k:zero for k in global_ultimate_totals(dict(actions=[]))}
        for path in result['paths']:
            totals = global_ultimate_totals(path)
            path['global_ultimate_totals'] = {k:str(v) for k,v in totals.items()}
            for k,v in totals.items():
                expected[k] += Fraction(path['probability'])*v
        result['global_ultimate_expectations'] = {k:str(v) if result['complete'] else None for k,v in expected.items()}
    if tick_damage:
        for field in ('assumed_damage','effective_hp_loss','overkill'):
            expected = zero
            for path in result['paths']:
                total = sum(h[field] for e in path_tick_boundaries(path) for h in e.get('conditional_tick_hits',()))
                path.setdefault('strong_acid_conditional_tick_totals',{})[field] = total
                expected += Fraction(path['probability'])*total
            result.setdefault('strong_acid_conditional_tick_expectations',{})[field] = str(expected) if result['complete'] else None
    return result


def _expand_research_modes(config):
    """Move explicit central selectors into existing, independently validated sections."""
    if not isinstance(config,dict) or 'research_modes' not in config:
        return config
    selections = config['research_modes']
    destinations = {
        'nominal_defense': (('skill_policy','klukai_resource','strong_acid','defense_research'),'defense_mode',NOMINAL_DEFENSE_MODES),
        'acid_timing': (('skill_policy','mechty_area','dream_state','night','sleepwalking','action_end_recovery','grenades','intra_grenade_acid'),'timing_mode',
                        ('grenade_hits_only','direct_prefix','prefix_threshold','each_occurrence')),
        'death_snapshot': (('death_chain','formula','dynamic_target'),'snapshot_mode',('boundary','direct','grenade','both')),
        'terrain_boundary': (('skill_policy','mechty_area','dream_state','acid_tiles','action_end_schedule'),'boundary_mode',
                             ('round_end','fixed_action','execution_ordinal')),
    }
    if not isinstance(selections,dict) or not selections or set(selections)-set(destinations):
        raise ValueError('산성 통합 연구 모드 목록 오류')
    expanded = deepcopy(config)
    del expanded['research_modes']
    for key,mode in selections.items():
        path,field,allowed = destinations[key]
        if type(mode) is not str or mode not in allowed:
            raise ValueError('산성 통합 연구 모드 값 오류: '+key)
        section = expanded
        for part in path:
            if not isinstance(section,dict) or part not in section:
                raise ValueError('산성 통합 연구 모드의 기존 설정 필요: '+key)
            section = section[part]
        if not isinstance(section,dict) or field in section:
            raise ValueError('산성 통합 연구 모드 중복 또는 설정 오류: '+key)
        section[field] = mode
    return expanded


def _has_primary_order_choice(steps):
    """Fixed-primary filtering is a no-op when each turn has at most one primary.

    Granted extras and recasts retain the same precedence in both searches.
    This checks the declared slots, not just the winning path (which may end early).
    """
    turns = set()
    for action, _ in steps:
        turn = action['turn']
        if turn in turns:
            return True
        turns.add(turn)
    return False


def _order_comparison(adaptive, baseline, objective):
    """Compare complete conditional expectations, never partial-path scores."""
    def summarize(model):
        sequences = {}
        for path in model['paths']:
            if not path['complete']:
                continue
            sequence = tuple((a['turn'],a['doll_id'],a['skill_id'],a['skill_selection']['selected_case_id'])
                             for a in path['actions'])
            sequences[sequence] = sequences.get(sequence,Fraction(0))+Fraction(path['probability'])
        return dict(complete=model['complete'],complete_probability=model['complete_probability'],
                    expected_kills=model['skill_policy']['expected_kills'],
                    expected_effective_hp_loss=(model['conditional_expectations'] or {}).get('effective_hp_loss'),
                    complete_order_paths=[dict(probability=str(weight),actions=[dict(turn=t,doll_id=d,skill_id=s,case_id=c)
                        for t,d,s,c in sequence]) for sequence,weight in sorted(sequences.items())])
    optimized, fixed = summarize(adaptive), summarize(baseline)
    delta = None
    if optimized['complete'] and fixed['complete']:
        delta = dict(expected_kills=str(Fraction(optimized['expected_kills'])-Fraction(fixed['expected_kills'])),
                     expected_effective_hp_loss=str(Fraction(optimized['expected_effective_hp_loss'])-Fraction(fixed['expected_effective_hp_loss'])))
    return dict(objective=objective,adaptive=optimized,fixed_primary=fixed,delta=delta,
                complete_comparison=delta is not None,extras_optimized_in_both=True,
                actual_battle_optimality_confirmed=False)


def compile_dynamic_preview(config, states, alternatives, timelines, *, checkpoint, future_actions, compare_intermediate, chain_rank=None, skill_roster=None):
    """Replay each deterministic crit/rounding/break hypothesis independently."""
    config = _expand_research_modes(config)
    optional = tuple(k for k in ('critical_branching','death_chain','retargeting','skill_policy','compare_action_order','cache_order_transitions') if isinstance(config,dict) and k in config)
    _shape(config, ('assume_no_external_changes','assume_no_death_effects','max_actions','conditions')+optional)
    compare_order = 'compare_action_order' in config
    if compare_order and (config['compare_action_order'] is not True or not isinstance(config.get('skill_policy'),dict) or config['skill_policy'].get('action_order')!='within_turn'):
        raise ValueError('행동 순서 비교에는 명시적 true 및 턴 내 순서 탐색 필요')
    cache_transitions = 'cache_order_transitions' in config
    if cache_transitions and (config['cache_order_transitions'] is not True or not compare_order):
        raise ValueError('행동 순서 재생 캐시는 비교 및 명시적 true 필요')
    chain = normalize_death_snapshot_mode(config.get('death_chain'))
    raw_policy = config.get('skill_policy',{})
    spatial = isinstance(raw_policy,dict) and isinstance(raw_policy.get('klukai_resource'),dict) and 'assume_spatial_effect_distances' in raw_policy['klukai_resource']
    if config['assume_no_external_changes'] is not True or config['assume_no_death_effects'] is not (chain is None):
        raise ValueError('동적 가설 외부 변화 및 사망 효과 조건 불일치')
    if chain is not None:
        if chain_rank is None:
            raise ValueError('동적 독성 침투 사망 연쇄 클루카이 필요')
        _shape(chain, ('provider_alive','active_toxic_ids','distances','damage','spread_order','assume_action_end_bursts','assume_no_other_toxic_changes','assume_no_burst_stability_damage') + (('formula',) if 'formula' in chain else ()))
        if any(chain[k] is not True for k in ('assume_action_end_bursts','assume_no_other_toxic_changes','assume_no_burst_stability_damage')):
            raise ValueError('동적 사망 연쇄 명시적 연구 가정 필요')
        chain = {k:v for k,v in chain.items() if not k.startswith('assume_')}
        if spatial:
            if chain['distances'] != []:
                raise ValueError('공간 효과 거리 모드의 명시 거리 목록은 비워야 함')
        else:
            _chain(chain,dict(final_targets=states,observed_deaths=[]),checkpoint,chain_rank,allow_unused=True)
    branching = config.get('critical_branching')
    branch_limit = None
    replay_limit = 8192
    share = False
    if branching is not None:
        _shape(branching, ('assume_independent_conditional_hits','max_paths')+tuple(k for k in ('share_action_states','max_replays') if isinstance(branching,dict) and k in branching))
        share = _bool(branching.get('share_action_states',False))
        if branching['assume_independent_conditional_hits'] is not True:
            raise ValueError('치명타 독립 분기 가정 필요')
        branch_limit = _int(branching['max_paths'],1,64,'치명타 분기 경로 수')
        replay_limit = _int(branching.get('max_replays',8192),1,65536,'치명타 분기 전체 재생 상한')
    limit = _int(config['max_actions'],1,12,'동적 가설 행동 수')
    intermediate = _bool(compare_intermediate)
    paths,refs = _paths(alternatives,timelines,checkpoint,future_actions,limit)
    skill_policy = None
    if 'skill_policy' in config:
        if not share or 'retargeting' in config:
            raise ValueError('동적 스킬 탐색은 확률 상태 공유 및 독립 선택 설정 필요')
        skill_policy,refs = configure_skill_policy(config['skill_policy'],paths,refs,states,checkpoint,
            {r['case_id'] for pid in paths for r in timelines[pid] if r['kind']=='direct'},skill_roster,action_limit=limit)
    enemy_buffs = (skill_policy or {}).get('peritya_area',{}).get('enemy_buffs')
    mk = (skill_policy or {}).get('mechty_area',{}).get('fixed_keys')
    if enemy_buffs is None and mk is not None:
        enemy_buffs = mk.get('enemy_buffs')
    grenade_vulnerability = bool(((skill_policy or {}).get('mechty_area',{}).get('dream_state',{}).get('night',{}).get('grenades') or {}).get('pre_attack_acid_vulnerability'))
    if mk is not None or grenade_vulnerability:
        states = {tid:dict(st,mechty_key_debuffs=()) for tid,st in states.items()}
    if enemy_buffs is not None:
        states = {tid:dict(st,enemy_buffs=enemy_buffs[tid]) for tid,st in states.items()}
    combined_lifecycle = False
    target_modifiers = False
    if skill_policy is not None and 'klukai' in skill_policy:
        klukai = skill_policy['klukai']
        acid = klukai.get('strong_acid',{})
        if klukai.get('spatial_effect_distances'):
            if chain is None:
                raise ValueError('공간 효과 거리에는 사망 연쇄 설정 필요')
            geo = klukai.get('ultimate_area',{}).get('geometry') or klukai['precision']['pull']['geometry']
            chain = spatial_chain_config(chain,position_from_geometry(geo))
            _chain(chain,dict(final_targets=states,observed_deaths=[]),checkpoint,chain_rank,allow_unused=True)
        if 'toxic_lifecycle' in acid:
            validate_combined_lifecycle(acid,chain,chain_rank,skill_policy['klukai']['rank'])
            combined_lifecycle = True
            target_modifiers = bool(acid.get('target_modifiers'))
        if acid.get('defense_research'):
            # Fixed direct/support only; lifecycle may include explicit ticks and independent burst formulas.
            burst_options = (chain or {}).get('formula',{}).get('dynamic_target',{})
            invalid_scope = (chain is None or set(burst_options)-{'defense_mode','assume_base_defense_excludes_strong_acid','assume_boundary_snapshot'} or 'effect_removal' in acid or
                             'tick_damage' not in acid or len(states)>3) if combined_lifecycle else (chain is not None or len(states)!=1)
            if (invalid_scope or 'retargeting' in config or
                    set(raw_policy) - {'objective','assume_fixed_primary_slots','assume_no_other_resource_or_trigger_changes','units','choices','klukai_resource','peritya_support','assume_first_alive_fallback'} or
                    (raw_policy['choices'] and not skill_policy.get('first_alive_fallback')) or set(raw_policy['klukai_resource']) - {'rank','initial_counter','support_key','assume_no_single_enemy_turn_key','strong_acid'} or
                    set(skill_policy.get('support',{})) - {'rank','cap','initial_used','rules','leap'}):
                raise ValueError('명목 강산 방어 연구는 고정 대상·행동, 일반/도약 지원 및 명시 틱/폭발만 허용')
            target_modifiers = True
    if (skill_policy or {}).get('first_alive_fallback') and (not combined_lifecycle or len(states) not in (2,3) or 'effect_removal' in acid or 'target_modifiers' in acid or 'tick_damage' not in acid):
        raise ValueError('대체 대상 연구는 2~3기 명시 틱 및 독성 수명 원장만 허용')
    dynamic_burst = (chain or {}).get('formula',{}).get('dynamic_target')
    if dynamic_burst is not None:
        if not combined_lifecycle:
            raise ValueError('사망 폭발 동적 보정에 강산/독성 수명 원장 필요')
        if dynamic_burst.get('assume_grenade_occurrence_snapshot') and not ((skill_policy or {}).get('mechty_area',{}).get('dream_state',{}).get('night',{}).get('grenades') or {}).get('intra_grenade_acid'):
            raise ValueError('유탄 사망 폭발 즉시 보정에 타격별 강산 원장 필요')
        if dynamic_burst.get('assume_base_defense_excludes_enemy_buffs') and enemy_buffs is None:
            raise ValueError('사망 폭발 적 방어 버프 원장 필요')
        if dynamic_burst.get('assume_base_excludes_341101_separate_factor') and mk is None and not grenade_vulnerability:
            raise ValueError('사망 폭발 산성 방어 디버프 원장 필요')
    retarget = _retarget_config(config['retargeting'],states,paths,refs) if 'retargeting' in config else None
    conditions = _conditions(config['conditions'],refs,intermediate,branching=branch_limit is not None,retarget=retarget,modifiers=target_modifiers or bool(skill_policy and (skill_policy.get('klukai',{}).get('zeal') or skill_policy.get('support',{}).get('movement_state') is not None or skill_policy.get('support',{}).get('debuff_state') is not None or skill_policy.get('peritya_keys') or skill_policy.get('peritya_area') or skill_policy.get('mechty_area',{}).get('dream_state') is not None or skill_policy.get('mechty_area',{}).get('fixed_keys') is not None or skill_policy.get('mechty_area',{}).get('imprint'))))
    selection = config.get('retargeting',{}).get('selection')
    objective = _selection_config(selection,conditions,retarget,share) if 'selection' in config.get('retargeting',{}) else None
    lookahead = isinstance(selection,dict) and selection.get('horizon')=='remaining_actions'
    if skill_policy is not None and any(c['critical'] is not None and c['rate']!=int(c['critical']) for c in conditions.values()):
        raise ValueError('동적 스킬 탐색에 불확실한 고정 치명타 사용 불가')
    names = _model_names(intermediate)
    catalog = [dict(case_id=cid,target_id=ref['target_id'],skill_id=ref['skill_id'],
                    turn=ref['turn'],action_index=ref['action_index'],hit_source=ref['hit_source'],
                    coefficient_permille=LITERAL[ref['skill_id']][1] if ref['skill_id'] in LITERAL else None,
                    nominal_stability_argument=_nominal_stability(ref['skill_id']),
                    supplied_break_states=[b for b in (False,True) if (cid,b) in conditions])
               for cid,ref in sorted(refs.items())]
    pairs = []
    budget = [replay_limit]
    modifier_cache = {}
    comparison_budget = [replay_limit]
    reused_baselines = saved_replays = transition_hits = 0
    for pid,steps in paths.items():
        has_order_choice = compare_order and _has_primary_order_choice(steps)
        transition_caches = {(n,t):dict(entries={},saved=0,hits=0) for n in names for t in ('immediate_zero','action_end_zero')} if has_order_choice and cache_transitions else {}
        models = [(_skill_branches(states,steps,conditions,name,timing,branch_limit,budget,chain,chain_rank,skill_policy,modifier_cache,intermediate,transition_caches.get((name,timing)))
                   if skill_policy is not None else _lookahead_branches(states,steps,conditions,name,timing,branch_limit,budget,chain,chain_rank,retarget,objective)
                   if lookahead else _replay(states,steps,conditions,name,timing,chain=chain,chain_rank=chain_rank,retarget=retarget)
                   if branch_limit is None else (_shared_branches(states,steps,conditions,name,timing,branch_limit,budget,chain,chain_rank,retarget,objective)
                   if share else _branches(states,steps,conditions,name,timing,branch_limit,budget,chain,chain_rank,retarget)))
                  for name in names for timing in ('immediate_zero','action_end_zero')]
        if compare_order:
            fixed_policy = dict(skill_policy,fixed_primary_order=True)
            for m in models:
                if has_order_choice:
                    transition_cache = transition_caches.get((m['model'],m['break_timing']))
                    baseline = _skill_branches(states,steps,conditions,m['model'],m['break_timing'],branch_limit,comparison_budget,chain,chain_rank,fixed_policy,{},intermediate,transition_cache,True)
                    if transition_cache is not None:
                        saved_replays += transition_cache['saved']
                        transition_hits += transition_cache['hits']
                else:
                    baseline = m
                    reused_baselines += 1
                m['action_order_comparison'] = _order_comparison(m,baseline,skill_policy['objective'])
        pairs.append(dict(pair_id=pid,models=models,complete_model_count=sum(m['complete'] for m in models),
                          all_models_complete=all(m['complete'] for m in models)))
    result = dict(scope='conditional_direct_support_hp_stability_only',max_actions=limit,initial_targets=deepcopy(states),
        compare_intermediate=intermediate,damage_model_count=len(names),joint_model_count=len(names)*2,
        assumed_no_external_changes=True,assumed_no_death_effects=chain is None,critical_outcome_is_assumed=branch_limit is None,
        condition_count=len(conditions),hit_catalog=catalog,pairs=pairs,actual_damage_formula_confirmed=False,
        actual_break_timing_confirmed=False,observations_reused=False,all_battle_effects_included=False,
        death_chain_combined=chain is not None,damage_scoring=False,recommendation_changed=False)
    if chain is not None:
        result.update(scope='conditional_hp_stability_and_death_chain',death_chain_assumptions=dict(action_end_bursts=True,no_other_toxic_changes=True,no_burst_stability_damage=True,damage_is_assumed=True))
    if combined_lifecycle:
        result['death_chain_assumptions'].update(explicit_toxic_lifecycle=True,static_distances=not spatial,death_spread_refresh_assumed=True)
    if branch_limit is not None:
        result.update(critical_branching=dict(independent_conditional_hits_assumed=True,max_paths=branch_limit,replay_calls=replay_limit-budget[0],fixed_outcomes_are_conditioned=True,actual_distribution_confirmed=False))
    if branch_limit is not None and 'max_replays' in branching:
        result['critical_branching']['max_replays'] = replay_limit
    if retarget is not None:
        result['retargeting'] = dict(priority='original_then_declared_alive_order',actual_legality_confirmed=False,
            no_retarget_trigger_changes_assumed=True,
            choices=[dict(case_id=cid,target_ids=list(ids),supplied_break_states=[dict(target_id=i,
                states=[b for b in (False,True) if (cid,i,b) in conditions]) for i in ids]) for cid,ids in sorted(retarget.items())])
    if objective is not None:
        result['retargeting'].update(priority='conditional_one_action_objective',objective=objective,
            all_declared_alive_targets_legal_assumed=True,complete_comparison_required=True,
            global_optimality_confirmed=False)
    if lookahead:
        result['retargeting'].update(priority='conditional_remaining_actions_objective',
            horizon='remaining_actions',terminal_on_all_declared_targets_dead=True)
    if skill_policy is not None:
        result['skill_policy'] = dict(objective=skill_policy['objective'],scope='fixed_primary_slots_explicit_skill_target_choices',
            initial_resources=resource_receipt(skill_policy['initial']),checkpoint_resources_assumed=True,
            actual_legality_confirmed=False,automatic_action_order=False,other_triggers_assumed_absent=True,
            rank_specific_catalog_checked=skill_roster is not None)
        if skill_policy.get('first_alive_fallback'):
            result['skill_policy'].update(target_policy='original_then_declared_alive_order', actual_target_policy_confirmed=False)
        if skill_policy.get('acid_vulnerability'):
            result['skill_policy']['acid_vulnerability_research'] = dict(buff_id=341101,snapshot='action_start',actual_application_confirmed=False,special_damage_included=skill_policy.get('acid_vulnerability_special',False))
        if skill_policy.get('reorder'):
            result['skill_policy'].update(scope='within_turn_primary_slots_explicit_skill_target_choices',
                automatic_action_order=True,order_scope='within_turn_declared_primary_slots',
                action_boundaries_are_projected=True,order_independent_operands_assumed=True,extra_actions_generated=False)
        if 'effects' in skill_policy:
            result['skill_policy'].update(resource_effects_assumed=deepcopy(skill_policy['effects']),
                resource_effect_triggers_confirmed=False)
        if 'extras' in skill_policy:
            result['skill_policy'].update(scope='within_turn_primary_and_granted_extra_slots',
                order_scope='within_turn_declared_primary_and_granted_extra_slots',extra_actions_generated=True,
                extra_action_triggers_confirmed=False,extra_actions_required_normal_cost_assumed=True,
                extra_action_rules=[{k:v for k,v in e.items() if k!='template'} for e in skill_policy['extras']])
            if skill_policy.get('extra_first_alive_fallback'):
                result['skill_policy'].update(scope='within_turn_primary_and_extra_first_alive_fallback',extra_target_policy='original_then_declared_alive_order')
        if 'mechty_area' in skill_policy:
            ma = skill_policy['mechty_area']
            result['skill_policy']['mechty_area'] = dict(rank=ma['rank'],key_205103=ma['key_205103'],case_ids=sorted(ma['casts']),actual_geometry_confirmed=False,conditional_direct_only='dream_state' not in ma,dream_state_research='dream_state' in ma,dream_cycle_research='cycle' in ma.get('dream_state',{}),dream_crit_research=bool(ma.get('dream_state',{}).get('critical_bonus')),acid_tile_ledger_research='acid_tiles' in ma.get('dream_state',{}),night_recovery_research='night' in ma.get('dream_state',{}),night_damage_buffs_research=ma.get('dream_state',{}).get('night',{}).get('damage_buffs',False))
            result['skill_policy']['mechty_area'].update(imprint_research=ma.get('imprint',False),sleepwalking_turn_start_research=ma.get('dream_state',{}).get('night',{}).get('sleepwalking',False))
            if ma.get('dream_state',{}).get('acid_tile_contact'):
                result['skill_policy']['mechty_area']['acid_tile_contact_research'] = True
            if 'acid_tile_ownership' in ma.get('dream_state',{}):
                result['skill_policy']['mechty_area']['acid_tile_ownership_research'] = dict(ma['dream_state']['acid_tile_ownership'],actual_ownership_confirmed=False,damage_scoring=False)
            if 'acid_tile_weakness' in ma.get('dream_state',{}):
                result['skill_policy']['mechty_area']['acid_tile_weakness_research'] = dict(terrain_id=51100,native_acid_weakness_target_ids=sorted(ma['dream_state']['acid_tile_weakness']),snapshot='pre_cast',owner_doll_id=1051,actual_application_confirmed=False,grenade_formula_research=ma['dream_state'].get('acid_tile_grenade_weakness',False),intra_grenade_creation_research=ma['dream_state'].get('acid_tile_intra_grenade',False))
            if 'acid_tile_instability' in ma.get('dream_state',{}):
                result['skill_policy']['mechty_area']['acid_tile_instability_research'] = dict(buff_id=262102,grants=[dict(target_id=i,first_active_turn=t) for i,t in ma['dream_state']['acid_tile_instability']],duration_model='two_global_rounds',actual_application_confirmed=False)
            if 'acid_tile_instability_cleanse' in ma.get('dream_state',{}):
                result['skill_policy']['mechty_area']['acid_tile_instability_cleanse_research'] = dict(buff_id=262102,events=[dict(target_id=i,turn=t) for i,t in ma['dream_state']['acid_tile_instability_cleanse']],timing='observed_before_allied_actions',actual_cleanse_skill_confirmed=False)
            if 'acid_tile_action_end_schedule' in ma.get('dream_state',{}):
                result['skill_policy']['mechty_area']['acid_tile_action_end_schedule_research'] = dict(scope='after_explicit_allied_action' if ma['dream_state']['acid_tile_action_end_schedule'].get('interleaved') else 'after_all_allied_round_slots',damage_scoring=True,actual_application_confirmed=False,toxic_death_chain_mode='batch_terrain_then_death_chain' if ma['dream_state']['acid_tile_action_end_schedule'].get('terrain_death_chain') else 'block_unresolved')
            if ma.get('dream_state',{}).get('acid_tile_action_end_schedule',{}).get('projected_boundary'):
                result['skill_policy']['mechty_area']['acid_tile_action_end_schedule_research'].update(
                    boundary_mode='projected_execution_ordinal',conditional_unreached_events_skipped=True)
            if 'acid_tile_observations' in ma.get('dream_state',{}):
                result['skill_policy']['mechty_area']['acid_tile_observations'] = deepcopy(ma['dream_state']['acid_tile_observations'])
            night_config = ma.get('dream_state',{}).get('night',{})
            if night_config.get('combined_followup'):
                result['skill_policy']['mechty_area']['night_sleepwalking_followup_research'] = True
            if night_config.get('sleepwalking'):
                result['skill_policy']['mechty_area'].update(sleepwalking_recovery_research=night_config.get('action_end_recovery') is not None,
                    awakening_research=night_config.get('awakening') is not None,grenade_damage_mode=(night_config.get('grenades') or {}).get('damage_mode','not_modeled'),
                    grenade_support_resource_research=bool(night_config.get('grenades') is not None and night_config['grenades'].get('extra_effects') is not None),
                    grenade_secondary_fixed_research='fixed_attack' in (night_config.get('grenades') or {}).get('secondary_effects',{}),
                    grenade_secondary_tiles_research=bool((night_config.get('grenades') or {}).get('secondary_effects',{}).get('acid_tiles')),
                    grenade_carry_alternation_research=bool((night_config.get('grenades') or {}).get('carry_alternation')),
                    grenade_basic_resource_research=bool((night_config.get('grenades') or {}).get('basic_resource')),
                    grenade_basic_bonus_research=(night_config.get('grenades') or {}).get('basic_bonus') is not None)
                if (night_config.get('grenades') or {}).get('support_formula_receipts') is not None:
                    result['skill_policy']['mechty_area']['grenade_support_formula_research'] = True
                if (night_config.get('grenades') or {}).get('support_movement'):
                    result['skill_policy']['mechty_area']['grenade_support_movement_research'] = True
                for flag in ('support_debuff','support_enemy_defense','enemy_buff_defense','support_mechty_keys','pre_attack_acid_vulnerability'):
                    if (night_config.get('grenades') or {}).get(flag):
                        result['skill_policy']['mechty_area']['grenade_'+flag+'_research'] = True
                if (night_config.get('grenades') or {}).get('night_damage_buffs'):
                    result['skill_policy']['mechty_area']['grenade_night_damage_buffs_research'] = True
                if (night_config.get('grenades') or {}).get('strong_acid_defense'):
                    result['skill_policy']['mechty_area']['grenade_strong_acid_defense_research'] = True
                if (night_config.get('grenades') or {}).get('recompute_existing_support'):
                    result['skill_policy']['mechty_area']['grenade_existing_support_acid_refresh_research'] = True
                if (night_config.get('grenades') or {}).get('threshold_prefix'):
                    result['skill_policy']['mechty_area']['grenade_prefix_threshold_research'] = True
                if (night_config.get('grenades') or {}).get('direct_threshold_support'):
                    result['skill_policy']['mechty_area']['grenade_direct_threshold_before_support_research'] = True
                if (night_config.get('grenades') or {}).get('occurrence_threshold'):
                    result['skill_policy']['mechty_area']['grenade_occurrence_threshold_research'] = True
                if (night_config.get('grenades') or {}).get('critical_probability_research'):
                    result['skill_policy']['mechty_area']['grenade_critical_probability_research'] = True
        if 'mechty_area' in skill_policy and 'fixed_keys' in skill_policy['mechty_area']:
            selected_keys = skill_policy['mechty_area']['fixed_keys']['keys']
            result['skill_policy']['mechty_area'].update(fixed_key_research=list(selected_keys),
                automatic_key_state_ids=[k for k in selected_keys if k in (205102,205103,205105) or (k==205104 and 'night' in ma.get('dream_state',{}))],
                unmodeled_key_effect_ids=[k for k in selected_keys if k in (205101,205106) or (k==205104 and 'night' not in ma.get('dream_state',{}))],
                key_debuff_damage_mode='not_modeled')
            if 'observations' in ma['fixed_keys']:
                result['skill_policy']['mechty_area']['fixed_key_observations'] = deepcopy(ma['fixed_keys']['observations'])
        if 'peritya_area' in skill_policy:
            pa = skill_policy['peritya_area']
            result['skill_policy']['peritya_area'] = dict(rank=pa['rank'],case_ids=sorted(pa['casts']),
                immune_target_ids=sorted(pa['immune_target_ids']),ring_hit_damage_assumed=True,
                suppression_damage_then_pull_assumed=True,imprint=pa['imprint'],leap_ring_pull=pa['leap_ring_pull'],erosion=pa['erosion'],enumerate_centers=pa['enumerate_centers'],actual_geometry_confirmed=False)
            if 'enemy_buffs' in pa:
                result['skill_policy']['peritya_area'].update(enemy_buff_research=True,flat_defense_only=True,
                    assumed_damage_before_dispel=True,actual_dispel_confirmed=False)
        if 'peritya_keys' in skill_policy:
            pk = skill_policy['peritya_keys']
            result['skill_policy']['peritya_keys'] = dict(key_ids=sorted(pk['keys']),immune_target_ids=sorted(pk['immune']),
                checkpoint_before_battle_start=pk['battle_start'],stateful_research='state' in pk,actual_application_confirmed=False)
        if 'support' in skill_policy:
            sp = skill_policy['support']
            result['skill_policy']['peritya_support'] = dict(rank=sp['rank'],nominal_turn_cap=sp['cap'],initial_used=sp['initial_used'],
                trigger='declared_area_positive_surviving_target',support_before_death_chain_assumed=True,
                no_leap_assumed=not sp['leap'],fixed_eligibility_and_movement_assumed='movement_state' not in sp,actual_triggers_confirmed=False,
                rules=[dict(source_case_id=cid,case_id=r['ref']['case_id'],skill_id=r['ref']['skill_id'],
                            moved_before=r['moved_before'],nominal_gain=r['gain']) for cid,r in sp['rules'].items()])
            if 'movement_state' in sp:
                result['skill_policy']['peritya_support'].update(turn_movement_research=True,initial_spent=sp['movement_state']['initial_spent'],
                    shared_turn_budget_assumed=True,reset_each_turn_assumed=True,damage_scalar_hypothesis='hit_damage',
                    base_and_terms_exclude_movement_bonus_assumed=True,actual_movement_bonus_confirmed=False)
            if 'debuff_state' in sp:
                result['skill_policy']['peritya_support'].update(debuff_damage_research=True,other_debuff_counts=sp['debuff_state'],
                    tracked_effects_count_once_assumed=True,other_counts_static_assumed=True,
                    debuff_snapshot='action_start',actual_debuff_application_confirmed=False,damage_scalar_hypothesis='hit_damage')
            if sp['leap']:
                result['skill_policy']['peritya_support'].update(leap_primary_only_assumed=True,leap_period=3,
                    leap_cases=[dict(source_case_id=cid,case_id=r['leap_ref']['case_id'],skill_id=r['leap_ref']['skill_id']) for cid,r in sp['rules'].items()])
            if sp.get('multi'):
                result['skill_policy']['peritya_support'].update(leap_primary_only_assumed=False,leap_declared_area_assumed=True,
                    leap_area_cases=[dict(source_case_id=cid,hits=[dict(case_id=h['case_id'],target_id=h['target_id']) for h in r['leap_area_refs']]) for cid,r in sp['rules'].items()],
                    counter_once_per_support_occurrence_assumed=True,area_geometry_confirmed=False)
            if sp.get('spatial'):
                result['skill_policy']['peritya_support'].update(spatial_support_selection=True,one_occurrence_per_cast_assumed=True,
                    leap_primary_only_assumed=False if sp['leap'] else None,leap_spatial_square_assumed=sp['leap'],area_geometry_confirmed=False)
        if 'klukai' in skill_policy:
            result['skill_policy']['klukai_resource'] = dict(skill_policy['klukai'],actual_triggers_confirmed=False,
                extra_acid_damage_assumed_absent=True,single_enemy_turn_key_assumed_absent=True)
            if 'strong_acid' in skill_policy['klukai']:
                result['skill_policy']['klukai_resource'].update(strong_acid_grant_ledger=True,
                    strong_acid_tick_damage_included=False,hit_grants_before_thresholds_assumed=True,
                    same_turn_no_enemy_actions_assumed=not skill_policy['klukai']['strong_acid'].get('lifecycle',False),new_own_grant_one_assumed=True,
                    existing_hit_grant_two_assumed=skill_policy['klukai']['rank']>=2,
                    existing_hit_grant_one_assumed=skill_policy['klukai']['rank']<2,
                    resource_threshold_grants_enabled=skill_policy['klukai']['rank']>=2,stack_dependent_damage_recomputed=False)
                if skill_policy['klukai']['strong_acid'].get('lifecycle'):
                    result['skill_policy']['klukai_resource'].update(explicit_lifecycle=True,
                        nominal_tick_basis_only=True,threshold_refresh_assumed=skill_policy['klukai']['rank']>=2,
                        provider_alive_assumed=True,enemy_boundary_completeness_assumed=True,
                        tick_damage_in_objective=False)
    if combined_lifecycle:
        acid_config = skill_policy['klukai']['strong_acid']
        global_config = skill_policy['klukai'].get('toxic_cast',{}).get('global_ultimate',{})
        automatic_tick_area = any('tick_radius' in e for e in acid_config['boundaries']) or any(
            'tick_radius' in e for e in global_config.get('tick_areas',{}).values())
        result['skill_policy']['klukai_resource'].update(toxic_action_end_and_spread=skill_policy['klukai']['rank']>=1,
            toxic_action_end_grant=True,toxic_death_spread=True,
            toxic_duration_in_state_cache=True,tick_order_explicit_assumption=True,
            actual_toxic_lifecycle_confirmed=False,
            area_tick_targets_explicit_only=not automatic_tick_area,actual_tick_radius_confirmed=False)
        if 'effect_removal' in acid_config:
            result['skill_policy']['klukai_resource'].update(provider_alive_assumed=False,provider_alive_at_checkpoint_assumed=True,
                explicit_provider_death_and_removal=True,strong_acid_cleanse_immune=True,actual_toxic_cleanse_confirmed=False)
    if skill_policy and skill_policy.get('klukai',{}).get('zeal'):
        result['skill_policy']['klukai_resource'].update(zeal_in_state_cache=True,zeal_action_snapshot_assumed=True,
            zeal_special_outgoing_bonus_applied=False,actual_zeal_timing_confirmed=False,
            zeal_leap_tick_coefficient_enabled=skill_policy['klukai']['zeal']['leap_key'])
    if spatial:
        result['skill_policy']['klukai_resource'].update(spatial_effect_distances=True,actual_effect_distance_confirmed=False)
    if skill_policy and skill_policy.get('klukai'):
        k = skill_policy['klukai']
        geo = k.get('ultimate_area',{}).get('geometry') or (k.get('precision',{}).get('pull') or {}).get('geometry') or {}
        if 'movement' in geo:
            result['skill_policy']['klukai_resource'].update(precast_walk=True,actual_movement_confirmed=False,
                walk_budget_per_primary_cast_assumed=True,extra_action_walk=False)
        if 'allies' in geo:
            result['skill_policy']['klukai_resource'].update(branch_local_allies=True,actual_ally_geometry_confirmed=False,ally_active_ranges_explicit=True,ally_support_radius_explicit=True)
        if 'target_footprints' in geo:
            result['skill_policy']['klukai_resource'].update(multi_tile_targets=True,minimum_occupied_tile_distance_assumed=True,
                multi_tile_targets_immovable_assumed=True,actual_multi_tile_geometry_confirmed=False)
    if skill_policy and skill_policy.get('klukai',{}).get('ultimate_area',{}).get('enumerate_landings'):
        result['skill_policy']['klukai_resource']['ultimate_area_enumerates_landings'] = True
    if combined_lifecycle and 'tusk' in skill_policy['klukai']:
        result['skill_policy']['klukai_resource'].update(tusk_counter_in_state_cache=True,
            tusk_first_child_only=True,tusk_second_child_formula_missing=True,
            tusk_damage_in_objective=skill_policy['klukai']['tusk']['mode']=='conditional_hp',
            actual_tusk_triggers_confirmed=False,tusk_automatic_debuff_grant=False)
    if combined_lifecycle and 'tick_damage' in skill_policy['klukai']['strong_acid']:
        result['skill_policy']['klukai_resource'].update(strong_acid_tick_damage_included=True,
            nominal_tick_basis_only=False,tick_damage_in_objective=True,conditional_tick_damage_only=True,
            actual_tick_damage_formula_confirmed=False,tick_death_chain_included=True,
            tick_stability_damage_assumed_absent=True)
    if skill_policy and skill_policy.get('klukai',{}).get('ultimate_area'):
        result['skill_policy']['klukai_resource'].update(ultimate_area_damage_in_objective=True,
            ultimate_area_automatic_geometry='geometry' in skill_policy['klukai']['ultimate_area'],ultimate_area_automatic_recast=any(e['trigger']=='ultimate_recast' for e in skill_policy.get('extras',())),actual_ultimate_area_formula_confirmed=False)
    if skill_policy and skill_policy.get('klukai',{}).get('precision'):
        result['skill_policy']['klukai_resource'].update(precision_damage_in_objective=True,
            precision_child_stack_snapshot_assumed=True,precision_automatic_movement=bool(skill_policy['klukai']['precision'].get('pull')),
            actual_precision_damage_formula_confirmed=False,precision_support_assumed_absent=not skill_policy['klukai']['precision'].get('assume_precision_child_support_after_pull',False))
    if skill_policy and skill_policy.get('klukai',{}).get('toxic_cast'):
        result['skill_policy']['klukai_resource'].update(toxic_cast_grants=True,
            forced_toxic_burst_in_objective=True,forced_toxic_damage_assumed=True,
            forced_rank6_global_activation_included='global_ultimate' in skill_policy['klukai']['toxic_cast'],toxic_cast_actual_timing_confirmed=False)
    if target_modifiers:
        result['skill_policy']['klukai_resource'].update(stack_dependent_damage_recomputed=True,
            target_modifier_hypothesis=True,modifier_cache_entries=len(modifier_cache),
            actual_defense_formula_confirmed=False,actual_toxic_trigger_confirmed=False,
            special_damage_modifiers_included=False)
        if acid.get('defense_research'):
            result['skill_policy']['klukai_resource']['nominal_defense_research'] = dict(
                acid['defense_research'], actual_application_confirmed=False, toxic_bonus_included=False,
                lifecycle_included=combined_lifecycle, special_damage_recomputed=bool((chain or {}).get('formula')),
                **({'burst_defense_mode_independent': True} if (chain or {}).get('formula') else {}))
    if share:
        result['critical_branching']['share_action_states'] = True
    if compare_order:
        result['action_order_comparison'] = dict(scope='declared_primary_order_vs_adaptive_within_turn',
            baseline_replay_calls=replay_limit-comparison_budget[0]-saved_replays,
            baseline_logical_replay_calls=replay_limit-comparison_budget[0],
            baseline_cached_replay_calls=saved_replays,baseline_transition_cache_hits=transition_hits,
            reused_baseline_models=reused_baselines,damage_scoring=False,actual_battle_optimality_confirmed=False)
    return result
