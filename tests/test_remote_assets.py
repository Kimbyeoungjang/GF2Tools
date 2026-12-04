from pathlib import Path

from gfl2tool.services.remote_assets import (
    ensure_cache_path, remote_asset_cache_path, request_from_cache_path,
)


def test_rest_asset_cache_paths_are_deterministic(tmp_path):
    target = remote_asset_cache_path(tmp_path, 1052, kind="gacha")
    assert target == tmp_path / "master_data" / "illustrations" / "doll_1052_gacha.png"
    assert request_from_cache_path(target) == (1052, "gacha")
    portrait = remote_asset_cache_path(tmp_path, 1052, kind="portrait")
    assert request_from_cache_path(portrait) == (1052, "portrait")


def test_rest_asset_loader_never_fetches_missing_files(tmp_path):
    target = remote_asset_cache_path(tmp_path, 1052)
    assert ensure_cache_path(target) is False
    target.parent.mkdir(parents=True)
    target.write_bytes(b"rest-cache")
    assert ensure_cache_path(target) is True


def test_non_rest_cache_filename_is_rejected(tmp_path):
    assert request_from_cache_path(Path(tmp_path) / "custom.png") is None


def test_entity_icons_are_typed_and_unambiguous(tmp_path):
    import json
    from gfl2tool.services.remote_assets import entity_icon_path
    path = tmp_path / 'remote-api-cache/site/api/v1/images.json'
    path.parent.mkdir(parents=True)
    def row(kind, id, filename):
        return {'category':'icons', 'entity_type':kind, 'entity_id':id,
                'path':'../../assets/icons/' + filename, 'sha256':'a'*64}
    path.write_text(json.dumps({'items':[row('item', 42, 'gift.webp'),
        row('common_key', 42, 'key.webp'), row('item', 43, 'one.webp'),
        row('item', 43, 'two.webp'), row('item', 44, '../bad.webp')]}))
    assert entity_icon_path(tmp_path, 'item', 42).name == 'gift.webp'
    assert entity_icon_path(tmp_path, 'common_key', 42).name == 'key.webp'
    assert entity_icon_path(tmp_path, 'item', 43) is None
    assert entity_icon_path(tmp_path, 'item', 44) is None
    assert entity_icon_path(tmp_path, 'unique_key', 42) is None
    assert entity_icon_path(tmp_path, 'item', None) is None


def _bundle_fixture(tmp_path, *, target_bytes=1024):
    import hashlib, json, runpy
    from gfl2tool.services import asset_bundles
    publisher = tmp_path / 'publisher'
    site = tmp_path / 'data/remote-api-cache/site'
    api = publisher / 'api/v1'
    api.mkdir(parents=True)
    rows = []
    for category, kind, variant, name in [('icons','item','default','a'), ('icons','item','default','b'), ('gacha','doll','default','c'), ('gacha','doll','skin','optional')]:
        rel = f'assets/{category}/{name}.webp'
        payload = name.encode() * 32
        path = publisher / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        rows.append(dict(category=category, entity_type=kind, variant=variant, path='../../'+rel, sha256=hashlib.sha256(payload).hexdigest()))
    (api/'images.json').write_text(json.dumps({'items':rows}))
    (api/'manifest.json').write_text(json.dumps({'data_version':'test','bundles':{'core_gzip':{'path':'core.gz'}}}))
    build = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools/build_api_asset_bundles.py'))['build']
    descriptor = build(publisher, target_bytes=target_bytes)
    assert build(publisher, target_bytes=target_bytes) == descriptor
    import shutil
    shutil.copytree(api, site/'api/v1', ignore=shutil.ignore_patterns('bundles'))
    return publisher, site, descriptor


def test_bulk_prefetch_installs_and_reuses_verified_shards(tmp_path, monkeypatch):
    import io
    from gfl2tool.services import asset_bundles, remote_assets
    publisher, site, descriptor = _bundle_fixture(tmp_path, target_bytes=40)
    seen = []
    def fetch(request, **kwargs):
        seen.append(request.full_url)
        return io.BytesIO((publisher/'api/v1/bundles'/request.full_url.rsplit('/',1)[-1]).read_bytes())
    monkeypatch.setattr(asset_bundles, 'urlopen', fetch)
    monkeypatch.setattr(remote_assets, 'ensure_cache_path', lambda *a, **k: (_ for _ in ()).throw(AssertionError('individual request')))
    root = tmp_path/'data'
    assert len(descriptor['parts']) == 3
    existing = site/'assets/icons/a.webp'
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b'a'*32)
    assert asset_bundles.needs_bundle_repair(site)
    progress = []
    assert remote_assets.prefetch_ui_assets(root, lambda a,b: progress.append((a,b))) == (2,2)
    assert len(seen) == 2 and progress[-1] == (2,2)
    assert (site/'assets/icons/b.webp').read_bytes() == b'b'*32
    assert (site/'assets/gacha/c.webp').read_bytes() == b'c'*32
    assert not (site/'assets/gacha/optional.webp').exists()
    assert not asset_bundles.needs_bundle_repair(site)
    assert remote_assets.prefetch_ui_assets(root) == (0,0) and len(seen) == 2


def test_bulk_corruption_does_not_publish_or_fall_back(tmp_path, monkeypatch):
    import io
    from gfl2tool.services import asset_bundles, remote_assets
    publisher, site, descriptor = _bundle_fixture(tmp_path)
    seen = []
    monkeypatch.setattr(asset_bundles, 'urlopen', lambda *a, **k: seen.append(1) or io.BytesIO(b'corrupt'))
    assert remote_assets.prefetch_ui_assets(tmp_path/'data') == (0,3)
    assert len(seen) == 1 and not (site/'assets').exists()


def test_bulk_cancellation_keeps_verified_previous_shard(tmp_path, monkeypatch):
    import io
    from gfl2tool.services import asset_bundles, remote_assets
    publisher, site, descriptor = _bundle_fixture(tmp_path, target_bytes=40)
    seen = []
    def fetch(request, **kwargs):
        seen.append(1)
        return io.BytesIO((publisher/'api/v1/bundles'/request.full_url.rsplit('/',1)[-1]).read_bytes())
    monkeypatch.setattr(asset_bundles, 'urlopen', fetch)
    progress = []
    assert remote_assets.prefetch_ui_assets(tmp_path/'data', lambda a,b: progress.append((a,b)), cancelled=lambda: (1,3) in progress) == (1,3)
    assert len(seen) == 1 and len(list((site/'assets').rglob('*.webp'))) == 1


def test_old_api_has_no_bulk_startup_requests(tmp_path, monkeypatch):
    import json
    from gfl2tool.services import asset_bundles, remote_assets
    _, site, _ = _bundle_fixture(tmp_path)
    (site/'api/v1/manifest.json').write_text(json.dumps({'data_version':'test','bundles':{}}))
    monkeypatch.setattr(asset_bundles, 'urlopen', lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected request')))
    assert remote_assets.prefetch_ui_assets(tmp_path/'data') == (0,0)


def test_archive_only_skin_repair_uses_shard_not_individual_url(tmp_path, monkeypatch):
    import json, hashlib, io, zipfile
    from gfl2tool.services import asset_bundles, remote_assets
    publisher, site, descriptor = _bundle_fixture(tmp_path)
    index_path = site/'api/v1/images.json'
    index = json.loads(index_path.read_text())
    for row in index['items']:
        row['filename'] = row['path'].split('/')[-1]
    index_path.write_text(json.dumps(index))
    name = 'assets/gacha/optional.webp'
    archive = publisher/'api/v1/bundles/ui-assets-skin.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr(name, b'optional'*32)
    data = archive.read_bytes()
    descriptor.update(coverage='all',storage='archive_only')
    descriptor['parts'].append(dict(path='bundles/'+archive.name, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), files=[name]))
    (site/'api/v1/manifest.json').write_text(json.dumps({'data_version':'test','bundles':{'ui_assets':descriptor}}))
    calls=[]
    def fetch(request, **kw):
        calls.append(request.full_url)
        return io.BytesIO((publisher/'api/v1/bundles'/request.full_url.rsplit('/',1)[-1]).read_bytes())
    monkeypatch.setattr(asset_bundles,'urlopen',fetch)
    monkeypatch.setattr(remote_assets,'urlopen',lambda *a,**k: (_ for _ in ()).throw(AssertionError('individual request')))
    assert remote_assets.ensure_cache_path(site/name)
    assert (site/name).read_bytes() == b'optional'*32
    assert len(calls)==1 and calls[0].endswith(archive.name)
    assert remote_assets.ensure_cache_path(site/name) and len(calls)==1
    assert remote_assets.prefetch_ui_assets(tmp_path/'data') == (3,3)
    assert not asset_bundles.needs_bundle_repair(site)
