"""Read-only V35 formation preview using the current allocation engines."""
from __future__ import annotations

import csv
import json
from functools import wraps
from pathlib import Path

from ..atomic_io import atomic_text_writer
from .integrated_formation_export import _csv_text, _markdown_cell
from .formation_attachment_optimizer import AssignmentCancelled, optimize_attachments
from .formation_key_optimizer import optimize_keys
from .key_allocation import key_owner_compatible
from .formation_loadouts import FormationLoadouts, FIELD_LABELS
from .recommendation_display import remolding_labels, equipment_label, shown_remoldings
from .formation_preferences import FormationMemberPreferenceStore, SCHEMA_ID, SCHEMA_VERSION
from .formations import FormationService
from .integrated_formation_revision import formation_file_token
from . import integrated_apply_recovery
from .data_operation_guard import exclusive_data_operation
from .optimizer import EquipmentOptimizer
from .remolding_allocation_priority import RemoldingAllocationPriorityStore


def uses_v35_capture(repo):
    """Select the V35 path even if its latest capture is stale or corrupted."""
    latest = repo.con.execute(
        'SELECT source_schema FROM account_captures ORDER BY id DESC LIMIT 1').fetchone()
    return bool(latest and str(latest['source_schema']).startswith('exporter-v35/'))


class _ProtectedPool:
    """Exclude observed external equipment unless explicitly in the baseline plan."""

    def __init__(self, engine, baseline):
        self.engine = engine
        members = set(engine.members.values())
        weapons = {row['weapon'] for row in baseline.values() if row['weapon']}
        parts = {u for row in baseline.values() for u in row['parts'].values() if u}
        keys = {u for row in baseline.values() for u in row['keys'] if u}
        # With protection enabled, unknown attachment owners are not free.
        # Explicitly selected baseline gear is retained even when the baseline
        # is a hypothetical saved formation, not the current equipment graph.
        self.parts = {u for u, row in engine.parts.items()
                      if row.get('weapon_uid') not in ('0', 0)
                      and str(row.get('weapon_uid')) not in weapons} - parts
        claims = {}
        for did, rows in engine.key_slots.items():
            for row in rows:
                if row['kind'] in ('common_uids', 'bond_uids') and row.get('value') not in (None, '', '0', 0):
                    claims.setdefault(str(row['value']), []).append((did, row['kind']))
        self.keys = set()
        for uid in engine.keys:
            if uid in keys:
                continue
            owners = claims.get(uid, [])
            link = {'owner_link': engine.key_owners.get(uid)}
            if not owners and key_owner_compatible(link, None,
                    allow_absent_detached=getattr(engine, 'complete_key_owners', False)):
                continue
            if (len(owners) == 1 and owners[0][0] in members and owners[0][1] == 'common_uids'
                    and key_owner_compatible(link, owners[0][0])):
                continue
            self.keys.add(uid)

    def __getattr__(self, name):
        return getattr(self.engine, name)

    def choices(self, did, kind, slot=None):
        blocked = self.parts if kind == 'parts' else self.keys if kind == 'keys' else set()
        return [u for u in self.engine.choices(did, kind, slot) if u not in blocked]


def _read_only_preview(fn):
    """Guard all SQLite writes, including incidental legacy profile migration."""
    @wraps(fn)
    def wrapped(repo, *args, **kwargs):
        previous = int(repo.con.execute('PRAGMA query_only').fetchone()[0])
        repo.con.execute('PRAGMA query_only=ON')
        try:
            return fn(repo, *args, **kwargs)
        finally:
            repo.con.execute(f'PRAGMA query_only={previous}')
    return wrapped


def _panel_plan_from_preview(engine, baseline, preview, *, allow_empty_scores=False):
    """Translate the audited unordered UID sets to the actual local slot plan."""
    from copy import deepcopy
    from decimal import Decimal
    from .key_allocation import CRIT_INDEX
    from .part_allocation import CRIT_EXPECTATION
    if preview['parts'].get('objective') != CRIT_EXPECTATION:
        raise ValueError('부착물 평가 기준 불일치')
    audit = preview.get('audit', {})
    if not (audit.get('not_written_to_account') is True and audit.get('distinct_within_each_category') is True
            and isinstance(audit.get('ownership_replay'), dict)):
        raise ValueError('검증되지 않은 전체 능력치 추천입니다.')
    positions = {int(did): pos for pos,did in engine.members.items()}
    final = deepcopy(baseline)
    key_scores = {}
    part_scores = {}
    seen = set()
    for row in preview['keys'].get('rows', []):
        did = row['doll_id']
        if did not in positions or did in seen:
            raise ValueError('공용키 추천 인형 불일치')
        seen.add(did)
        pos = positions[did]
        old, new = set(row['old_uids']), set(row['new_uids'])
        slots = final[pos]['keys']
        if (old != {uid for uid in slots if uid} or len(old) != len(new)
                or len(old) != len(row['old_uids']) or len(new) != len(row['new_uids'])):
            raise ValueError('현재 공용키 슬롯과 전체 능력치 추천이 일치하지 않습니다.')
        if not row.get('calculated_basis') or row.get('criterion') != CRIT_INDEX:
            if old != new:
                raise ValueError('미확인 공용키는 변경하지 않습니다.')
            continue
        incoming = iter(sorted(new-old))
        final[pos]['keys'] = [next(incoming) if uid in old-new else uid for uid in slots]
        key_scores[did] = (row['before'], row['after'])
    seen.clear()
    for row in preview['parts'].get('rows', []):
        did = row['doll_id']
        if did not in positions or did in seen:
            raise ValueError('부착물 추천 인형 불일치')
        seen.add(did)
        pos = positions[did]
        slots = final[pos]['parts']
        replacement = {s['old_uid']: s['new_uid'] for s in row['rows']}
        if (len(replacement) != len(row['rows']) or set(replacement) != {uid for uid in slots.values() if uid}
                or len(set(replacement.values())) != len(replacement)
                or any(not s.get('same_model_effect') and s['old_uid'] != s['new_uid'] for s in row['rows'])):
            raise ValueError('현재 부착물 슬롯과 전체 능력치 추천이 일치하지 않습니다.')
        if not (row.get('calculated_basis') and row.get('crit_estimate')):
            if any(old != new for old,new in replacement.items()):
                raise ValueError('미확인 부착물은 변경하지 않습니다.')
            continue
        final[pos]['parts'] = {slot: replacement.get(uid, uid) for slot,uid in slots.items()}
        before, after = row['before'], row['after']
        if did in key_scores:
            # The part allocator starts with the recommended keys and the
            # original parts. Use the original whole-panel value only once.
            if before != key_scores[did][1]:
                raise ValueError('공용키·부착물 기대 지표 기준 불일치')
            before = key_scores[did][0]
        part_scores[did] = (before, after)
    scores = {**key_scores, **part_scores}
    if not scores and not allow_empty_scores:
        raise ValueError('검증된 전체 능력치 기준이 없습니다. 최신 계정 백업을 확인하세요.')
    if any(not isinstance(value, Decimal) or not value.is_finite() for pair in scores.values() for value in pair):
        raise ValueError('전체 능력치 점수 형식 불일치')
    if any(after < before for before,after in scores.values()):
        raise ValueError('전체 능력치 추천에서 기존 기대 지표가 감소합니다.')
    return engine.validate(final), {positions[did]: pair for did,pair in scores.items()}


def _preview_panel_plan(repo, plan_id, engine, baseline, priority_keys, character_level_override, should_cancel, emit, search_depth, *, allow_empty_scores=False):
    from .. import reference
    from .integrated_formation import preview_formation
    from .key_allocation import CRIT_INDEX
    from .part_allocation import CRIT_EXPECTATION
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    from .tactic_equipment import ImportedEquipmentStore
    if engine.identity != VALIDATED_PANEL_REFERENCE:
        raise ValueError('검증된 전체 능력치 참조 팩이 필요합니다.')
    def progress(event):
        n, m = event.get('work_done'), event.get('work_total')
        emit(f"{event.get('stage_index', 1)}/{event.get('stage_total', 4)} · {event.get('stage', '')} · {event.get('detail', '')}"
             + (f' {n}/{m}' if n is not None and m else ''))
    try:
        preview = preview_formation(repo, reference.account_reference(), ImportedEquipmentStore(repo).load(), plan_id,
            priority_keys=priority_keys, key_objective=CRIT_INDEX, part_objective=CRIT_EXPECTATION,
            character_level_override=character_level_override, should_cancel=should_cancel, on_progress=progress,
            search_depth=search_depth)
    except RuntimeError as exc:
        if str(exc) == '계산 취소':
            raise AssignmentCancelled('계산 취소') from exc
        raise
    final, scores = _panel_plan_from_preview(engine, baseline, preview, allow_empty_scores=allow_empty_scores)
    # The static set view is independent of the raw effect-ID comparison.
    if any(engine.set_summary(baseline[p]) != engine.set_summary(final[p]) for p in final):
        raise ValueError('전체 능력치 추천의 세트 효과 유지 검증 실패')
    return final, scores, preview


@_read_only_preview
def preview_current_panel_keys(repo, plan_id, baseline, *, selected_position=None,
                               should_cancel=None, progress=None, search_depth='balanced', fill_empty_keys=False):
    """Current-capture key-only recommendation; no parts/remolding or account writes."""
    from gf2_account_import.reference_data import use_snapshot
    from .panel_part_baseline import _prepare_panel_inputs, panel_key_payload, rebase_common_keys
    from .tactic_equipment import ImportedEquipmentStore
    from .key_allocation import CRIT_INDEX, allocate_keys
    from .part_allocation import CRIT_EXPECTATION, expected_crit_index
    from .integrated_formation import _audit_final_ownership
    from .general_loadout_search import refine_general_keys, search_budgets
    search_budgets(search_depth)
    if type(fill_empty_keys) is not bool:
        raise ValueError('빈 공용키 계획 옵션 오류')
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    engine = FormationLoadouts.from_repo(repo, plan_id)
    baseline = engine.validate(baseline)
    if engine.identity != VALIDATED_PANEL_REFERENCE or baseline != engine.current():
        raise ValueError('전체 능력치 공용키 추천은 현재 장비에서만 계산할 수 있습니다.')
    if selected_position is not None and selected_position not in engine.members:
        raise ValueError('인형 우선순위 오류')
    positions = list(engine.members)
    if selected_position is not None:
        positions.remove(selected_position)
        positions.insert(0, selected_position)
    levels = {int(r['doll_id']): int(r['level']) for r in repo.rows('dolls')}
    ordered = [(int(engine.members[p]), levels[int(engine.members[p])]) for p in positions
               if int(engine.members[p]) in levels]
    imported = ImportedEquipmentStore(repo).load()
    if should_cancel and should_cancel():
        raise AssignmentCancelled('계산 취소')
    if progress:
        progress('전체 능력치 검증')
    payload, contexts, snapshot = _prepare_panel_inputs(repo, imported, ordered)
    payload = panel_key_payload(payload, snapshot)
    if not payload.get('capture_complete_key_owners'):
        raise ValueError('공용키 전체 소유권 검증 필요')
    def emit(event):
        if progress:
            progress(f"공용키 {event['member_index']}/{event['member_total']} · {event['detail']} "
                     f"{event['work_done']}/{event['work_total']}")
    try:
        with use_snapshot(snapshot):
            result = allocate_keys(payload, imported, ordered, objective=CRIT_INDEX,
                                   panel_contexts=contexts, should_cancel=should_cancel, on_progress=emit)
    except RuntimeError as exc:
        if str(exc) == '계산 취소':
            raise AssignmentCancelled('계산 취소') from exc
        raise
    if result.get('reason'):
        raise ValueError(result['reason'])
    def audit(candidate):
        return _audit_final_ownership(imported, candidate, {}, engine.plan, payload=payload, key_only=True)
    def joint_progress(event):
        if progress:
            progress(f"{event['detail']} · {event['work_done']}/{event['work_total']} {event['work_unit']}")
    try:
        with use_snapshot(snapshot):
            result, diagnostics = refine_general_keys(payload, imported, contexts, result, audit,
                should_cancel=should_cancel, on_progress=joint_progress, search_depth=search_depth)
    except RuntimeError as exc:
        if str(exc) == '계산 취소':
            raise AssignmentCancelled('계산 취소') from exc
        raise
    for row in result['rows']:
        did = row['doll_id']
        original = contexts[did]
        updated = rebase_common_keys(original, row['old_uids'], row['new_uids'], imported['common_keys_by_uid'], payload)
        if updated is None:
            raise ValueError('공용키 전체 능력치 재생 실패')
        def score(context):
            panel = context['calculated_panel']
            return expected_crit_index(panel['attack'], panel['crit_rate'], panel['crit_damage'])
        if (score(original), score(updated)) != (row['before'], row['after']):
            raise ValueError('공용키 전체 능력치 점수 불일치')
    ownership = audit(result)
    final, scores = _panel_plan_from_preview(engine, baseline, {
        'keys': result, 'parts': {'objective': CRIT_EXPECTATION, 'rows': []},
        'audit': {'not_written_to_account': True, 'distinct_within_each_category': True, 'ownership_replay': ownership}},
        allow_empty_scores=fill_empty_keys)
    extra = None
    if fill_empty_keys:
        from .panel_expansion import expand_key_only_plan
        with use_snapshot(snapshot):
            final, scores, extra = expand_key_only_plan(engine, baseline, final, scores, positions, contexts,
                imported['common_keys_by_uid'], payload, should_cancel=should_cancel, progress=progress)
        if not scores:
            raise ValueError('검증된 전체 능력치 기준이 없습니다. 최신 계정 백업을 확인하세요.')
    pool = _ProtectedPool(engine, baseline)
    if any(u in pool.keys for row in final.values() for u in row['keys']):
        raise ValueError('외부 장착 공용키 보호 오류')
    if should_cancel and should_cancel():
        raise AssignmentCancelled('계산 취소')
    return {'loadouts': final, 'scores': scores, 'changed': sum(a != b for p,row in baseline.items() for a,b in zip(row['keys'], final[p]['keys'])),
            'skipped': len(positions)-len(scores), 'limited': not diagnostics['complete'] or extra is not None,
            'expansion': extra,
            'diagnostics': diagnostics,
            'binding': engine._binding()}


@_read_only_preview
def preview_integrated_loadouts(repo, plan_id, *, source='current', coefficients=None, member_coefficients=None,
                                priority_keys=None, priorities=None, required_sets=None,
                                preserve_sets=True, hypotheses=False, protect_external=True,
                                character_level_override=None, should_cancel=None, progress=None, objective_mode='weighted', search_depth='balanced', expand_slots=False, fill_empty_keys=False, static_only=False):
    """Compute a joint panel objective or independent weighted gear objectives.

    No account or plan writes. Remolding is evaluated separately. Weighted
    gear uses additive weights; panel gear uses lexicographic priorities.
    """
    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    def emit(text):
        check()
        if progress:
            progress(text)

    if objective_mode not in ('weighted','panel_crit'):
        raise ValueError('장비 평가 기준 오류')
    from .general_loadout_search import search_budgets
    search_budgets(search_depth)
    panel_mode = objective_mode == 'panel_crit'
    if (any(type(x) is not bool for x in (expand_slots, fill_empty_keys, static_only))
            or ((expand_slots or fill_empty_keys or static_only) and not panel_mode)
            or ((fill_empty_keys or static_only) and not expand_slots)):
        raise ValueError('빈 슬롯·무기 확장은 전체 치명 기대 확장 추천에서만 지원합니다.')
    if panel_mode and (source != 'current' or required_sets or not preserve_sets or hypotheses or not protect_external or priorities is not None or member_coefficients is not None):
        raise ValueError('전체 치명 기대 추천은 현재 장비·세트 유지·외부 보호 기준만 지원합니다.')
    emit('1/4 · 계정 및 제대 검증')
    engine = FormationLoadouts.from_repo(repo, plan_id)
    if source == 'current':
        baseline = engine.current()
    elif source == 'captured':
        baseline = engine.captured()
    elif source == 'saved':
        baseline = engine.read(FormationMemberPreferenceStore(repo.path.parent))
        if baseline is None:
            raise ValueError('현재 계정과 일치하는 저장 장비 계획이 없습니다.')
    else:
        raise ValueError('장비 기준 오류')
    baseline = engine.validate(baseline)
    if not baseline:
        raise ValueError('제대에 인형을 먼저 배치하세요.')
    optimizer = EquipmentOptimizer(repo)
    by_key = {}
    for pos, did in engine.members.items():
        key = optimizer.character_key_for_doll(int(did))
        if key:
            if key in by_key:
                raise ValueError('동일 리몰딩 캐릭터가 제대에 중복되었습니다.')
            by_key[key] = pos
    ordered = (list(priority_keys) if priority_keys is not None else
               RemoldingAllocationPriorityStore(repo.path.parent).formation_order(plan_id, by_key))
    if len(ordered) != len(set(ordered)) or any(k not in by_key for k in ordered):
        raise ValueError('인형 배분 우선순위 오류')
    ordered.extend(k for k in by_key if k not in ordered)
    # Rank-derived defaults are weights, not strict gear priority.
    weights = {pos: 1 for pos in baseline}
    weights.update({by_key[k]: len(ordered) - i for i, k in enumerate(ordered)})
    if priorities is not None:
        weights.update(priorities)
    coeff = {2: 1} if coefficients is None else dict(coefficients)
    field = next(iter(coeff), 2)
    pool = _ProtectedPool(engine, baseline) if protect_external else engine
    panel_scores, panel_preview, expansion = {}, None, None
    panel_details = {}
    current_remolding_details = {}
    if panel_mode:
        final, panel_scores, panel_preview = _preview_panel_plan(repo, plan_id, engine, baseline, ordered,
            character_level_override, should_cancel, emit, search_depth, allow_empty_scores=expand_slots)
        parts = keys = None
        remolding = panel_preview['remoldings']
        if expand_slots:
            from .panel_expansion import expand_panel_plan, audit_expanded_plan
            positions = [by_key[k] for k in ordered]
            positions.extend(p for p in baseline if p not in positions)
            final, panel_scores, expansion = expand_panel_plan(repo, engine, baseline, final, panel_scores,
                positions, fill_empty_keys=fill_empty_keys, static_only=static_only,
                should_cancel=should_cancel, progress=lambda text: emit('확장 · ' + text))
            if not panel_scores:
                raise ValueError('검증된 전체 능력치 기준이 없습니다. 최신 계정 백업을 확인하세요.')
            emit('확장 · 최종 능력치 검증')
            audit_expanded_plan(repo, engine, baseline, final, panel_scores, expansion,
                                panel_details=panel_details, remolding_details=current_remolding_details, should_cancel=should_cancel)
    else:
        emit('2/4 · 부착물')
        parts = optimize_attachments(pool, baseline, field, coefficients=coeff, member_coefficients=member_coefficients, priorities=weights,
                                     required_sets=required_sets, preserve_sets=preserve_sets,
                                     hypotheses=hypotheses, should_cancel=should_cancel,
                                     progress=lambda text: emit('2/4 · 부착물 · ' + text))
        emit('3/4 · 공용키')
        keys = optimize_keys(pool, parts.loadouts, field, coefficients=coeff, member_coefficients=member_coefficients,
                             priorities=weights, hypotheses=hypotheses, should_cancel=should_cancel,
                             progress=lambda text: emit('3/4 · 공용키 · ' + text))
        final = engine.validate(keys.loadouts)
        emit('4/4 · 리몰딩')
        remolding = optimizer.optimize_formation(
            plan_id, {'remolding'}, remolding_character_priority_order=ordered,
            character_level_override=character_level_override, should_cancel=should_cancel,
            on_progress=lambda event: emit('4/4 · 리몰딩 · ' + str(event.get('detail') or '')
                                           + (f" {event['work_done']}/{event['work_total']}"
                                              if event.get('work_done') is not None and event.get('work_total') else '')))
    check()
    if not expand_slots and any(final[p]['weapon'] != baseline[p]['weapon'] for p in baseline):
        raise ValueError('추천 무기 변경 오류')
    if protect_external and (any(u in pool.parts for row in final.values() for u in row['parts'].values())
                             or any(u in pool.keys for row in final.values() for u in row['keys'])):
        raise ValueError('외부 장착 장비 보호 오류')
    check()
    members = remolding['members']
    if {str(p): str(row['doll_id']) for p, row in members.items()} != engine.members:
        raise ValueError('리몰딩 제대 구성 불일치')
    uids = [str(u) for row in members.values() for u in row['remolding_uids']]
    owned_rows = repo.rows('remoldings')
    owned = {str(row['uid']) for row in owned_rows}
    if len(uids) != len(set(uids)) or not set(uids) <= owned:
        raise ValueError('리몰딩 UID 검증 실패')
    names = {str(m['position']): m.get('doll_name') or str(m['doll_id']) for m in engine.plan['members']}
    changes = []
    for pos, old in baseline.items():
        new = final[pos]
        if old['weapon'] != new['weapon']:
            changes.append((names[pos], '무기', engine.label('weapon', old['weapon']), engine.label('weapon', new['weapon'])))
        for slot, uid in old['parts'].items():
            if uid != new['parts'][slot]:
                changes.append((names[pos], engine.slots(engine.members[pos])[slot],
                                equipment_label(engine, 'parts', uid, hypotheses),
                                equipment_label(engine, 'parts', new['parts'][slot], hypotheses)))
        for i, uid in enumerate(old['keys']):
            if uid != new['keys'][i]:
                changes.append((names[pos], f'공용키 {i+1}', ('빈 슬롯' if fill_empty_keys and not uid and i in engine.observed_empty_key_slots(engine.members[pos]) else engine.label('keys', uid)),
                                engine.label('keys', new['keys'][i])))
    sets = {p: (engine.set_summary(baseline[p])[0], engine.set_summary(final[p])[0]) for p in baseline}
    return {'baseline': baseline, 'loadouts': final, 'parts': parts, 'keys': keys,
            'remolding': remolding, 'weights': weights, 'order': ordered, 'source': source,
            'names': names, 'changes': changes, 'sets': sets, 'coefficients': coeff,
            'member_coefficients': {p: dict(c) for p,c in (member_coefficients or {}).items()},
            'remolding_labels': remolding_labels(owned_rows, uids),
            'protect_external': protect_external, 'hypotheses': hypotheses,
            'plan_id': int(plan_id), 'binding': engine._binding(), 'objective_mode': objective_mode,
            'panel_scores': panel_scores, 'expansion': expansion, 'panel_details': panel_details,
            'current_remolding_details': current_remolding_details,
            'reviewed_effect_selection': {p: {side:engine.combat_effect_selection(row[p]) for side,row in (('before',baseline),('after',final))} for p in panel_details},
            'combat_effect_changes': {p: engine.combat_effect_changes(baseline[p], final[p]) for p in baseline} if static_only else {},
            'panel_diagnostics': (panel_preview or {}).get('general_refinement'),
            'panel_warnings': (panel_preview or {}).get('warnings', [])}



@_read_only_preview
def preview_goal_integrated_loadouts(repo, plan_id, baseline, goals, order, *,
                                     should_cancel=None, progress=None, **options):
    """One plan, two independent objectives; never impute combat traits as static stats."""
    from .final_panel_joint import preview_final_panel_joint

    def emit(text):
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')
        if progress:
            progress(text)

    emit('1/2 · 최종 능력치 목표 및 장비 배분')
    panel = preview_final_panel_joint(repo, plan_id, baseline, goals, order,
        should_cancel=should_cancel, progress=lambda text: emit('1/2 · ' + text), **options)
    engine = FormationLoadouts.from_repo(repo, plan_id)
    if panel['binding'] != engine._binding() or engine.validate(baseline) != engine.current():
        raise ValueError('계정 또는 제대 구성이 변경되었습니다.')
    locked = set(panel.get('locked_members', ())) | set(panel.get('skipped', {}))
    optimizer = EquipmentOptimizer(repo)
    keys = [optimizer.character_key_for_doll(int(engine.members[p])) for p in order if p not in locked]
    ordered = [k for k in keys if k]
    emit('2/2 · 리몰딩 현상 및 특성 목표 배분')
    def remolding_progress(event):
        done, total = event.get('work_done'), event.get('work_total')
        emit('2/2 · 리몰딩 · ' + str(event.get('detail') or event.get('stage') or '')
             + (f' {done}/{total}' if done is not None and total else ''))
    remolding = optimizer.optimize_formation(plan_id, {'remolding'},
        remolding_character_priority_order=ordered, locked_positions=sorted(map(int,locked)),
        should_cancel=should_cancel, on_progress=remolding_progress)
    members = remolding['members']
    if {str(p):str(row['doll_id']) for p,row in members.items()} != engine.members:
        raise ValueError('리몰딩 제대 구성 불일치')
    owned_rows = repo.rows('remoldings')
    uids = [u for row in members.values() for u in row['remolding_uids']]
    if (len(uids) != len(set(uids)) or not set(uids) <= {str(row['uid']) for row in owned_rows}
            or any(len(row['remolding_uids']) > 6 for row in members.values())):
        raise ValueError('리몰딩 배정 검증 실패')
    emit('통합 계획 검증 완료')
    return {**panel, 'baseline':engine.validate(baseline), 'plan_id':int(plan_id),
            'objective_mode':'panel_goals_remolding', 'protect_external':True,
            'remolding':remolding, 'remolding_labels':remolding_labels(owned_rows,uids),
            'remolding_changed':sum(set(row['before']) != set(row['after']) for row in remolding['changes']),
            'joint_optimal':False}


@exclusive_data_operation("repo", attribute="path", parent=True)
def apply_integrated_loadouts(repo, plan_id, result, *, expected_token):
    """Apply a trusted in-process preview to the local plan, never the account.

    The caller's revision token must come from the same Repository connection
    before calculation. Hold a DB write reservation until the sidecar is saved.
    A journal and SQLite commit marker recover interrupted writes on reopen.
    """
    if repo.con.in_transaction:
        raise ValueError('통합 추천 적용은 독립 작업으로 실행해야 합니다.')
    if result.get('plan_id') != int(plan_id):
        raise ValueError('추천 제대가 일치하지 않습니다.')

    def check_revision():
        if (repo.state_token(), formation_file_token(repo.path)) != expected_token:
            raise ValueError('계정 또는 제대가 변경되었습니다. 다시 계산하세요.')

    from .data_backup import pending_restore_info
    if pending_restore_info(repo.path.parent):
        raise ValueError('전체 백업 복원을 완료한 후 적용하세요.')
    integrated_apply_recovery.recover(repo)
    check_revision()
    store = FormationMemberPreferenceStore(repo.path.parent)
    previous = None
    repo.con.execute('BEGIN IMMEDIATE')
    try:
        check_revision()
        engine = FormationLoadouts.from_repo(repo, plan_id)
        if result.get('binding') != engine._binding():
            raise ValueError('계정 또는 제대 구성이 변경되었습니다.')
        clean = engine.validate(result['loadouts'])
        baseline = engine.validate(result['baseline'])
        extra = result.get('expansion')
        if extra is not None and result.get('objective_mode') != 'panel_crit':
            raise ValueError('확장 추천 기준 오류')
        goal_mode = result.get('objective_mode') == 'panel_goals_remolding'
        if any(clean[p]['weapon'] != baseline[p]['weapon'] for p in clean) and not extra and not goal_mode:
            raise ValueError('추천 무기 변경 오류')
        if result.get('objective_mode') == 'panel_crit':
            if not result['protect_external'] or baseline != engine.validate(engine.current()):
                raise ValueError('현재 장비 또는 세트 유지 기준이 변경되었습니다.')
            if extra is not None:
                from .panel_expansion import audit_expanded_plan
                audit_expanded_plan(repo, engine, baseline, clean, result['panel_scores'], extra)
            elif any(engine.set_summary(baseline[p]) != engine.set_summary(clean[p]) for p in clean):
                raise ValueError('현재 장비 또는 세트 유지 기준이 변경되었습니다.')
        if goal_mode:
            from .panel_calculation import AccountPanel
            from .final_panel_comparison import attach_panel_comparison
            from .final_panel_joint import KINDS, normalize_kinds
            if (not result['protect_external'] or baseline != engine.current()
                    or not result.get('mandatory_met', True)):
                raise ValueError('필수 목표 또는 현재 장비 검증 실패')
            selected = normalize_kinds(result['selected_kinds'])
            locked = set(result.get('locked_members', ())) | set(result.get('skipped', {}))
            for p in clean:
                if any(clean[p][k] != baseline[p][k] for k in KINDS if p in locked or k not in selected):
                    raise ValueError('고정 또는 제외 장비 변경 오류')
            if not result.get('allow_set_changes') and any(engine.set_summary(clean[p]) != engine.set_summary(baseline[p]) for p in clean):
                raise ValueError('세트 유지 기준 불일치')
            for (p,k,slot), uid in result.get('required_slots', {}).items():
                if (clean[p][k] if k == 'weapon' else clean[p][k][slot]) != uid:
                    raise ValueError('필수 장착품 불일치')
            panel = AccountPanel.from_repo(repo)
            if panel is None:
                raise ValueError('계정 능력치 없음')
            replay = attach_panel_comparison(engine,panel,baseline,result)
            if replay['panel_comparison'] != result['panel_comparison']:
                raise ValueError('최종 능력치 재검증 불일치')
            for p, targets in result.get('minimum_goals', {}).items():
                for target in targets:
                    actual = replay['panel_comparison'][p][target['metric']]['after']
                    met = actual is not None and actual >= target['target']
                    if not target['ignore'] and not met:
                        raise ValueError('필수 최소 목표 미충족')
            original = {str(m['position']):m['remolding_uids'] for m in engine.plan['members']}
            for p,row in result['remolding']['members'].items():
                if str(p) in locked and row['remolding_uids'] != original[str(p)]:
                    raise ValueError('고정 인형 리몰딩 변경 오류')
        if result['protect_external']:
            pool = _ProtectedPool(engine, baseline)
            if (any(u in pool.parts for row in clean.values() for u in row['parts'].values())
                    or any(u in pool.keys for row in clean.values() for u in row['keys'])):
                raise ValueError('외부 장착 장비 보호 오류')
        remolding = result['remolding']['members']
        if {str(p): str(row['doll_id']) for p, row in remolding.items()} != engine.members or len(remolding) != len(engine.members):
            raise ValueError('리몰딩 제대 구성 불일치')
        if any(not isinstance(row['remolding_uids'], list) or len(row['remolding_uids']) > 6
               or any(not isinstance(u, str) or not u for u in row['remolding_uids']) for row in remolding.values()):
            raise ValueError('리몰딩 장착 수량 또는 UID 오류')
        if store.path.exists():
            previous = store.path.read_bytes()
            raw = json.loads(previous)
            if (not isinstance(raw, dict) or raw.get('schema_id') != SCHEMA_ID
                    or raw.get('schema_version') != SCHEMA_VERSION
                    or any(not isinstance(raw[k], dict) for k in ('plans', 'equipment_plans', 'captured_formations', 'final_panel_presets') if k in raw)):
                raise ValueError('제대 설정 파일이 손상되었습니다. 복구 후 다시 적용하세요.')
        payload = store.load(strict=True)
        payload.setdefault('equipment_plans', {})[str(plan_id)] = {'binding': engine._binding(), 'loadouts': clean}
        check_revision()
        saved = FormationService(repo).apply_remolding_plan(plan_id, remolding)
        # Reject sidecar edits made while SQL was being prepared.
        if formation_file_token(repo.path) != expected_token[1]:
            raise ValueError('제대 설정이 변경되었습니다. 다시 계산하세요.')
        new = store.encode(payload)
        integrated_apply_recovery.prepare(repo, previous, new)
        if formation_file_token(repo.path) != expected_token[1]:
            raise ValueError('제대 설정이 변경되었습니다. 다시 계산하세요.')
        store.save(payload)
        if store.path.read_bytes() != new:
            raise RuntimeError('제대 설정 저장 결과가 일치하지 않습니다.')
        repo.con.commit()
    except BaseException:
        repo.con.rollback()
        integrated_apply_recovery.recover(repo)
        raise
    # If cleanup is interrupted, the next opener sees the committed marker.
    integrated_apply_recovery.recover(repo)
    return saved


def _display_label(label, hide_uids):
    # FormationLoadouts.label adds the physical UID as its final suffix.
    return label.rsplit(' · #', 1)[0] if hide_uids else label


def integrated_member_summary(result):
    """Display-only comparison by slot position, with no physical UIDs."""
    remolding = result['remolding']
    previous = {str(row['position']): row['before'] for row in remolding.get('changes', ())
                if row.get('category') == 'remolding'}
    members = {str(pos): row for pos, row in remolding['members'].items()}

    def met(rows):
        return ', '.join(name for _, n, required, name in rows if n >= required) or '없음'

    rows = []
    for pos, old in sorted(result['baseline'].items(), key=lambda item: int(item[0])):
        new = result['loadouts'][pos]
        member = members[pos]
        before, after = result['sets'][pos]
        count = len(member['remolding_uids'])
        old_count = len(previous[pos]) if pos in previous else None
        rows.append({'name': f'{pos}번 · {result["names"][pos]}',
                     'weapon': '변경' if old['weapon'] != new['weapon'] else '유지',
                     'parts': sum(uid != new['parts'][slot] for slot, uid in old['parts'].items()),
                     'keys': sum(a != b for a, b in zip(old['keys'], new['keys'])),
                     'sets_before': met(before), 'sets_after': met(after),
                     'remolding': f'{old_count if old_count is not None else "미확인"} → {count}',
                     'note': ' · '.join([*result.get('combat_effect_changes', {}).get(pos, []),
                                      member.get('notes', {}).get('remolding', '')]).strip(' · ')})
    return rows


def integrated_loadout_report(result, *, hide_uids=False):
    lines = ['제대 통합 추천 · 적용 전 미리보기',
             '기준: ' + {'current': '현재 장비', 'captured': '게임 저장 장비', 'saved': '저장 장비 계획'}[result['source']],
             '연구 가설: ' + ('사용' if result['hypotheses'] else '미사용')]
    if result.get('objective_mode') == 'panel_crit':
        lines.append('목표: 전체 능력치 치명 기대 지표 (인형별 우선순위)')
        from .general_loadout_search import SEARCH_DEPTHS
        depth = (result.get('panel_diagnostics') or {}).get('search_depth')
        if depth in SEARCH_DEPTHS:
            lines.append('탐색 깊이: ' + SEARCH_DEPTHS[depth])
        for pos in result['baseline']:
            pair = result['panel_scores'].get(pos)
            lines.append(f'{result["names"][pos]}: ' + (f'{pair[0]:,.3f} → {pair[1]:,.3f}' if pair else '계산 제외'))
        lines.extend(result.get('panel_warnings', []))
        if result.get('panel_details'):
            lines.append('전투 계산용 능력치 (리몰딩 추천 효과 제외)')
            for pos, pair in result['panel_details'].items():
                a, b = pair['before'], pair['after']
                lines.append(f'{result["names"][pos]}: 공격 {a["attack"]:,.2f} → {b["attack"]:,.2f} · '
                             f'치명률 {a["crit_rate"]:,.2f}% → {b["crit_rate"]:,.2f}% · '
                             f'치명 피해 {a["crit_damage"]:,.2f}% → {b["crit_damage"]:,.2f}%')
        if (extra := result.get('expansion')) is not None:
            lines.append(f'확장 제한 탐색: 빈 부착물 {extra["filled_parts"]}개 · 부착물 교체 {extra.get("replaced_parts", 0)}개 · 무기 {extra["weapons"]}개 · 빈 공용키 {extra.get("filled_keys", 0)}개 · 추가 계산 {extra["scored_added"]}명. 전체 최적해 미보장.')
            if extra.get('fill_empty_keys'):
                lines.append('빈 공용키 계획: 슬롯 해금·게임 장착 가능 여부는 별도 확인 필요.')
            if extra.get('static_only'):
                lines.append('다른 무기·세트 비교: 무기 스킬 및 세트 전투 효과를 제외한 능력치 지표. 실제 전투 성능과 다를 수 있음.')
                if extra.get('joint_weapon_members'):
                    lines.append(f'무기 공동 배분: {extra["joint_weapon_members"]}명 · 후보 {extra["joint_weapon_trials"]}개 · 추가 변경 {extra["joint_weapon_changes"]}명. 키·부착물 고정 범위 내 우선순위 최적해.')
                for pos, notices in result.get('combat_effect_changes', {}).items():
                    if notices:
                        lines.append(f'{result["names"][pos]}: ' + ' · '.join(notices))
    else:
        lines.extend(['목표: ' + ' + '.join(f'{FIELD_LABELS[f]} × {w}' for f, w in result['coefficients'].items()),
                      '장비 가중치: ' + ' · '.join(f'{result["names"][p]} × {w}' for p, w in result['weights'].items())])
        for pos, coeff in result.get('member_coefficients', {}).items():
            lines.append(f'{result["names"][pos]} 개별 목표: ' + ' + '.join(f'{FIELD_LABELS[f]} × {w}' for f,w in coeff.items()))
        if result.get('member_coefficients'):
            lines.append('개별 목표 전체에서 확인된 장비만 공동 배분합니다. 서로 다른 단위의 가중 점수이며 최종 패널 능력치는 아닙니다.')
        for kind, label in [('parts', '부착물'), ('keys', '공용키')]:
            row = result[kind]
            lines.append(f'{label} 점수: {float(row.before):,.3f} → {float(row.after):,.3f} '
                         f'· 변경 {row.changed_slots} / 계산 {row.optimized_slots} · 보호 {row.protected_slots} '
                         f'· 미확인 후보 {row.excluded_candidates}')
    lines.append('')
    for name, slot, old, new in result['changes']:
        lines.append(f'{name} · {slot}: {_display_label(old, hide_uids)} → {_display_label(new, hide_uids)}')
    lines.append('\n세트 충족 후보')
    for pos, (before, after) in result['sets'].items():
        def met(rows):
            return ', '.join(name for _, n, required, name in rows if n >= required) or '없음'
        lines.append(f'{result["names"][pos]}: {met(before)} → {met(after)}')
    lines.append('\n리몰딩 (기존 현상·목표 우선)')
    for pos, row in result['remolding']['members'].items():
        lines.append(f'{result["names"][str(pos)]}: {row.get("notes", {}).get("remolding", "")}')
        lines.append(f"  추천 {len(row['remolding_uids'])}개")
        lines.extend('    ' + label for label in shown_remoldings(result, row['remolding_uids'], hide_uids))
    lines.extend(['', '서로 다른 점수를 합산하지 않습니다. 실제 피해량 및 세트 전투 효과 미검증.',
                  '외부 장착 보호: ' + ('관측된 외부 장착 제외 (기준 계획에 포함된 장비 제외)' if result['protect_external'] else '전체 보유 장비 사용'),
                  '계산만으로 계정·제대 계획을 변경하지 않습니다.'])
    return '\n'.join(lines)


def save_integrated_loadout_report(path, result, *, hide_uids=True):
    """Export only the audited preview; no raw capture or inventory sidecar."""
    target = Path(path)
    ext = target.suffix.lower()
    if ext not in ('.md', '.csv'):
        raise ValueError('저장 파일은 .md 또는 .csv 확장자를 사용해야 합니다.')
    report = integrated_loadout_report(result, hide_uids=hide_uids)
    with atomic_text_writer(target, encoding='utf-8-sig' if ext == '.csv' else 'utf-8', newline='') as fp:
        if ext == '.md':
            fp.write('# 제대 통합 추천\n\n')
            fp.write('계정 관련 자료입니다. UID 숨김 여부와 관계없이 공유 전 검토하세요.\n\n')
            for line in report.splitlines():
                fp.write('- ' + _markdown_cell(line) + '\n' if line else '\n')
        else:
            writer = csv.writer(fp)
            writer.writerow(['구분', '인형', '항목', '기존', '추천', '설명'])
            if result.get('objective_mode') == 'panel_crit':
                for pos in result['baseline']:
                    pair = result['panel_scores'].get(pos)
                    writer.writerow([_csv_text(v) for v in ('전체 능력치', result['names'][pos], '치명 기대 지표',
                        pair[0] if pair else '', pair[1] if pair else '', '' if pair else '계산 제외')])
            else:
                for kind, label in [('parts', '부착물'), ('keys', '공용키')]:
                    row = result[kind]
                    writer.writerow([label, '', '가중 점수', str(row.before), str(row.after),
                                     f'변경 {row.changed_slots} / 계산 {row.optimized_slots} / 보호 {row.protected_slots}'])
            for name, slot, old, new in result['changes']:
                writer.writerow([_csv_text(v) for v in ('장비 변경', name, slot,
                    _display_label(old, hide_uids), _display_label(new, hide_uids), '')])
            for pos, row in result['remolding']['members'].items():
                recommendation = ' / '.join(shown_remoldings(result, row['remolding_uids'], hide_uids)) or '0개'
                writer.writerow([_csv_text(v) for v in ('리몰딩', result['names'][str(pos)], '추천', '',
                    recommendation, row.get('notes', {}).get('remolding', ''))])
            for line in report.splitlines():
                # Preserve settings, set changes and warnings, including UID masking.
                if line:
                    writer.writerow(['요약', '', '', '', '', _csv_text(line)])
    return target
