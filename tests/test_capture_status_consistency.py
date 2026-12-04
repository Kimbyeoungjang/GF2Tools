"""Compare status sidecar with manifest, including incompatible/corrupt backups."""
from __future__ import annotations

import csv
import io
import json
import zipfile
import pytest
from tools.audit_account_extension import DOMAINS, inspect_archive


def make_archive(tmp_path, *, status_manifest=None, status_sidecar=None):
    path = tmp_path/'backup.zip'
    manifest = {'schema_id':'gfl2-user-csv-backup'}
    if status_manifest is not None:
        manifest['account_extension_status'] = status_manifest
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('manifest.json',json.dumps(manifest))
        if status_sidecar is not None:
            buf=io.StringIO()
            writer=csv.writer(buf)
            writer.writerow(['format_version','section','status'])
            for name, value in status_sidecar.items():
                writer.writerow([1,name,value])
            z.writestr('account_status.csv',buf.getvalue())
    return path


def test_rejects_manifest_and_status_sidecar_conflict(tmp_path):
    a=dict.fromkeys(DOMAINS,'observed')
    b=dict(a)
    b['wardrobe_11627']='missing'
    with pytest.raises(ValueError,match='상태 불일치'):
        inspect_archive(make_archive(tmp_path,status_manifest=a,status_sidecar=b))


def test_accepts_matching_status_sources(tmp_path):
    a=dict.fromkeys(DOMAINS,'observed')
    result=inspect_archive(make_archive(tmp_path,status_manifest=a,status_sidecar=a))
    assert result['coverage']=='7/7' and result['missing']==[]


def test_legacy_status_sidecar_without_manifest_status(tmp_path):
    a=dict.fromkeys(DOMAINS,'missing')
    result=inspect_archive(make_archive(tmp_path,status_sidecar=a))
    assert result['coverage']=='0/7'


def test_rejects_duplicate_status_sidecar_rows(tmp_path):
    a=dict.fromkeys(DOMAINS,'observed')
    path=make_archive(tmp_path,status_manifest=a,status_sidecar=a)
    with zipfile.ZipFile(path,'r') as z:
        manifest=z.read('manifest.json');sidecar=z.read('account_status.csv')
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('manifest.json',manifest)
        z.writestr('account_status.csv',sidecar + b'1,wardrobe_11627,observed\n')
    with pytest.raises(ValueError,match='중복'):
        inspect_archive(path)
