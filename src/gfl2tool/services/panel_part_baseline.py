"""Capture-bound full-panel inputs for part allocation (no manual assumptions)."""
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from .panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from .equipment_planner import equipped_weapon, weapon_parts, objective_value


def exact_decimal(value):
    n = Fraction(value)
    d = Decimal(n.numerator) / Decimal(n.denominator)
    if Fraction(d) != n:
        raise ValueError('정확한 십진수 변환 불가')
    return d


def build_context(panel, imported, did, *, allow_empty_parts=False):
    """Return exact totals only if the relevant source subtotals agree."""
    # Detail display ties do not affect the exact optimizer objective.
    a = panel.calculated_metric(did, 'attack')
    if a['status'] not in ('calculated', 'display_tie_unverified'):
        return None
    uid, weapon = equipped_weapon(imported, did)
    parts = weapon_parts(imported, uid)
    if not weapon or (not parts and not allow_empty_parts):
        return None
    result = panel.metric(did, 'attack', display_mode='detail')
    groups = result['groups']
    def agree(metric, section, code):
        source = next((r['value'] for r in metric['rows'] if r['key'] == (section, 'parts')), None)
        values = [objective_value(row, code) for _, row in parts]
        return source is not None and None not in values and Fraction(sum(values, Decimal(0))) == source
    if not agree(result, 'base', 1) or not agree(result, 'bonus_pp', 29):
        return None
    totals = {'fixed': exact_decimal(groups['base']['subtotal']),
              'bonus_percent': exact_decimal(groups['bonus_pp']['subtotal']),
              'emblem': exact_decimal(groups['emblem']['subtotal']),
              'attack': exact_decimal(result['modeled'])}
    c = panel.calculated_metric(did, 'crit_pp')
    d = panel.calculated_metric(did, 'crit_damage_pp')
    if (c['status'] == d['status'] == 'calculated'
            and agree(panel.metric(did, 'crit_pp'), 'direct', 9)
            and agree(panel.metric(did, 'crit_damage_pp'), 'direct', 10)):
        totals.update(crit_rate=exact_decimal(c['exact']), crit_damage=exact_decimal(d['exact']))
    return {'calculated_panel': totals}


def compatible_payload(catalog):
    """Adapt approved slot metadata, not legacy growth or stat formulas."""
    if catalog.get('schema') != 1 or catalog.get('reference_sha256') != VALIDATED_PANEL_REFERENCE:
        raise ValueError('능력치와 장비 참조 불일치')
    return {'source_table_version': catalog['source_table_version'],
            'panel_reference_sha256': catalog['reference_sha256'],
            'key_names': dict(catalog.get('key_names', {})),
            'part_models': [{'id': int(k), 'part_type_id': v[0], 'name_ko': v[1]} for k,v in catalog['parts'].items()],
            'part_types': [{'id': int(k), 'weapon_type_id': v[0], 'slot_type_raw': v[1], 'name_ko': v[2]} for k,v in catalog['types'].items()],
            'weapon_models': [{'id': int(k), 'weapon_type_id': v[0]} for k,v in catalog['weapons'].items()]}


def _prepare_panel_inputs(repo, imported, ordered_dolls, *, weapon_terms=False):
    """Reproject the original archive; reject stale/edited inventory or levels."""
    from .account_v35 import _read_saved_v35, _project
    from .account_reference_bridge import read_application_session, reference_for_identity, application_reference_cache
    from .loadout_reference import resolve_compatibility
    from gf2_account_import.reference_data import load_index
    bound = _read_saved_v35(repo, lambda p, root: read_application_session(p, root, include_bundle=True))
    if bound is None:
        raise ValueError('최신 계정 백업 필요')
    session, bundle = bound
    panel = AccountPanel(session)
    if panel.reference_data.get('sha256') != VALIDATED_PANEL_REFERENCE:
        raise ValueError('검증된 능력치 참조 필요')
    with TemporaryDirectory(prefix='gf2-panel-parts-') as tmp:
        _, projected, _, _ = _project(Path(tmp), bundle, session, {})
    if any(imported.get(k) != projected.get(k) for k in ('dolls','weapons_by_uid','attachments_by_uid','common_keys_by_uid','items_by_id')):
        raise ValueError('원본 CSV와 장비 상태 불일치: 백업 다시 가져오기 필요')
    levels = {int(r['doll_id']): int(r['level']) for r in session['rows']['dolls.csv']}
    idx = reference_for_identity(panel.reference_data['sha256'], repo.path.parent)
    snapshot = load_index(idx)
    catalog = resolve_compatibility(snapshot, application_reference_cache(repo.path.parent))
    payload = compatible_payload(catalog)
    # read_application_session requires a complete capture; read_bundle independently
    # verifies every owner row against both forward common/bond slot claims.
    owner_meta = bundle.manifest['current_equipment_owner_links']
    owner_rows = [r for r in session['rows'].get('equipment_owner_links.csv', []) if r['kind']=='common_key']
    payload['capture_complete_key_owners'] = bool(bundle.complete_capture
        and owner_meta['doll_snapshot_available'] is True and 'common_key' in owner_meta['observed_kinds']
        and len(owner_rows) == len(imported['common_keys_by_uid'])
        and all(r['reference_status'] in ('verified', 'slot_only', 'detached') for r in owner_rows))
    from gf2_account_import.bundle_import import SLOT_FILE
    # read_bundle validates the complete forward/reverse slot graph when present.
    payload['capture_complete_part_owners'] = bool(bundle.complete_capture and SLOT_FILE in bundle.rows)
    contexts = {}
    current_traits = {}
    if weapon_terms:
        from .combat_remolding_capture import current_remolding_levels
        current_traits = current_remolding_levels(bundle, [did for did, _ in ordered_dolls])
    for did, level in ordered_dolls:
        if levels.get(did) == level and did in panel.results:
            context = build_context(panel, imported, did, allow_empty_parts=payload['capture_complete_part_owners'])
            if context is not None:
                if weapon_terms:
                    pairs = (('attack', ('base', 'weapon')), ('attack', ('bonus_pp', 'weapon')),
                             ('crit_pp', ('direct', 'weapon')), ('crit_damage_pp', ('direct', 'weapon')))
                    values = [next((r['value'] for r in panel.metric(did, metric)['rows'] if r['key'] == key), None)
                              for metric, key in pairs]
                    if None not in values:
                        context['weapon_vector'] = tuple(exact_decimal(v) for v in values)
                if did in current_traits:
                    context['current_remolding_levels'] = current_traits[did]
                contexts[did] = context
    return payload, contexts, snapshot


def prepare_panel_part_inputs(repo, imported, ordered_dolls):
    payload, contexts, _ = _prepare_panel_inputs(repo, imported, ordered_dolls)
    return payload, contexts


def panel_key_payload(payload, snapshot):
    """Use only the same approved reference as the complete account panel."""
    from gf2_account_import.reference_data import use_snapshot
    from gf2_account_import.common_key_enhancement_catalog import base_catalog
    if snapshot.sha256 != VALIDATED_PANEL_REFERENCE or payload.get('panel_reference_sha256') != snapshot.sha256:
        raise ValueError('공용키 참조 불일치')
    with use_snapshot(snapshot):
        refs = base_catalog()
        if not refs:
            raise ValueError('공용키 참조 없음')
        # The panel's ordinary-key terms support these percentage fields only.
        if any(p.field_code not in (9, 10, 29, 30, 32) for entries in refs.values() for p in entries):
            raise ValueError('지원하지 않는 공용키 능력치')
        return {**payload, 'common_key_properties': [
            {'id': model, 'name_ko': payload.get('key_names', {}).get(str(model), ''),
             'property_raw': {str(p.field_code): p.value_units for p in entries}}
            for model, entries in refs.items()]}


def rebase_common_keys(context, old_uids, new_uids, keys, payload, *, allow_additions=False):
    """Replace ordinary-key contributions only; retain bond keys and all other terms.

    Called after physical ownership replay and capture-bound input validation.
    Unknown attack contribution invalidates the context; unknown crit only
    invalidates the optional critical expectation. Never mutate the input.
    """
    from .account_reference import index, instance_key_properties
    from collections import Counter
    if ((len(old_uids) != len(new_uids) and not (allow_additions and len(old_uids) < len(new_uids) <= 3))
            or len(set(old_uids)) != len(old_uids) or len(set(new_uids)) != len(new_uids)):
        raise ValueError('공용키 슬롯 불일치')
    delta_uids = Counter(new_uids)
    delta_uids.subtract(old_uids)
    refs = index(payload, 'common_key_properties')
    delta = dict.fromkeys(('29', '9', '10'), Decimal(0))
    for uid, sign in delta_uids.items():
        if not sign:
            continue
        row = keys.get(str(uid))
        if not isinstance(row, dict) or str(row.get('key_type')) != '2':
            raise ValueError('일반 공용키가 아닙니다.')
        props = instance_key_properties(refs.get(row.get('key_id')), row)
        if props is None or any(props[k] != 0 for k in ('2', '3', '5')):
            return None
        for field in delta:
            if props[field] is None:
                delta[field] = None
            elif delta[field] is not None:
                delta[field] += sign * props[field]
    if delta['29'] is None:
        return None
    totals = dict(context['calculated_panel'])
    totals['bonus_percent'] += delta['29']
    totals['attack'] = totals['fixed'] * (1 + totals['bonus_percent'] / 100) + totals['emblem']
    if 'crit_rate' in totals:
        if delta['9'] is None or delta['10'] is None:
            totals.pop('crit_rate')
            totals.pop('crit_damage')
        else:
            totals['crit_rate'] += delta['9']
            totals['crit_damage'] += delta['10']
    if min(totals.values()) < 0:
        return None
    return {**context, 'calculated_panel': totals}
