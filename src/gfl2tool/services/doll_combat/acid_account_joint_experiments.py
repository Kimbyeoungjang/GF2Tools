"""Bounded joint physical equipment experiments; no account mutation or ranking."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from math import prod

from gf2_account_import.reference_data import load_index, use_snapshot

from ..combat_key_catalog import KEY_CATALOG
from ..panel_calculation import AccountPanel
from .acid_account_experiments import _plan_templates, _token, account_acid_experiment_templates
from .acid_joint_evaluation import evaluate_joint_schedules
from .acid_action_matrix import compile_action_matrix, evaluate_action_matrix
from .acid_joint_schedule import compile_joint_schedule, schedule_round_totals, mark_nominal_support_predictions
from .acid_schedule_special import attach_special_totals
from .acid_account_slot_experiments import MAX_INVENTORY, _candidate, _delta, _panel_projection
from .receipts import _int, _shape
from .team_account_parts import _assignment, _inventory, _project as project_parts
from .team_account_traits import account_trait_pool, _key_panel_delta, _project as project_traits
from .team_account_weapons import _equipment_panel_delta, _panel_from_delta

MAX_NODES = 20000
MAX_PLANS = 256


def _baseline_traits(pool):
    return [{k: deepcopy(row[k]) for k in ('doll_id', 'keys', 'remoldings')} for row in pool['baseline']]


def _slots(parts, traits):
    result = {}
    for row in parts['baseline']:
        did = row['doll_id']
        result[did, 'weapon', 1] = row['weapon_choice_id']
        for part in row['parts']:
            result[did, 'attachment', part['slot_type']] = part['choice_id']
    for row in traits['baseline']:
        for field, kind in (('keys', 'key'), ('remoldings', 'remolding')):
            for i, choice in enumerate(row[field], 1):
                result[row['doll_id'], kind, i] = choice
    return result


def _records(parts, traits, selected):
    p, t = deepcopy(parts['baseline']), _baseline_traits(traits)
    for row in p:
        did = row['doll_id']
        row['weapon_choice_id'] = selected[did, 'weapon', 1]
        for part in row['parts']:
            part['choice_id'] = selected[did, 'attachment', part['slot_type']]
    for row in t:
        for field, kind in (('keys', 'key'), ('remoldings', 'remolding')):
            row[field] = [selected[row['doll_id'], kind, i] for i in range(1, len(row[field])+1)]
    return p, t


def _domains(parts, traits, compatibility, baseline, choices):
    if type(choices) is not list or len(choices) > len(baseline):
        raise ValueError('전체 슬롯 범위 내 후보 목록 필요')
    pools = {k: {r['choice_id']: r for r in rows} for k, rows in (
        ('weapon', parts['weapon_choices']), ('attachment', parts['part_choices']),
        ('key', traits['key_choices']), ('remolding', traits['remolding_choices']))}
    domains = {k: [v] for k, v in baseline.items()}
    seen = set()
    for row in choices:
        _shape(row, ('doll_id', 'kind', 'slot', 'choice_ids'))
        did = _int(row['doll_id'], 1, 1000000, '인형')
        kind = row['kind']
        if not isinstance(kind, str) or kind not in pools:
            raise ValueError('장비 종류 오류')
        slot = _int(row['slot'], 1, 100, '슬롯')
        key = did, kind, slot
        values = row['choice_ids']
        if key not in domains or key in seen or type(values) is not list or not 1 <= len(values) <= 12:
            raise ValueError('중복 없는 슬롯별 후보 1~12개 필요')
        seen.add(key)
        lookup = pools[kind]
        valid = []
        for value in values:
            c = _int(value, 1 if kind == 'weapon' else 0, len(lookup), '장비 선택')
            if c in valid:
                raise ValueError('슬롯 후보 중복')
            if kind == 'weapon' and did not in lookup[c]['compatible_doll_ids']:
                raise ValueError('무기 호환성 오류')
            if kind == 'attachment' and c and (lookup[c]['weapon_type'], lookup[c]['slot_type']) != (compatibility['dolls'][str(did)], slot):
                raise ValueError('부착물 호환성 오류')
            if kind == 'remolding':
                old = baseline[key]
                if bool(old) != bool(c) or (c and lookup[c]['model_id'] != lookup[old]['model_id']):
                    raise ValueError('리몰딩 기존 슬롯·모델 유지 필요')
            valid.append(c)
        domains[key] = sorted(valid)
    return domains


def _automatic_domains(parts, traits, compatibility, baseline, request):
    """Select a bounded, deterministic research domain, not a damage ranking."""
    _shape(request, ('kinds', 'max_combinations', 'max_candidates_per_slot'))
    kinds = request['kinds']
    order = ('weapon', 'attachment', 'key', 'remolding')
    if (type(kinds) is not list or not kinds or any(type(k) is not str or k not in order for k in kinds)
            or len(set(kinds)) != len(kinds)):
        raise ValueError('자동 탐색 장비 종류 오류')
    cap = _int(request['max_combinations'], 1, MAX_PLANS, '자동 조합 상한')
    width = _int(request['max_candidates_per_slot'], 1, 12, '자동 슬롯 후보 상한')
    # Product upper-bounds leaves, and (slots+1)*product bounds all visited nodes.
    cap = min(cap, MAX_NODES // (len(baseline)+1))
    if cap < 1:
        raise ValueError('자동 탐색 노드 상한 초과')
    pools = {k: {r['choice_id']: r for r in rows} for k, rows in (
        ('weapon', parts['weapon_choices']), ('attachment', parts['part_choices']),
        ('key', traits['key_choices']), ('remolding', traits['remolding_choices']))}
    owners = {(k[1], c): k for k, c in baseline.items() if c}
    eligible = {}
    for k, old in baseline.items():
        did, kind, slot = k
        pool = pools[kind]
        values = {old}
        if kind in kinds:
            for c, r in pool.items():
                if kind == 'weapon' and did not in r['compatible_doll_ids']:
                    continue
                if kind == 'attachment' and (r['weapon_type'], r['slot_type']) != (compatibility['dolls'][str(did)], slot):
                    continue
                if kind == 'remolding' and (not old or r['model_id'] != pool[old]['model_id']):
                    continue
                values.add(c)
            if kind in ('attachment', 'key'):
                values.add(0)
        eligible[k] = values
    # Prefer a distinct model/effect family and an unassigned instance, never a guessed damage score.
    def signature(kind, c):
        if not c:
            return ()
        r = pools[kind][c]
        if kind == 'weapon':
            return r['weapon_model_id'], r['rank']
        if kind == 'attachment':
            return (r['part_model_id'],)
        if kind == 'key':
            return (r['key_id'],)
        return tuple(sorted(r['rolled_option_ids']))
    domains = {k: {old} for k, old in baseline.items()}
    keys = sorted(baseline, key=lambda k: (order.index(k[1]), k[2], k[0]))
    while True:
        changed = False
        for k in keys:
            kind = k[1]
            known = {signature(kind, c) for c in domains[k]}
            candidates = sorted(eligible[k]-domains[k], key=lambda c: (
                not bool(c), signature(kind, c) in known, (kind, c) in owners, c))
            for c in candidates:
                additions = {k: c}
                donor = owners.get((kind, c))
                if donor is not None and donor != k:
                    # A transfer requires a reciprocal swap or a legal empty donor slot.
                    replacement = baseline[k]
                    if replacement not in eligible[donor]:
                        replacement = 0
                    if replacement not in eligible[donor] or replacement == c:
                        continue
                    additions[donor] = replacement
                if any(len(domains[d] | {v}) > width for d, v in additions.items()):
                    continue
                bound = prod(len(domains[d] | {additions[d]}) if d in additions else len(domains[d]) for d in keys)
                if bound > cap:
                    continue
                for d, v in additions.items():
                    domains[d].add(v)
                changed = True
                break
        if not changed:
            break
    choices = [dict(doll_id=k[0], kind=k[1], slot=k[2], choice_ids=sorted(domains[k]))
               for k in keys if len(domains[k]) > 1]
    coverage = [dict(doll_id=k[0], kind=k[1], slot=k[2], compatible_count=len(eligible[k]),
                     selected_count=len(domains[k]), omitted_count=len(eligible[k]-domains[k])) for k in keys]
    return choices, dict(selection_policy='diversity_and_ownership_no_damage_ranking',
                         requested_kinds=[k for k in order if k in kinds], max_candidates_per_slot=width,
                         requested_max_combinations=request['max_combinations'], effective_max_combinations=cap,
                         cartesian_upper_bound=prod(map(len, domains.values())),
                         node_upper_bound=(len(baseline)+1)*prod(map(len, domains.values())),
                         coverage=coverage, all_compatible_in_requested_kinds_selected=not any(r['omitted_count'] for r in coverage),
                         global_damage_optimality_confirmed=False)


def _required_slots_feasible(keys, domains, used):
    """Exact bipartite feasibility for mandatory slots, ignoring optional constraints."""
    matching = {}
    required = [k for k in keys if 0 not in domains[k]]
    def augment(key, visited):
        for c in domains[key]:
            identity = key[1], c
            if identity in used or identity in visited:
                continue
            visited.add(identity)
            previous = matching.get(identity)
            if previous is None or augment(previous, visited):
                matching[identity] = key
                return True
        return False
    return all(augment(key, set()) for key in required)


def _enumerate(domains, baseline, accept):
    # Visit fixed slots first to prune conflicts with unchanged team equipment.
    order = sorted(domains, key=lambda k: (len(domains[k]), k))
    used = set()
    selected = {}
    counts = Counter(nodes=0, collision_branches=0, invalid_assignments=0, infeasible_required_slot_branches=0)
    def visit(depth):
        counts['nodes'] += 1
        if counts['nodes'] > MAX_NODES:
            raise ValueError('통합 장비 탐색 노드 상한 초과')
        if depth == len(order):
            if selected != baseline and not accept(selected):
                counts['invalid_assignments'] += 1
            return
        key = order[depth]
        for c in domains[key]:
            identity = key[1], c
            if c and identity in used:
                counts['collision_branches'] += 1
                continue
            if c:
                used.add(identity)
            selected[key] = c
            remaining = order[depth+1:]
            if sum(0 not in domains[k] for k in remaining) >= 2 and not _required_slots_feasible(remaining, domains, used):
                counts['infeasible_required_slot_branches'] += 1
            else:
                visit(depth+1)
            if c:
                used.remove(identity)
        selected.pop(key, None)
    visit(0)
    return dict(counts)


def _combined_panel(panel, did, old_part, new_part, traits, old_trait, new_trait):
    if old_trait['remoldings'] != new_trait['remoldings']:
        raise ValueError('리몰딩 교체 패널 미지원')
    delta = _equipment_panel_delta(panel, did, old_part, new_part)
    if old_trait['keys'] != new_trait['keys']:
        kd = _key_panel_delta(traits, panel, did, old_trait, new_trait)
        delta = [a+b for a, b in zip(delta, kd, strict=True)]
    return _panel_from_delta(panel, did, delta)


def _build_joint(bundle, revision, doll_ids, choices, pool_token, panel_session, auto_search):
    base = account_acid_experiment_templates(bundle, revision=revision, doll_ids=doll_ids)
    if any(m['status'] == 'blocked' for m in base['members']):
        raise ValueError('전체 제대 기준 장착 상태 확인 필요')
    if any(len(bundle.rows.get(name, [])) > MAX_INVENTORY for name in
           ('attachments.csv', 'common_keys.csv', 'remolding_details.csv', 'weapons.csv')):
        raise ValueError('장비 인벤토리 탐색 상한 초과')
    parts, private, compatibility = _inventory(bundle, revision, doll_ids)
    traits = account_trait_pool(bundle, revision=revision, doll_ids=doll_ids)
    baseline = _slots(parts, traits)
    token = _token(dict(base=base['capture_token'], parts=parts, traits=traits))
    if auto_search is not None and choices:
        raise ValueError('자동 및 명시적 장비 탐색은 배타적')
    if (choices or pool_token is not None) and pool_token != token:
        raise ValueError('통합 장비 선택 원본 토큰 불일치')
    panel = None if panel_session is None else AccountPanel(panel_session)
    if panel is not None and panel.bundle_sha256 != bundle.archive_sha256:
        raise ValueError('교체 패널과 CSV 원본 불일치')
    old_assign = _assignment(parts, compatibility, parts['baseline'])
    old_parts = {d: project_parts(parts, private, compatibility, d, old_assign[d]) for d in doll_ids}
    old_traits = project_traits(traits, _baseline_traits(traits))
    for member, old_trait in zip(base['members'], old_traits, strict=True):
        old_part = old_parts[member['doll_id']]
        loadout = member['loadout']
        if (any(loadout[k] != old_part[k] for k in ('weapon_skill_id', 'set_skill_id')) or
                Counter(old_trait['key_ids']) != Counter(loadout['common_key_ids']+loadout['other_key_ids']) or
                sorted(r['option_id'] for r in old_trait['levels']) != sorted(loadout['effective_remolding_ids'])):
            raise ValueError('통합 장비 기준 상태 불일치')
    current = deepcopy(base['members'])
    for row in current:
        row['variant_id'] = row['template']['variant_id'] = 'current'
    plans = [dict(variant_id='current', members=current, parts=parts['baseline'], traits=_baseline_traits(traits))]
    auto_report = None
    if auto_search is not None:
        choices, auto_report = _automatic_domains(parts, traits, compatibility, baseline, auto_search)
    domains = _domains(parts, traits, compatibility, baseline, choices)
    def accept(selected):
        p, t = _records(parts, traits, selected)
        try:
            assigned = _assignment(parts, compatibility, p)
            projected = [project_parts(parts, private, compatibility, d, assigned[d]) for d in doll_ids]
            trait_rows = project_traits(traits, t)
        except ValueError:
            return False
        if len(plans) >= MAX_PLANS:
            raise ValueError('통합 장비 조합 상한 초과')
        vid = f'joint-{len(plans)}'
        members = []
        for member, eq, tr, old_tr, new_tr in zip(base['members'], projected, trait_rows, traits['baseline'], t, strict=True):
            did = member['doll_id']
            new = dict(member['loadout'], weapon_skill_id=eq['weapon_skill_id'], set_skill_id=eq['set_skill_id'],
                       common_key_ids=[k for k in tr['key_ids'] if KEY_CATALOG[k][0] == 2],
                       effective_remolding_ids=[r['option_id'] for r in tr['levels']])
            row = _candidate(member, vid, dict(kind='joint', phenomenon_candidate_ids=tr['phenomenon_candidate_ids'],
                             validation_notes=tr['blocking_reasons']), new,
                             dict(weapon_vector=_delta(old_parts[did]['weapon_panel_vector'], eq['weapon_panel_vector']),
                                  attachment_vector=_delta(old_parts[did]['part_panel_vector'], eq['part_panel_vector'])))
            row['weapon_model'] = dict(item_id=eq['weapon_model_id'], rank=eq['rank'])
            row['static_panel_projection'] = _panel_projection(panel, did, lambda: _combined_panel(
                panel, did, old_parts[did], eq, traits, old_tr, new_tr))
            members.append(row)
        plans.append(dict(variant_id=vid, members=members, parts=p, traits=t))
        return True
    stats = _enumerate(domains, baseline, accept)
    baseline_selected = all(value in domains[k] for k, value in baseline.items())
    stats.update(baseline_in_selected_domains=baseline_selected,
                 valid_selected_assignments=len(plans)-1+int(baseline_selected))
    selected_domains = [dict(doll_id=k[0], kind=k[1], slot=k[2], choice_ids=domains[k]) for k in sorted(domains)]
    base.update(pool_token=token, part_pool=parts, trait_pool=traits, joint_variants=plans, search=stats, selected_domains=selected_domains,
                scope='bounded_explicit_joint_physical_assignments', post_swap_panel_required=True,
                exhaustive_within_selected_domains=True, global_damage_optimality_confirmed=False)
    if auto_report is not None:
        realized = {k: set() for k in baseline}
        for plan in plans:
            for k, c in _slots({'baseline': plan['parts']}, {'baseline': plan['traits']}).items():
                realized[k].add(c)
        for row in auto_report['coverage']:
            k = row['doll_id'], row['kind'], row['slot']
            row['realized_count'] = len(realized[k])
            row['selected_but_unrealized_ids'] = sorted(set(domains[k])-realized[k])
        base['automatic_selection'] = auto_report
        base['scope'] = 'bounded_automatic_joint_physical_assignments'
    base['capture_token'] = _token(dict(base=base['capture_token'], pool=token, plans=plans, domains=selected_domains))
    return base


def account_acid_joint_templates(bundle, *, revision, doll_ids, choices=None, pool_token=None, panel_session=None, auto_search=None):
    """Enumerate explicit or automatically bounded snapshot-local slot domains."""
    snapshot = load_index(Path(__file__).resolve().parents[2] / 'reference_data' /
                          'approved_reference' / 'reference_data.json')
    with use_snapshot(snapshot):
        return _build_joint(bundle, revision, doll_ids, [] if choices is None else choices, pool_token, panel_session, auto_search)


def plan_account_acid_joint_experiments(bundle, *, revision, doll_ids, compare_intermediate, cases,
                                       choices=None, pool_token=None, observations=None, panel_session=None, auto_search=None, evaluation=None, schedule=None, action_matrix=None):
    templates = account_acid_joint_templates(bundle, revision=revision, doll_ids=doll_ids, choices=choices,
                                             pool_token=pool_token, panel_session=panel_session, auto_search=auto_search)
    variants = {(row['doll_id'], plan['variant_id']): row for plan in templates['joint_variants'] for row in plan['members']}
    if action_matrix is not None:
        if schedule is not None or evaluation is not None:
            raise ValueError('행동 행렬과 기존 평가/스케줄 입력은 배타적')
        skills, matrix = compile_action_matrix(templates, action_matrix, cases, compare_intermediate)
        templates['capture_token'] = matrix['matrix_token']
        buffs = None if 'attack_buffs' not in matrix else {r['case_id']:r for r in matrix['attack_buffs']['cases']}
        result = _plan_templates(templates, compare_intermediate=compare_intermediate, cases=cases,
                                 observations=observations, variants=variants, scheduled_skills=skills, scheduled_buffs=buffs)
        matrix['evaluation'] = evaluate_action_matrix(matrix, cases, result['research'])
        result['action_matrix'] = matrix
        return result
    schedule_report = None
    if schedule is not None:
        if evaluation is not None:
            raise ValueError('자동 스케줄 및 수동 평가 입력은 배타적')
        cases, evaluation, schedule_report = compile_joint_schedule(templates, schedule, cases)
        templates['capture_token'] = schedule_report['schedule_token']
    resolved = schedule_report is not None and schedule_report.get('nominal_hit_resolution',False)
    scheduled_skills = None
    if resolved:
        scheduled_skills = {r['case_id']:(r['doll_id'],r['skill_id']) for r in schedule_report['mapping']
                            if r['hit_source']=='nominal_support' or r['skill_id']!=r.get('planned_skill_id')}
    scheduled_buffs = None if schedule_report is None or 'attack_buffs' not in schedule_report else {r['case_id']:r for r in schedule_report['attack_buffs']['cases']}
    result = _plan_templates(templates, compare_intermediate=compare_intermediate, cases=cases,
                             observations=observations, variants=variants, scheduled_skills=scheduled_skills, scheduled_buffs=scheduled_buffs)
    if evaluation is not None:
        result['joint_evaluation'] = evaluate_joint_schedules(result, cases, evaluation, allow_unmatched_unconfirmed=resolved)
    if schedule_report is not None:
        state = schedule_report.get('state_replay')
        if resolved:
            mark_nominal_support_predictions(schedule_report, result['research'])
        if state is not None and not state['all_legal_under_supplied_rules']:
            result['joint_evaluation']['status'] = 'blocked_conditional_state'
        elif resolved and not schedule_report['matched_nominal_hit_schedule']:
            result['joint_evaluation']['status'] = 'blocked_unmatched_nominal_schedule'
        elif state is not None and state.get('unpriced_nominal_support'):
            result['joint_evaluation']['status'] = 'blocked_unpriced_support'
        if scheduled_buffs is not None and schedule_report['attack_buffs']['unresolved_case_ids']:
            result['joint_evaluation']['status'] = 'blocked_unresolved_attack_buffs'
        schedule_report['round_totals'] = schedule_round_totals(schedule_report, result['joint_evaluation'], result['research'])
        if 'special_damage' in schedule_report:
            special = schedule_report['special_damage']
            attach_special_totals(special, schedule_report['round_totals'])
            # Preserve direct-only diagnostics but never expose their winners as total damage.
            result['direct_only_joint_evaluation'] = result['joint_evaluation']
            result['joint_evaluation'] = dict(status='blocked_special_damage_formula', variants=[], models={},
                                              unanimous_best_variant_ids=[], nondominated_variant_ids=[],
                                              final_damage_formula_confirmed=False, recommendation_changed=False)
        if 'target_vitals' in schedule_report:
            if 'direct_only_joint_evaluation' not in result:
                result['direct_only_joint_evaluation'] = result['joint_evaluation']
            result['joint_evaluation'] = dict(status='blocked_target_vitals_research', variants=[], models={},
                                              unanimous_best_variant_ids=[], nondominated_variant_ids=[],
                                              final_damage_formula_confirmed=False, recommendation_changed=False)
        result['joint_schedule'] = schedule_report
    return result
