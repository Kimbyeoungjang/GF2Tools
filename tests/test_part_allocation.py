from decimal import Decimal
import copy
import itertools
import os
from pathlib import Path

import pytest
from gfl2tool import reference
from gfl2tool.repository import Repository
from gfl2tool.services.account_reference import empty_reference
from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
from gfl2tool.services.part_allocation import allocate_parts, ATTACK_ESTIMATE
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
from gfl2tool.services.dolls import expand_linked_owned_doll_rows


def fixture():
    p = empty_reference()
    p.update(source_table_version='1212770',
             doll_base_properties=[{'id':i,'property_raw':{'2':100,'3':100,'5':100}} for i in (1,2,3)],
             doll_level_rates=[{'id':60,'property_raw':{'2':1000,'3':1000,'5':1000}}],
             weapon_models=[{'id':123,'weapon_type_id':4,'property_raw':{'2':100}}],
             weapon_level_rates=[{'id':60,'property_raw':{'2':1000,'3':1000,'5':1000}}],
             part_models=[{'id':11,'part_type_id':1},{'id':12,'part_type_id':2}],
             part_types=[{'id':1,'slot_type_raw':1,'weapon_type_id':4},{'id':2,'slot_type_raw':2,'weapon_type_id':4}],
             core_links=[{'id':1,'core_id':1}], cores=[{'id':1,'attack':200,'hp':0,'defense':0}],
             core_levels=[{'id':1,'attack_per_mille':1000,'hp_per_mille':1000,'defense_per_mille':1000}])
    def part(flat, ratio, owner=0, model=11, cal=0, state=0, effect=0):
        return {'part_id':model,'weapon_uid':owner,'state_raw':state,'effect_id':effect,
                'packed_stats': ((29*256+ratio)<<16 if ratio else 0) + (256+flat if flat else 0),
                'packed_calibration':cal}
    i={'dolls':{str(d):{'weapon_uid':80+d} for d in (1,2,3)},
       'weapons_by_uid':{str(80+d):{'item_id':123,'level':60,'equipped_doll_id':d} for d in (1,2,3)},
       'attachments_by_uid':{'a':part(20,0,81),'b':part(1,0,82),'outside':part(200,0,83),
                             'c':part(40,0),'d':part(0,200),'e':part(250,0,cal=100),
                             'locked':part(200,0,state=1),'uncertain':part(230,0,state=3),
                             'other_effect':part(240,0,effect=2)}}
    return p,i,part


def test_nonlinear_formula_and_context_change():
    p,i,_=fixture()
    # 200 base, 20% adds 40 (tie, select deterministic), raise baseline to 400
    # so percent becomes more valuable than 40 flat.
    i['attachments_by_uid']['d']['packed_stats']=(29*256+190)<<16
    before=allocate_parts(p,i,[(1,60)],include_locked=False)['rows'][0]
    assert before['rows'][0]['new_uid']=='c' and before['after']==240
    after=allocate_parts(p,i,[(1,60)],include_locked=False,contexts={1:{'core_level':1}})['rows'][0]
    assert after['rows'][0]['new_uid']=='d' and after['after']==476
    assert after['tradeoff'] and after['gain']==56
    assert allocate_parts(p,i,[(1,60)],include_locked=False,contexts={1:{'additional_fixed':200}})['rows'][0]['after']==476


def test_priority_release_and_no_outside_stealing():
    p,i,_=fixture()
    original=copy.deepcopy(i)
    # Fixed objective: c goes to first doll, its old a can be reused by second.
    r=allocate_parts(p,i,[(1,60),(2,60),(1,60)],objective=1,include_locked=False)
    assert [row['rows'][0]['new_uid'] for row in r['rows']]==['c','a']
    assert r['changed']==2 and i==original
    reverse=allocate_parts(p,i,[(2,60),(1,60)],objective=1,include_locked=False)
    assert [row['rows'][0]['new_uid'] for row in reverse['rows']]==['c','a']
    no_reuse=allocate_parts(p,i,[(1,60),(2,60)],objective=1,include_locked=False,reuse_released=False)
    assert [row['rows'][0]['new_uid'] for row in no_reuse['rows']]==['c','b']


def test_unknown_current_and_locked_state():
    p,i,_=fixture()
    i['attachments_by_uid']['a']['packed_calibration']=100
    r=allocate_parts(p,i,[(1,60),(2,60)])
    assert [row['doll_id'] for row in r['skipped']] == [1]
    assert r['rows'][0]['doll_id'] == 2 and r['rows'][0]['rows'][0]['new_uid']=='locked'
    linear = allocate_parts(p,i,[(1,60)],objective=1)['rows'][0]
    assert linear['frozen_slots']==1 and linear['rows'][0]['new_uid']=='a'
    r=allocate_parts(p,i,[(2,60)],include_unknown_state=True)
    assert r['rows'][0]['rows'][0]['new_uid']=='uncertain'
    r=allocate_parts(p,i,[(2,60)],include_other_models=True)
    assert r['rows'][0]['rows'][0]['new_uid']=='other_effect'
    assert not r['rows'][0]['rows'][0]['same_model_effect']


def test_combined_two_slots_matches_exhaustive():
    p,i,part=fixture()
    i['attachments_by_uid'].update({'old2':part(0,50,81,12),'x':part(40,0,model=12),'y':part(0,200,model=12)})
    r=allocate_parts(p,i,[(1,60)],include_locked=False)['rows'][0]
    best=max((Decimal(200+a+c)*(1+Decimal(b+d)/100) for (a,b),(c,d) in itertools.product([(20,0),(40,0),(0,20)],[(0,5),(40,0),(0,20)])))
    assert r['after']==best
    assert len({row['new_uid'] for row in r['rows']})==2


def test_missing_old_api_or_invalid_context():
    p,i,_=fixture()
    assert allocate_parts(empty_reference(),i,[(1,60)])['reason']
    assert allocate_parts(p,i,[(1,60)],contexts={1:{'additional_fixed':'NaN'}})['skipped']
    assert allocate_parts(p,i,[(1,60)],contexts={1:{'core_level':60}})['skipped']
    assert allocate_parts(p,i,[(1,60)],contexts={1:{'additional_percent':-101}})['skipped']
    with pytest.raises(ValueError):
        allocate_parts(p,i,[(1,60)],objective=999)


def test_real_existing_exporter(tmp_path):
    bundle=os.getenv('GF2_RC14_TEST_USER_ZIP')
    package=os.getenv('GF2_RC14_TEST_STATIC_ZIP')
    if not bundle or not package:
        pytest.skip('Optional user-owned replay')
    root=tmp_path/'data'
    try:
        RemoteCatalogBootstrap(root).install_offline_package(package)
        reference.configure_override_root(root)
        with Repository(root/'gfl2.db') as repo:
            counts=import_user_csv_bundle(repo,Path(bundle))
            i=ImportedEquipmentStore(repo).load()
            original=copy.deepcopy(i)
            owned=[(r['doll_id'],r['level']) for r in expand_linked_owned_doll_rows(repo.rows('dolls'))]
            p=reference.account_reference()
            for objective in (ATTACK_ESTIMATE,1,9,10,29):
                r=allocate_parts(p,i,owned,objective=objective)
                assert len(r['rows'])+len(r['skipped'])==len(owned)
                assert all(row['gain']>=0 for row in r['rows'])
                uids=[slot['new_uid'] for row in r['rows'] for slot in row['rows']]
                assert len(uids)==len(set(uids))
                assert r['changed']>0
                assert i==original
            out=tmp_path/'roundtrip.zip'
            export_user_csv_bundle(repo,out)
            again=import_user_csv_bundle(repo,out)
            assert all(counts[k]==again[k] for k in ('dolls','remoldings','formations','equipment_dolls','weapons','attachments_by_uid','common_keys_by_uid','items_by_id'))
    finally:
        reference.configure_override_root(None)


def test_promotion_stage_hypothesis_validates_caps_and_does_not_use_rank():
    from gfl2tool.services.account_reference import promotion_stats
    p,i,_=fixture()
    p['doll_base_properties'][0]['class_group_id']=1
    p['doll_class_stages']=[{'id':k,'class_group_id':1,'stage':k,'level_cap':cap,
                             'property_id':99999999 if k==1 else 100+k,
                             'property_raw':{} if k==1 else {'2':k*10,'3':k*20,'5':k*5}}
                            for k,cap in enumerate((20,30,40,50,60),1)]
    assert promotion_stats(p,1,20,-1)['stage']==1
    assert promotion_stats(p,1,21,-1)['stage']==2
    assert promotion_stats(p,1,40,-1)['fixed']['attack']==50
    assert promotion_stats(p,1,40,4)['fixed']['attack']==90
    assert promotion_stats(p,1,60,4) is None
    assert promotion_stats(p,1,60,-1)['fixed']['attack']==140
    baseline=allocate_parts(p,i,[(1,60)],include_locked=False)
    assumed=allocate_parts(p,i,[(1,60)],include_locked=False,contexts={1:{'promotion_stage':-1}})
    assert assumed['rows'][0]['before']-baseline['rows'][0]['before']==140
    p['doll_class_stages'][4]['property_raw'].pop('2')
    assert promotion_stats(p,1,60,-1) is None


def test_r3_real_promotion_optional(tmp_path):
    from gfl2tool.services.account_reference import promotion_stats
    path=os.getenv('GF2_RC17_TEST_STATIC_ZIP')
    bundle=os.getenv('GF2_RC14_TEST_USER_ZIP')
    if not path or not bundle:
        pytest.skip('Optional R3 replay')
    root=tmp_path/'data'
    try:
        result=RemoteCatalogBootstrap(root).install_offline_package(path)
        assert result.data_version=='table.1212770.3'
        reference.configure_override_root(root)
        p=reference.account_reference()
        assert len(p['doll_class_stages'])==340
        assert all(promotion_stats(p,row['id'],60,-1) for row in p['doll_base_properties'])
        with Repository(root/'gfl2.db') as repo:
            import_user_csv_bundle(repo,Path(bundle))
            i=ImportedEquipmentStore(repo).load()
            owned=[(r['doll_id'],r['level']) for r in expand_linked_owned_doll_rows(repo.rows('dolls'))]
            r=allocate_parts(p,i,owned,contexts={did:{'promotion_stage':-1} for did,_ in owned})
            assert len(r['rows'])==51
            assert all(row['gain']>=0 and row['promotion_stage']==-1 for row in r['rows'])
            assert len({s['new_uid'] for row in r['rows'] for s in row['rows']})==200
    finally:
        reference.configure_override_root(None)
