"""Single-slot owned gear experiments, with exact component deltas, not live panels."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

from gf2_account_import.reference_data import load_index, use_snapshot

from ..combat_effect_rules import required_effect_state_fields
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import key_confirmation_template
from ..combat_remolding_effects import required_plan_remolding_fields
from ..panel_calculation import AccountPanel
from .acid_account_experiments import (
    OPERANDS, _plan_templates, _token, account_acid_experiment_templates)
from .team_account_parts import _assignment, _inventory, _project as project_parts
from .team_account_traits import account_trait_pool, _key_panel, _project as project_traits
from .team_account_weapons import _rebase_panel

MAX_INVENTORY = 4096
MAX_VARIANTS = 2048


def _delta(before, after):
    if before is None or after is None:
        return None
    return [str(Fraction(b)-Fraction(a)) for a, b in zip(before, after, strict=True)]


def _key_delta(before, after):
    if before is None or after is None or set(before) != set(after):
        return None
    return {k: str(Fraction(after[k])-Fraction(before[k])) for k in sorted(before)}


def _candidate(member, variant_id, change, loadout, component_delta):
    row = deepcopy(member)
    row.update(variant_id=variant_id, status='owned_slot_swap_candidate', change=change,
               loadout=loadout, panel_component_delta=component_delta)
    state = dict.fromkeys(('hp_permille', 'out_of_turn', 'shielded', 'melee',
                           'damage_kind', 'target_stability_broken'))
    state.update(dict.fromkeys(required_effect_state_fields(loadout['weapon_skill_id'], loadout['set_skill_id'])))
    state.update(dict.fromkeys(required_plan_remolding_fields(loadout['effective_remolding_ids'])))
    state.pop('element', None)
    state.pop('hit_weakness_count', None)
    row['template'].update(variant_id=variant_id, operands=dict.fromkeys(OPERANDS), state=state,
                           key_confirmations=key_confirmation_template(loadout['common_key_ids']),
                           other_damage_terms=None, confirmed_loadout=False, confirmed_no_overlap=False)
    return row


def _append(variants, row):
    if len(variants) >= MAX_VARIANTS:
        raise ValueError('슬롯 교체 후보 탐색 상한 초과')
    variants.append(row)


def _panel_projection(panel, did, calculate):
    if panel is None:
        return dict(status='no_panel_session', values=None, confirmed=False)
    if did not in panel.doll_ids:
        return dict(status='doll_panel_unavailable', values=None, confirmed=False)
    try:
        values = calculate()
    except ValueError:
        return dict(status='component_or_panel_unresolved', values=None, confirmed=False)
    return dict(status='calculated_not_game_verified', values=values, confirmed=False)


def _part_variants(bundle, revision, member, variants, excluded, panel):
    did = member['doll_id']
    try:
        pool, private, compatibility = _inventory(bundle, revision, [did])
    except ValueError:
        excluded['part_pool_unresolved'] += 1
        return
    base = pool['baseline']
    assigned = _assignment(pool, compatibility, base)
    original = project_parts(pool, private, compatibility, did, assigned[did])
    loadout = member['loadout']
    if any(original[k] != loadout[k] for k in ('weapon_skill_id', 'set_skill_id')):
        excluded['part_baseline_mismatch'] += 1
        return
    for part in pool['part_choices']:
        if part['current_weapon_choice_id'] is not None:
            continue
        record = deepcopy(base)
        slot = next(s for s in record[0]['parts'] if s['slot_type'] == part['slot_type'])
        slot['choice_id'] = part['choice_id']
        try:
            assignment = _assignment(pool, compatibility, record)
            projected = project_parts(pool, private, compatibility, did, assignment[did])
        except ValueError:
            excluded['part_projection_unresolved'] += 1
            continue
        new = dict(loadout, set_skill_id=projected['set_skill_id'])
        delta = _delta(original['part_panel_vector'], projected['part_panel_vector'])
        change = dict(kind='attachment', slot_type=part['slot_type'], choice_id=part['choice_id'],
                      part_model_id=part['part_model_id'], old_set_skill_id=original['set_skill_id'])
        row = _candidate(member, f'part-{part["choice_id"]}', change, new, dict(attachment_vector=delta))
        row['static_panel_projection'] = _panel_projection(panel, did, lambda: _rebase_panel(panel, did, original, projected))
        _append(variants, row)


def _trait_variants(bundle, revision, member, variants, excluded, panel):
    did = member['doll_id']
    try:
        pool = account_trait_pool(bundle, revision=revision, doll_ids=[did])
    except ValueError:
        excluded['trait_pool_unresolved'] += 1
        return
    baseline = [{k: deepcopy(pool['baseline'][0][k]) for k in ('doll_id', 'keys', 'remoldings')}]
    original = project_traits(pool, baseline)[0]
    loadout = member['loadout']
    if (Counter(original['key_ids']) != Counter(loadout['common_key_ids']+loadout['other_key_ids']) or
            sorted(r['option_id'] for r in original['levels']) != sorted(loadout['effective_remolding_ids'])):
        excluded['trait_baseline_mismatch'] += 1
        return
    for field, choice_field, kind in (('keys', 'key_choices', 'key'), ('remoldings', 'remolding_choices', 'remolding')):
        lookup = {r['choice_id']: r for r in pool[choice_field]}
        for choice in lookup.values():
            if choice['current_slot'] is not None:
                continue
            for i, old in enumerate(baseline[0][field]):
                if kind == 'remolding' and (not old or lookup[old]['model_id'] != choice['model_id']):
                    continue
                records = deepcopy(baseline)
                records[0][field][i] = choice['choice_id']
                try:
                    result = project_traits(pool, records)[0]
                except ValueError:
                    excluded[kind+'_projection_unresolved'] += 1
                    continue
                new = dict(loadout, common_key_ids=[k for k in result['key_ids'] if KEY_CATALOG[k][0] == 2],
                           effective_remolding_ids=[r['option_id'] for r in result['levels']])
                change = dict(kind=kind, slot=i+1, choice_id=choice['choice_id'],
                              old_choice_id=old, phenomenon_candidate_ids=result['phenomenon_candidate_ids'],
                              validation_notes=result['blocking_reasons'])
                delta = None
                if kind == 'key':
                    change['key_id'] = choice['key_id']
                    after = choice['panel_properties']
                    before = lookup[old]['panel_properties'] if old else (None if after is None else dict.fromkeys(after, '0'))
                    delta = _key_delta(before, after)
                else:
                    change.update(model_id=choice['model_id'], old_factor_levels=original['factor_levels'],
                                  factor_levels=result['factor_levels'], rolled_option_ids=result['rolled_option_ids'])
                variant_id = f'{kind}-{i+1}-{choice["choice_id"]}'
                row = _candidate(member, variant_id, change, new, dict(key_properties=delta) if kind == 'key' else {})
                row['static_panel_projection'] = (_panel_projection(panel, did, lambda: _key_panel(
                    pool, panel, did, pool['baseline'][0], records[0])) if kind == 'key' else
                    dict(status='remolding_panel_projection_unsupported', values=None, confirmed=False))
                _append(variants, row)


def account_acid_slot_templates(bundle, *, revision, doll_ids, panel_session=None):
    base = account_acid_experiment_templates(bundle, revision=revision, doll_ids=doll_ids)
    if any(len(bundle.rows.get(name, [])) > MAX_INVENTORY for name in
           ('attachments.csv', 'common_keys.csv', 'remolding_details.csv', 'weapons.csv')):
        raise ValueError('장비 인벤토리 탐색 상한 초과')
    panel = None if panel_session is None else AccountPanel(panel_session)
    if panel is not None and panel.bundle_sha256 != bundle.archive_sha256:
        raise ValueError('교체 패널과 CSV 원본 불일치')
    snapshot = load_index(Path(__file__).resolve().parents[2] / 'reference_data' /
                          'approved_reference' / 'reference_data.json')
    groups = []
    with use_snapshot(snapshot):
        for member in base['members']:
            variants, excluded = [], Counter()
            if member['status'] == 'blocked':
                excluded['baseline_unresolved'] += 1
            else:
                current = deepcopy(member)
                current['variant_id'] = 'current'
                current['template']['variant_id'] = 'current'
                variants.append(current)
                _part_variants(bundle, revision, member, variants, excluded, panel)
                _trait_variants(bundle, revision, member, variants, excluded, panel)
            groups.append(dict(doll_id=member['doll_id'], variants=variants, excluded=dict(sorted(excluded.items()))))
    base.update(slot_variants=groups, scope='independent_single_slot_owned_detached_candidates',
                post_swap_panel_required=True, panel_component_order=['flat_attack', 'attack_bonus_pp', 'crit_rate_pp', 'crit_damage_pp'])
    base['capture_token'] = _token(dict(base=base['capture_token'], groups=groups))
    return base


def plan_account_acid_slot_experiments(bundle, *, revision, doll_ids, compare_intermediate,
                                      cases, observations=None, panel_session=None):
    templates = account_acid_slot_templates(bundle, revision=revision, doll_ids=doll_ids, panel_session=panel_session)
    variants = {(g['doll_id'], v['variant_id']): v for g in templates['slot_variants'] for v in g['variants']}
    return _plan_templates(templates, compare_intermediate=compare_intermediate, cases=cases,
                           observations=observations, variants=variants)
