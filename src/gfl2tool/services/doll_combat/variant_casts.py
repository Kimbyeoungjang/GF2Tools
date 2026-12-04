"""Observed direct-component skill replacement, with an explicit shared slot.

Replacement activation, key eligibility and complete skill semantics are not
inferred. The base ID is only a confirmed resource ledger slot, not a cast of
its original effects.
"""
from copy import deepcopy
from .receipts import _shape


def resource_only_variant_reference(source_skill_id, selection):
    from .support_springfield import RESOURCE_ONLY_VARIANT_GAINS
    row = RESOURCE_ONLY_VARIANT_GAINS.get(source_skill_id)
    if row is None or not isinstance(selection, dict):
        return None
    record, actual, index, amount = row
    if selection.get('skill_id') != actual or selection.get('replacement_record_id') != record:
        return None
    return dict(field=17, command_index=index, nominal_gain=amount, actual_skill_id=actual)


def validate_variant_cast(revision, doll_id, rank, source_skill_id, replacement):
    from .damage import _selection
    from .profile import _rank_catalog, reviewed_cast_skills
    from .registry import BY_DOLL
    from .team_resources import DEDICATED
    _shape(replacement, ('selection', 'confirmed_shared_cooldown_slot'))
    selection = replacement['selection']
    _shape(selection, ('rank', 'skill_id', 'source_skill_id', 'replacement_record_id', 'replacement_confirmed'))
    if (replacement['confirmed_shared_cooldown_slot'] is not True or type(rank) is not int
            or type(selection['rank']) is not int or selection['rank'] != rank
            or type(source_skill_id) is not int or selection['source_skill_id'] != source_skill_id
            or doll_id in DEDICATED):
        raise ValueError('현재 돌파 교체 시전 및 공통 쿨타임 슬롯 확인 필요')
    rows = _rank_catalog()[0].get((doll_id, rank), ())
    if (not any(r['skill_id']==source_skill_id and 1 <= r['position'] <= 4 for r in rows)
            or source_skill_id not in reviewed_cast_skills(BY_DOLL[doll_id])):
        raise ValueError('검토된 기본 행동 슬롯의 교체 시전 필요')
    # Non-damaging summons cannot satisfy the direct damage selector. Accept
    # only the independently audited Springfield rank pair and exact record.
    from .support_springfield import DOLL_ID as SPRINGFIELD
    from .skill_sources import replacement_references, raw_skill_source
    resource = resource_only_variant_reference(source_skill_id, selection)
    if doll_id == SPRINGFIELD and resource is not None:
        from ..combat_key_effects import REVISION
        if (revision != REVISION or selection['replacement_confirmed'] is not True
                or any(type(selection[k]) is not int for k in ('skill_id','source_skill_id','replacement_record_id'))):
            raise ValueError('관측된 지수 전용 교체 참조 필요')
        matches = [r for r in replacement_references(doll_id,rank)
                   if r['record_id'] == selection['replacement_record_id']
                   and source_skill_id in r['current_rank_source_ids']
                   and selection['skill_id'] in r['variant_skill_ids']]
        if len(matches) != 1 or raw_skill_source(source_skill_id)['field10'] != raw_skill_source(selection['skill_id'])['field10']:
            raise ValueError('현재 돌파의 동일 원본 스킬 계열 교체 필요')
        return dict(selection=deepcopy(selection), confirmed_shared_cooldown_slot=True,
                    coefficient=None, resource_slot_skill_id=source_skill_id,
                    resource_only_gain_reference=resource,
                    runtime_activation_confirmed=False, complete_skill_confirmed=False)
    component = _selection(revision, doll_id, selection)
    return dict(selection=deepcopy(selection), confirmed_shared_cooldown_slot=True,
                coefficient=component['components'][0], resource_slot_skill_id=source_skill_id,
                runtime_activation_confirmed=False, complete_skill_confirmed=False)


def selection_matches_cast(selection, cast):
    if 'replacement' in cast:
        return selection == cast['replacement']['selection']
    return selection.get('skill_id') == cast['skill_id'] and 'source_skill_id' not in selection


def references_cast_slot(selection, cast):
    return (selection.get('skill_id') == cast['skill_id'] or selection.get('source_skill_id') == cast['skill_id']
            or ('replacement' in cast and selection.get('skill_id') == cast['replacement']['selection']['skill_id']))
