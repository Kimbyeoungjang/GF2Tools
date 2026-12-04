from __future__ import annotations

import json
from pathlib import Path
import zipfile

import pytest

from gfl2tool.services.remote_catalog import (
    DEFAULT_REMOTE_API_CONFIG, DEFAULT_STATIC_API_URL, RemoteCatalogBootstrap,
)


def test_remote_catalog_placeholder_uses_only_official_static_api(tmp_path):
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    state = catalog.ensure_placeholder()
    payload = json.loads(state.config_path.read_text(encoding="utf-8"))
    assert payload["schema"] == 5
    assert not payload["github_release_url"]
    assert payload["pages_base_url"] == DEFAULT_STATIC_API_URL
    assert payload["base_url"] == DEFAULT_STATIC_API_URL
    assert payload["enabled"] is True
    assert DEFAULT_REMOTE_API_CONFIG["base_url"] == DEFAULT_STATIC_API_URL


@pytest.mark.parametrize('schema', [2, 4, 5])
def test_remote_catalog_migrates_old_provider_addresses(tmp_path, schema):
    data = tmp_path / "data"
    data.mkdir()
    (data / "remote-api.json").write_text(json.dumps({"schema": schema,
        "base_url": "https://old.invalid", "pages_base_url": "https://old.invalid",
        "github_release_url": "https://old.invalid/releases", "github_release_tag": "v2",
        "game_version": "3.0.1", "data_version": "table.123"}), encoding="utf-8")
    catalog = RemoteCatalogBootstrap(data)
    catalog.ensure_placeholder()
    payload = catalog.load_config()
    assert payload["schema"] == 5
    assert not payload["github_release_url"] and not payload["github_release_tag"]
    assert payload["base_url"] == DEFAULT_STATIC_API_URL
    assert payload["pages_base_url"] == DEFAULT_STATIC_API_URL
    assert payload["data_version"] == "table.123"
    assert payload["game_version"] == "3.0.1"


def test_offline_package_import_matches_supplied_package_contract(tmp_path):
    package = next(
        (path for path in (
            Path("/mnt/data/gfl2-gf2tools-offline-table.1151583(2).zip"),
            Path("/mnt/data/gfl2-gf2tools-offline-table.1151583(1).zip"),
            Path("/mnt/data/gfl2-gf2tools-offline-table.1151583.zip"),
        ) if path.is_file()),
        None,
    )
    if package is None:
        pytest.skip("conversation fixture is unavailable")
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    result = catalog.install_offline_package(package)
    assert result.data_version == "table.1151583"
    assert result.provider == "오프라인 패키지"
    dolls = json.loads((catalog.site_dir / "api/v1/dolls.json").read_text(encoding="utf-8"))
    weapons = json.loads((catalog.site_dir / "api/v1/weapons.json").read_text(encoding="utf-8"))
    assert dolls["count"] == 62
    assert weapons["count"] == 181

    split_counts = {
        "remolding.json": 139,
        "weapon_part_effects.json": 16,
        "weapon_part_power_map.json": 33,
        "weapon_part_types.json": 37,
        "item_ranks.json": 4,
        "unclassified_polarity_plans.json": 6,
    }
    for filename, expected in split_counts.items():
        payload = json.loads((catalog.site_dir / "api/v1" / filename).read_text(encoding="utf-8"))
        assert payload["count"] == expected

    normalized = json.loads(
        (tmp_path / "data/reference_data/program_remolding_catalog.json").read_text(encoding="utf-8")
    )
    assert len(normalized["property_definitions"]) == 139
    assert len(normalized["power_effects"]) == 16
    assert len(normalized["power_map"]) == 33
    assert len(normalized["mod_types"]) == 37
    assert len(normalized["ranks"]) == 4
    assert len(normalized["polarity_plans"]) == 6


def test_pages_sync_preserves_current_split_api_datasets(tmp_path, monkeypatch):
    exported = Path("/mnt/data/new_exported")
    if not (exported / "latest.json").is_file():
        pytest.skip("extracted Pages fixture is unavailable")

    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    catalog.ensure_placeholder()

    def local_download(url: str) -> bytes:
        marker = DEFAULT_STATIC_API_URL + "/"
        assert url.startswith(marker)
        relative = url[len(marker):]
        return (exported / relative).read_bytes()

    monkeypatch.setattr(catalog, "_download", local_download)
    result = catalog.sync_now()
    assert result.changed is True
    assert result.provider == "정적 API"
    assert result.data_version == "table.1151583"
    for filename in (
        "remolding.json",
        "weapon_part_effects.json",
        "weapon_part_power_map.json",
        "weapon_part_types.json",
        "item_ranks.json",
        "unclassified_polarity_plans.json",
    ):
        assert (catalog.site_dir / "api/v1" / filename).is_file(), filename


def test_update_check_uses_only_static_metadata(tmp_path, monkeypatch):
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    catalog.ensure_placeholder()
    version_dir = catalog.data_root / "reference_data"
    version_dir.mkdir(parents=True)
    (version_dir / "program_version.json").write_text(json.dumps({"game_version": "2.0.3935", "data_version": "table.1151582"}), encoding="utf-8")
    calls = []
    def download(url):
        calls.append(url)
        if url == DEFAULT_STATIC_API_URL + "/latest.json":
            return json.dumps({"game_version": "2.0.3936", "data_version": "table.1151583", "manifest": "api/v1/manifest.json"}).encode()
        if url == DEFAULT_STATIC_API_URL + "/api/v1/manifest.json":
            return b'{"data_version":"table.1151583"}'
        raise AssertionError(url)
    monkeypatch.setattr(catalog, "_download", download)
    result = catalog.check_for_update()
    assert result.reachable and result.update_available
    assert result.provider == "정적 API"
    assert result.latest_data_version == "table.1151583"
    assert calls == [DEFAULT_STATIC_API_URL + "/latest.json", DEFAULT_STATIC_API_URL + "/api/v1/manifest.json"]


def test_static_failure_never_attempts_another_provider(tmp_path, monkeypatch):
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    calls = []
    def fail(url):
        calls.append(url)
        raise OSError("offline")
    monkeypatch.setattr(catalog, "_download", fail)
    assert not catalog.check_for_update().reachable
    result = catalog.sync_now()
    assert not result.changed and result.failed
    assert calls == [DEFAULT_STATIC_API_URL + "/latest.json"] * 2


def test_static_manifest_change_is_detected_even_when_versions_are_unchanged(tmp_path, monkeypatch):
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    catalog.ensure_placeholder()
    config = catalog.load_config()
    config["data_version"] = "table.1151583"
    config["game_version"] = "2.0.3936"
    catalog.config_path.write_text(json.dumps(config), encoding="utf-8")

    local_api = catalog.site_dir / "api/v1"
    local_api.mkdir(parents=True)
    (local_api / "manifest.json").write_text('{"revision":"old"}', encoding="utf-8")

    latest = {
        "data_version": "table.1151583",
        "game_version": "2.0.3936",
        "manifest": "api/v1/manifest.json",
    }
    remote_manifest = {"revision": "new", "data_version": "table.1151583"}

    def fake_download(url: str) -> bytes:
        if url.endswith("/latest.json"):
            return json.dumps(latest).encode("utf-8")
        if url.endswith("/api/v1/manifest.json"):
            return json.dumps(remote_manifest, sort_keys=True).encode("utf-8")
        raise AssertionError(url)

    monkeypatch.setattr(catalog, "_download", fake_download)
    result = catalog.check_for_update()
    assert result.reachable is True
    assert result.provider == "정적 API"
    assert result.update_available is True


def test_pages_sync_reinstalls_changed_manifest_without_version_bump(tmp_path, monkeypatch):
    import gzip
    import hashlib

    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    catalog.ensure_placeholder()
    config = catalog.load_config()
    config["data_version"] = "table.1151583"
    config["game_version"] = "2.0.3936"
    catalog.config_path.write_text(json.dumps(config), encoding="utf-8")

    local_api = catalog.site_dir / "api/v1"
    local_api.mkdir(parents=True)
    (local_api / "dolls.json").write_text('{"count":1,"items":[{"id":1}]}', encoding="utf-8")
    (local_api / "manifest.json").write_text('{"revision":"old"}', encoding="utf-8")

    datasets = {
        "dolls": {"count": 1, "items": [{"id": 1001, "name_ko": "테스트 인형", "assets": {}}]},
        "weapons": {"count": 1, "items": [{"id": 1, "name_ko": "테스트 무기"}]},
        "common_keys": {"count": 0, "items": []},
        "unique_keys": {"count": 0, "items": []},
        "expansion_keys": {"count": 0, "items": []},
        "remolding": {"count": 0, "items": []},
    }
    decoded = {"data_version": "table.1151583", "datasets": datasets}
    core_raw = gzip.compress(json.dumps(decoded).encode("utf-8"))
    core_sha = hashlib.sha256(core_raw).hexdigest()
    manifest = {
        "data_version": "table.1151583",
        "game_version": "2.0.3936",
        "bundles": {
            "core_gzip": {
                "path": "bundles/core-data-table.1151583.json.gz",
                "sha256": core_sha,
            }
        },
    }
    latest = {
        "data_version": "table.1151583",
        "game_version": "2.0.3936",
        "manifest": "api/v1/manifest.json",
    }

    def fake_download(url: str) -> bytes:
        if url.endswith("/latest.json"):
            return json.dumps(latest).encode("utf-8")
        if url.endswith("/api/v1/manifest.json"):
            return json.dumps(manifest, sort_keys=True).encode("utf-8")
        if url.endswith("/api/v1/bundles/core-data-table.1151583.json.gz"):
            return core_raw
        raise AssertionError(url)

    monkeypatch.setattr(catalog, "_download", fake_download)
    result = catalog.sync_now()
    assert result.changed is True
    assert result.data_version == "table.1151583"
    installed_manifest = json.loads((catalog.site_dir / "api/v1/manifest.json").read_text(encoding="utf-8"))
    assert installed_manifest == manifest


def test_installed_identity_detects_same_version_manifest_change(tmp_path):
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    catalog.ensure_placeholder()
    local_api = catalog.site_dir / "api/v1"
    local_api.mkdir(parents=True)
    manifest = local_api / "manifest.json"
    manifest.write_text('{"revision":1}', encoding="utf-8")
    before = catalog.installed_identity()
    manifest.write_text('{"revision":2}', encoding="utf-8")
    assert catalog.installed_identity() != before


@pytest.mark.parametrize('failure_target', ['program_version.json', 'dolls.json', 'remote-api.json', 'site'])
@pytest.mark.parametrize('existing', [True, False])
def test_install_commit_restores_previous_files(tmp_path, monkeypatch, failure_target, existing):
    from gfl2tool.services import remote_catalog as module
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    reference_dir = catalog.data_root / 'reference_data'
    reference_dir.mkdir(parents=True)
    staging = tmp_path / 'staging'
    staging.mkdir()
    (staging / 'new.txt').write_bytes(b'new')
    if existing:
        catalog.site_dir.mkdir(parents=True)
        (catalog.site_dir / 'old.txt').write_bytes(b'old')
        (reference_dir / 'program_version.json').write_bytes(b'{"old":1}\n')
        catalog.config_path.write_bytes(b'{"old":2}\n')
    # One pre-existing unrelated override must never be touched.
    (reference_dir / 'unrelated.json').write_bytes(b'unchanged')
    real_write = module.atomic_write_json
    real_replace = module.os.replace

    def fail_write(path, payload, **kwargs):
        if path.name == failure_target:
            raise OSError('injected write error')
        return real_write(path, payload, **kwargs)

    def fail_replace(src, dst):
        if failure_target == 'site' and Path(src).name == 'site.new':
            raise OSError('injected activation error')
        return real_replace(src, dst)

    monkeypatch.setattr(module, 'atomic_write_json', fail_write)
    monkeypatch.setattr(module.os, 'replace', fail_replace)
    normalized = {'program_version.json': {'new': 1}, 'dolls.json': {'new': 2}}
    with pytest.raises(OSError, match='injected'):
        catalog._commit_site(staging, reference_dir, normalized, {'new': 3})
    assert not (catalog.cache_dir / 'site.rollback').exists()
    assert not (catalog.cache_dir / 'site.new').exists()
    assert not (reference_dir / 'dolls.json').exists()
    assert (reference_dir / 'unrelated.json').read_bytes() == b'unchanged'
    if existing:
        assert (catalog.site_dir / 'old.txt').read_bytes() == b'old'
        assert not (catalog.site_dir / 'new.txt').exists()
        assert (reference_dir / 'program_version.json').read_bytes() == b'{"old":1}\n'
        assert catalog.config_path.read_bytes() == b'{"old":2}\n'
    else:
        assert not catalog.site_dir.exists()
        assert not (reference_dir / 'program_version.json').exists()
        assert not catalog.config_path.exists()
    monkeypatch.setattr(module, 'atomic_write_json', real_write)
    monkeypatch.setattr(module.os, 'replace', real_replace)
    catalog._commit_site(staging, reference_dir, normalized, {'new': 3})
    assert (catalog.site_dir / 'new.txt').read_bytes() == b'new'
    assert json.loads(catalog.config_path.read_bytes()) == {'new': 3}
    assert not (catalog.cache_dir / 'site.rollback').exists()


def test_rollback_failure_retains_previous_reference_files(tmp_path, monkeypatch):
    from gfl2tool.services import remote_catalog as module
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    ref = catalog.data_root / 'reference_data'
    ref.mkdir(parents=True)
    (ref / 'dolls.json').write_bytes(b'old')
    staging = tmp_path / 'staging'
    staging.mkdir()
    real_write = module.atomic_write_json

    def fail_config(path, payload, **kwargs):
        if path == catalog.config_path:
            raise OSError('config failure')
        return real_write(path, payload, **kwargs)

    def fail_rollback(*args, **kwargs):
        raise OSError('rollback failure')

    monkeypatch.setattr(module, 'atomic_write_json', fail_config)
    monkeypatch.setattr(module, 'atomic_write_bytes', fail_rollback)
    with pytest.raises(RuntimeError, match='복구 실패'):
        catalog._commit_site(staging, ref, {'dolls.json': {'new': 1}}, {})
    recovery = catalog.cache_dir / 'site.rollback'
    assert (recovery / '0-dolls.json').read_bytes() == b'old'
    with pytest.raises(RuntimeError, match='복구 자료'):
        catalog._commit_site(staging, ref, {'dolls.json': {'new': 2}}, {})
    assert (recovery / '0-dolls.json').read_bytes() == b'old'


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('point', ['prepare', 'old-moved', 'new-active', 'partial', 'committed', 'retired'])
def test_process_exit_recovery(tmp_path, existing, point):
    """Terminate a separate process, not just an exception in the installer."""
    import os
    import subprocess
    import sys
    data = tmp_path / 'data'
    code = r'''
import os, sys
from pathlib import Path
from gfl2tool.services import remote_catalog as m
c = m.RemoteCatalogBootstrap(Path(sys.argv[1]))
existing, point = sys.argv[2] == 'True', sys.argv[3]
ref = c.data_root / 'reference_data'
ref.mkdir(parents=True)
(ref / 'unrelated.json').write_bytes(b'untouched')
staging = c.data_root.parent / 'staging'
staging.mkdir()
(staging / 'new.txt').write_bytes(b'new')
if existing:
    c.site_dir.mkdir(parents=True)
    (c.site_dir / 'old.txt').write_bytes(b'old')
    (ref / 'dolls.json').write_bytes(b'old dolls')
    c.config_path.write_bytes(b'old config')
real_replace, real_write = m.os.replace, m.atomic_write_json
def replace(src, dst):
    real_replace(src, dst)
    name, target = Path(src).name, Path(dst).name
    if ((point == 'prepare' and target == 'site.rollback')
        or (point == 'old-moved' and (name == 'site' if existing else target == 'site.rollback'))
        or (point == 'new-active' and name == 'site.new')
        or (point == 'retired' and target == 'site.retired')):
        os._exit(77)
def write(path, payload, **kwargs):
    real_write(path, payload, **kwargs)
    if ((point == 'partial' and Path(path).name == 'dolls.json')
        or (point == 'committed' and Path(path).name == 'journal.json' and payload['phase'] == 'committed')):
        os._exit(77)
m.os.replace, m.atomic_write_json = replace, write
c._commit_site(staging, ref, {'dolls.json': {'new': 1}, 'program_version.json': {'new': 2}}, {'new': 3})
'''
    env = dict(os.environ)
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1] / 'src')
    child = subprocess.run([sys.executable, '-c', code, str(data), str(existing), point], env=env)
    assert child.returncode == 77
    catalog = RemoteCatalogBootstrap(data)
    catalog.recover_interrupted_install()
    assert not catalog.recover_interrupted_install()
    ref = data / 'reference_data'
    assert (ref / 'unrelated.json').read_bytes() == b'untouched'
    if point in ('committed', 'retired'):
        assert (catalog.site_dir / 'new.txt').read_bytes() == b'new'
        assert json.loads(catalog.config_path.read_bytes()) == {'new': 3}
        assert json.loads((ref / 'dolls.json').read_bytes()) == {'new': 1}
    elif existing:
        assert (catalog.site_dir / 'old.txt').read_bytes() == b'old'
        assert catalog.config_path.read_bytes() == b'old config'
        assert (ref / 'dolls.json').read_bytes() == b'old dolls'
        assert not (ref / 'program_version.json').exists()
    else:
        assert not catalog.site_dir.exists()
        assert not catalog.config_path.exists()
        assert not (ref / 'dolls.json').exists()
        assert not (ref / 'program_version.json').exists()
    assert not any((catalog.cache_dir / name).exists() for name in ('site.rollback', 'site.prepare', 'site.new', 'site.retired'))


def test_legacy_recovery_is_not_deleted_or_backed_up(tmp_path):
    from gfl2tool.services.data_backup import _iter_data_files, _iter_program_data_files
    from gfl2tool.services.remote_catalog import CatalogRecoveryError
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    recovery = catalog.cache_dir / 'site.rollback'
    recovery.mkdir(parents=True)
    (recovery / 'old.json').write_bytes(b'old')
    with pytest.raises(CatalogRecoveryError):
        catalog.recover_interrupted_install()
    with pytest.raises(RuntimeError, match='복구'):
        _iter_data_files(catalog.data_root, catalog.data_root / 'gfl2.db')
    with pytest.raises(RuntimeError, match='복구'):
        _iter_program_data_files(catalog.data_root)
    assert (recovery / 'old.json').read_bytes() == b'old'


def test_backup_excludes_catalog_temporary_folders(tmp_path):
    from gfl2tool.services.data_backup import _iter_data_files, _iter_program_data_files
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    for name in ('site.prepare', 'site.new', 'site.retired', 'site'):
        folder = catalog.cache_dir / name
        folder.mkdir(parents=True)
        (folder / 'file.json').write_bytes(b'{}')
    assert _iter_data_files(catalog.data_root, catalog.data_root / 'gfl2.db') == [catalog.site_dir / 'file.json']
    assert _iter_program_data_files(catalog.data_root) == [catalog.site_dir / 'file.json']


def test_recovery_prevalidates_all_snapshots_and_can_retry(tmp_path, monkeypatch):
    from gfl2tool.services import remote_catalog as module
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    ref = catalog.data_root / 'reference_data'
    ref.mkdir(parents=True)
    recovery = catalog.cache_dir / 'site.rollback'
    recovery.mkdir(parents=True)
    old = {'dolls.json': b'old dolls', 'program_version.json': b'old version',
           module.REMOTE_CONFIG_NAME: b'old config'}
    targets = []
    active = {}
    for index, (name, raw) in enumerate(old.items()):
        target = catalog.config_path if name == module.REMOTE_CONFIG_NAME else ref / name
        target.write_bytes(b'new ' + raw)
        active[target] = target.read_bytes()
        (recovery / f'{index}-{name}').write_bytes(raw)
        targets.append({'name': name, 'sha256': module._sha256_bytes(raw)})
    catalog.site_dir.mkdir(parents=True)
    (catalog.site_dir / 'new.txt').write_bytes(b'new')
    (recovery / 'journal.json').write_text(json.dumps({'schema': 1, 'phase': 'prepared',
        'had_site': False, 'targets': targets}), encoding='utf-8')
    damaged = recovery / '2-remote-api.json'
    damaged.write_bytes(b'bad')
    with pytest.raises(module.CatalogRecoveryError):
        catalog.recover_interrupted_install()
    assert all(path.read_bytes() == raw for path, raw in active.items())
    assert (catalog.site_dir / 'new.txt').exists()
    assert recovery.exists()
    damaged.write_bytes(old[module.REMOTE_CONFIG_NAME])
    real_write = module.atomic_write_bytes
    def fail_second(path, raw):
        if path.name == 'program_version.json':
            raise OSError('injected rollback failure')
        return real_write(path, raw)
    monkeypatch.setattr(module, 'atomic_write_bytes', fail_second)
    with pytest.raises(module.CatalogRecoveryError):
        catalog.recover_interrupted_install()
    assert catalog.config_path.read_bytes() == old[module.REMOTE_CONFIG_NAME]
    assert recovery.exists()
    monkeypatch.setattr(module, 'atomic_write_bytes', real_write)
    assert catalog.recover_interrupted_install()
    assert not catalog.recover_interrupted_install()
    assert not recovery.exists()
    assert not catalog.site_dir.exists()
    assert (ref / 'dolls.json').read_bytes() == old['dolls.json']
    assert (ref / 'program_version.json').read_bytes() == old['program_version.json']


def test_snapshot_hash_streams_without_read_bytes(tmp_path, monkeypatch):
    from gfl2tool.services import remote_catalog as module
    path = tmp_path / 'snapshot.json'
    data = b'0123456789' * 100_000
    path.write_bytes(data)
    def forbidden(*args, **kwargs):
        raise AssertionError('must stream hash')
    monkeypatch.setattr(Path, 'read_bytes', forbidden)
    assert module._sha256_file(path) == module._sha256_bytes(data)


def _synthetic_catalog_files():
    import gzip
    import hashlib
    version = 'table.99001'
    datasets = {name: {'count': 0, 'items': []} for name in
                ('common_keys', 'unique_keys', 'expansion_keys', 'remolding')}
    datasets.update(dolls={'count': 1, 'items': [{'id': 1, 'name_ko': '인형'}]},
                    weapons={'count': 1, 'items': [{'id': 1, 'name_ko': '무기'}]})
    def encode(obj):
        return json.dumps(obj, ensure_ascii=False).encode('utf-8')
    core = gzip.compress(encode({'data_version': version, 'datasets': datasets}))
    manifest = {'data_version': version, 'game_version': '9.9.1', 'bundles': {
        'core_gzip': {'path': 'bundles/core.json.gz', 'sha256': hashlib.sha256(core).hexdigest()}}}
    return {'latest.json': encode({'data_version': version, 'game_version': '9.9.1'}),
            'api/v1/manifest.json': encode(manifest), 'api/v1/bundles/core.json.gz': core,
            **{f'api/v1/{name}.json': encode(data) for name, data in datasets.items()}}


@pytest.mark.parametrize('broken', ['missing', 'invalid', 'different_version', 'empty_version'])
def test_metadata_failure_is_not_reported_as_current(tmp_path, monkeypatch, broken):
    from gfl2tool import reference
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    files = _synthetic_catalog_files()
    monkeypatch.setattr(catalog, '_download', lambda url: files[url.removeprefix(DEFAULT_STATIC_API_URL + '/')])
    try:
        assert catalog.sync_now().changed
        original = {p.relative_to(catalog.data_root): p.read_bytes() for p in
                    [catalog.config_path, *catalog.site_dir.rglob('*.json'),
                     *(catalog.data_root / 'reference_data').glob('*.json')]}
        if broken == 'missing':
            del files['api/v1/manifest.json']
        elif broken == 'invalid':
            files['api/v1/manifest.json'] = b'not json'
        elif broken == 'different_version':
            files['api/v1/manifest.json'] = b'{"data_version":"table.2"}'
        else:
            files['latest.json'] = b'{"game_version":"9.9.1"}'
            files['api/v1/manifest.json'] = b'{}'
        check = catalog.check_for_update()
        assert not check.reachable and not check.update_available
        assert catalog.sync_now().failed
        assert all((catalog.data_root / p).read_bytes() == raw for p, raw in original.items())
    finally:
        reference.configure_override_root(None)


@pytest.mark.parametrize('relative,corrupt', [('remote-api-cache/site/api/v1/weapons.json', False),
    ('remote-api-cache/site/api/v1/common_keys.json', True), ('reference_data/program_dolls.json', True)])
def test_same_version_repairs_missing_or_invalid_catalog(tmp_path, monkeypatch, relative, corrupt):
    from gfl2tool import reference
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    files = _synthetic_catalog_files()
    monkeypatch.setattr(catalog, '_download', lambda url: files[url.removeprefix(DEFAULT_STATIC_API_URL + '/')])
    try:
        assert catalog.sync_now().changed
        target = catalog.data_root / relative
        original = target.read_bytes()
        if corrupt:
            target.write_bytes(b'[]')
        else:
            target.unlink()
        assert catalog.check_for_update().update_available
        assert catalog.sync_now().changed
        assert target.read_bytes() == original
        assert not catalog.check_for_update().update_available
    finally:
        reference.configure_override_root(None)


def _write_synthetic_offline(path, files):
    import hashlib
    metadata = {'schema_id': 'gfl2-tools-offline-data-package', 'schema_version': 2,
                'data_version': 'table.99001', 'files': [
                    {'path': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                    for name, raw in files.items()]}
    with zipfile.ZipFile(path, 'w') as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
        archive.writestr('gfl2tools-package.json', json.dumps(metadata))


def test_synthetic_offline_install_accepts_empty_declared_file(tmp_path):
    from gfl2tool import reference
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    files = _synthetic_catalog_files()
    files['assets/empty.txt'] = b''
    package = tmp_path / 'offline.zip'
    _write_synthetic_offline(package, files)
    try:
        result = catalog.install_offline_package(package)
        assert result.changed and result.provider == '오프라인 패키지'
        assert (catalog.site_dir / 'assets/empty.txt').read_bytes() == b''
        assert catalog._installed_catalog_complete()
    finally:
        reference.configure_override_root(None)


@pytest.mark.parametrize('name', ['API/V1/DOLLS.JSON', 'GFL2TOOLS-PACKAGE.JSON', 'assets/CON.txt',
                                  'assets/alias. ', 'api/v1/%2e%2e/escape.json', 'assets/file?.json'])
def test_offline_rejects_windows_aliases_before_activation(tmp_path, name):
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    files = _synthetic_catalog_files()
    files[name] = b'{}'
    package = tmp_path / 'offline.zip'
    _write_synthetic_offline(package, files)
    with pytest.raises(ValueError):
        catalog.install_offline_package(package)
    assert not catalog.site_dir.exists()


def test_program_data_update_reuses_only_unchanged_declared_images(tmp_path):
    import hashlib
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    staging = tmp_path / 'staging'
    index = staging / 'api/v1/images.json'; index.parent.mkdir(parents=True)
    rows = []
    for name, old, new in [('same', b'same', b'same'), ('changed', b'old', b'new')]:
        rel = f'assets/icons/{name}.webp'
        path = catalog.site_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(old)
        rows.append({'path': '../../' + rel, 'sha256': hashlib.sha256(new).hexdigest()})
    rows.append({'path':'assets/../outside', 'sha256':'a'*64})
    index.write_text(json.dumps({'items':rows}))
    catalog._reuse_cached_assets(staging)
    assert (staging / 'assets/icons/same.webp').read_bytes() == b'same'
    assert not (staging / 'assets/icons/changed.webp').exists()
    assert not (staging / 'outside').exists()


def test_ui_sync_prepares_missing_images_even_if_current(tmp_path, monkeypatch):
    from gfl2tool.services import remote_assets
    from gfl2tool.services.remote_catalog import RemoteCatalogSyncResult
    catalog = RemoteCatalogBootstrap(tmp_path / 'data')
    monkeypatch.setattr(catalog, '_sync_pages', lambda _: RemoteCatalogSyncResult(True, False, 'current'))
    seen = []
    def fetch(root):
        seen.append(root)
        return 2,3
    monkeypatch.setattr(remote_assets, 'prefetch_ui_assets', fetch)
    assert not catalog.sync_now().changed and not seen
    result = catalog.sync_now(prepare_images=True)
    assert result.changed and not result.failed and '2/3' in result.message
    assert seen == [catalog.data_root]


def test_sync_cancel_before_commit_preserves_existing_install(tmp_path, monkeypatch):
    from gfl2tool.services import remote_catalog as service
    catalog = service.RemoteCatalogBootstrap(tmp_path / 'data')
    existing = catalog.site_dir / 'keep.json'
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b'old')
    seen = []
    def staged(_):
        service._checkpoint('staging')
        service._checkpoint('before commit')
        raise AssertionError('cancelled install must not commit')
    monkeypatch.setattr(catalog, '_sync_pages', staged)
    result = catalog.sync_now(progress=seen.append, cancelled=lambda: 'staging' in seen)
    assert result.cancelled and not result.failed and not result.changed
    assert existing.read_bytes() == b'old'
    assert 'staging' in seen and 'before commit' not in seen


def test_sync_cancel_after_commit_retains_installed_result(tmp_path, monkeypatch):
    from gfl2tool.services import remote_catalog as service, remote_assets
    catalog = service.RemoteCatalogBootstrap(tmp_path / 'data')
    done = []
    def committed(_):
        done.append(True)
        return service.RemoteCatalogSyncResult(True, True, 'installed')
    monkeypatch.setattr(catalog, '_sync_pages', committed)
    monkeypatch.setattr(remote_assets, 'prefetch_ui_assets', lambda *a, **k: pytest.fail('cancelled image work'))
    result = catalog.sync_now(prepare_images=True, cancelled=lambda: bool(done))
    assert result.changed and result.cancelled and not result.failed
    assert 'installed' in result.message


def test_sync_reports_image_progress_and_partial_cancellation(tmp_path, monkeypatch):
    from gfl2tool.services import remote_catalog as service, remote_assets
    catalog = service.RemoteCatalogBootstrap(tmp_path / 'data')
    seen = []
    monkeypatch.setattr(catalog, '_sync_pages', lambda _: service.RemoteCatalogSyncResult(True, True, 'installed'))
    def fetch(root, progress, *, cancelled, on_status=None):
        progress(4, 12)
        assert cancelled()
        return 3, 12
    monkeypatch.setattr(remote_assets, 'prefetch_ui_assets', fetch)
    result = catalog.sync_now(prepare_images=True, progress=seen.append,
                              cancelled=lambda: any('4/12' in x for x in seen))
    assert result.changed and result.cancelled and not result.failed
    assert any('4/12 (33%)' in x for x in seen)
    assert '3/12' in result.message


@pytest.mark.parametrize('options,suffix', [({'separators':(',',':')}, '\n'), ({'indent':2}, '\n'), ({'separators':(',',':')}, '')])
def test_verified_core_json_reconstructs_publisher_bytes(options,suffix):
    from gfl2tool.services.remote_catalog import _matching_bundle_json
    import hashlib
    value = {'items': [{'id': 1, 'name': '인형'}], 'count': 1}
    raw = (json.dumps(value, ensure_ascii=False, **options) + suffix).encode('utf-8')
    metadata = {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
    assert _matching_bundle_json(value, metadata) == raw
    assert _matching_bundle_json({'items': []}, metadata) is None
    assert _matching_bundle_json(value, {**metadata, 'sha256':'0'*64}) is None
