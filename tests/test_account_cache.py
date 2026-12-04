"""Regression coverage for account/reference snapshot reuse and invalidation."""
import base64
import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from gf2_account_import import panel_references as panels
from gf2_account_import.reference_data import baseline, current, load_index, use_snapshot
from gfl2tool.repository import Repository
from gfl2tool.services import account_reference_bridge as bridge, account_v35, data_exchange
from gfl2tool.services.account_captures import current_capture
from test_v35_synthetic_integration import synthetic_bundle


def approved_index():
    return Path(bridge.__file__).resolve().parents[1] / 'reference_data' / 'approved_reference' / 'reference_data.json'


def test_static_catalog_cache_is_snapshot_bound_and_returns_independent_objects():
    panels._selected_static_csv.cache_clear()
    try:
        with use_snapshot(baseline()):
            first = panels.read_static_csv()
            expected = panels.read_static_csv()
            first[0].clear()
            assert panels.read_static_csv() == expected
        with use_snapshot(load_index(approved_index())):
            panels.read_static_csv()
            panels.read_static_csv()
        stats = panels._selected_static_csv.cache_info()
        assert stats.misses == 2 and stats.hits == 3
    finally:
        panels._selected_static_csv.cache_clear()


def test_explicit_static_directory_is_not_cached(tmp_path, monkeypatch):
    calls = []
    def read(path):
        calls.append(path)
        return len(calls)
    monkeypatch.setattr(panels, '_read_static_csv', read)
    assert panels.read_static_csv(tmp_path) == 1
    assert panels.read_static_csv(tmp_path) == 2
    assert calls == [tmp_path, tmp_path]


def test_import_reference_pack_loaded_once(tmp_path, monkeypatch):
    index = approved_index()
    snap = load_index(index)
    path = tmp_path/'hint.zip'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('manifest.json', json.dumps({'reference_data': snap.metadata()}))
    calls = []
    original = bridge.load_index
    def counted(path):
        calls.append(path)
        return original(path)
    def fake_session(path, **kwargs):
        assert current() is snap
        assert kwargs['include_bundle']
        return {'reference_data':current().metadata(), 'bundle_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}, 'bundle'
    monkeypatch.setattr(bridge, 'load_index', counted)
    monkeypatch.setattr(bridge, '_read_account_session', fake_session)
    assert bridge.import_account(path, tmp_path/'cache', bundled_index=index, include_bundle=True)[1] == 'bundle'
    assert calls == [index]
    assert current() is baseline()


def test_bundle_rejects_replacement_during_reference_selection(tmp_path, monkeypatch):
    first = synthetic_bundle(tmp_path/'first')
    second = synthetic_bundle(tmp_path/'second', level=50)
    real = bridge._resolve_reference_snapshot
    def swap(*args, **kwargs):
        result = real(*args, **kwargs)
        first.write_bytes(second.read_bytes())
        return result
    monkeypatch.setattr(bridge, '_resolve_reference_snapshot', swap)
    with pytest.raises(ValueError, match='backup changed during reference selection'):
        bridge.read_application_bundle(first, tmp_path)


def test_capture_digest_and_cache_invalidation_across_connections(tmp_path):
    first = synthetic_bundle(tmp_path/'first')
    second = synthetic_bundle(tmp_path/'second', level=50)
    with Repository(tmp_path/'data'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, first)
        queries = []
        repo.con.set_trace_callback(queries.append)
        info = current_capture(repo)
        assert info['source_sha256'] == hashlib.sha256(first.read_bytes()).hexdigest()
        assert account_v35.read_saved_v35(repo)['rows']['dolls.csv'][0]['level'] == '60'
        assert account_v35.read_saved_v35(repo)['rows']['dolls.csv'][0]['level'] == '60'
        repo.con.set_trace_callback(None)
        assert not any('SELECT source_sha256 FROM account_captures WHERE' in q for q in queries)
        with Repository(repo.path) as other:
            data_exchange.import_user_csv_bundle(other, second)
        result = account_v35.read_saved_v35(repo)
        assert result['rows']['dolls.csv'][0]['level'] == '50'
        assert result['bundle_sha256'] == hashlib.sha256(second.read_bytes()).hexdigest()
        result['rows']['dolls.csv'].clear()
        assert len(account_v35.read_saved_v35(repo)['rows']['dolls.csv']) == 1


def test_decoded_archive_limit(tmp_path, monkeypatch):
    with Repository(tmp_path/'data'/'test.db') as repo:
        target = repo.path.parent/'master_data'/'tactic_equipment_user.json'
        target.parent.mkdir(exist_ok=True)
        raw = b'abc'
        digest = hashlib.sha256(raw).hexdigest()
        target.write_text(json.dumps({'v35_snapshot': {'schema':1, 'archive_b64':base64.b64encode(raw).decode(), 'sha256':digest}}))
        monkeypatch.setattr(account_v35, 'MAX_ARCHIVE', 2)
        monkeypatch.setattr(account_v35, 'current_capture', lambda _: {'id':1, 'stale':False, 'source_schema':'exporter-v35/35', 'source_sha256':digest})
        with pytest.raises(ValueError, match='크기 제한'):
            account_v35.read_saved_v35(repo)
        assert not repo.v35_read_cache
