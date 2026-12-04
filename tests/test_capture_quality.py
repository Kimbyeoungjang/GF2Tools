"""RC54 optional-domain coverage audit, no account ID or raw payload handling."""
from pathlib import Path
import importlib.util
import io
import json
import zipfile
import pytest

TOOL = Path(__file__).resolve().parents[1] / 'tools' / 'audit_account_extension.py'
spec = importlib.util.spec_from_file_location('audit_account_extension', TOOL)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def make_zip(path, status=None, csv_status=None):
    with zipfile.ZipFile(path,'w') as z:
        data={'schema_id':'gfl2-user-csv-backup','schema_version':1}
        if status is not None:
            data['account_extension_status']=status
        z.writestr('manifest.json',json.dumps(data))
        if csv_status is not None:
            z.writestr('account_status.csv','format_version,section,status\n' +
                       ''.join(f'1,{section},{st}\n' for section,st in csv_status.items()))


def test_new_manifest_distinguishes_missing_from_empty(tmp_path):
    f=tmp_path/'backup.zip'
    statuses=dict.fromkeys(module.DOMAINS,'observed')
    statuses['wardrobe_11627']='missing'
    make_zip(f,statuses)
    info=module.inspect_archive(f)
    assert info=={'schema':'extension-v1','coverage':'6/7','missing':['wardrobe_11627'],'invalid':[]}


def test_legacy_csv_status_can_be_read_without_uid(tmp_path):
    f=tmp_path/'backup.zip'; statuses=dict.fromkeys(module.DOMAINS,'observed')
    statuses['support_chips']='invalid'
    make_zip(f,csv_status=statuses)
    r=module.inspect_archive(f)
    assert r['invalid']==['support_chips'] and r['coverage']=='6/7'


def test_no_extension_yields_unknown_not_empty(tmp_path):
    f=tmp_path/'backup.zip';make_zip(f)
    assert module.inspect_archive(f)['coverage']=='unknown'


def test_duplicate_or_bad_domain_rejected(tmp_path):
    f=tmp_path/'bad.zip'
    make_zip(f,{'wardrobe_11627':'observed'})
    with pytest.raises(ValueError,match='계약'):
        module.inspect_archive(f)
    make_zip(f,csv_status=dict.fromkeys(module.DOMAINS,'implausible'))
    with pytest.raises(ValueError,match='계약'):
        module.inspect_archive(f)


def test_zip_duplicate_rejected(tmp_path):
    f=tmp_path/'bad.zip'
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        with zipfile.ZipFile(f,'w') as z:
            z.writestr('manifest.json','{}'); z.writestr('manifest.json','{}')
    with pytest.raises(ValueError,match='중복'):
        module.inspect_archive(f)
