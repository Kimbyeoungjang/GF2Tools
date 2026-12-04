"""Read-only prospective weapon swaps for acid formula experiments.

Only explicitly unassigned weapons with compatible, reviewed equipment and
observed attachment slots are offered. No item instance ID is exported.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path

from gf2_account_import.equipment_graph_audit import audit_equipment_graph
from gf2_account_import.panel_state_evidence import weapon_slot_evidence
from gf2_account_import.reference_data import load_index, use_snapshot
from gf2_account_import.weapon_property_catalog import break_reference

from ..combat_effect_rules import required_effect_state_fields
from ..combat_remolding_effects import required_plan_remolding_fields
from ..loadout_reference import bundled_compatibility
from ..panel_calculation import VALIDATED_PANEL_REFERENCE
from .acid_account_experiments import (
    OPERANDS, _plan_templates, _token, account_acid_experiment_templates)
from .team_account import _graph_ready, _set_candidate

MAX_WEAPONS = 512


def _explicitly_free(weapon, claimed):
    return (weapon.get('equipped_doll_id') in ('0', 0)
            and str(weapon['uid']) not in claimed)


def _variant(member, weapon, skill, set_skill, variant_id):
    row = deepcopy(member)
    row['variant_id'] = variant_id
    row['weapon_model'] = dict(item_id=int(weapon['item_id']), rank=int(weapon['rank']))
    row['status'] = 'owned_weapon_swap_candidate'
    loadout = row['loadout']
    loadout.update(weapon_skill_id=skill, set_skill_id=set_skill)
    state = dict.fromkeys(('hp_permille', 'out_of_turn', 'shielded', 'melee',
                           'damage_kind', 'target_stability_broken'))
    state.update(dict.fromkeys(required_effect_state_fields(skill, set_skill)))
    state.update(dict.fromkeys(required_plan_remolding_fields(loadout['effective_remolding_ids'])))
    state.pop('element', None)
    state.pop('hit_weakness_count', None)
    row['template'].update(variant_id=variant_id, state=state, operands=dict.fromkeys(OPERANDS),
                           confirmed_loadout=False, confirmed_no_overlap=False)
    return row


def account_acid_weapon_templates(bundle, *, revision, doll_ids):
    base = account_acid_experiment_templates(bundle, revision=revision, doll_ids=doll_ids)
    rows = bundle.rows
    graph = audit_equipment_graph(bundle)
    compatibility = bundled_compatibility()
    snapshot = load_index(Path(__file__).resolve().parents[2] / 'reference_data' /
                          'approved_reference' / 'reference_data.json')
    if snapshot.sha256 != VALIDATED_PANEL_REFERENCE or compatibility['reference_sha256'] != snapshot.sha256:
        raise ValueError('전투 장비 참조 팩 불일치')
    claimed = {str(r.get('weapon_uid')) for name in ('dolls.csv', 'additional_doll_observations.csv')
               for r in rows.get(name, [])}
    ready = (_graph_ready(graph, 'current_doll_weapons') and
             _graph_ready(graph, 'current_weapon_parts'))
    empty = {str(uid) for uid, evidence in weapon_slot_evidence(bundle, graph).items()
             if evidence['no_rows_v36_inventory_empty']}
    weapons = rows['weapons.csv']
    if len(weapons) > MAX_WEAPONS:
        raise ValueError('무기 인벤토리 탐색 상한 초과')
    candidates = []
    with use_snapshot(snapshot):
        for member in base['members']:
            did = member['doll_id']
            if member['status'] == 'blocked':
                candidates.append(dict(doll_id=did, variants=[], excluded={'baseline_unresolved': 1}))
                continue
            current = deepcopy(member)
            current['variant_id'] = 'current'
            current['template']['variant_id'] = 'current'
            doll = next(r for r in rows['dolls.csv'] if int(r['doll_id']) == did)
            weapon = next(r for r in weapons if r['uid'] == doll['weapon_uid'])
            current['weapon_model'] = dict(item_id=int(weapon['item_id']), rank=int(weapon['rank']))
            variants = [current]
            excluded = Counter()
            if not ready:
                excluded['ownership_or_attachment_graph_unresolved'] += 1
            else:
                wt = compatibility['dolls'][str(did)]
                # Stable ordering is local only; identical model instances are
                # kept separate since their attachment stat panels can differ.
                ordered = sorted(weapons, key=lambda w: (int(w['item_id']), str(w['uid'])))
                for weapon in ordered:
                    if weapon['uid'] == doll['weapon_uid']:
                        continue
                    if compatibility['weapons'].get(str(weapon['item_id']), [None])[0] != wt:
                        excluded['incompatible_weapon'] += 1
                        continue
                    if not _explicitly_free(weapon, claimed):
                        excluded['not_explicitly_unassigned'] += 1
                        continue
                    if weapon.get('rank_reference_status') != 'within_observed_positive_range' or not weapon.get('rank'):
                        excluded['weapon_rank_unresolved'] += 1
                        continue
                    ref = break_reference(int(weapon['item_id']), int(weapon['rank']))
                    if ref is None:
                        excluded['weapon_rank_unresolved'] += 1
                        continue
                    set_skill, reason = _set_candidate(rows, weapon['uid'], wt, compatibility,
                                                       verified_no_parts=str(weapon['uid']) in empty)
                    if set_skill is None:
                        excluded[reason] += 1
                        continue
                    try:
                        required_effect_state_fields(ref.skill_id, set_skill)
                    except ValueError:
                        excluded['weapon_or_set_effect_unreviewed'] += 1
                        continue
                    variants.append(_variant(member, weapon, ref.skill_id, set_skill,
                                             f'weapon-{len(variants)}'))
            candidates.append(dict(doll_id=did, variants=variants, excluded=dict(sorted(excluded.items()))))
    base['weapon_variants'] = candidates
    base['capture_token'] = _token(dict(base=base['capture_token'], candidates=candidates))
    base['scope'] = 'current_and_explicitly_unassigned_weapon_candidates'
    base['post_swap_panel_required'] = True
    return base


def plan_account_acid_weapon_experiments(bundle, *, revision, doll_ids, compare_intermediate,
                                        cases, observations=None):
    """Compare current and owned swap conditions in one research report.

    All post-swap effective operands and activations remain explicit. A candidate
    is not evidence that the weapon has actually been equipped.
    """
    templates = account_acid_weapon_templates(bundle, revision=revision, doll_ids=doll_ids)
    variants = {(group['doll_id'], row['variant_id']): row
                for group in templates['weapon_variants'] for row in group['variants']}
    return _plan_templates(templates, compare_intermediate=compare_intermediate, cases=cases,
                           observations=observations, variants=variants)
