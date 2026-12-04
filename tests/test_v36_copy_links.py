"""Synthetic V36 contract, migration and snapshot comparison regression."""
import csv
import hashlib
import io
import json
import zipfile

import pytest
from gf2_account_import.common_key_copy_links import FILE, HEADERS, validate_rows
from gfl2tool.repository import Repository
from gfl2tool.services import data_exchange, account_v35
from gfl2tool.services.account_snapshot_diff import compare_user_csv_bundles
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
from test_v35_synthetic_integration import synthetic_bundle


def upgrade(old, target, *, invalid=False):
    with zipfile.ZipFile(old) as z:
        files = {n:z.read(n) for n in z.namelist()}
    manifest = json.loads(files['manifest.json'])
    manifest['account_data_contract'] = 36
    text = io.StringIO(newline='')
    writer = csv.DictWriter(text, HEADERS)
    writer.writeheader()
    writer.writerow(dict(uid='301', field6_status='observed' if invalid else 'field_absent',copy_uids='301' if invalid else ''))
    raw = text.getvalue().encode('utf-8-sig')
    files[FILE] = raw
    manifest['datasets'][FILE] = dict(present=True,role='account_data',status='observed_projection',columns=HEADERS,primary_key=['uid'],rows=1,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
    files['manifest.json'] = json.dumps(manifest).encode()
    with zipfile.ZipFile(target,'w') as z:
        for n,data in files.items(): z.writestr(n,data)
    return target


def test_v36_migration_and_comparison(tmp_path):
    old=synthetic_bundle(tmp_path/'old')
    new=upgrade(old,tmp_path/'new.zip')
    comparison=compare_user_csv_bundles(old,new)
    row=next(x for x in comparison['extended']['files'] if x['file']==FILE)
    assert not row['comparable'] and row['before'] is None and row['after']==1
    with Repository(tmp_path/'db'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo,old)
        assert account_v35.read_saved_v35(repo)['common_key_copy_links'] is None
        data_exchange.import_user_csv_bundle(repo,new)
        keys=ImportedEquipmentStore(repo).load()['common_keys_by_uid']
        assert keys['301']['copy_observation']['observed_copy_count'] is None
        assert account_v35.read_saved_v35(repo)['common_key_copy_links']['301']['field6_status']=='field_absent'
        with pytest.raises(ValueError):
            data_exchange.import_user_csv_bundle(repo,upgrade(old,tmp_path/'invalid.zip',invalid=True))
        assert ImportedEquipmentStore(repo).load()['common_keys_by_uid']==keys


def test_observed_link_only():
    keys=[dict(uid='1',key_id='10'),dict(uid='2',key_id='10')]
    rows=[dict(uid='1',field6_status='observed',copy_uids='2'),dict(uid='2',field6_status='field_absent',copy_uids='')]
    result=validate_rows(rows,keys)
    assert result['1']['observed_copy_count']==1
    assert result['2']['original_uid']=='1'
    assert result['2']['observed_copy_count'] is None
