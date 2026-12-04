"""Legacy 12-domain and current 13-domain capture contracts coexist."""
import hashlib
import json
import zipfile

import pytest

from gf2_account_import.account_export_scope import (
    CORE_ACCOUNT_TYPES, DEFAULT_EXPORT_TYPES, LEGACY_EXPORT_TYPES, MANAGEMENT_TYPE,
    account_packet_coverage,
)
from gf2_account_import.bundle_import import read_bundle
from gfl2tool.repository import Repository
from gfl2tool.services import account_v35, data_exchange
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state
from test_v36_copy_links import upgrade


def make_current(tmp_path, *, missing=False, marker='account_13_only'):
    old = synthetic_bundle(tmp_path / 'fixture')
    v36 = upgrade(old, tmp_path / 'v36.zip')
    with zipfile.ZipFile(v36) as z:
        files = {n: z.read(n) for n in z.namelist()}
    m = json.loads(files['manifest.json'])
    counts = {n: 1 for n in DEFAULT_EXPORT_TYPES if not missing or n != MANAGEMENT_TYPE}
    m['payload_counts'] = {str(n): v for n, v in counts.items()}
    m['packet_export_scope'] = marker
    m['account_packet_coverage'] = account_packet_coverage(
        counts, {}, CORE_ACCOUNT_TYPES | ({MANAGEMENT_TYPE} if not missing else set()),
        m['account_extension_status'], progress_snapshot_status='observed', schema_version=2)
    files['manifest.json'] = json.dumps(m).encode()
    base = tmp_path / 'current.zip'
    with zipfile.ZipFile(base, 'w') as z:
        for n, raw in files.items():
            z.writestr(n, raw)
    return base


def test_scope_metadata():
    assert len(LEGACY_EXPORT_TYPES) == 12
    assert DEFAULT_EXPORT_TYPES == LEGACY_EXPORT_TYPES | {MANAGEMENT_TYPE}
    with pytest.raises(ValueError):
        account_packet_coverage({}, {}, set(), {}, schema_version=True)


def test_current_import_and_legacy_history(tmp_path):
    base = make_current(tmp_path)
    integrated = _with_embedded_state(base, tmp_path / 'integrated.zip')
    with Repository(tmp_path / 'db' / 'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, integrated)
        session = account_v35.read_saved_v35(repo)
        assert session['sidecar_status'] == {'panel_state': 'valid', 'equipment_state': 'valid'}
        assert session['bundle_sha256'] == hashlib.sha256(integrated.read_bytes()).hexdigest()
        assert session['panel']['confirmed_final_values'] == 0
        legacy = tmp_path / 'fixture.zip'
        data_exchange.import_user_csv_bundle(repo, legacy)
        assert account_v35.read_saved_v35(repo)['bundle_sha256'] == hashlib.sha256(legacy.read_bytes()).hexdigest()


def test_complete_current_without_integrated_state_rejected(tmp_path):
    base = make_current(tmp_path)
    with pytest.raises(ValueError, match='lacks integrated state'):
        read_bundle(base)


def test_missing_management_observation_rejected(tmp_path):
    base = make_current(tmp_path)
    integrated = _with_embedded_state(base, tmp_path / 'bad.zip', panel_values=(None,'both_absent','absent',None,None,None,None,None))
    with pytest.raises(ValueError, match='management observation'):
        read_bundle(integrated)


def test_partial_current_requires_permission(tmp_path):
    base = make_current(tmp_path, missing=True)
    with pytest.raises(ValueError, match='partial capture'):
        read_bundle(base)
    assert not read_bundle(base, allow_partial=True).complete_capture


def test_scope_marker_mismatch(tmp_path):
    base = make_current(tmp_path, marker='account_12_only')
    with pytest.raises(ValueError, match='packet scope mismatch'):
        read_bundle(base, allow_partial=True)
