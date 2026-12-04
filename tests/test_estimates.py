from decimal import Decimal as D
from pathlib import Path
import copy
import os
import pytest
from gfl2tool.services.account_reference import part_options, helix_contribution, common_key_contribution
from gfl2tool.services.equipment_planner import objective_value
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION, ATTACK_ESTIMATE, expected_crit_index
from test_part_allocation import fixture


def test_calibration_opt_in_and_range():
    _,_,part=fixture()
    for cal,value in [(0,20),(1000,40),(5096,40),(6096,60),(6100,60)]:
        row=part(20,0,cal=cal)
        assert objective_value(row,1,assume_calibration=True)==value
        assert part_options(row,assume_calibration=True)[0]['tentative']==(cal not in (0,6100))
        assert objective_value(row,1)==(value if cal in (0,6100) else None)
    for cal in (99,2500,8192,65535):
        assert objective_value(part(20,0,cal=cal),1,assume_calibration=True) is None


def test_crit_expectation_clamps_and_total_multiplier():
    assert expected_crit_index(D(100),D(50),D(150))==125
    assert expected_crit_index(D(100),D(200),D(150))==150
    assert expected_crit_index(D(100),D(-20),D(150))==100
    assert expected_crit_index(D(100),D(100),D(100))==100


def test_crit_changes_choice_and_calibration_controls_availability():
    p,i,part=fixture()
    p['doll_base_properties'][0]['property_raw'].update({'9':100,'10':2000})
    i['attachments_by_uid']={'a':part(20,0,81),'crit':{**part(0,0),'packed_stats':9*256+250},'flat':part(30,0)}
    assert allocate_parts(p,i,[(1,60)],objective=ATTACK_ESTIMATE)['rows'][0]['rows'][0]['new_uid']=='flat'
    r=allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION)['rows'][0]
    assert r['rows'][0]['new_uid']=='crit' and r['gain']>0
    i['attachments_by_uid']['a']['packed_calibration']=1000
    strict=allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION)
    opt=allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION,assume_calibration=True)['rows'][0]
    assert not strict['rows'] and strict['skipped'] and opt['frozen_slots']==0


def test_helix_bonus_max_tier_and_key_multiplicity():
    p,i,_=fixture(); p['helix_nodes']=[{'id':n,'doll_id':1,'node_index':n,'property_raw':{'2':10,'29':50} if n==2 else {'2':10}} for n in range(1,7)]
    p['helix_bonuses']=[{'id':n,'required_nodes':n,'property_raw':{'29':v}} for n,v in ((2,20),(4,60),(6,120))]
    assert helix_contribution(p,1,2)['29']==7
    assert helix_contribution(p,1,6)['29']==17
    assert helix_contribution(p,1,6)['2']==60
    assert helix_contribution(p,999,6) is None
    p['common_key_properties']=[{'id':10,'property_raw':{'29':30}}]; i['dolls']['1']['common_key_uids']=[1,2]; i['common_keys_by_uid']={'1':{'key_id':10},'2':{'key_id':10}}
    assert common_key_contribution(p,i,1)['29']==6
    r=allocate_parts(p,i,[(1,60)],contexts={1:{'helix_nodes':6,'assume_common_keys':True}})['rows'][0]
    assert r['before']==D(280)*D('1.23')
    i['dolls']['1']['common_key_uids']=[1,3]
    assert common_key_contribution(p,i,1) is None
    assert allocate_parts(p,i,[(1,60)],contexts={1:{'assume_common_keys':True}})['skipped']


def test_actual_r4_and_existing_csv(tmp_path):
    from gfl2tool import reference
    from gfl2tool.repository import Repository
    from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
    from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
    from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
    from gfl2tool.services.dolls import expand_linked_owned_doll_rows
    package=os.getenv('GF2_RC18_TEST_STATIC_ZIP'); bundle=os.getenv('GF2_RC14_TEST_USER_ZIP')
    if not package or not bundle: pytest.skip('optional real account replay')
    root=tmp_path/'data'
    try:
        result=RemoteCatalogBootstrap(root).install_offline_package(package)
        assert result.data_version=='table.1212770.4'
        reference.configure_override_root(root)
        p=reference.account_reference()
        assert len(p['helix_nodes'])==402 and len(p['common_key_properties'])==158
        assert all(helix_contribution(p,row['id'],6) is not None for row in p['doll_base_properties'])
        with Repository(root/'gfl2.db') as repo:
            counts=import_user_csv_bundle(repo,bundle)
            i=ImportedEquipmentStore(repo).load(); original=copy.deepcopy(i)
            owned=[(r['doll_id'],r['level']) for r in expand_linked_owned_doll_rows(repo.rows('dolls'))]
            for objective in (ATTACK_ESTIMATE,CRIT_EXPECTATION):
                for assume in (False,True):
                    r=allocate_parts(p,i,owned,objective=objective,assume_calibration=assume)
                    assert len(r['rows'])+len(r['skipped'])==len(owned)
                    assert all(row['gain']>=0 for row in r['rows'])
                    uids=[s['new_uid'] for row in r['rows'] for s in row['rows']]
                    assert len(uids)==len(set(uids))
                    assert i==original
            out=tmp_path/'roundtrip.zip'; export_user_csv_bundle(repo,out); again=import_user_csv_bundle(repo,out)
            assert all(counts[k]==again[k] for k in ('dolls','remoldings','formations','equipment_dolls','weapons','attachments_by_uid','common_keys_by_uid','items_by_id'))
    finally:
        reference.configure_override_root(None)
