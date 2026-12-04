from decimal import Decimal
import os
from pathlib import Path

import pytest
from gfl2tool import reference
from gfl2tool.repository import Repository
from gfl2tool.services.account_reference import empty_reference, index
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.equipment_planner import (
    contribution_summary, equipped_weapon, objective_value, scenario_totals,
    suggest_parts, weapon_stats,
)
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore


def fixture():
    payload = empty_reference()
    payload.update(source_table_version='1212770',
                   weapon_models=[{'id': 123, 'weapon_type_id': 4, 'property_raw': {'2':52,'29':150}}],
                   weapon_level_rates=[{'id':60,'property_raw':{'2':6950,'3':6950,'5':6950}}],
                   part_models=[{'id': 12345, 'part_type_id': 1}, {'id': 12346, 'part_type_id': 2}],
                   part_types=[{'id':1,'slot_type_raw':1,'weapon_type_id':4}, {'id':2,'slot_type_raw':2,'weapon_type_id':4}])
    def part(value, uid=0, state=0, cal=0, model=12345, effect=0):
        return {'part_id':model, 'weapon_uid':uid, 'state_raw':state, 'packed_stats': 256+value,
                'packed_calibration':cal, 'effect_id':effect}
    imported = {'dolls':{'1':{'weapon_uid':80}}, 'weapons_by_uid':{'80':{'item_id':123,'level':60, 'equipped_doll_id':1}},
                'attachments_by_uid':{'a':part(10,80),'b':part(20), 'c':part(90, state=2),
                                      'd':part(80,cal=100), 'e':part(100,uid=81), 'f':part(95,state=1),
                                      'g':part(70,effect=1), 'h':part(70,model=12346)}}
    return payload, imported


def test_weapon_levels_and_revision():
    p, _ = fixture()
    assert weapon_stats(p,123,60)['fixed']['attack'] == 362
    assert weapon_stats(p,123,60)['ratio']['attack'] == 15
    assert weapon_stats(p,123,61) is None
    p['source_table_version'] = 'unknown'
    assert weapon_stats(p,123,60) is None
    assert RemoteCatalogBootstrap._version_is_newer('table.1212770.2', 'table.1212770.1')


def test_same_model_and_effect_optimizer_filters_and_does_not_mutate():
    import copy
    p, i = fixture()
    original = copy.deepcopy(i)
    res = suggest_parts(p,i,1,1)
    assert res['rows'][0]['new_uid'] == 'b'
    assert res['rows'][0]['gain'] == 10
    assert res['excluded_unknown'] == 1
    assert suggest_parts(p,i,1,1,include_other_equipped=True)['rows'][0]['new_uid'] == 'e'
    assert suggest_parts(p,i,1,1,include_locked=True)['rows'][0]['new_uid'] == 'f'
    assert suggest_parts(p,i,1,1,include_unknown_state=True)['rows'][0]['new_uid'] == 'c'
    broad = suggest_parts(p,i,1,1,include_other_models=True)
    assert broad['rows'][0]['new_uid'] == 'g'
    assert not broad['rows'][0]['same_model_effect']
    assert i == original


def test_no_unknown_as_zero_or_imaginary_slot():
    p,i = fixture()
    i['attachments_by_uid']['a']['packed_calibration'] = 100
    res = suggest_parts(p,i,1,1)
    assert res['rows'][0]['old_value'] is None
    assert res['rows'][0]['gain'] is None
    assert objective_value({'packed_stats':0},1) is None
    i['attachments_by_uid']['a']['weapon_uid'] = 0
    assert suggest_parts(p,i,1,1)['rows'] == []
    assert suggest_parts(empty_reference(),i,1,1)['rows'] == []


def test_linked_doll_reverse_join_and_ambiguous_reverse():
    _,i=fixture()
    i['weapons_by_uid']['82']={'equipped_doll_id':1075}
    assert equipped_weapon(i,1075)[0] == '82'
    i['weapons_by_uid']['83']={'equipped_doll_id':1075}
    assert equipped_weapon(i,1075)==(None,None)


def test_explicit_scenario():
    summary = {'base': {'attack':100,'hp':200,'defense':50},'weapon':None,'core':None,
               'parts':{1:Decimal(20),29:Decimal(10)},'emblem':{'attack':1,'defense':1,'hp':4}}
    fixed={'attack':10,'hp':0,'defense':0}
    ratio={'attack':20,'hp':0,'defense':0}
    assert scenario_totals(summary,fixed,ratio) == {'attack':Decimal(170),'hp':Decimal(204),'defense':Decimal(51)}


def test_real_csv_and_revised_api(tmp_path):
    bundle=os.getenv('GF2_RC14_TEST_USER_ZIP')
    package=os.getenv('GF2_RC14_TEST_STATIC_ZIP')
    if not bundle or not package:
        pytest.skip('Optional local user-owned replay')
    root=tmp_path/'data'
    try:
        result=RemoteCatalogBootstrap(root).install_offline_package(package)
        assert result.data_version=='table.1212770.2'
        reference.configure_override_root(root)
        p=reference.account_reference()
        assert len(p['weapon_models']) == 194
        assert len(p['weapon_level_rates']) == 60
        assert len(p['part_types']) == 37
        assert weapon_stats(p,10793,60)['fixed']['attack']==362
        models=index(p,'part_models')
        types=index(p,'part_types')
        weapons=index(p,'weapon_models')
        with Repository(root/'gfl2.db') as repo:
            counts=import_user_csv_bundle(repo,Path(bundle))
            assert counts['attachments_by_uid']==960
            i=ImportedEquipmentStore(repo).load()
            equipped=[a for a in i['attachments_by_uid'].values() if a['weapon_uid']]
            assert len(equipped)==200
            for a in equipped:
                weapon=i['weapons_by_uid'][str(a['weapon_uid'])]
                assert types[models[a['part_id']]['part_type_id']]['weapon_type_id']==weapons[weapon['item_id']]['weapon_type_id']
            recommendations=0
            comparisons=0
            for row in repo.rows('dolls'):
                did=row['doll_id']
                summary=contribution_summary(p,i,did,row['level'])
                assert summary['emblem']=={'attack':1,'hp':4,'defense':1}
                for code in (1,9,10,29):
                    res=suggest_parts(p,i,did,code,include_locked=True)
                    for rec in res['rows']:
                        comparisons+=1
                        if rec['gain'] is not None:
                            assert rec['gain']>=0
                            recommendations+=rec['gain']>0
            assert comparisons>100 and recommendations>0
    finally:
        reference.configure_override_root(None)
