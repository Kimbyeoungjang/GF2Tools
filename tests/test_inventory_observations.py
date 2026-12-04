"""Synthetic observations plus optional private full-account regression."""
import os
from pathlib import Path
import pytest
from gfl2tool.services.inventory_observations import (
    AccountInventoryObservations, affix_display, attachment_display, weapon_rank, weapon_owner,
)


def test_affix_units_and_missing_calibration():
    row = {'stat_code':'30','stat_unit_candidate':'percentage_points','base_stat_milli_candidate':'3800',
           'amplification_percent_candidate':'200','amplified_stat_milli_candidate':'11400'}
    result = affix_display(row)
    assert result['name'] == '체력 보너스'
    assert result['base'] == '3.8% (후보)'
    assert result['calibration'] == '200% (후보)'
    assert result['final'] == '11.4% (후보)'
    missing = affix_display({**row,'amplification_percent_candidate':'','amplified_stat_milli_candidate':''})
    assert missing['calibration'] == missing['final'] == '미확인'
    assert '기본 3.8%' in missing['summary']
    assert affix_display({**row,'stat_unit_candidate':'unknown'})['base'] == '미확인'


def test_attachment_zero_not_missing_and_no_fake_upgrade():
    assert attachment_display({'upgrade_level_candidate':'0'})['level'] == '미확인'
    assert attachment_display({'upgrade_level_candidate':'16'})['level'] == '미확인'
    assert attachment_display({})['level'] == '미확인'
    assert affix_display({'stat_code':'1','stat_unit_candidate':'flat','base_stat_milli_candidate':'24000'})['base'] == '24 (후보)'


def test_weapon_owner_no_legacy_fallback_for_unobserved_modern_link():
    assert weapon_owner({'owner_reference_status':'no_link_observed'},42) == (0,'장착 연결 미관측')
    assert weapon_owner({'owner_reference_status':'owner_outside_owned_dolls','equipped_doll_id':43},42)[0] == 0
    assert weapon_owner({'owner_reference_status':'verified','equipped_doll_id':43},42) == (43,'')
    assert weapon_owner({},42) == (42,'')
    assert weapon_rank({'rank':'0','rank_reference_status':'field_absent'}) == '미확인'
    assert weapon_rank({'rank':0}) == '0'


def test_independent_observation_missing_and_explicit_zero():
    s = {'rows':{'dolls.csv':[{'doll_id':'1','level':'20','rank':'0','rank_reference_status':'field_absent'}],
                 'doll_progress.csv':[{'doll_id':'1','affinity_present':'1','affinity_level':'0','affinity_cumulative_xp':'0','core_present':'0'}],
                 'doll_key_values.csv':[{'doll_id':'1','kind':'fixed_keys','position':'1','value':'0'},
                                        {'doll_id':'1','kind':'fixed_keys','position':'2','value':'123'}]},'panel':{}}
    index = AccountInventoryObservations(s)
    assert index.doll(2) is None
    sections = index.doll(1,name_for=lambda k,m:f'{k}-{m}')
    growth = dict(sections['성장'])
    assert growth['돌파']=='미확인' and growth['결합도 Lv']=='0'
    assert growth['리몰딩 코어 Lv']=='미수집'
    assert growth['뉴럴 헬릭스']=='미수집'
    assert dict(sections['키·스킬']) == {'고유키 1':'0 (빈 참조)','고유키 2':'fixed_keys-123'}


def test_actual_account_all_doll_details(tmp_path):
    raw = os.environ.get('GF2_V35_TEST_ZIP')
    if not raw: pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.account_v35 import read_saved_v35
    with Repository(tmp_path/'db.sqlite') as repo:
        import_user_csv_bundle(repo,Path(raw))
        session = read_saved_v35(repo)
        idx = AccountInventoryObservations(session)
        for doll in session['rows']['dolls.csv']:
            detail = idx.doll(int(doll['doll_id']))
            assert detail is not None and set(detail)=={'성장','장비','키·스킬'}
            if doll['rank_reference_status']!='catalog_consistent':
                assert dict(detail['성장'])['돌파']=='미확인'
        from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
        rows = ImportedEquipmentStore(repo).load()['attachments_by_uid']
        for row in rows.values():
            detail = attachment_display(row)
            assert detail['options']
            assert len(row['normalized_affixes']) == int(row['affix_count'])


def test_common_key_evolution_status_and_no_assumed_percentage():
    from gfl2tool.services.inventory_observations import common_key_evolution
    assert common_key_evolution({'evolution_observation_status':'field_absent'}) == '미수집'
    assert common_key_evolution({'evolution_observation_status':'explicit_zero'}) == '0 관측 · 의미 미확인'
    assert common_key_evolution({'evolution_observation_status':'structure_candidate', 'evolution_stat_code_1':'29', 'evolution_stage_candidate_1':'10'}) == '공격 보너스 10단계 (후보)'
