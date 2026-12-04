from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import os
import pytest
from gfl2tool.services.panel_part_baseline import rebase_common_keys, _prepare_panel_inputs, panel_key_payload
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION, expected_crit_index
from gfl2tool.services.key_allocation import allocate_keys, key_owner_compatible
from gfl2tool.services.integrated_formation import _audit_final_ownership
from test_measured_part_baseline import scenario


def fixture():
    ctx = {'calculated_panel': dict(fixed=D(420), bonus_percent=D(8), emblem=D(1), attack=D('454.6'), crit_rate=D(30), crit_damage=D(135))}
    keys = {'a': {'key_id': 1, 'key_type': '2', 'evolution_observation_status': 'field_absent'},
            'b': {'key_id': 2, 'key_type': '2', 'evolution_observation_status': 'field_absent'}}
    p = {'common_key_properties': [{'id': 1, 'property_raw': {'29': 30, '9': 20}}, {'id': 2, 'property_raw': {'29': 50, '10': 50}}]}
    return ctx, keys, p


def test_replace_only_common_key_and_keep_bond_and_emblem():
    c,k,p = fixture(); original = deepcopy((c,k,p))
    updated = rebase_common_keys(c,['a'],['b'],k,p)['calculated_panel']
    # Keep the other 5% (e.g. bond key), subtract old 3%, add new 5%.
    assert updated == dict(fixed=D(420),bonus_percent=D(10),emblem=D(1),attack=D(463),crit_rate=D(28),crit_damage=D(140))
    assert (c,k,p) == original
    assert rebase_common_keys({'calculated_panel': updated},['b'],['a'],k,p)==c
    assert rebase_common_keys(c,['a'],['a'],k,p)==c


def test_rebased_totals_feed_both_part_objectives():
    c,k,p = fixture(); p2,i = scenario()
    ctx = rebase_common_keys(c,['a'],['b'],k,p)
    for objective in (0,CRIT_EXPECTATION):
        row = allocate_parts(p2,i,[(1,60)],contexts={1:ctx},objective=objective)['rows'][0]
        expect = D(463) if objective==0 else expected_crit_index(D(463),D(28),D(140))
        assert row['before']==expect and row['calculated_basis'] and row['gain']>=0


@pytest.mark.parametrize('change', ['bond','missing','unsupported_flat','unrecognized'])
def test_bad_candidate_never_fabricates_total(change):
    c,k,p=fixture()
    if change=='bond':
        k['b']['key_type']='4'
        with pytest.raises(ValueError): rebase_common_keys(c,['a'],['b'],k,p)
        return
    if change=='missing':
        with pytest.raises(ValueError): rebase_common_keys(c,['a'],['x'],k,p)
        return
    if change=='unsupported_flat': p['common_key_properties'][1]['property_raw']['2']=10
    if change=='unrecognized': k['b']['evolution_observation_status']='invalid'
    assert rebase_common_keys(c,['a'],['b'],k,p) is None


def test_slot_count_and_duplicate_rejected():
    c,k,p=fixture()
    for old,new in [(['a'],[]),(['a','b'],['b','b'])]:
        with pytest.raises(ValueError): rebase_common_keys(c,old,new,k,p)


def test_real_archive_key_and_part_replay(tmp_path):
    path=os.environ.get('GF2_V35_TEST_ZIP')
    if not path: pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
    from gf2_account_import.reference_data import use_snapshot
    from gfl2tool.services.formations import FormationService
    from gfl2tool.services.integrated_formation import preview_formation
    from gfl2tool.services.account_reference import empty_reference
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo,Path(path)); i=ImportedEquipmentStore(repo).load(); original=deepcopy(i)
        order=[(r['doll_id'],r['level']) for r in repo.rows('dolls')]
        p,c,s=_prepare_panel_inputs(repo,i,order); k=panel_key_payload(p,s)
        with use_snapshot(s):
            keys=allocate_keys(k,i,order)
            assert keys['rows'] and not keys['reason']
            assert all(r['gain']>=0 for r in keys['rows'])
            assert allocate_keys(k,i,order,objective='crit_index')['reason']
            audit=_audit_final_ownership(i,keys,{}, {'members':[{'doll_id':d} for d,_ in order]},payload=k)
            assert audit['keys_checked']==len(keys['rows'])
            from gfl2tool.services.equipment_planner import equipped_weapon, weapon_parts
            did=next(r['doll_id'] for r in keys['rows'] if r['doll_id'] in c and weapon_parts(i,equipped_weapon(i,r['doll_id'])[0]))
            old=next(r['old_uids'] for r in keys['rows'] if r['doll_id']==did)
            # Deliberately simulate a feasible alternative, not a claim of an improvement.
            free=[uid for uid,row in i['common_keys_by_uid'].items() if key_owner_compatible(row,None,allow_absent_detached=k['capture_complete_key_owners']) and str(row.get('key_type'))=='2' and row['key_id'] in {r['id'] for r in k['common_key_properties']} and not (911000<=row['key_id']<=911999)]
            trial=None
            for uid in free:
                new=old[:-1]+[uid]
                updated=rebase_common_keys(c[did],old,new,i['common_keys_by_uid'],k)
                if updated and updated != c[did]:
                    trial={'rows':[{'doll_id':did,'old_uids':old,'new_uids':new}]};break
            assert trial is not None
            _audit_final_ownership(i,trial,{}, {'members':[{'doll_id':did}]},payload=k)
            assert allocate_parts(p,i,[(did,dict(order)[did])],contexts={did:updated})['rows'][0]['before']==updated['calculated_panel']['attack']
        plan=FormationService(repo).create_shared('test',[{'position':1,'doll_id':did}])
        result=preview_formation(repo,empty_reference(),i,plan,include_remoldings=False)
        assert result['keys']['rows'] and result['parts']['rows']
        assert i==original


def test_absent_owner_only_in_capture_bound_mode():
    row={'owner_link':{'reference_status':'detached','owner_field_present':'0','owner_doll_id':''}}
    assert not key_owner_compatible(row,None)
    assert key_owner_compatible(row,None,allow_absent_detached=True)
    for status in ('slot_only','owner_only','slot_mismatch','doll_snapshot_unavailable'):
        row['owner_link']['reference_status']=status
        assert not key_owner_compatible(row,None,allow_absent_detached=True)
