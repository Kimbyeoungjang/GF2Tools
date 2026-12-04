"""Conservative, read-only formation preview across three *independent* allocators.

No single score combines remolding levels and hypothetical equipment stats.
All final physical UIDs are audited by resource namespace.  An optional
key-to-part scenario re-evaluates part choices after hypothetical key changes;
it is NOT a claim about the game's unverified key stat formula.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable
from decimal import Decimal

from .account_reference import index
from .equipment_planner import _int
from .recommendation_display import remolding_labels, shown_remoldings
from .dolls import expand_linked_owned_doll_rows
from .formations import FormationService
from .key_allocation import ATTACK_RATIO, CRIT_INDEX, allocate_keys, key_owner_compatible, instance_score_properties
from .joint_key_audit import compare_joint_keys
from .joint_part_audit import compare_joint_parts
from .optimizer import EquipmentOptimizer
from .part_allocation import ATTACK_ESTIMATE, CRIT_EXPECTATION, allocate_parts
from .remolding_allocation_priority import RemoldingAllocationPriorityStore


def _audit_final_ownership(imported: dict, keys: dict, parts: dict, plan: dict, *, payload=None, key_only=False) -> dict:
    """Independently replay proposals against *the entire* account ownership.

    Allocators already check their candidate pools, but an independent replay
    detects stale/malformed results before they can be shown as trustworthy.
    Never writes to the imported account or persistent repository.
    """
    members = {str(row['doll_id']) for row in plan.get('members', [])}
    dolls = imported.get('dolls') or {}
    key_rows_by_uid = imported.get('common_keys_by_uid') or {}
    key_inventory = {str(uid) for uid in key_rows_by_uid}
    common_models = index(payload, 'common_key_properties') if payload is not None else {}
    part_models = index(payload, 'part_models') if payload is not None else {}
    part_types = index(payload, 'part_types') if payload is not None else {}
    weapon_models = index(payload, 'weapon_models') if payload is not None else {}
    part_inventory = imported.get('attachments_by_uid') or {}
    if not isinstance(dolls, dict) or not isinstance(part_inventory, dict):
        raise ValueError('최종 장착 소유권 검증용 계정 데이터가 잘못됐습니다.')

    key_owners: dict[str, str] = {}
    for did, row in dolls.items():
        if not isinstance(row, dict) or not isinstance(row.get('common_key_uids'), list):
            continue
        for original_uid in row['common_key_uids']:
            uid = str(original_uid)
            if uid not in key_inventory or uid in key_owners:
                raise ValueError('원본 키 장착 UID 중복 또는 보유 정보 오류')
            key_owners[uid] = str(did)
    from .panel_calculation import VALIDATED_PANEL_REFERENCE
    allow_absent = (payload is not None and payload.get('panel_reference_sha256') == VALIDATED_PANEL_REFERENCE
                    and payload.get('capture_complete_key_owners') is True)
    free_keys = {uid for uid in key_inventory - set(key_owners)
                 if key_owner_compatible(key_rows_by_uid.get(uid), None, allow_absent_detached=allow_absent)}
    key_checked = 0
    seen_key_dolls: set[str] = set()
    key_rows = keys.get('rows', [])
    if not isinstance(key_rows, list):
        raise ValueError('키 추천 목록 형식이 잘못됐습니다.')
    # Atomic exchange is only valid on the complete modern ownership graph.
    # Keep original ownership immutable for validation; check final claims
    # independently of row order, while preserving sequential release for
    # rows that are not part of the fully scored exchange scope.
    atomic = keys.get('joint_exchange') is True
    exchange_scope = set()
    claimed = set()
    if atomic:
        if not allow_absent:
            raise ValueError('동시 키 교환에는 검증된 전체 소유권이 필요합니다.')
        scored = {str(r['doll_id']) for r in parts.get('rows', [])
                  if isinstance(r, dict) and r.get('calculated_basis')
                  and isinstance(r.get('after'), Decimal) and r['after'].is_finite()}
        if key_only:
            if parts.get('rows'):
                raise ValueError('공용키 단독 검증에 파츠 변경 포함')
            scored = {str(r['doll_id']) for r in key_rows if isinstance(r, dict)
                      and r.get('criterion') == CRIT_INDEX and r.get('calculated_basis')
                      and all(isinstance(r.get(k), Decimal) and r[k].is_finite() for k in ('before', 'after'))
                      and r['after'] >= r['before']}
        exchange_scope = {str(r['doll_id']) for r in key_rows
                          if isinstance(r, dict) and r.get('calculated_basis')
                          and str(r.get('doll_id')) in scored}
        if len(exchange_scope) < 2:
            raise ValueError('동시 키 교환의 평가 대상이 부족합니다.')
    for proposal in key_rows:
        if (not isinstance(proposal, dict)
                or not all(k in proposal for k in ('doll_id', 'old_uids', 'new_uids'))
                or not isinstance(proposal['old_uids'], list)
                or not isinstance(proposal['new_uids'], list)):
            raise ValueError('키 추천 행의 장착 UID 정보가 누락되었거나 잘못됐습니다.')
        did = str(proposal['doll_id'])
        if did in seen_key_dolls:
            raise ValueError('동일 인형의 키 추천이 두 번 포함됐습니다.')
        seen_key_dolls.add(did)
        if did not in members or did not in dolls:
            raise ValueError('제대에 없는 인형의 키 추천이 포함됐습니다.')
        if not isinstance(dolls[did], dict) or not isinstance(dolls[did].get('common_key_uids'), list):
            raise ValueError('키 장착 정보가 미수집이거나 손상됐습니다.')
        old = [str(uid) for uid in proposal['old_uids']]
        new = [str(uid) for uid in proposal['new_uids']]
        if len(old) != len(new) or len(set(old)) != len(old) or len(set(new)) != len(new):
            raise ValueError('키 슬롯 수량 또는 UID 중복 오류')
        if any(not key_owner_compatible(key_rows_by_uid.get(uid), did) for uid in old):
            raise ValueError('키 추천의 원본 장착 연결이 계정 기록과 다릅니다.')
        if set(old) != {uid for uid, owner in key_owners.items() if owner == did}:
            raise ValueError('키 추천의 원본 장착 상태가 계정과 다릅니다.')
        available = free_keys | set(old)
        if atomic and did in exchange_scope:
            available |= {uid for uid, owner in key_owners.items() if owner in exchange_scope}
        if not set(new).issubset(available) or (atomic and claimed.intersection(new)):
            raise ValueError('다른 인형의 장착 키를 사용하는 추천이 포함됐습니다.')
        if payload is not None:
            for uid in new:
                row = key_rows_by_uid.get(uid)
                model = row.get('key_id') if isinstance(row, dict) else None
                if type(model) is not int or model not in common_models or (911000 <= model <= 911999 and model != 910000 + int(did)):
                    raise ValueError('추천 키의 공용키 장착 조건이 일치하지 않습니다.')
                if atomic and uid not in old and key_owners.get(uid) in exchange_scope:
                    props = instance_score_properties(common_models[model], row, CRIT_INDEX)
                    if str(row.get('key_type')) != '2' or props is None or props['2'] != 0:
                        raise ValueError('동시 교환 키의 능력치가 미확인입니다.')
        if atomic:
            claimed.update(new)
        else:
            for uid in old:
                key_owners.pop(uid)
            for uid in new:
                key_owners[uid] = did
        free_keys.update(set(old) - set(new))
        free_keys.difference_update(new)
        key_checked += 1

    if atomic and claimed.intersection(uid for uid, owner in key_owners.items()
                                      if owner not in seen_key_dolls):
        raise ValueError('평가되지 않은 인형의 키가 교환에 포함됐습니다.')

    part_owners = {}
    free_parts = set()
    for uid, row in part_inventory.items():
        if not isinstance(row, dict):
            continue
        owner = _int(row.get('weapon_uid'))
        if owner is None or owner < 0:
            # Unknown ownership is not evidence of an unmounted item.
            continue
        if owner:
            part_owners[str(uid)] = str(owner)
        else:
            free_parts.add(str(uid))
    part_checked = 0
    seen_part_dolls: set[str] = set()
    seen_part_weapons: set[str] = set()
    part_rows = parts.get('rows', [])
    if not isinstance(part_rows, list):
        raise ValueError('파츠 추천 목록 형식이 잘못됐습니다.')
    atomic_parts = parts.get('joint_exchange') is True
    part_scope = set()
    part_claims = set()
    if atomic_parts:
        from .equipment_planner import equipped_weapon
        if (payload is None or payload.get('panel_reference_sha256') != VALIDATED_PANEL_REFERENCE
                or payload.get('capture_complete_part_owners') is not True):
            raise ValueError('동시 파츠 교환에는 검증된 전체 소유권이 필요합니다.')
        for r in part_rows:
            if (not isinstance(r, dict) or not r.get('calculated_basis') or not r.get('crit_estimate')
                    or not isinstance(r.get('after'), Decimal) or not r['after'].is_finite()):
                raise ValueError('미평가 파츠 교환 대상')
            uid, _ = equipped_weapon(imported, r['doll_id'])
            if not uid:
                raise ValueError('파츠 교환 무기 미확인')
            part_scope.add(uid)
        if len(part_scope) < 2:
            raise ValueError('파츠 교환 대상 부족')
    for proposal in part_rows:
        if (not isinstance(proposal, dict) or 'doll_id' not in proposal
                or not isinstance(proposal.get('rows'), list)):
            raise ValueError('파츠 추천 행의 장착 슬롯 정보가 누락되었거나 잘못됐습니다.')
        did = str(proposal['doll_id'])
        if did in seen_part_dolls:
            raise ValueError('동일 인형의 파츠 추천이 두 번 포함됐습니다.')
        seen_part_dolls.add(did)
        if did not in members:
            raise ValueError('제대에 없는 인형의 파츠 추천이 포함됐습니다.')
        doll = dolls.get(did)
        direct = _int(doll.get('weapon_uid')) if isinstance(doll, dict) else None
        weapons = imported.get('weapons_by_uid') or {}
        if not isinstance(weapons, dict):
            raise ValueError('보유 무기 목록 형식이 잘못됐습니다.')
        reverse = [str(uid) for uid, row in weapons.items()
                   if isinstance(row, dict) and str(row.get('equipped_doll_id')) == did]
        if direct:
            weapon = str(direct)
            if weapons and weapon not in weapons:
                raise ValueError('파츠 추천의 무기 UID가 보유 무기 목록에 없습니다.')
            if reverse and reverse != [weapon]:
                raise ValueError('파츠 추천의 무기 소유자가 계정 기록과 다릅니다.')
            if weapons and (not isinstance(weapons[weapon], dict) or
                            str(weapons[weapon].get('equipped_doll_id') or '0') != did):
                raise ValueError('파츠 추천의 무기 소유자가 계정 기록과 다릅니다.')
        elif direct is None and len(reverse) == 1:
            # A linked form can have only the weapon-side association.
            weapon = reverse[0]
        else:
            raise ValueError('파츠 추천의 장착 무기가 누락됐거나 중복됐습니다.')
        if weapon in seen_part_weapons:
            raise ValueError('서로 다른 인형에 동일한 무기가 중복 장착됐습니다.')
        seen_part_weapons.add(weapon)
        weapon_model = weapon_models.get(_int(weapons.get(weapon, {}).get('item_id')), {}) if payload is not None else {}
        seen_types = set()
        # Reject malformed rows before comparing the complete slot set.
        if any(not isinstance(slot, dict) or 'old_uid' not in slot or 'new_uid' not in slot
               for slot in proposal['rows']):
            raise ValueError('파츠 추천 슬롯의 UID 정보가 누락되었거나 잘못됐습니다.')
        old_slot_uids = [str(slot['old_uid']) for slot in proposal['rows']]
        if len(set(old_slot_uids)) != len(old_slot_uids):
            raise ValueError('동일 무기의 파츠 슬롯에 UID가 중복됐습니다.')
        # Each part proposal is a complete snapshot of the current weapon.
        # Without this check a truncated row could silently leave another
        # occupied slot unvalidated while claiming the weapon was audited.
        expected_slots = {uid for uid, owner in part_owners.items() if owner == weapon}
        proposed_slots = {str(slot.get('old_uid')) for slot in proposal['rows']
                          if isinstance(slot, dict) and 'old_uid' in slot}
        if proposed_slots != expected_slots or len(proposed_slots) != len(proposal['rows']):
            raise ValueError('파츠 추천의 원본 장착 슬롯 전체가 계정과 일치하지 않습니다.')
        seen_old_slots: set[str] = set()
        seen_new_slots: set[str] = set()
        for slot in proposal['rows']:
            if (not isinstance(slot, dict)
                    or not all(k in slot for k in ('old_uid', 'new_uid'))):
                raise ValueError('파츠 추천 슬롯의 UID 정보가 누락되었거나 잘못됐습니다.')
            old, new = str(slot['old_uid']), str(slot['new_uid'])
            if old in seen_old_slots or new in seen_new_slots:
                raise ValueError('동일 무기의 파츠 슬롯에 UID가 중복됐습니다.')
            seen_old_slots.add(old)
            seen_new_slots.add(new)
            if old not in part_inventory or new not in part_inventory:
                raise ValueError('파츠 추천에 보유하지 않은 UID가 포함됐습니다.')
            if part_owners.get(old) != weapon:
                raise ValueError('파츠 추천의 원본 장착 상태가 계정과 다릅니다.')
            if payload is not None:
                original, candidate = part_inventory[old], part_inventory[new]
                if not isinstance(original, dict) or not isinstance(candidate, dict):
                    raise ValueError('파츠 모델 정보가 잘못됐습니다.')
                model = part_models.get(_int(original.get('part_id')), {})
                typ = part_types.get(model.get('part_type_id'), {})
                slot_type = typ.get('slot_type_raw')
                if (not slot_type or slot_type in seen_types or not weapon_model
                        or typ.get('weapon_type_id') != weapon_model.get('weapon_type_id')):
                    raise ValueError('추천 파츠의 무기 유형 또는 슬롯이 일치하지 않습니다.')
                seen_types.add(slot_type)
                if old != new and (_int(original.get('part_id')) != _int(candidate.get('part_id'))
                        or _int(original.get('effect_id')) is None
                        or _int(original.get('effect_id')) != _int(candidate.get('effect_id'))
                        or _int(candidate.get('state_raw')) not in (0, 1)):
                    raise ValueError('추천 파츠의 모델·세트 효과 또는 상태가 일치하지 않습니다.')
            if atomic_parts:
                from .part_exchange import part_vector
                if (new in part_claims or (new not in free_parts and part_owners.get(new) not in part_scope)
                        or (old != new and (part_vector(part_inventory[old]) is None or part_vector(part_inventory[new]) is None))):
                    raise ValueError('동시 파츠 교환의 소유권 또는 능력치 오류')
                part_claims.add(new)
            elif old != new:
                if new not in free_parts:
                    raise ValueError('다른 무기에 장착된 파츠를 사용하는 추천이 포함됐습니다.')
                part_owners.pop(old)
                part_owners[new] = weapon
                free_parts.add(old)
                free_parts.remove(new)
            part_checked += 1
    return {'keys_checked': key_checked, 'part_slots_checked': part_checked}


def _audit_unique(imported: dict, keys: dict, parts: dict, remoldings: dict, plan: dict,
                  owned_remolding_uids: set[str] | None = None, *, payload=None) -> dict:
    """Raise on inconsistent physical plans rather than report false success."""
    key_inventory = imported.get('common_keys_by_uid') or {}
    part_inventory = imported.get('attachments_by_uid') or {}
    if not isinstance(key_inventory, dict) or not isinstance(part_inventory, dict):
        raise ValueError('계정 장착 데이터 구조 오류')
    key_uids = [str(uid) for row in keys['rows'] for uid in row['new_uids']]
    part_uids = [str(slot['new_uid']) for row in parts['rows'] for slot in row['rows']]
    members = remoldings.get('members') or {}
    remodeling_uids = [str(uid) for row in members.values() for uid in row.get('remolding_uids', [])]
    for label, uids, owned in (
        ('키', key_uids, key_inventory), ('파츠', part_uids, part_inventory)
    ):
        if len(uids) != len(set(uids)) or any(uid not in owned for uid in uids):
            raise ValueError(f'{label} 개체 UID 중복 또는 보유 정보 불일치')
    if len(remodeling_uids) != len(set(remodeling_uids)):
        raise ValueError('리몰딩 UID가 제대 내에 중복되었습니다.')
    if owned_remolding_uids is not None and any(uid not in owned_remolding_uids for uid in remodeling_uids):
        raise ValueError('보유하지 않은 리몰딩 UID가 추천에 포함됐습니다.')
    if remoldings and payload is not None:
        expected = {str(row['position']): int(row['doll_id']) for row in plan['members']}
        actual = {str(pos): row.get('doll_id') for pos, row in members.items()}
        if len(actual) != len(members) or actual != expected:
            raise ValueError('리몰딩 추천의 제대 슬롯 또는 인형이 일치하지 않습니다.')
    ownership = _audit_final_ownership(imported, keys, parts, plan, payload=payload)
    # The remolding allocator verifies type/ownership itself.  This secondary
    # independent check also catches malformed or stale simulated results.
    return {
        'key_uids': len(key_uids),
        'part_uids': len(part_uids),
        'remolding_uids': len(remodeling_uids),
        'distinct_within_each_category': True,
        'not_written_to_account': True,
        'ownership_replay': ownership,
    }


def _virtual_key_assignments(imported: dict, key_result: dict) -> dict:
    """Simulate only final key assignments; never edit import sidecars on disk."""
    hypothetical = dict(imported)
    original_dolls = imported.get('dolls') or {}
    hypothetical['dolls'] = dict(original_dolls)
    for row in key_result['rows']:
        did = str(row['doll_id'])
        old = original_dolls.get(did)
        if not isinstance(old, dict) or not isinstance(old.get('common_key_uids'), list):
            continue
        hypothetical['dolls'][did] = dict(old, common_key_uids=list(row['new_uids']))
    return hypothetical


def preview_formation(
    repo,
    payload: dict,
    imported: dict,
    plan_id: int,
    *,
    priority_keys: Iterable[str] | None = None,
    part_objective: int = ATTACK_ESTIMATE,
    key_objective: str = ATTACK_RATIO,
    assume_key_to_part: bool = False,
    assume_calibration: bool = False,
    include_remoldings: bool = True,
    character_level_override: int | None = None,
    compare_joint_key_scores: bool = False,
    compare_joint_part_scores: bool = False,
    general_search: bool = True,
    search_depth: str = 'balanced',
    should_cancel: Callable[[], bool] | None = None,
    on_progress: Callable[[dict], None] | None = None,
) -> dict[str, Any]:
    """Preview one formation with separate, audited, explicitly bounded scores.

    Defaults protect currently equipped items on other Dolls, exclude unknown
    part state and combined-key candidates, and do not fill hypothetical slots.
    """
    from .general_loadout_search import search_budgets
    search_budgets(search_depth)
    if type(plan_id) is not int or plan_id <= 0:
        raise ValueError('제대 계획 ID 오류')
    if not isinstance(payload, dict) or not isinstance(imported, dict):
        raise ValueError('정적 기준 또는 계정 데이터 오류')
    if part_objective not in (ATTACK_ESTIMATE, CRIT_EXPECTATION, 1, 9, 10, 29):
        raise ValueError('파츠 평가 기준 오류')
    if key_objective not in (ATTACK_RATIO, CRIT_INDEX):
        raise ValueError('키 평가 기준 오류')
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    plan = FormationService(repo).get(plan_id)
    members = sorted(plan['members'], key=lambda r: int(r['position']))
    if not members:
        raise ValueError('제대에 인형을 먼저 배치하세요.')
    member_ids = [int(row['doll_id']) for row in members]
    if len(set(member_ids)) != len(member_ids):
        raise ValueError('제대에 동일 인형이 중복되어 있습니다.')
    levels = {
        int(row['doll_id']): int(row['level'])
        for row in expand_linked_owned_doll_rows([dict(row) for row in repo.rows('dolls')])
    }
    if any(did not in levels for did in member_ids):
        raise ValueError('제대에 보유 기록이 없는 인형이 있습니다.')
    optimizer = EquipmentOptimizer(repo)
    by_key = {optimizer.character_key_for_doll(did): did for did in member_ids}
    available_keys = [key for key in by_key if key]
    requested = list(priority_keys) if priority_keys is not None else (
        RemoldingAllocationPriorityStore(repo.path.parent).formation_order(plan_id, available_keys)
    )
    # Reject duplicates and unrecognized priority entries, rather than silently
    # transferring ownership or priorities to the wrong form.
    if len(requested) != len(set(requested)) or any(key not in by_key or not key for key in requested):
        raise ValueError('인형 배분 우선순위 오류')
    ordered = [by_key[key] for key in requested]
    ordered.extend(did for did in member_ids if did not in ordered)
    ordered_dolls = [(did, levels[did]) for did in ordered]
    phase_total = 4 if include_remoldings else 3
    def stage(name, stage_index, event=None):
        if on_progress:
            on_progress({'stage': name, 'stage_index': stage_index,
                         'stage_total': phase_total, **(event or {})})
    def relay(name, stage_index):
        return (lambda event: stage(name, stage_index, event)) if on_progress else None
    from .part_allocation import uses_modern_part_observations
    modern = uses_modern_part_observations(imported)
    part_payload, key_payload, contexts = payload, payload, {}
    panel_input_error = None
    snapshot = None
    linked_keys = 0
    if modern:
        from .panel_part_baseline import _prepare_panel_inputs, panel_key_payload, rebase_common_keys
        from gf2_account_import.reference_data import use_snapshot
        try:
            part_payload, contexts, snapshot = _prepare_panel_inputs(repo, imported, ordered_dolls)
            key_payload = panel_key_payload(part_payload, snapshot)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            part_payload, key_payload, contexts, snapshot = {}, {}, {}, None
            panel_input_error = str(exc)
    original_contexts = dict(contexts)
    stage('키', 1)
    from contextlib import nullcontext
    with use_snapshot(snapshot) if snapshot is not None else nullcontext():
        key_result = allocate_keys(key_payload, imported, ordered_dolls, objective=key_objective,
                                   include_combined=False, allow_reassign=False, fill_empty=False,
                                   panel_contexts=contexts if modern else None,
                                   should_cancel=should_cancel, on_progress=relay('키', 1))
        if modern and not key_result.get('reason'):
            # Replay ownership before any virtual stat calculation.
            _audit_final_ownership(imported, key_result, {}, plan, payload=key_payload)
            for row in key_result['rows']:
                did = row['doll_id']
                if did not in contexts or set(row['old_uids']) == set(row['new_uids']):
                    continue
                updated = rebase_common_keys(contexts[did], row['old_uids'], row['new_uids'],
                                             imported['common_keys_by_uid'], key_payload)
                if updated is None:
                    contexts.pop(did)
                else:
                    contexts[did] = updated
                    linked_keys += 1
        joint_comparison = (compare_joint_keys(key_payload, imported, ordered_dolls,
                                               objective=key_objective, should_cancel=should_cancel)
                            if compare_joint_key_scores else None)
    if panel_input_error:
        key_result['reason'] = panel_input_error
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    stage('파츠', 2)
    # The modern context is already rebased. Do not add the keys again.
    part_source = imported
    if not modern and assume_key_to_part and not key_result.get('reason'):
        part_source = _virtual_key_assignments(imported, key_result)
        contexts = {did: {'assume_common_keys': True} for did in ordered}
    part_result = allocate_parts(part_payload, part_source, ordered_dolls,
                                 objective=part_objective, contexts=contexts,
                                 include_locked=True, include_unknown_state=False,
                                 include_other_models=False, reuse_released=True,
                                 assume_calibration=assume_calibration,
                                 should_cancel=should_cancel, on_progress=relay('파츠', 2))
    if panel_input_error:
        part_result['reason'] = panel_input_error
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    joint_refinement = None
    if modern and snapshot is not None and not panel_input_error and not assume_calibration and (
            key_objective == CRIT_INDEX and part_objective == CRIT_EXPECTATION):
        from .joint_key_part_refinement import refine_joint_keys_parts
        def evaluate_trial(trial_contexts):
            return allocate_parts(part_payload, part_source, ordered_dolls,
                                  objective=part_objective, contexts=trial_contexts,
                                  include_locked=True, include_unknown_state=False,
                                  include_other_models=False, reuse_released=True,
                                  assume_calibration=False, should_cancel=should_cancel)
        audit_payload = {**key_payload, **{k: part_payload[k] for k in
                         ('part_models', 'part_types', 'weapon_models') if k in part_payload}}
        with use_snapshot(snapshot):
            key_result, part_result, contexts, joint_refinement = refine_joint_keys_parts(
                key_payload, imported, original_contexts, contexts, key_result, part_result,
                evaluate_trial, lambda k, p: _audit_final_ownership(imported, k, p, plan, payload=audit_payload),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
        linked_keys = sum(row['doll_id'] in contexts and set(row['old_uids']) != set(row['new_uids'])
                          for row in key_result['rows'])
    part_exchange = None
    if modern and snapshot is not None and not panel_input_error and not assume_calibration and part_objective == CRIT_EXPECTATION:
        from .part_exchange import refine_part_exchanges
        with use_snapshot(snapshot):
            part_result, part_exchange = refine_part_exchanges(
                part_payload, imported, contexts, part_result,
                lambda p: _audit_final_ownership(imported, key_result, p, plan, payload={**key_payload, **part_payload}),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
    mixed_exchange = None
    if joint_refinement is not None and part_exchange is not None:
        from .joint_key_part_refinement import refine_mixed_exchanges
        with use_snapshot(snapshot):
            key_result, part_result, contexts, mixed_exchange = refine_mixed_exchanges(
                key_payload, part_payload, imported, original_contexts, contexts, key_result, part_result,
                lambda k, p: _audit_final_ownership(imported, k, p, plan, payload=audit_payload),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
        linked_keys = sum(row['doll_id'] in contexts and set(row['old_uids']) != set(row['new_uids'])
                          for row in key_result['rows'])
    part_cycles = None
    if part_exchange is not None:
        from .part_exchange import refine_part_cycles
        with use_snapshot(snapshot):
            part_result, part_cycles = refine_part_cycles(
                part_payload, imported, contexts, part_result,
                lambda p: _audit_final_ownership(imported, key_result, p, plan, payload={**key_payload, **part_payload}),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
    key_cycles = None
    if joint_refinement is not None and part_exchange is not None:
        from .joint_key_part_refinement import refine_key_cycles
        with use_snapshot(snapshot):
            key_result, part_result, contexts, key_cycles = refine_key_cycles(
                key_payload, part_payload, imported, original_contexts, contexts, key_result, part_result,
                lambda k, p: _audit_final_ownership(imported, k, p, plan, payload=audit_payload),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
        linked_keys = sum(row['doll_id'] in contexts and set(row['old_uids']) != set(row['new_uids'])
                          for row in key_result['rows'])
    multi_part_exchange = None
    if part_exchange is not None:
        from .part_exchange import refine_multi_part_exchanges
        with use_snapshot(snapshot):
            part_result, multi_part_exchange = refine_multi_part_exchanges(
                part_payload, imported, contexts, part_result,
                lambda p: _audit_final_ownership(imported, key_result, p, plan, payload={**key_payload, **part_payload}),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
    multi_key_exchange = None
    if key_cycles is not None:
        from .joint_key_part_refinement import refine_multi_key_exchanges
        with use_snapshot(snapshot):
            key_result, part_result, contexts, multi_key_exchange = refine_multi_key_exchanges(
                key_payload, part_payload, imported, original_contexts, contexts, key_result, part_result,
                lambda k, p: _audit_final_ownership(imported, k, p, plan, payload=audit_payload),
                should_cancel=should_cancel, on_progress=relay('파츠', 2))
        linked_keys = sum(row['doll_id'] in contexts and set(row['old_uids']) != set(row['new_uids'])
                          for row in key_result['rows'])
    general_refinement = None
    if general_search and part_exchange is not None:
        from .general_loadout_search import refine_general_loadouts
        with use_snapshot(snapshot):
            key_result, part_result, contexts, general_refinement = refine_general_loadouts(
                key_payload, part_payload, imported, original_contexts, contexts, key_result, part_result,
                lambda k, p: _audit_final_ownership(imported, k, p, plan, payload={**key_payload, **part_payload}),
                should_cancel=should_cancel, on_progress=relay('파츠', 2), search_depth=search_depth)
        linked_keys = sum(row['doll_id'] in contexts and set(row['old_uids']) != set(row['new_uids'])
                          for row in key_result['rows'])
    # Development-only bounded comparison. It never replaces the actual
    # priority recommendation or changes any account/formation state.
    joint_part_comparison = (compare_joint_parts(
        part_payload, part_source, ordered_dolls, objective=part_objective,
        contexts=contexts, include_locked=True, include_other_models=False,
        assume_calibration=assume_calibration, should_cancel=should_cancel,
    ) if compare_joint_part_scores else None)
    remolding_result: dict[str, Any] = {}
    if include_remoldings:
        stage('리몰딩', 3)
        remolding_result = optimizer.optimize_formation(
            plan_id, {'remolding'},
            remolding_character_priority_order=[key for key in requested if key],
            character_level_override=character_level_override,
            should_cancel=should_cancel, on_progress=relay('리몰딩', 3),
        )
    stage('검증', phase_total, {'detail': '추천 UID 검증', 'work_done': 0,
                                  'work_total': 1, 'work_unit': '작업'})
    remolding_rows = repo.rows('remoldings') if include_remoldings else []
    owned_remoldings = ({str(row['uid']) for row in remolding_rows} if include_remoldings else None)
    audit = _audit_unique(imported, key_result, part_result, remolding_result,
                          plan, owned_remoldings, payload={**key_payload, **{k: part_payload[k] for k in ('part_models','part_types','weapon_models') if k in part_payload}})
    if should_cancel and should_cancel():
        raise RuntimeError('계산 취소')
    stage('검증', phase_total, {'detail': '추천 UID 검증', 'work_done': 1,
                                  'work_total': 1, 'work_unit': '작업'})
    # Preserve section-specific units: remolding scores are NOT additive with
    # key ratio or hypothetical attack/crit estimates.
    warnings = [
        '리몰딩 점수·키 비율·파츠 공격력은 서로 다른 단위입니다. 합산하지 않습니다.',
        '리몰딩은 별도 평가하며 장비 탐색의 최적성은 표시된 후보 범위에 한정됩니다.',
        '계정 데이터와 게임 장착 상태는 변경하지 않습니다.',
    ]
    if modern and any(row.get('calculated_basis') for row in key_result.get('rows', [])):
        warnings.append('공용키 치명 기대 지표는 현재 장착품을 포함한 전체 능력치 기준이며 실제 전투 피해량은 아닙니다.')
    if modern and linked_keys:
        warnings.append(f'추천 공용키 변경을 전체 파츠 평가 기준에 반영했습니다 ({linked_keys}명). 파츠 이전값은 추천 키 장착 기준입니다.')
    elif assume_key_to_part and not modern:
        warnings.append('키 정적 능력치 가정을 파츠 평가에 반영했습니다. 파츠 이전값도 추천 키를 가상 착용한 기준입니다.')
    elif any(row.get('calculated_basis') for row in part_result.get('rows', [])):
        warnings.append('현재 CSV에 장착된 키의 능력치는 포함하며, 추천 키 변경은 반영하지 않습니다.')
    else:
        warnings.append('파츠의 공격력 계산에는 공용키 보너스를 연동하지 않았습니다.')
    if joint_refinement and joint_refinement['trials']:
        warnings.append(f"키·파츠 공동 제한 탐색: 후보 {joint_refinement['trials']}개, 평가 {joint_refinement['members_evaluated']}명, 개선 {joint_refinement['accepted']}명. 최종 치명 기대 지표가 감소하는 조합은 제외했습니다. 키 단독 점수는 감소할 수 있습니다.")
    if mixed_exchange and mixed_exchange['trials']:
        warnings.append(f"키·파츠 동시 제한 교환: 후보 {mixed_exchange['trials']}개, 채택 {mixed_exchange['accepted']}회. 공동 전역 최적해는 보장하지 않습니다.")
    if part_cycles and part_cycles['trials']:
        warnings.append(f"파츠 3인 제한 순환 교환: 후보 {part_cycles['trials']}개, 채택 {part_cycles['accepted']}회. 전역 최적해는 보장하지 않습니다.")
    if key_cycles and key_cycles['trials']:
        warnings.append(f"키 3인 제한 순환 교환: 후보 {key_cycles['trials']}개, 채택 {key_cycles['accepted']}회. 전역 최적해는 보장하지 않습니다.")
    if multi_part_exchange and multi_part_exchange['trials']:
        warnings.append(f"파츠 복수 슬롯 제한 교환: 후보 {multi_part_exchange['trials']}개, 채택 {multi_part_exchange['accepted']}회. 전역 최적해는 보장하지 않습니다.")
    if multi_key_exchange and multi_key_exchange['trials']:
        warnings.append(f"키 복수 슬롯 제한 교환: 후보 {multi_key_exchange['trials']}개, 채택 {multi_key_exchange['accepted']}회. 전역 최적해는 보장하지 않습니다.")
    if general_refinement and general_refinement['part_members']:
        mode = '범위 내 최적해' if general_refinement['complete'] else '제한 탐색 (최적해 미보장)'
        warnings.append(f"공동 장비 배분: {mode}, 인형별 조합 {general_refinement['local_trials']}개, 배분 후보 {general_refinement['assignment_trials']}개. 기존 점수 비감소·기존 슬롯·동일 모델/세트·검증된 장비 범위에 한정됩니다.")
    if include_remoldings:
        warnings.append('리몰딩 코어 성장 능력치는 현재 기준에 포함되지만, 리몰딩 부품의 현상·스킬 효과는 치명 기대 지표에 합산하지 않습니다.')
    if key_result.get('joint_exchange'):
        warnings.append('평가된 제대원 사이의 공용키 동시 교환이 포함됩니다. 교환 대상 키를 먼저 해제한 뒤 장착하는 가상 계획입니다.')
    if part_result.get('joint_exchange'):
        warnings.append('평가된 제대원 사이의 부착물 교환이 포함됩니다. 교환 대상 파츠를 먼저 해제한 뒤 장착하세요.')
    if assume_calibration:
        warnings.append('파츠 교정량 잠정 배율 가정을 적용했습니다. 실측 검증 전입니다.')
    if any(row.get('candidate_limited') for row in key_result.get('rows', [])):
        warnings.append('일부 인형의 공용키 후보를 제한하여 탐색했습니다. 최적해 보장은 없습니다.')
    if any(row.get('search_mode') == 'beam' for row in part_result.get('rows', [])):
        warnings.append('일부 인형의 치명 파츠를 근사 탐색했습니다. 최적해 보장은 없습니다.')
    if any(res.get('reason') or res.get('skipped') for res in (key_result, part_result)):
        warnings.append('자료가 부족하거나 판독할 수 없는 인형/슬롯은 계산에서 제외됐습니다.')
    result = {
        'schema': 1, 'plan_id': plan_id,
        'plan_name': str(plan.get('name') or ''),
        'order': ordered, 'levels': {str(did): levels[did] for did in ordered},
        'names': {str(row['doll_id']): str(row.get('doll_name') or row['doll_id']) for row in members},
        'remoldings': remolding_result, 'keys': key_result, 'parts': part_result,
        'assumptions': {'assume_key_to_part': assume_key_to_part and not modern,
                        'calculated_key_to_part_count': linked_keys,
                        'assume_calibration': assume_calibration,
                        'include_remoldings': include_remoldings},
        'audit': audit, 'warnings': warnings,
    }
    result['display_names'] = {
        kind: {str(uid): str(models.get(_int(row.get(model_key)), {}).get('name_ko') or '이름 미등록')
               for uid, row in (imported.get(inventory) or {}).items() if isinstance(row, dict)}
        for kind, inventory, model_key, models in (
            ('keys', 'common_keys_by_uid', 'key_id', index(key_payload, 'common_key_properties')),
            ('parts', 'attachments_by_uid', 'part_id', index(part_payload, 'part_models')),
        )
    }
    result['remolding_labels'] = remolding_labels(remolding_rows, [
        uid for member in remolding_result.get('members', {}).values()
        for uid in member.get('remolding_uids', [])])
    if joint_refinement is not None:
        result['key_part_refinement'] = joint_refinement
    if part_exchange is not None:
        result['part_exchange'] = part_exchange
    if mixed_exchange is not None:
        result['mixed_exchange'] = mixed_exchange
    if part_cycles is not None:
        result['part_cycles'] = part_cycles
    if key_cycles is not None:
        result['key_cycles'] = key_cycles
    if multi_part_exchange is not None:
        result['multi_part_exchange'] = multi_part_exchange
    if multi_key_exchange is not None:
        result['multi_key_exchange'] = multi_key_exchange
    if general_refinement is not None:
        result['general_refinement'] = general_refinement
    if compare_joint_key_scores:
        result['key_joint_comparison'] = joint_comparison
    if compare_joint_part_scores:
        result['part_joint_comparison'] = joint_part_comparison
    return result


def report_text(result: dict[str, Any], *, hide_uids=False) -> str:
    """Plain-text UI/CLI report with distinct units and per-Doll changes."""
    def label(kind, uid):
        name = result.get('display_names', {}).get(kind, {}).get(str(uid), '이름 미등록')
        return name if hide_uids else f'{name} · #{uid}'

    out = [str(result['plan_name']) + ' · 통합 추천 (읽기 전용)',
           '우선순위: ' + ' → '.join(str(result['names'].get(str(did), did)) for did in result['order']), '']
    for title, name, unit in [('키', 'keys', '%p 또는 기대 지표'),
                              ('파츠', 'parts', '옵션 수치 또는 잠정 공격력/기대 지표')]:
        section = result[name]
        out.append(f'{title} · 교체 제안 {section.get("changed", 0)}개 ({unit})')
        if section.get('reason'):
            out.append('  ' + section['reason'])
        for entry in section.get('rows', []):
            did = entry['doll_id']
            out.append(f'  {result["names"].get(str(did), did)}: {entry["before"]:,.2f} → {entry["after"]:,.2f} (+{entry["gain"]:,.2f})')
            if name == 'keys':
                if entry.get('changes'):
                    out.append('    장착 키: ' + ', '.join(label('keys', uid) for uid in entry['old_uids']) + ' → ' + ', '.join(label('keys', uid) for uid in entry['new_uids']))
            else:
                for slot in entry.get('rows', []):
                    if slot['old_uid'] != slot['new_uid']:
                        out.append(f'    {slot["slot_name"]}: {label('parts', slot["old_uid"])} → {label('parts', slot["new_uid"])}' +
                                   ('' if slot['same_model_effect'] else ' (세트 효과 미검증)'))
                if entry.get('frozen_slots'):
                    out.append(f'    미해독 슬롯 {entry["frozen_slots"]}개 유지')
        if section.get('skipped'):
            out.append('  계산 제외: ' + '; '.join(
                f'{result["names"].get(str(r["doll_id"]), r["doll_id"])} ({r["reason"]})'
                for r in section['skipped']))
        out.append('')
    comparison = result.get('key_joint_comparison')
    if comparison is not None:
        if comparison['status'] == 'exact':
            out.append('공용키 공동 배분 비교 · 소규모 잠정 점수 (적용 안 함)')
            out.append(f'  기존 우선순위: {comparison["greedy_total"]:,.2f} · '
                       f'팀 합계 최대: {comparison["team_total"]:,.2f}')
            out.append('  점수 하락 없는 비교안일 뿐, 실제 추천과 게임 장착 상태는 변경하지 않았습니다.')
        else:
            out.append('공용키 공동 배분 비교 제외: ' + comparison['reason'])
        out.append('')
    part_comparison = result.get('part_joint_comparison')
    if part_comparison is not None:
        if part_comparison['status'] == 'exact':
            out.append('파츠 공동 배분 비교 · 소규모 잠정 점수 (적용 안 함)')
            out.append(f'  기존 우선순위: {part_comparison["greedy_total"]:,.2f} · '
                       f'팀 합계 최대: {part_comparison["team_total"]:,.2f}')
            out.append('  슬롯·UID 제약을 유지한 진단 결과이며, 실제 추천이나 장착은 변경하지 않았습니다.')
        else:
            out.append('파츠 공동 배분 비교 제외: ' + part_comparison['reason'])
        out.append('')
    remodeling = result['remoldings']
    if remodeling:
        out.append('리몰딩 · 제대 목표/현상 기준')
        for member in remodeling.get('members', {}).values():
            did = member['doll_id']
            uids = list(member.get('remolding_uids') or [])
            out.append(f'  {result["names"].get(str(did), did)}: {len(uids)}개 추천')
            out.extend('    ' + label for label in shown_remoldings(result, uids, hide_uids))
        out.append('')
    out.extend('주의: ' + line for line in result['warnings'])
    out.append('검증: 키 {key_uids}개 · 파츠 {part_uids}개 · 리몰딩 {remolding_uids}개 (분류별 UID 중복 없음)'.format(**result['audit']))
    replay = result['audit'].get('ownership_replay', {})
    out.append(f'계정 전체 소유권 재검증: 키 배분 {replay.get("keys_checked", 0)}명 · 파츠 슬롯 {replay.get("part_slots_checked", 0)}개')
    return '\n'.join(out)
