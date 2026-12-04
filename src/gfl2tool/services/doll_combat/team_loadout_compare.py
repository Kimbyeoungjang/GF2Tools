"""Paired, bounded comparison of reviewed conditional equipment effects.

Panels, actions, targets and all non-loadout observations are identical. This
is not an inventory allocator or a full equipment/character damage estimator.
"""
from copy import deepcopy
from decimal import localcontext

from ..combat_effect_rules import resolve_combat_effects
from ..combat_scenarios import _panel
from .team_sequence import HIT_FIELDS
from .receipts import _events, _int, _shape
from .team_equipment import TeamEquipment
from .team_round_search import _prepare_rounds, search_team_rounds, expand_action_library
from .team_sequence import replay_team_sequence
from .callback_panels import CALLBACK_MODE, callback_records, callback_panel, replace_callback_panel

MAX_VARIANTS = 8
MAX_COMPARISON_NODES = 4000


def _path_key(path):
    return tuple((r['turn'], r['unit_id'], r['action_id']) for r in path)


def _condition_fields(candidate, roster):
    equipment = TeamEquipment(candidate['revision'], roster)
    for event in candidate['events']:
        if event['event']=='team_equipment_loadout':
            equipment.apply(event,0,{})
    return {u:set(row['required_state_fields']) for u,row in equipment.loadouts.items()}


def _project_conditions(candidate, fields, union):
    # Only project caller-provided conditions on supported hit observations.
    # Existing replay still checks presence, dynamic snapshots and conflicts.
    def visit(obj):
        if isinstance(obj,list):
            for item in obj:
                visit(item)
        elif isinstance(obj,dict):
            if 'hit_observations' in obj and isinstance(obj.get('hit'),dict):
                hit = obj['hit']
                u = hit.get('attacker_id')
                for obs in obj['hit_observations']:
                    if obs.get('event') != 'team_equipment_hit':
                        continue
                    state = obs['state']
                    if u not in fields or not isinstance(state,dict) or set(state)-union[u]:
                        raise ValueError('공통 장비 조건의 미등록 인형 또는 불필요한 필드')
                    # Validate supplied fields and cross-field consistency with
                    # the existing validator. Placeholders are ONLY validation
                    # scaffolding, never passed to damage evaluation.
                    check = dict(hp_permille=0,out_of_turn=False,shielded=False,melee=False,
                                 element=hit['element'],damage_kind=hit['attack_type']) | state
                    resolve_combat_effects(revision=candidate['revision'],weapon_skill_id=0,set_skill_id=0,state=check)
                    obs['state'] = {k:v for k,v in state.items() if k in fields[u]}
            for value in obj.values():
                visit(value)
    visit(candidate['rounds'])


def _hit_panels(candidate, replacements=None, *, include_callbacks=False):
    """Collect only actual hit templates, optionally replacing a unit's static panel."""
    found = {}
    def visit(obj):
        if isinstance(obj,list):
            for item in obj:
                visit(item)
        elif isinstance(obj,dict):
            if 'reference_bases' in obj:
                raise ValueError('참조 기준 능력치가 있는 타격의 계정/장비 패널 자동 교체 미지원')
            if set(obj)==set(HIT_FIELDS):
                u = obj['attacker_id']
                value = _panel(obj['panel'])
                found.setdefault(u,[]).append(value)
                if replacements is not None and u in replacements:
                    obj['panel'] = deepcopy(replacements[u])
            else:
                for value in obj.values():
                    visit(value)
    visit(candidate['events'])
    visit(candidate['rounds'])
    if include_callbacks:
        for row in callback_records([candidate['events'], candidate['rounds']]):
            u = _int(row['unit_id'], 1, 1000000, '후속 공격 인형')
            found.setdefault(u, []).append(callback_panel(row))
            if replacements is not None and u in replacements:
                replace_callback_panel(row, replacements[u])
    return found


def compare_team_loadouts(*, scenario, variants, shared_conditions=False, callback_objective=None):
    """Compare a baseline and alternatives on exactly the same supplied paths.

    Only existing equipment loadout registrations may be replaced. Missing
    observations, unresolved orders, or a missing receipt preclude ranking.
    Explicitly blocked branches are excluded; feasible path sets must match.
    All equipment effects remain held constant on the before/after buff sides.
    """
    if callback_objective not in (None, CALLBACK_MODE):
        raise ValueError('확인된 정적 후속 공격 비교 모드 필요')
    include_callbacks = callback_objective == CALLBACK_MODE
    if type(shared_conditions) is not bool:
        raise ValueError('공통 조건 투영 true/false 필요')
    _shape(scenario, ('revision','members','model','tololo_initial','events','rounds')
           + (('action_library',) if 'action_library' in scenario else ()))
    if not isinstance(variants,list) or not 1 <= len(variants) <= MAX_VARIANTS:
        raise ValueError('기준 외 장비 후보 1~8개 필요')
    base = deepcopy(scenario)
    base['rounds'] = expand_action_library(base['rounds'], base.pop('action_library', None))
    list(_events(base['events']))
    initial = replay_team_sequence(**{k:v for k,v in base.items() if k!='rounds'})
    if initial['hits']:
        raise ValueError('장비 비교는 첫 타격 이전의 공통 시작 상태 필요')
    roster = {m['unit_id']:m for m in base['members']}
    _, nodes, orders = _prepare_rounds(base['rounds'],roster)
    if nodes*(len(variants)+1)>MAX_COMPARISON_NODES:
        raise ValueError(f'장비 전체 비교 최대 {MAX_COMPARISON_NODES}노드')
    positions = {e['unit_id']:i for i,e in enumerate(base['events']) if e['event']=='team_equipment_loadout'}
    if not positions:
        raise ValueError('비교할 기존 장비 등록 필요')
    names = {'baseline'}
    all_inputs = [('baseline',base)]
    signatures = set()
    def signature(events):
        return tuple((u,events[i]['weapon_skill_id'],events[i]['set_skill_id'],
                      tuple(sorted(events[i]['rolled_option_ids']))) for u,i in sorted(positions.items()))
    signatures.add((signature(base['events']),()))
    changed_units = set()
    panel_units = set()
    recomputed_callback_units = {}
    baseline_panels = None
    if include_callbacks:
        if not list(callback_records([base['events'], base['rounds']])):
            raise ValueError('명시 후속 공격 템플릿 필요')
        baseline_panels = _hit_panels(base, include_callbacks=True)
        callback_units = {r['unit_id'] for r in callback_records([base['events'], base['rounds']])}
        for u in callback_units:
            originals = baseline_panels[u]
            if u not in roster or any(v != originals[0] for v in originals):
                raise ValueError('후속 공격과 직접 타격의 동일 정적 기준 패널 필요')
    for variant in variants:
        if not isinstance(variant,dict):
            raise ValueError('장비 후보 형식 오류')
        _shape(variant, ('id','loadouts') + (('panels',) if 'panels' in variant else ()))
        name = variant['id']
        if not isinstance(name,str) or not 1<=len(name)<=64 or name in names:
            raise ValueError('고유 장비 후보 ID 필요 (baseline 예약)')
        names.add(name)
        loadouts = variant['loadouts']
        if not isinstance(loadouts,list) or not 1<=len(loadouts)<=len(positions):
            raise ValueError('교체할 기존 장비 등록 목록 필요')
        candidate = deepcopy(base)
        seen = set()
        replacements = {}
        if 'panels' in variant:
            if not isinstance(variant['panels'],list) or not variant['panels']:
                raise ValueError('명시 변경 패널 목록 필요')
            if baseline_panels is None:
                baseline_panels = _hit_panels(base)
            for row in variant['panels']:
                _shape(row, ('unit_id','panel','confirmed_no_overlap'))
                u = _int(row['unit_id'],1,1000000,'패널 인형')
                if u in replacements or u not in positions or row['confirmed_no_overlap'] is not True:
                    raise ValueError('중복 없는 장비 인형 및 패널 중복 없음 확인 필요')
                _panel(row['panel'])
                originals = baseline_panels.get(u,[])
                if not originals or any(v != originals[0] for v in originals):
                    raise ValueError('교체 패널은 동일한 초기 타격 패널이 확인된 인형만 지원')
                replacements[u] = row['panel']
        for loadout in loadouts:
            _shape(loadout, ('unit_id','weapon_skill_id','set_skill_id','rolled_option_ids'))
            u = _int(loadout['unit_id'],1,1000000,'장비 인형')
            if u not in positions or u in seen:
                raise ValueError('중복 없는 기존 장비 인형 필요')
            seen.add(u)
            idx = positions[u]
            event = dict(candidate['events'][idx],**deepcopy(loadout))
            # Validate IDs and rolled-option shape before any expensive search.
            TeamEquipment(base['revision'],roster).apply(event,0,{})
            if signature(candidate['events']) == signature(candidate['events'][:idx]+[event]+candidate['events'][idx+1:]) and (u not in replacements or _panel(replacements[u]) == baseline_panels[u][0]):
                raise ValueError('기존 장비와 동일한 교체 금지')
            candidate['events'][idx] = event
        if set(replacements)-seen:
            raise ValueError('교체 장비 인형만 패널 변경 가능')
        if include_callbacks:
            recomputed_callback_units[name] = sorted(callback_units.intersection(replacements))
        if replacements:
            _hit_panels(candidate,replacements, include_callbacks=include_callbacks)
            panel_units.update(replacements)
        sig = (signature(candidate['events']),tuple((u,tuple(sorted(_panel(v).items()))) for u,v in sorted(replacements.items()) if _panel(v)!=baseline_panels[u][0]))
        if sig in signatures:
            raise ValueError('동일 장비 조합 중복 금지')
        signatures.add(sig)
        changed_units.update(seen)
        all_inputs.append((name,candidate))

    if shared_conditions:
        field_sets = [_condition_fields(candidate,roster) for _,candidate in all_inputs]
        union = {u:set.union(*(fields[u] for fields in field_sets)) for u in positions}
        for (_,candidate),fields in zip(all_inputs,field_sets,strict=True):
            _project_conditions(candidate,fields,union)

    results, leaf_maps, callback_replays = [], {}, {}
    for name, candidate in all_inputs:
        try:
            out = search_team_rounds(**candidate, collect_callback_objective=include_callbacks)
            if include_callbacks:
                callback_replays[name] = out['callback_objective']
        except ValueError as exc:
            # A common observation can be incompatible with another loadout.
            # Preserve the other runs, but never rank an incomplete comparison.
            results.append(dict(id=name,status='invalid_input',error=str(exc)))
            leaf_maps[name] = {}
            continue
        leaves = {_path_key(r['path']):r for r in out['branches']
                  if r['status']=='replayed' and len(r['path'])==out['action_count']}
        missing_keys = {key for key,r in leaves.items()
                        if any(r['equipment_coverage'][u]['hits']!=r['equipment_coverage'][u]['confirmed'] for u in positions)}
        missing = [r['path'] for key,r in leaves.items() if key in missing_keys]
        valid = {key:r for key,r in leaves.items() if key not in missing_keys}
        leaf_maps[name] = valid
        scored = bool(valid) and not out['boundary_failure_count'] and not missing and not (set(out['status_counts'])-{'replayed','blocked'})
        results.append(dict(id=name,status='complete' if scored else 'incomplete',
                            declared_orders=orders,completed_orders=len(leaves),covered_orders=len(valid),
                            missing_equipment_paths=missing,status_counts=out['status_counts'],
                            boundary_failure_count=out['boundary_failure_count'],replay_calls=out['replay_calls'],
                            failed_paths=[{k:r[k] for k in ('path','status','error','boundary_error') if k in r}
                                          for r in out['branches'] if r['status']!='replayed' or 'boundary_error' in r],
                            best_replay_events=out['best_replay_events'] if scored else None))
    common = set.intersection(*(set(m) for m in leaf_maps.values()))
    complete = bool(common) and all(r['status']=='complete' for r in results) and all(set(m)==common for m in leaf_maps.values())
    paired = []
    with localcontext() as ctx:
        ctx.prec = 256
        for key in sorted(common):
            original = leaf_maps['baseline'][key]
            scores = []
            for name,_ in all_inputs:
                row = leaf_maps[name][key]
                observed = row['snapshot']['observed_attack_damage_summary']
                # These are full-replay observation subtotals, not deltas.
                # They are never silently rebased or included in the objective.
                observed_report = {k:deepcopy(observed[k]) for k in ('observed_count','modeled_count','modeled_expected_subtotal','missing_damage_context_occurrences','modeled_expected_by_owner')}
                observed_report.update(ranking_included=False, context_recomputed=bool(recomputed_callback_units.get(name)))
                scores.append(dict(id=name,expected_damage=row['modeled_delta']['after'],
                                   delta_from_baseline=row['modeled_delta']['after']-original['modeled_delta']['after'],
                                   unit_delta_from_baseline={u:row['unit_damage_delta'][u]['after']-original['unit_damage_delta'][u]['after'] for u in roster},
                                   nominal_vector_fixed=row['nominal_vector_fixed_delta'],
                                   observed_attack_snapshot=observed_report,
                                   status_callback_forecast_snapshot=deepcopy(row['snapshot']['status_callback_forecasts']),
                                   predicted_status_damage_snapshot=deepcopy(row['snapshot']['predicted_status_damage_summary'])))
            paired.append(dict(path=original['path'],scores=scores))
        winners = []
        if complete:
            for row in results:
                candidates = list(leaf_maps[row['id']].values())
                best = max(r['modeled_delta']['after'] for r in candidates)
                row.update(best_expected_damage=best,best_paths=[r['path'] for r in candidates if r['modeled_delta']['after']==best])
            baseline_best = results[0]['best_expected_damage']
            for row in results:
                row['best_delta_from_baseline'] = row['best_expected_damage']-baseline_best
            maximum = max(r['best_expected_damage'] for r in results)
            winners = [r['id'] for r in results if r['best_expected_damage']==maximum]
    callback_comparison = {}
    if include_callbacks:
        callback_comparison = {'callback_comparison': _compare_callbacks(complete, common, leaf_maps, callback_replays, paired, roster) | {'recomputed_callback_units': recomputed_callback_units}}
    return dict(**callback_comparison, status='complete' if complete else 'incomplete',declared_orders=orders,
                total_declared_nodes=nodes*len(all_inputs),compared_units=sorted(changed_units),
                coverage_units=sorted(positions),shared_conditions=shared_conditions,
                explicit_panel_units=sorted(panel_units),
                common_covered_orders=len(common),variants=results,paired_paths=paired,best_variants=winners,
                scope=('Same confirmed actions, targets and observations; reviewed equipment effects and explicitly supplied direct-hit panels may change. Other stat-dependent observations are not recomputed except callbacks in the explicit static callback mode. ' if panel_units else 'Same confirmed actions, targets, panels and observations; only reviewed equipment loadout effects change. ') + 'Not full equipment value or inventory allocation. All feasible paths must complete with equipment receipts for every registered equipment-unit hit; known blocked paths may be excluded only when the feasible sets match; fixed nominal, observed summon/callback subtotals and unmodeled effects excluded. Observation snapshots include the prefix; only explicitly enabled observed callback panels are rebased; conditional status forecasts are not rebased or ranked.')


def _compare_callbacks(complete, common, leaf_maps, replays, paired, roster):
    """Secondary objective: same explicit callbacks, all modeled, no summons.

    A separate result avoids changing legacy direct-only winners. Never rank
    when any branch is unknown, a callback is incomplete, or observations differ.
    """
    result = dict(status='incomplete', best_variants=[], variants=[],
                  scope='Direct plus explicitly observed static-panel callbacks only; caller confirms invariant activation, target and non-panel damage modifiers. No summons, nominal fixed effects, automatic triggers or full battle claim.')
    if not complete:
        result['reason'] = 'direct_comparison_incomplete'
        return result
    if not all(r['status']=='complete' for r in replays.values()):
        result['reason'] = 'callback_objective_incomplete'
        return result
    if not any(leaf_maps['baseline'][key]['callback_objective']['signature'] for key in common):
        result['reason'] = 'no_replayed_callbacks'
        return result
    for key in common:
        original = leaf_maps['baseline'][key]['callback_objective']
        if any(m[key]['callback_objective']['signature'] != original['signature'] for m in leaf_maps.values()):
            result['reason'] = 'callback_observation_mismatch'
            return result
    with localcontext() as ctx:
        ctx.prec = 256
        for pair in paired:
            key = _path_key(pair['path'])
            baseline = leaf_maps['baseline'][key]['callback_objective']
            for score in pair['scores']:
                row = leaf_maps[score['id']][key]['callback_objective']
                score['confirmed_callback_expected_damage'] = row['callback_expected']
                score['direct_plus_callback_expected_damage'] = row['expected_damage']
                score['direct_plus_callback_delta_from_baseline'] = row['expected_damage'] - baseline['expected_damage']
                score['direct_plus_callback_unit_delta'] = {
                    u: score['unit_delta_from_baseline'][u] + row['by_unit'][u] - baseline['by_unit'][u] for u in roster}
        baseline_best = replays['baseline']['best_expected_damage']
        for name, row in replays.items():
            result['variants'].append(dict(id=name, best_expected_damage=row['best_expected_damage'],
                    best_paths=row['best_paths'], best_replay_events=row['best_replay_events'],
                    best_delta_from_baseline=row['best_expected_damage']-baseline_best))
        maximum = max(r['best_expected_damage'] for r in result['variants'])
        result.update(status='complete', best_variants=[r['id'] for r in result['variants'] if r['best_expected_damage']==maximum])
    return result
