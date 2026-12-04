"""Conditional evidence for absent panel inputs, never a decoded zero mask.

Level gates bound the candidate property nodes. A validated V36 inventory
with complete reverse owners can establish zero equipped parts, without
reconstructing an absent slot vector or cosmetic state.
"""
from collections import defaultdict
from .reference_data import lru_cache, current
from . import helix_effect_catalog as he
from .doll_growth_catalog import _rows
from .equipment_graph_audit import audit_equipment_graph


@lru_cache(maxsize=1)
def helix_level_gates():
    refs = he.catalog()
    if refs is None: raise ValueError('helix catalog unavailable')
    gates = {}
    for r in _rows('helix_level_conditions.csv'):
        nid, cid, level = (int(r[k]) for k in ('node_id','condition_id','required_level'))
        if nid in gates or nid not in refs.nodes or refs.nodes[nid].field5_raw != cid or level <= 0:
            raise ValueError('invalid helix level gate')
        gates[nid] = level
    if set(gates) != {n.node_id for n in refs.nodes.values() if n.field5_raw is not None}:
        raise ValueError('incomplete helix level gates')
    return gates


def absent_helix_evidence(did, level):
    refs = he.doll_references(did)
    if not refs or type(level) is not int or not 1 <= level <= 60:
        return None
    gates = helix_level_gates()
    eligible = [n for n in refs if gates.get(n.node_id,0) <= level]
    direct = [n for n in eligible if n.property is not None]
    fixed = sum(n.node_type_raw == 3 for n in eligible)
    bonuses = [b for b in he.bonus_references(did) if b.threshold_raw <= fixed]
    # Over-approximate: do not assume all level-eligible nodes are unlocked.
    # A field absent from every possible direct and threshold effect is invariant.
    changing = {c for n in direct for c,v in n.property.values if v}
    changing |= {c for b in bonuses for c,v in b.property.values if v}
    return {'status':'conditional_static_level_gate_not_mask_decoding',
            'eligible_direct_nodes':len(direct),'eligible_fixed_nodes':fixed,
            'possible_thresholds':[b.threshold_raw for b in bonuses],
            'possibly_nonzero_fields':sorted(changing)}


# RC88: player-confirmed normal Nemesis Lv.10, first direct node inactive.
# Restrict the interpretation to the matching V36 reference and observed shape;
# this is not a universal rule for absent helix masks.
RC88_HELIX_REFERENCE = '9ade73e743e74185d8de9fa71124e2a30235b18060c4dde0d309630d4d0aa3f2'


def nemesis_initial_helix_corroborated(bundle, did, level, progress, context, mask_present):
    if (did != 1008 or level != 10 or mask_present or not bundle.complete_capture
            or bundle.manifest.get('account_data_contract') != 36
            or bundle.manifest.get('reference_data', {}).get('sha256') != RC88_HELIX_REFERENCE
            or current().sha256 != RC88_HELIX_REFERENCE
            or progress.get('helix_present') != '0' or progress.get('fixed_keys_present') != '1'
            or context is None or context['eligible_direct_nodes'] != 1
            or context['eligible_fixed_nodes'] != 0 or context['possible_thresholds']
            or context['possibly_nonzero_fields'] != [2,5]):
        return False
    fixed = [(r['position'], r['value']) for r in bundle.rows['doll_key_values.csv']
             if int(r['doll_id']) == did and r['kind'] == 'fixed_keys']
    return sorted(fixed) == [('1','0'),('2','0'),('3','0')]


def weapon_slot_evidence(bundle, graph=None):
    if not bundle.complete_capture: raise ValueError('complete bundle required')
    g = (audit_equipment_graph(bundle) if graph is None else graph)['current_weapon_parts']
    c = g['counts']
    reliable = (g['source_ready'] and g['target_ready'] and c.get('positive_claims',0)==c.get('matching_owner',0)
                and not any(c.get(k,0) for k in ('repeated_same_owner_positions','multiple_owner_items','reverse_without_matching_claim')))
    reverse = defaultdict(int); slots = defaultdict(list); unknown_owner = False
    for r in bundle.rows['attachments.csv']:
        value = r['weapon_uid']
        if value in ('',None): unknown_owner = True
        elif int(value)>0: reverse[int(value)]+=1
    for r in bundle.rows['weapon_slot_observations.csv']:
        slots[int(r['weapon_uid'])].append(r)
    meta = bundle.manifest.get('weapon_slot_observations', {})
    # V36's importer checks that every positively owned part appears in the
    # released projection and rejects unsupported slot structures. Require
    # actual observed groups as well as the checked manifest summary.
    observed_groups = {uid for uid, group in slots.items() if group}
    validated_inventory = (bundle.manifest.get('account_data_contract') == 36
                           and meta.get('status') == 'validated_observed_links'
                           and meta.get('unsupported_weapons') == 0
                           and bool(observed_groups)
                           and meta.get('weapons_with_field8') == len(observed_groups)
                           and meta.get('weapons_with_supported_structure') == len(observed_groups)
                           and meta.get('observed_positions') == sum(map(len, slots.values())))
    out = {}
    for r in bundle.rows['weapons.csv']:
        uid = int(r['uid']); observed=slots[uid]
        missing = sum(s['attachment_uid'] in ('',None) for s in observed)
        positive = [int(s['attachment_uid']) for s in observed if s['attachment_uid'] not in ('',None,'0')]
        complete_positions = sorted(int(s['wire_position']) for s in observed) == [1, 2, 3, 4]
        consistent = reliable and len(positive) == len(set(positive)) == reverse[uid]
        explicit_complete = complete_positions and consistent and not missing
        # RC50 005→006 controlled removal: forward UID disappears and reverse
        # owner becomes zero. Restrict the rule to a full vector with exactly
        # one omitted UID, three distinct positive links and complete owners.
        single_empty = bool(complete_positions and consistent and not unknown_owner
                            and missing == 1 and len(positive) == 3)
        # V36 full inventory: unassigned parts have explicit reverse owner 0.
        # A complete four-position empty vector and no reverse claims exclude
        # every owned attachment; never infer an empty vector from absent rows.
        all_empty = bool(bundle.manifest.get('account_data_contract') == 36
                         and complete_positions and consistent and not unknown_owner
                         and missing == 4 and not positive and reverse[uid] == 0)
        no_rows_empty = bool(validated_inventory and reliable and not unknown_owner
                             and not observed and reverse[uid] == 0)
        # Only a complete four-position vector with a consistent positive/reverse
        # join is eligible for the explicit blank-as-empty scenario.
        if explicit_complete:
            status='complete_explicit_slot_rows'
        elif missing and complete_positions and consistent and not unknown_owner:
            status='partial_slot_rows_reverse_consistent_candidate'
        elif observed:
            status='slot_rows_observed'
        elif no_rows_empty:
            status='no_equipped_parts_v36_inventory'
        elif reliable and not unknown_owner and not reverse[uid]:
            status='no_positive_reverse_owner_candidate'
        else:
            status='slot_state_unresolved'
        out[uid]={'status':status,'observed_slot_rows':len(observed),'reverse_part_count':reverse[uid],
                  'missing_attachment_uid_rows':missing,
                  'explicit_complete':bool(explicit_complete),
                  'single_empty_corroborated':single_empty,
                  'all_empty_v36_corroborated':all_empty,
                  'no_rows_v36_inventory_empty':no_rows_empty,
                  'reverse_graph_consistent':bool(reliable),'all_part_owner_values_present':not unknown_owner}
    return out
