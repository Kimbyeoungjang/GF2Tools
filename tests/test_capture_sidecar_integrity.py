"""RC56: strict sidecar contract with legacy compatibility."""
import io
import json
import zipfile
import pytest
from tools.audit_account_extension import DOMAINS, inspect_archive


def make_zip(path, *, sidecar=None, status=None):
    with zipfile.ZipFile(path, 'w') as z:
        meta = {'schema_id': 'gfl2-user-csv-backup'}
        if status is not None:
            meta['account_extension_status'] = status
        z.writestr('manifest.json', json.dumps(meta))
        if sidecar is not None:
            z.writestr('account_status.csv', sidecar)
    return path


def csv_status(values):
    return 'format_version,section,status\n' + ''.join(f'1,{name},{value}\n' for name, value in values.items())


def test_sidecar_rejects_wrong_version(tmp_path):
    values = dict.fromkeys(DOMAINS, 'observed')
    sidecar = csv_status(values).replace('1,dolls', '2,dolls')
    with pytest.raises(ValueError, match='CSV 상태 계약'):
        inspect_archive(make_zip(tmp_path/'a.zip', sidecar=sidecar))


def test_sidecar_rejects_extra_column_and_duplicate_header(tmp_path):
    values = dict.fromkeys(DOMAINS, 'observed')
    with pytest.raises(ValueError, match='CSV 헤더'):
        inspect_archive(make_zip(tmp_path/'a.zip', sidecar=csv_status(values).replace('section,status','section,section')))
    with pytest.raises(ValueError, match='CSV 상태 계약'):
        inspect_archive(make_zip(tmp_path/'a.zip', sidecar=csv_status(values).replace('1,dolls,observed', '1,dolls,observed,extra')))


def test_sidecar_rejects_missing_domain(tmp_path):
    values = dict.fromkeys(DOMAINS, 'observed')
    values.pop('wardrobe_11627')
    with pytest.raises(ValueError, match='영역 누락'):
        inspect_archive(make_zip(tmp_path/'a.zip', sidecar=csv_status(values)))


def test_legacy_no_sidecar_still_supported(tmp_path):
    assert inspect_archive(make_zip(tmp_path/'a.zip'))['coverage'] == 'unknown'
