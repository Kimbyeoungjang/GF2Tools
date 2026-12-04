"""New per-topic CSV export/import; no user packets or personal data in fixtures."""
from __future__ import annotations
import csv
import io
import json
import zipfile
from pathlib import Path

import pytest

from gfl2tool.account_extension import ExtensionCollector, validate_document, NAME
from gfl2tool.account_csv import serialize, deserialize, STATUS_FILE, SECTION_FILES
from gfl2tool.services.account_captures import prepare_extension, current_capture
from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle, export_user_csv_bundle


def sample_doc():
    doc=ExtensionCollector().document()
    doc['sections']={
        'dolls': {
            'rows': {'1008': {
                'doll_id':1008,'costume_id':321,'costume_state_raw':1,
                'affinity':{'level':10,'cumulative_xp':180},
                'core':{'level':20,'model_id':1008,'remolding_slots':['123',None,None,None,None,None]},
                'fixed_key_ids_raw':[2,3], 'common_key_ids_raw':[5,5],
                'common_key_uids_raw':['71',None], 'helix_values_raw':[0,2,7],
                'expansion_key_ids_raw':[88], 'expansion_stage_raw':4,
                'bond_key_ids_raw':[55], 'bond_key_uids_raw':['92'],
                'skill_setting_raw': {'mode_raw':770,'submode_raw':5,'entries':[{'skill_id':124,'parameter_raw':0},{'skill_id':125,'parameter_raw':None}]},
            }},
            'wardrobe_11101': {'321':{'costume_id':321,'state_raw':1}}
        },
        'remoldings': {'123':{'uid':'123','model_id':321,'option_ids':[1,2,3]}},
        'support_formations': {
            'level':21, 'selected_position_raw':1, 'ammunition_ids':[6,2],
            'formations':[{'position':1,'units':[None,{'unit_id':300,'skill_id':66,'extra_ids_raw':[2,4]}],
               'attributes':{'1':{'attribute_id':1,'value':250}},
               'used_capacity':7,
               'frames':{'33':{'frame_id':33,'header_raw':[8,9],'slots':['456',None,None,None,None,None,None]}},
               'special_slots':['789',None]}]
        },
        'support_chips':{'normal':{'456':{'uid':'456','model_id':21,'attributes':[10,20,30,40,50,60]}},
                         'special':{'789':{'uid':'789','model_id':22,'current_player_amplification_level':None}}},
        'support_unit_ids':[300,301],
        'achievement_states':{'rows':{'100':{'achievement_id':100,'state_raw':1}, '101':{'achievement_id':101,'state_raw':0}},'counted_state1':1},
        'wardrobe_11627':{'321':{'costume_id':321,'state_raw':1}},
    }
    doc['status']={k:'observed' for k in doc['status']}
    validate_document(doc)
    return doc


def base_bundle(root:Path, extra=None):
    root.mkdir(parents=True,exist_ok=True)
    for name,cols,items in [
       ('dolls.csv',['doll_id','level','rank'],[[1008,60,6]]),
       ('remoldings.csv',['uid','stat1','stat2','stat3'],[['U123','','','']]),
       ('formations.csv',['formation_name','position','doll_id','doll_name'],[]),
    ]:
        with (root/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(cols);w.writerows(items)
    for name,data in (extra or {}).items():
        (root/name).write_bytes(data)
    (root/'manifest.json').write_text(json.dumps({'schema_id':'gfl2-user-csv-backup','schema_version':1,'export_reason':'login_sync'}),encoding='utf-8')
    target=root.with_suffix('.zip')
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for f in root.iterdir():z.write(f,f.name)
    return target


def test_all_categories_roundtrip_and_utf8_bom():
    original=sample_doc()
    out=serialize(original)
    assert len(out)==21
    assert all(blob.startswith(b'\xef\xbb\xbf') for blob in out.values())
    assert set(out)=={STATUS_FILE}|{name for group in SECTION_FILES.values() for name in group}
    assert deserialize(out,doll_ids=['1008'],remolding_uids=['123'])==original
    assert NAME not in out


def test_explicit_unknown_vs_empty():
    doc=ExtensionCollector().document()
    assert serialize(doc)=={}
    doc['status']['support_unit_ids']='observed'
    doc['sections']['support_unit_ids']=[]
    out=serialize(doc)
    assert out[STATUS_FILE]
    assert deserialize(out)==doc
    doc['status']['support_unit_ids']='missing'
    doc['sections'].pop('support_unit_ids')
    assert serialize(doc)=={}


def test_per_topic_import_db_export_and_legacy_csv(tmp_path):
    old=base_bundle(tmp_path/'old')
    new=base_bundle(tmp_path/'new',serialize(sample_doc()))
    with Repository(tmp_path/'user.db') as repo:
        assert import_user_csv_bundle(repo,old)['dolls']==1
        assert not current_capture(repo)['document']['sections']
        assert import_user_csv_bundle(repo,new)['remoldings']==1
        assert current_capture(repo)['document']==sample_doc()
        export=export_user_csv_bundle(repo,tmp_path/'exported.zip')
        with zipfile.ZipFile(export) as z:
            names=set(z.namelist())
            assert STATUS_FILE in names and NAME not in names
            assert 'dolls.csv' in names and 'equipment_user.json' not in names
            assert z.read('doll_progress.csv').startswith(b'\xef\xbb\xbf')
        with Repository(tmp_path/'another.db') as target:
            import_user_csv_bundle(target,export)
            assert current_capture(target)['document']==sample_doc()
    with Repository(tmp_path/'user.db') as repo:
        assert len(repo.rows('account_captures'))==2


def test_missing_necessary_file_fails_without_changing_database(tmp_path):
    files=serialize(sample_doc());files.pop('support_chips.csv')
    bundle=base_bundle(tmp_path/'corrupt',files)
    with Repository(tmp_path/'user.db') as repo:
        with pytest.raises(ValueError, match='dataset CSV set mismatch'):
            import_user_csv_bundle(repo,bundle)
        assert repo.rows('dolls')==[]
        assert repo.rows('account_captures')==[]


def test_orphan_slot_and_wrong_header_rejected():
    files=serialize(sample_doc())
    files['doll_core_slots.csv']+=b'999,1,123\n'
    with pytest.raises(ValueError):deserialize(files)
    files=serialize(sample_doc())
    files['support_frames.csv']=files['support_frames.csv'].replace(b'header_1',b'header_x')
    with pytest.raises(ValueError,match='header mismatch'):deserialize(files)


def test_conflicting_extension_forms_rejected(tmp_path):
    files=serialize(sample_doc())
    files[NAME]=json.dumps(sample_doc()).encode('utf-8')
    archive=base_bundle(tmp_path/'both',files)
    with Repository(tmp_path/'user.db') as repo:
        with pytest.raises(ValueError,match='동시에'):
            import_user_csv_bundle(repo,archive)
        assert repo.rows('dolls')==[]


def test_old_json_import_exports_as_split_csv(tmp_path):
    old=base_bundle(tmp_path/'old_json',{NAME:json.dumps(sample_doc()).encode('utf-8')})
    with Repository(tmp_path/'user.db') as repo:
        import_user_csv_bundle(repo,old)
        assert current_capture(repo)['document']==sample_doc()
        export=export_user_csv_bundle(repo,tmp_path/'converted.zip')
        with zipfile.ZipFile(export) as z:
            assert STATUS_FILE in z.namelist() and NAME not in z.namelist()


def test_old_csv_ignore_no_capture(tmp_path):
    old=base_bundle(tmp_path/'old')
    with Repository(tmp_path/'u.db') as repo:
        import_user_csv_bundle(repo,old)
        export=export_user_csv_bundle(repo,tmp_path/'round.zip')
        with zipfile.ZipFile(export) as z:
            assert STATUS_FILE not in z.namelist()
            assert 'dolls.csv' in z.namelist()


def test_manifest_declared_but_file_missing_rejected(tmp_path):
    """Do not silently lose every new file when a ZIP was damaged in transit."""
    files=serialize(sample_doc())
    archive=base_bundle(tmp_path/'normal',files)
    path=tmp_path/'damaged.zip'
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(path,'w') as target:
        manifest=json.loads(source.read('manifest.json'))
        manifest['account_csv_schema']=1
        manifest['account_csv_files']=sorted(files)
        for member in source.infolist():
            if member.filename=='account_status.csv':
                continue
            target.writestr(member,json.dumps(manifest) if member.filename=='manifest.json' else source.read(member))
    with Repository(tmp_path/'u.db') as repo:
        with pytest.raises(ValueError,match='계정 CSV 목록'):
            import_user_csv_bundle(repo,path)
        assert repo.rows('account_captures')==[]


def test_manifest_rejects_unsupported_category_version(tmp_path):
    files=serialize(sample_doc())
    archive=base_bundle(tmp_path/'original',files)
    path=tmp_path/'version.zip'
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(path,'w') as target:
        manifest=json.loads(source.read('manifest.json'))
        manifest['account_csv_schema']=99
        manifest['account_csv_files']=sorted(files)
        for member in source.infolist():
            target.writestr(member,json.dumps(manifest) if member.filename=='manifest.json' else source.read(member))
    with Repository(tmp_path/'u.db') as repo:
        with pytest.raises(ValueError,match='형식 버전'):
            import_user_csv_bundle(repo,path)
        assert repo.rows('dolls')==[]


def test_status_schema_version_is_validated():
    files=serialize(sample_doc())
    files[STATUS_FILE]=files[STATUS_FILE].replace(b'1,dolls,observed',b'2,dolls,observed')
    with pytest.raises(ValueError,match='schema version'):
        deserialize(files)


def test_core_capture_queries_reuse_one_snapshot(tmp_path):
    archive = base_bundle(tmp_path/'new', serialize(sample_doc()))
    with Repository(tmp_path/'user.db') as repo:
        import_user_csv_bundle(repo, archive)
        statements = []
        repo.con.set_trace_callback(statements.append)
        try:
            assert current_capture(repo)['document'] == sample_doc()
        finally:
            repo.con.set_trace_callback(None)
        selects = [sql for sql in statements if sql.upper().startswith('SELECT')]
        assert len(selects) == 3
        assert statements[0] == 'BEGIN' and statements[-1] == 'ROLLBACK'
