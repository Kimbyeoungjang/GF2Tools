import hashlib
import json
import os
from pathlib import Path
import zipfile

import pytest

from gf2_account_import.reference_data import _snapshot, load_index
from gfl2tool.services.loadout_reference import (DATASETS, bundled_compatibility, derive_compatibility,
                                                resolve_compatibility, stage_compatibility)


@pytest.fixture
def approved():
    path = os.environ.get('GF2_TEST_API')
    if not path:
        pytest.skip('external approved API not provided')
    index = Path(__file__).resolve().parents[1] / 'src/gfl2tool/reference_data/approved_reference/reference_data.json'
    with zipfile.ZipFile(path) as z:
        return load_index(index), json.loads(z.read('api/v1/manifest.json')), {k: z.read('api/v1/' + k + '.json') for k in DATASETS}


def _replace(manifest, payloads, key, data):
    raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
    payloads[key] = raw
    manifest['files'][key].update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def _write(api, payloads):
    api.mkdir(exist_ok=True)
    for key, raw in payloads.items():
        (api / (key + '.json')).write_bytes(raw)


def test_approved_catalog_matches_bundled(approved, tmp_path):
    snap, manifest, payloads = approved
    assert derive_compatibility(snap, manifest, payloads) == bundled_compatibility()
    api, cache = tmp_path/'api', tmp_path/'cache'
    _write(api, payloads)
    stage_compatibility(api, cache, snap, manifest)
    assert resolve_compatibility(snap, cache) == bundled_compatibility()
    stage_compatibility(api, cache, snap, manifest)
    payloads['dolls'] += b' '
    _write(api, payloads)
    with pytest.raises(ValueError, match='digest mismatch'):
        stage_compatibility(api, cache, snap, manifest)
    assert resolve_compatibility(snap, cache) == bundled_compatibility()


def test_future_identity_and_conflict(approved, tmp_path):
    snap, manifest, payloads = approved
    data = dict(snap.data)
    key = 'static_tables/doll_stat_model_reference.csv'
    data[key] = data[key].rstrip(b'\r\n') + b'\n999999,11001,2001,1\n'
    new = _snapshot(data)
    manifest['exporter_reference']['reference_sha256'] = new.sha256
    manifest['source_table_version'] = 'future-test'
    manifest['exporter_reference']['source_table_version'] = 'future-test'
    for name in DATASETS:
        p = json.loads(payloads[name])
        p['source_table_version'] = 'future-test'
        if name == 'dolls':
            p['items'].append({'id':999999, 'weapon_type_id':4})
            p['count'] += 1
        _replace(manifest, payloads, name, p)
    cache, api = tmp_path/'cache', tmp_path/'api'
    with pytest.raises(ValueError, match='호환성'):
        resolve_compatibility(new, cache)
    _write(api, payloads)
    stage_compatibility(api, cache, new, manifest)
    result = resolve_compatibility(new, cache)
    assert result['dolls']['999999'] == 4
    assert '999999' not in resolve_compatibility(snap, cache)['dolls']
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    session = {'bundle_sha256':'test', 'reference_data':new.metadata(), 'rows':{}}
    plan = {'members':[{'position':1, 'doll_id':999999}]}
    engine = FormationLoadouts(session, new, plan, catalog=result)
    assert engine.slots(999999) == {'1':'AR 조준기', '2':'AR 총구', '3':'AR 총열덮개', '12':'AR 그립'}
    p = json.loads(payloads['dolls'])
    p['items'][-1]['weapon_type_id'] = 1
    _replace(manifest, payloads, 'dolls', p)
    _write(api, payloads)
    with pytest.raises(ValueError, match='conflicts'):
        stage_compatibility(api, cache, new, manifest)
    assert resolve_compatibility(new, cache) == result
    path = cache/new.sha256/'loadout-catalog'/'catalog.json'
    envelope = json.loads(path.read_bytes())
    envelope['catalog']['dolls']['999999'] = 2
    path.write_text(json.dumps(envelope))
    with pytest.raises(ValueError, match='cache mismatch'):
        resolve_compatibility(new, cache)


def test_mixed_version_and_incomplete_inventory(approved):
    snap, manifest, payloads = approved
    p = json.loads(payloads['dolls'])
    p['source_table_version'] = 'other'
    _replace(manifest, payloads, 'dolls', p)
    with pytest.raises(ValueError, match='version mismatch'):
        derive_compatibility(snap, manifest, payloads)
    p['source_table_version'] = manifest['source_table_version']
    p['items'].pop()
    p['count'] -= 1
    _replace(manifest, payloads, 'dolls', p)
    with pytest.raises(ValueError, match='inventory mismatch'):
        derive_compatibility(snap, manifest, payloads)


def test_cached_catalog_used_by_real_plan(tmp_path, approved):
    path = os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('external private fixture not supplied')
    from gfl2tool import reference
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.formations import FormationService
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
    try:
        RemoteCatalogBootstrap(tmp_path).install_offline_package(Path(os.environ['GF2_TEST_API']))
        with Repository(tmp_path/'db') as repo:
            import_user_csv_bundle(repo, Path(path))
            svc = FormationService(repo)
            pid = svc.import_game_formation(svc.list_game_formations()[0]['id'])
            engine = FormationLoadouts.from_repo(repo, pid)
            assert engine.catalog == bundled_compatibility()
            assert engine.validate(engine.captured())
    finally:
        reference.configure_override_root(None)
