from __future__ import annotations

import copy
import os
from pathlib import Path

import pytest

from gfl2tool import reference
from gfl2tool.services.account_reference import empty_reference
from gfl2tool.services.phenomenon_reference import (
    STAGES, LEVELS, static_phenomena, character_phenomena,
)
from gfl2tool.services.remolding_recommendation import RemoldingRecommendationService
from gfl2tool.services.optimizer import EquipmentOptimizer
from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap


def make_payload(did=1009):
    p = empty_reference()
    p.update(source_table_version='1212770',
             core_links=[{'id':did,'core_id':23}],
             cores=[{'id':23,'phenomenon_ids':list(range(1,7))}],
             phenomena=[{'id':i,'name_ko':stage,'requirements':[4,0,9,1],
                        'description_ko':'<color=#f26c1c>확인용 효과</color>'}
                        for i,stage in enumerate(STAGES,1)])
    return p


def test_complete_required_and_factor_order():
    p = make_payload()
    result = static_phenomena(p,1009)
    assert tuple(result) == STAGES
    assert tuple(row['min_level'] for row in result.values()) == LEVELS
    assert result['꽃눈']['requirements'] == {'bulwark':4,'support':9,'sentinel':1}
    assert static_phenomena(p, 9999) == {}
    for corrupt in ('missing','type','order','duplicate','empty'):
        bad=copy.deepcopy(p)
        if corrupt == 'missing': bad['phenomena'].pop()
        if corrupt == 'type': bad['phenomena'][0]['requirements']=[4,0,True,1]
        if corrupt == 'order': bad['cores'][0]['phenomenon_ids'].reverse()
        if corrupt == 'duplicate': bad['cores'][0]['phenomenon_ids'][5]=1
        if corrupt == 'empty': bad['phenomena'][0]['requirements']=[0]*4
        assert static_phenomena(bad,1009) == {}, corrupt


def test_missing_and_ambiguous_id_not_guessed():
    p=make_payload(); characters={'a':{'dollId':1009, 'nameKR':'이름'}}
    catalog={1009:{'name_ko':'이름'},1010:{'name_ko':'다른 이름'}}
    assert set(character_phenomena(p,characters,catalog)) == {'a'}
    catalog[1010]['name_ko']='이름'
    assert character_phenomena(p,characters,catalog) == {}
    assert character_phenomena(p,{'dummy_a':characters['a']},{1009:catalog[1009]}) == {}


def test_table_precedence_gate_and_legacy_fallback(monkeypatch):
    p=make_payload()
    monkeypatch.setattr(reference,'account_reference',lambda:p)
    svc=RemoldingRecommendationService()
    assert svc.phenomenon_requirements('colphne')['꽃눈']['support']==9
    monkeypatch.setattr(svc,'aggregate_factor_levels',lambda _: {'bulwark':4,'support':8,'sentinel':1})
    state=svc.phenomenon_status('colphne',[],character_level=20)
    assert state['requirements_source']=='game_table' and state['scenario_only']
    assert state['desired']['missing']['support']==1 and not state['desired']['active']
    monkeypatch.setattr(svc,'aggregate_factor_levels',lambda _: {'bulwark':4,'support':9,'sentinel':1})
    assert svc.phenomenon_status('colphne',[],character_level=20)['desired']['active']
    at_zero=svc.phenomenon_status('colphne',[],character_level=0)
    assert at_zero['highest_active'] is None and not at_zero['stages'][0]['level_met']
    assert svc.phenomenon_status('colphne',[],character_level=1)['stages'][0]['active']
    p['phenomena'].pop()
    old=RemoldingRecommendationService()
    assert old.phenomenon_requirements('colphne')['꽃눈']['support']==8
    assert old.phenomenon_source('colphne')=='legacy'


def test_real_table_and_unchanged_legacy_exporter(tmp_path):
    bundle=os.getenv('GF2_RC14_TEST_USER_ZIP')
    package=os.getenv('GF2_RC14_TEST_STATIC_ZIP')
    if not bundle or not package:
        pytest.skip('Optional local user-owned replay')
    root=tmp_path/'data'
    try:
        RemoteCatalogBootstrap(root).install_offline_package(package)
        reference.configure_override_root(root)
        payload=reference.account_reference()
        with Repository(root/'gfl2.db') as repo:
            counts=import_user_csv_bundle(repo,Path(bundle))
            opt=EquipmentOptimizer(repo)
            svc=opt.recommendation
            assert len(svc._static_phenomena)==67
            assert sum(map(len,svc._static_phenomena.values()))==402
            assert svc.phenomenon_requirements('colphne')['꽃눈']['support']==9
            for did in range(1080,1085):
                key=f'doll_{did}'
                assert len(svc.phenomenon_requirements(key))==6
                assert svc.get_character(key)['profileSource']=='role_fallback'
                assert svc.phenomenon_source(key)=='game_table'
            # Use real owned inventory, not the RAW or fabricated current equipment.
            result=opt.allocate_remoldings(['koleda','colphne'],character_level_override=20)
            uids=[p['uid'] for row in result['rows'] for p in row['pieces']]
            assert len(uids)==len(set(uids))==12
            for row in result['rows']:
                status=row['phenomenon_status']
                assert status['requirements_source']=='game_table'
                assert status['desired_stage']=='꽃눈'
                assert len(status['stages'])==6
                assert all(not s['active'] for s in status['stages'] if s['min_level']>20)
                for stage in status['stages']:
                    expected=all(status['factor_levels'].get(f,0)>=n for f,n in stage['requirements'].items())
                    assert stage['active']==(expected and stage['min_level']<=20)
            out=tmp_path/'roundtrip.zip'
            export_user_csv_bundle(repo,out)
            again=import_user_csv_bundle(repo,out)
            assert all(counts[k]==again[k] for k in ('dolls','remoldings','formations','equipment_dolls','weapons','attachments_by_uid','common_keys_by_uid','items_by_id'))
    finally:
        reference.configure_override_root(None)
