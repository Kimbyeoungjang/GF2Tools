"""RC31 coordinated read-only formation preview and physical UID audit."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from gfl2tool.services.integrated_formation import (
    _audit_unique, _virtual_key_assignments, preview_formation, report_text,
)


def _scenario():
    from gfl2tool.services.account_reference import empty_reference
    p = empty_reference()
    p.update(source_table_version='1212770',
             doll_base_properties=[{'id':i,'property_raw':{'2':100,'3':100,'5':100}}
                                   for i in (1,2)],
             doll_level_rates=[{'id':60,'property_raw':{'2':1000,'3':1000,'5':1000}}],
             weapon_models=[{'id':123,'weapon_type_id':4,'property_raw':{'2':100}}],
             weapon_level_rates=[{'id':60,'property_raw':{'2':1000,'3':1000,'5':1000}}],
             part_models=[{'id':11,'part_type_id':1}],
             part_types=[{'id':1,'slot_type_raw':1,'weapon_type_id':4}],
             common_key_properties=[{'id':9101,'property_raw':{'29':10}},
                                    {'id':9102,'property_raw':{'29':40}}])
    def part(flat, owner=0):
        return {'part_id':11,'weapon_uid':owner,'state_raw':0,'effect_id':0,
                'packed_stats':256+flat,'packed_calibration':0}
    i = {'dolls': {'1':{'weapon_uid':81,'common_key_uids':['k_old']},
                   '2':{'weapon_uid':82,'common_key_uids':[]}},
         'weapons_by_uid': {'81':{'item_id':123,'level':60,'equipped_doll_id':1},
                            '82':{'item_id':123,'level':60,'equipped_doll_id':2}},
         'attachments_by_uid': {'a':part(10,81),'b':part(1,82),'c':part(30)},
         'common_keys_by_uid': {'k_old':{'key_id':9101}, 'k_new':{'key_id':9102}}}
    plan = {'id':5, 'name':'가상 제대', 'members':[
        {'position':1,'doll_id':1,'doll_name':'인형1', 'remolding_uids':[]},
        {'position':2,'doll_id':2,'doll_name':'인형2', 'remolding_uids':[]}]}
    repo = SimpleNamespace(path=Path('/tmp/fake.db'), rows=lambda table: (
        [{'doll_id':1,'level':60}, {'doll_id':2,'level':60}] if table=='dolls'
        else [{'uid':'r1'}, {'uid':'r2'}] if table=='remoldings' else []))
    class FakeOptimizer:
        def __init__(self, repo): pass
        def character_key_for_doll(self, did): return f'char{did}'
        def optimize_formation(self, *args, **kwargs):
            return {'members': {1:{'doll_id':1,'remolding_uids':['r1']},
                                2:{'doll_id':2,'remolding_uids':['r2']}},
                    'changes':[], 'solver':{'backend':'heuristic'}}
    return p, i, plan, repo, FakeOptimizer


def _preview(*, couple=False):
    p, i, plan, repo, optimizer = _scenario()
    original = deepcopy(i)
    with patch('gfl2tool.services.integrated_formation.FormationService') as forms, \
         patch('gfl2tool.services.integrated_formation.EquipmentOptimizer', optimizer), \
         patch('gfl2tool.services.integrated_formation.expand_linked_owned_doll_rows', side_effect=lambda rows:rows):
        forms.return_value.get.return_value=plan
        r=preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
                            assume_key_to_part=couple)
    assert i == original
    return r


def test_independent_read_only_three_resource_result():
    r=_preview()
    assert r['order']==[1,2]
    assert r['keys']['changed']==1 and r['parts']['changed']==2
    assert r['audit']=={'key_uids':1,'part_uids':2,'remolding_uids':2,
                        'distinct_within_each_category':True,'not_written_to_account':True,
                        'ownership_replay':{'keys_checked':1,'part_slots_checked':2}}
    assert '키 · 교체 제안' in report_text(r)
    assert '리몰딩' in report_text(r)
    assert '합산하지 않습니다' in report_text(r)


def test_key_coupling_is_explicit_and_changes_provisional_parts_baseline():
    a=_preview(couple=False)
    b=_preview(couple=True)
    assert b['assumptions']['assume_key_to_part']
    assert a['keys']['rows'][0]['new_uids']==b['keys']['rows'][0]['new_uids']
    assert b['parts']['rows'][0]['before']>a['parts']['rows'][0]['before']
    assert any('추천 키를 가상 착용' in s for s in b['warnings'])


def test_duplicate_remolding_or_missing_physical_uid_rejected():
    _, i, plan, _, _ = _scenario()
    keys={'rows':[{'new_uids':['k_new']}], 'skipped':[], 'reason':''}
    parts={'rows':[{'rows':[{'new_uid':'c'}]}], 'skipped':[], 'reason':''}
    with pytest.raises(ValueError,match='리몰딩'):
        _audit_unique(i,keys,parts,{'members':{
            1:{'remolding_uids':['r1']},2:{'remolding_uids':['r1']}}},plan)
    with pytest.raises(ValueError,match='파츠'):
        _audit_unique(i,keys,{'rows':[{'rows':[{'new_uid':'missing'}]}]},
                      {'members':{}},plan)


def test_virtual_projection_is_copy_on_write():
    _,i,_,_,_=_scenario()
    original=deepcopy(i)
    projected=_virtual_key_assignments(i,{'rows':[{'doll_id':1,'new_uids':['k_new']}]})
    assert projected['dolls']['1']['common_key_uids']==['k_new']
    assert projected['dolls']['2'] is i['dolls']['2']
    assert i==original


def test_unknown_settings_fail_closed():
    p,i,plan,repo,opt=_scenario()
    with pytest.raises(ValueError,match='제대 계획 ID'):
        preview_formation(repo,p,i,0)
    with pytest.raises(ValueError,match='평가 기준'):
        preview_formation(repo,p,i,5,part_objective=999)


def test_real_rc31_read_only_replay_when_supplied(tmp_path):
    """Replay a user's exporter ZIP without ever placing it in the release."""
    import os
    user_zip = os.getenv('GF2_RC31_USER_ZIP')
    static_zip = os.getenv('GF2_RC31_STATIC_ZIP')
    if not user_zip or not static_zip:
        pytest.skip('Optional verified account and static data replay')
    from gfl2tool import reference
    from gfl2tool.repository import Repository
    from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
    from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle
    from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
    from gfl2tool.services.formations import FormationService
    from gfl2tool.services.optimizer import EquipmentOptimizer
    from gfl2tool.services.equipment_planner import equipped_weapon, weapon_parts

    root = tmp_path / 'profile'
    RemoteCatalogBootstrap(root).install_offline_package(static_zip)
    reference.configure_override_root(root)
    try:
        with Repository(root / 'account.db') as repo:
            counts = import_user_csv_bundle(repo, Path(user_zip))
            imported = ImportedEquipmentStore(repo).load()
            before = deepcopy(imported)
            optimizer = EquipmentOptimizer(repo)
            members = []
            for row in repo.rows('dolls'):
                did = row['doll_id']
                weapon_id, weapon = equipped_weapon(imported, did)
                if weapon and weapon_parts(imported, weapon_id) and optimizer.character_key_for_doll(did):
                    members.append(did)
                if len(members) >= 4:
                    break
            assert len(members) == 4
            formations = FormationService(repo)
            plan_id = formations.create('RC31 검증 제대')
            for position, did in enumerate(members, 1):
                formations.set_member(plan_id, position, did)
            starting = repo.state_token()
            p = reference.account_reference()
            for assume in (False, True):
                progress_events = []
                result = preview_formation(repo, p, imported, plan_id,
                                           assume_key_to_part=assume,
                                           on_progress=progress_events.append)
                assert [e['stage'] for e in progress_events if e.get('detail') == '추천 UID 검증'] == ['검증', '검증']
                assert progress_events[-1]['stage_index'] == 4
                assert any(e['stage'] == '리몰딩' and 'work_total' in e for e in progress_events)
                assert len(result['order']) == 4
                assert len(result['parts']['rows']) == 4
                assert len(result['remoldings']['members']) == 4
                assert result['audit']['remolding_uids'] > 0
                assert result['audit']['distinct_within_each_category']
                assert '주의:' in report_text(result)
                from gfl2tool.services.integrated_formation_export import format_csv, format_markdown
                assert '읽기 전용' in format_csv(result)
                assert '게임 장착' in format_markdown(result)
                assert repo.state_token() == starting
                assert imported == before
            exported = tmp_path / 'after.zip'
            export_user_csv_bundle(repo, exported)
            counts_after = import_user_csv_bundle(repo, exported)
            assert all(counts[k] == counts_after[k] for k in (
                'dolls', 'weapons', 'attachments_by_uid', 'remoldings',
                'common_keys_by_uid', 'items_by_id'))
    finally:
        reference.configure_override_root(None)
