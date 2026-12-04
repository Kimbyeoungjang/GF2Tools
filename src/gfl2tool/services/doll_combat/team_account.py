"""Prepare a team from an explicit validated account CSV; no inferred combat state."""
from collections import Counter
from pathlib import Path

from gf2_account_import.account_semantics import set_catalog, set_selection
from gf2_account_import.equipment_graph_audit import audit_equipment_graph
from gf2_account_import.panel_state_evidence import weapon_slot_evidence
from gf2_account_import.reference_data import load_index, use_snapshot
from gf2_account_import.weapon_property_catalog import break_reference

from ..combat_effect_rules import required_effect_state_fields
from ..combat_key_capture import current_key_projection
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import REVISION, key_confirmation_template
from ..combat_phenomenon_capture import project_phenomenon_stages
from ..combat_remolding_capture import current_remolding_levels, _factor_totals
from ..combat_skill_coefficients import current_skill_coefficients, coefficient_reference
from ..loadout_reference import bundled_compatibility
from ..panel_calculation import VALIDATED_PANEL_REFERENCE
from .profile import _rank_catalog
from .registry import BY_DOLL


def _graph_ready(graph, name):
    row = graph[name]
    counts = row['counts']
    # An independently verified alternate form is not a normal-doll claim.
    # Only the exact separately matched pairs may account for reverse extras.
    separate = (graph.get('separate_records', {}).get('distinct_separate_weapon_reverse_matches', 0)
                if name == 'current_doll_weapons' else 0)
    return (row['source_ready'] and row['target_ready'] and
            counts.get('positive_claims', 0) == counts.get('matching_owner', 0) and
            counts.get('reverse_without_matching_claim', 0) == separate and
            not any(counts.get(k, 0) for k in ('repeated_same_owner_positions',
                    'multiple_owner_items')))


def _set_candidate(rows, uid, weapon_type, compatibility, *, verified_no_parts=False):
    # Wire position is not a compatibility slot. Require four explicitly
    # observed positions and unique catalog-matched nonempty physical slots.
    slots = [r for r in rows.get('weapon_slot_observations.csv', []) if r['weapon_uid'] == uid]
    if not slots and verified_no_parts and not any(p.get('weapon_uid') == uid for p in rows['attachments.csv']):
        return 0, 'verified_empty_inventory_candidate'
    if Counter(int(r['wire_position']) for r in slots) != Counter(range(1, 5)):
        return None, 'attachment_positions_unobserved'
    parts = {r['uid']: r for r in rows['attachments.csv']}
    models, effects = set_catalog()
    counts, seen = Counter(), set()
    for slot in slots:
        part_uid = slot['attachment_uid']
        if part_uid in ('', '0', None):
            # A blank field in a validated slot row is still only an empty
            # observation; absence of a whole row is never treated as empty.
            continue
        part = parts.get(part_uid, {})
        model = part.get('part_id')
        ref = compatibility['parts'].get(str(model))
        kind = compatibility['types'].get(str(ref[0])) if ref else None
        if (not kind or kind[0] != weapon_type or kind[1] in seen or
                part.get('weapon_uid') != uid):
            return None, 'attachment_compatibility_unresolved'
        seen.add(kind[1])
        if kind[1] == 2:
            continue  # Muzzle does not participate in the three-piece set.
        raw, status = part.get('upgrade_level_candidate'), part.get('upgrade_reference_status')
        if status == 'catalog_consistent_candidate' and raw and str(raw).isdecimal():
            effect, reason = set_selection(int(model), int(raw), models)
        elif status == 'field_absent' and not raw:
            effect, reason = set_selection(int(model), None, models)
        else:
            return None, 'attachment_set_unresolved'
        if effect is not None:
            counts[effect] += 1
        elif reason != 'no_static_set_plan':
            return None, 'attachment_set_unresolved'
    active = [effect for effect, count in counts.items() if count >= effects[effect][0]]
    if len(active) > 1:
        return None, 'multiple_sets_unsupported'
    return effects[active[0]][1] if active else 0, 'threshold_candidate'


def _equipment_candidate(rows, doll, compatibility, graph, remolding, *, verified_empty_weapons=()):
    result = dict(weapon_skill_id=None, set_skill_id=None,
                  rolled_option_ids=None if remolding is None else remolding['rolled_option_ids'],
                  candidate_event=None, reasons=[])
    reasons = result['reasons']
    uid = doll.get('weapon_uid')
    weapon = next((r for r in rows['weapons.csv'] if r['uid'] == uid), None)
    wt = compatibility['dolls'].get(doll['doll_id'])
    if not _graph_ready(graph, 'current_doll_weapons') or not weapon or weapon.get('equipped_doll_id') != doll['doll_id']:
        reasons.append('weapon_link_unresolved')
    elif wt is None or compatibility['weapons'].get(weapon['item_id'], [None])[0] != wt:
        reasons.append('weapon_compatibility_unresolved')
    else:
        if weapon.get('rank_reference_status') == 'within_observed_positive_range' and weapon.get('rank'):
            ref = break_reference(int(weapon['item_id']), int(weapon['rank']))
            if ref is not None:
                result['weapon_skill_id'] = ref.skill_id
        if result['weapon_skill_id'] is None:
            reasons.append('weapon_rank_unresolved')
        if _graph_ready(graph, 'current_weapon_parts'):
            result['set_skill_id'], status = _set_candidate(rows, uid, wt, compatibility, verified_no_parts=uid in verified_empty_weapons)
            if result['set_skill_id'] is None:
                reasons.append(status)
        else:
            reasons.append('attachment_graph_unresolved')
    if remolding is None:
        reasons.append('remolding_unobserved')
    if not reasons:
        try:
            required_effect_state_fields(result['weapon_skill_id'], result['set_skill_id'])
        except ValueError:
            reasons.append('weapon_or_set_effect_unreviewed')
        else:
            # A static set threshold is not proof of actual in-game activation.
            result['candidate_event'] = dict(event='team_equipment_loadout',
                weapon_skill_id=result['weapon_skill_id'], set_skill_id=result['set_skill_id'],
                rolled_option_ids=list(result['rolled_option_ids']))
    return result


def prepare_account_team(bundle, *, revision, doll_ids):
    """Project current normal-doll equipment, without UIDs or inferred activation.

    A candidate is not an automatic cast list or a panel/damage prediction.
    The account must already have passed the version-matched bundle importer.
    """
    if (revision != REVISION or not bundle.complete_capture or
            bundle.manifest.get('reference_data', {}).get('sha256') != VALIDATED_PANEL_REFERENCE):
        raise ValueError('검증된 리비전의 완전한 계정 CSV 필요')
    if (not isinstance(doll_ids, list) or not 1 <= len(doll_ids) <= 12 or
            any(type(did) is not int or did not in BY_DOLL or not did for did in doll_ids) or
            len(set(doll_ids)) != len(doll_ids)):
        raise ValueError('서로 다른 지원 인형 ID 1~12개 필요')
    snapshot = load_index(Path(__file__).resolve().parents[2] / 'reference_data' / 'approved_reference' / 'reference_data.json')
    compatibility = bundled_compatibility()
    if snapshot.sha256 != VALIDATED_PANEL_REFERENCE or compatibility['reference_sha256'] != snapshot.sha256:
        raise ValueError('전투 장비 참조 팩 불일치')
    with use_snapshot(snapshot):
        return _prepare(bundle, revision, doll_ids, compatibility)


def _prepare(bundle, revision, doll_ids, compatibility):
    rows = bundle.rows
    dolls = {int(r['doll_id']): r for r in rows['dolls.csv']}
    progress = {int(r['doll_id']): r for r in rows['doll_progress.csv']}
    graph = audit_equipment_graph(bundle)
    verified_empty_weapons = {str(uid) for uid, evidence in weapon_slot_evidence(bundle, graph).items()
                              if evidence['no_rows_v36_inventory_empty']}
    keys = current_key_projection(bundle, revision=revision, doll_ids=doll_ids)['dolls']
    tactics = current_skill_coefficients(bundle, revision=revision, doll_ids=doll_ids, normal_only=True)['dolls']
    remolds = current_remolding_levels(bundle, doll_ids, include_raw=True)
    grades, links = _rank_catalog()
    from .skill_sources import rank_tactic_evidence, replacement_references, special_key_stage_reference
    from .skill_graph import grade_auxiliary_references
    members, result, events = [], [], []
    for unit, did in enumerate(doll_ids, 1):
        doll, p = dolls.get(did), progress.get(did, {})
        module = BY_DOLL[did]
        rank = None
        if doll and doll.get('rank_reference_status') == 'catalog_consistent' and doll.get('rank') not in ('', None):
            candidate = int(doll['rank'])
            if (did, candidate) in grades:
                rank = candidate
        row = dict(unit_id=unit, doll_id=did, name_ko=module.DOLL_NAME_KO,
                   rank=rank, status='ready' if rank is not None else 'rank_unobserved' if doll else 'normal_doll_unobserved',
                   expansion_stage_raw=int(p['expansion_stage_raw']) if p.get('expansion_stage_raw') not in ('', None) else None,
                   key_loadout_status='unresolved', key_slots=keys[str(did)]['slots'],
                   key_ids=None, key_confirmation_template=None, key_skill_references=[],
                   observed_tactic_entries=tactics[str(did)]['observed_tactic_entries'],
                   equipment=None, phenomenon_candidate=None)
        row['rank_tactic_evidence'] = rank_tactic_evidence(did, row['observed_tactic_entries'], rank)
        row['skill_replacement_references'] = replacement_references(did,rank) if rank is not None else None
        row['grade_auxiliary_references'] = grade_auxiliary_references(did,rank) if rank is not None else None
        result.append(row)
        if rank is None:
            continue
        members.append(dict(unit_id=unit, doll_id=did, rank=rank))
        observed = keys[str(did)]
        ids = observed['complete_observed_key_ids']
        # Confirm reverse owner links too; model/UID matching alone is not enough.
        if ids is not None and _graph_ready(graph, 'current_doll_keys') and all(
                KEY_CATALOG[k][0] == 2 or KEY_CATALOG[k][3] == did for k in ids):
            row.update(key_loadout_status='observed', key_ids=ids, key_confirmation_template=key_confirmation_template(ids))
            events.append(dict(event='team_key_loadout', occurrence=len(events)+1, unit_id=unit, key_ids=ids))
        else:
            row['key_loadout_status'] = 'owner_graph_unresolved' if ids is not None else 'slots_unresolved'
        selected = set(observed['observed_key_ids'])
        for key, ref in sorted(KEY_CATALOG.items()):
            if ref[3] != did or ref[0] not in (1, 3, 5) or not ref[1]:
                continue
            extra = [r['skill_id'] for r in links.get((did, rank), []) if r['key_id'] == key]
            if ref[0] == 1 and not extra:
                continue
            row['key_skill_references'].append(dict(key_id=key, key_type=ref[0],
                observed_link=key in selected, selection_complete=ids is not None and row['key_ids'] is not None,
                parent_key_id=ref[4] or None, skill_reference=coefficient_reference(ref[1]),
                special_key_stage_reference=special_key_stage_reference(key),
                rank_key_skill_references=[coefficient_reference(sid) for sid in extra],
                runtime_replacement_confirmed=False))
        remolding = remolds.get(did)
        row['equipment'] = _equipment_candidate(rows, doll, compatibility, graph, remolding, verified_empty_weapons=verified_empty_weapons)
        event = row['equipment']['candidate_event']
        if event is not None:
            event['unit_id'] = unit
        if remolding is not None:
            try:
                phenotype = project_phenomenon_stages(revision=revision, core_model_id=int(p['core_model_id']),
                    core_level=int(p['core_level']), factor_levels=_factor_totals(remolding['levels']))
            except (ValueError, TypeError, KeyError):
                pass
            else:
                row['phenomenon_candidate'] = dict(projected_active_skill_ids=phenotype['projected_active_skill_ids'],
                    runtime_activation_confirmed=False, factor_levels=_factor_totals(remolding['levels']))
    ready = len(members) == len(doll_ids)
    return dict(revision=revision, members=members if ready else None, dolls=result,
                key_loadout_events=events if ready else None,
                all_key_loadouts_ready=ready and len(events) == len(doll_ids),
                scope='current normal-doll CSV only; equipment and phenomenon are candidates requiring confirmation; no activation, replacement, initial gauge, combat panel or damage inferred')


def _bind_account_panels(bundle, session, doll_ids, selected, events, rounds, *, confirmed_static_callback_panels=False):
    """Opt-in exact account panel projection; no unresolved or rounded substitutes."""
    from decimal import Decimal, localcontext
    from fractions import Fraction
    from ..panel_calculation import AccountPanel
    from ..combat_scenarios import _panel
    from .team_sequence import HIT_FIELDS
    from .callback_panels import callback_records, bind_callback_panel
    if (not isinstance(selected,list) or not selected or any(type(d) is not int or d not in doll_ids for d in selected)
            or len(set(selected))!=len(selected)):
        raise ValueError('편성 내 중복 없는 계정 패널 인형 필요')
    if (not isinstance(session,dict) or not getattr(bundle,'archive_sha256',None)
            or session.get('bundle_sha256')!=bundle.archive_sha256):
        raise ValueError('계정 패널과 CSV 원본 불일치')
    panel = AccountPanel(session)
    panels = {}
    for did in selected:
        if did not in panel.doll_ids:
            raise ValueError('계정 패널 인형 미관측')
        values = {}
        for field, metric in (('attack','attack'),('crit_rate','crit_pp'),('crit_damage','crit_damage_pp')):
            if metric not in panel.results[did]['metrics']:
                raise ValueError(f'인형 {did}: {metric} 미관측')
            result = panel.calculated_combat_metric(did,metric)
            if result['status']!='calculated' or result['exact'] is None:
                raise ValueError(f'인형 {did}: {metric} {result["status"]}')
            exact = Fraction(result['exact'])
            with localcontext() as ctx:
                ctx.prec=256
                value=Decimal(exact.numerator)/Decimal(exact.denominator)
            if Fraction(value)!=exact:
                raise ValueError('계정 패널 유한 소수 변환 불가')
            values[field]=str(value)
        _panel(values)
        panels[doll_ids.index(did)+1]=values
    # Only actual hit-shaped records are rewritten. No arbitrary panel-like
    # dictionaries, no numeric coercion of unrelated fields, no in-place edits.
    counts=dict.fromkeys(panels,0)
    def visit(node):
        if isinstance(node,list):
            for item in node:
                visit(item)
        elif isinstance(node,dict):
            if 'reference_bases' in node:
                raise ValueError('참조 기준 능력치가 있는 타격의 계정/장비 패널 자동 교체 미지원')
            if set(node)==set(HIT_FIELDS):
                u=node['attacker_id']
                if type(u) is int and u in panels:
                    if node['panel'] is not None and _panel(node['panel'])!=_panel(panels[u]):
                        raise ValueError('명시 패널과 계정 계산 패널 불일치')
                    node['panel']=dict(panels[u])
                    counts[u]+=1
                elif node['panel'] is None:
                    raise ValueError('계정 패널을 선택하지 않은 타격은 명시 패널 필요')
            else:
                for item in node.values():
                    visit(item)
    visit(events)
    visit(rounds)
    callback_counts = dict.fromkeys(panels,0)
    if confirmed_static_callback_panels:
        for row in callback_records([events,rounds]):
            u = row.get('unit_id')
            if type(u) is not int or u not in panels:
                raise ValueError('계정 패널을 선택한 후속 공격 인형 필요')
            bind_callback_panel(row,panels[u],allow_null=True)
            callback_counts[u] += 1
    return [dict(unit_id=u,doll_id=doll_ids[u-1],panel=values,hit_templates=counts[u],
                 status='calculated_not_game_verified',
                 **({'callback_templates':callback_counts[u]} if confirmed_static_callback_panels else {})) for u,values in panels.items()]


def prepare_account_round_input(bundle, *, revision, doll_ids, model, tololo_initial, events, rounds,
                                confirm_equipment, confirm_phenomena, account_panel_doll_ids=None,
                                confirmed_account_panel_no_overlap=None, panel_session=None,
                                confirmed_static_callback_panels=False, action_library=None):
    """Combine validated normal-doll CSV loadouts and explicit combat inputs.

    Key registrations use observed complete slots. Equipment/phenomena require
    explicit selection of the prepared candidate, not inferred runtime activity.
    Existing combat occurrences are preserved; callers reserve room before them
    (start at 100 to accommodate all twelve members' registrations).
    """
    from copy import deepcopy
    from .receipts import _events
    prepared = prepare_account_team(bundle, revision=revision, doll_ids=doll_ids)
    if prepared['members'] is None or not prepared['all_key_loadouts_ready']:
        raise ValueError('모든 편성 인형의 확인된 돌파 및 키 슬롯/소유권 필요')
    for ids in (confirm_equipment, confirm_phenomena):
        if (not isinstance(ids,list) or any(type(did) is not int or did not in doll_ids for did in ids)
                or len(set(ids))!=len(ids)):
            raise ValueError('편성 내 중복 없는 확인 장비/현상 인형 목록 필요')
    registrations = deepcopy(prepared['key_loadout_events'])
    coverage = []
    for row in prepared['dolls']:
        did,u = row['doll_id'],row['unit_id']
        equipment, phenomenon = row['equipment'],row['phenomenon_candidate']
        if did in confirm_equipment:
            candidate = equipment['candidate_event']
            if candidate is None:
                raise ValueError(f'{row["name_ko"]}: 확인할 수 있는 장비 후보 없음')
            registrations.append(dict(deepcopy(candidate),occurrence=len(registrations)+1))
        if did in confirm_phenomena:
            if phenomenon is None:
                raise ValueError(f'{row["name_ko"]}: 확인할 수 있는 현상 후보 없음')
            registrations.append(dict(event='team_phenomenon_loadout',unit_id=u,
                active_skill_ids=deepcopy(phenomenon['projected_active_skill_ids']),occurrence=len(registrations)+1))
        coverage.append(dict(unit_id=u,doll_id=did,name_ko=row['name_ko'],rank=row['rank'],
            key_ids=deepcopy(row['key_ids']),equipment_registered=did in confirm_equipment,
            phenomenon_registered=did in confirm_phenomena,
            equipment_candidate_available=equipment['candidate_event'] is not None,
            phenomenon_candidate_available=phenomenon is not None))
    combat = deepcopy(events)
    list(_events(combat))
    if combat and combat[0]['occurrence']<=len(registrations):
        raise ValueError('계정 등록 이벤트와 전투 발생 번호 충돌; 전투 번호 100부터 권장')
    key_by_unit = {r['unit_id']:r['key_ids'] for r in coverage}
    for event in combat:
        kind = event.get('event')
        if kind in ('team_key_loadout','team_equipment_loadout','team_phenomenon_loadout'):
            raise ValueError('계정에서 준비한 장착 정보만 사용 가능')
        if kind=='team_resource_start':
            u=event.get('unit_id')
            if type(u) is not int or u not in key_by_unit:
                raise ValueError('계정 제대원 지수 등록 필요')
            ids=key_by_unit[u]
            if 'key_ids' in event and (not isinstance(event['key_ids'],list) or Counter(event['key_ids'])!=Counter(ids)):
                raise ValueError('계정 관측 장착 키와 지수 등록 불일치')
            event['key_ids']=deepcopy(ids)
    from .team_round_search import expand_action_library
    plans=deepcopy(expand_action_library(rounds, action_library))
    panel_coverage=[]
    if type(confirmed_static_callback_panels) is not bool or (confirmed_static_callback_panels and account_panel_doll_ids is None):
        raise ValueError('확인된 계정 후속 공격 패널 선택 필요')
    if account_panel_doll_ids is not None:
        if confirmed_account_panel_no_overlap is not True:
            raise ValueError('계정 패널과 전투 효과의 중복 없음 확인 필요')
        panel_coverage=_bind_account_panels(bundle,panel_session,doll_ids,account_panel_doll_ids,combat,plans,
                                            confirmed_static_callback_panels=confirmed_static_callback_panels)
    elif confirmed_account_panel_no_overlap is not None or panel_session is not None:
        raise ValueError('명시 계정 패널 선택 필요')
    return dict(scenario=dict(revision=revision,members=prepared['members'],model=model,
                    tololo_initial=deepcopy(tololo_initial),events=registrations+combat,rounds=plans),
                panel_coverage=panel_coverage,
                loadout_coverage=coverage, registration_count=len(registrations),
                scope='Observed normal-doll rank and complete key slots only; selected equipment and phenomenon candidates are caller-confirmed. Optional exact calculated account panels are not game-verified; runtime activation, targets, costs and effects remain explicit. Unregistered categories are omitted, not asserted inactive or empty.')


def search_account_rounds(bundle, **kwargs):
    from .team_round_search import search_team_rounds
    prepared=prepare_account_round_input(bundle, **kwargs)
    return dict(loadout_coverage=prepared['loadout_coverage'], panel_coverage=prepared['panel_coverage'], registration_count=prepared['registration_count'],
                scope=prepared['scope'], result=search_team_rounds(**prepared['scenario']))
