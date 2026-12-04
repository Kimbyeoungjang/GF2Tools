"""RC73 asset and page lifecycle regression tests (native Qt optional)."""
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gfl2tool.services import remote_assets as assets
from gfl2tool.qtui import data
from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from test_job_lifecycle import methods


def _site(root):
    site = root / 'remote-api-cache' / 'site'
    index = site / 'api/v1/images.json'
    index.parent.mkdir(parents=True)
    return site, index


def test_image_manifest_index_is_reused_and_refreshes(tmp_path, monkeypatch):
    _, index = _site(tmp_path)
    index.write_text(json.dumps({'items': [{'path': '../assets/a.png', 'sha256': 'AA'},
        {'path': 'assets/a.png', 'sha256': 'duplicate'}, {'path': 'assets/b.png', 'sha256': 'BB'}]}))
    original = Path.read_text
    reads = []
    def tracked(path, *args, **kwargs):
        if path == index:
            reads.append(path)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', tracked)
    assert assets._expected_sha(tmp_path, 'assets/a.png') == 'aa'
    assert assets._expected_sha(tmp_path, 'assets/b.png') == 'bb'
    assert len(reads) == 1
    index.write_text(json.dumps({'items': [{'path': 'assets/a.png', 'sha256': 'CC'}]}))
    assert assets._expected_sha(tmp_path, 'assets/a.png') == 'cc'
    assert assets._expected_sha(tmp_path, 'assets/b.png') == ''
    assert len(reads) == 2


def test_transient_manifest_read_failure_not_cached(tmp_path, monkeypatch):
    _, index = _site(tmp_path)
    index.write_text(json.dumps({'items': [{'path': 'assets/a.png', 'sha256': 'aa'}]}))
    original = Path.read_text
    def fail(path, *args, **kwargs):
        if path == index:
            raise OSError('temporary')
        return original(path, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'read_text', fail)
        assert assets._expected_sha(tmp_path, 'assets/a.png') == ''
    assert assets._expected_sha(tmp_path, 'assets/a.png') == 'aa'


@pytest.mark.parametrize('value', ['oops', [], {}, float('inf')])
def test_bad_asset_timeout_uses_default(tmp_path, monkeypatch, value):
    site, index = _site(tmp_path)
    (tmp_path / 'remote-api.json').write_text(json.dumps({'timeout_seconds': value}))
    payload = b'asset'
    index.write_text(json.dumps({'items': [{'path': 'assets/a.png', 'sha256': hashlib.sha256(payload).hexdigest()}]}))
    opener = Mock(return_value=io.BytesIO(payload))
    monkeypatch.setattr(assets, 'urlopen', opener)
    target = site / 'assets/a.png'
    assert assets.ensure_cache_path(target)
    assert opener.call_args.kwargs['timeout'] == 20
    assert target.read_bytes() == payload
    assert not list(target.parent.glob('*.tmp'))


@pytest.mark.parametrize('payload', [b'', b'wrong'])
def test_empty_or_invalid_hash_asset_not_published(tmp_path, monkeypatch, payload):
    site, index = _site(tmp_path)
    (tmp_path / 'remote-api.json').write_text('{}')
    index.write_text(json.dumps({'items': [{'path': 'assets/a.png', 'sha256': hashlib.sha256(b'valid').hexdigest()}]}))
    monkeypatch.setattr(assets, 'urlopen', Mock(return_value=io.BytesIO(payload)))
    target = site / 'assets/a.png'
    assert not assets.ensure_cache_path(target)
    assert not target.exists()


def test_non_object_asset_configuration_and_manifest_are_safe(tmp_path, monkeypatch):
    site, index = _site(tmp_path)
    (tmp_path / 'remote-api.json').write_text('[]')
    index.write_text('{"items": 42}')
    opener = Mock()
    monkeypatch.setattr(assets, 'urlopen', opener)
    assert not assets.ensure_cache_path(site / 'assets/a.png')
    opener.assert_not_called()
    assert assets._expected_sha(tmp_path, 'assets/a.png') == ''
    catalog = tmp_path / 'reference_data/program_dolls.json'
    catalog.parent.mkdir()
    catalog.write_text('{"items": 42}')
    assert assets.remote_asset_cache_path(tmp_path, 1052).name == 'doll_1052.png'


def test_deferred_refresh_timer_cancels_on_deactivation_and_requeues():
    fn = methods('pages/base.py', 'DeferredRefreshPage', 'set_active', 'request_refresh', '_dispatch_refresh')
    page = SimpleNamespace(_page_active=False, _refresh_queued=False, _refresh_timer=Mock(),
                           on_activated=Mock(), on_deactivated=Mock(), refresh=Mock(), refreshFailed=Mock())
    page.request_refresh = lambda: fn.request_refresh(page)
    fn.set_active(page, True)
    fn.set_active(page, True)
    page._refresh_timer.start.assert_called_once_with(0)
    fn.set_active(page, False)
    page._refresh_timer.stop.assert_called_once()
    assert not page._refresh_queued
    fn._dispatch_refresh(page)
    page.refresh.assert_not_called()
    fn.set_active(page, True)
    fn._dispatch_refresh(page)
    page.refresh.assert_called_once()
    assert not page._refresh_queued


def test_null_portrait_notifies_consumer_and_releases_pending():
    fn = methods('images.py', 'PortraitLoader', '_ready')._ready
    loader = SimpleNamespace(_pending={'a'}, _requests_suspended=False, _file_revision=lambda _: (1, 1),
                             _remember_failure=Mock(), imageFailed=Mock(), imageReady=Mock())
    fn(loader, ('a', (1, 1), None))
    assert not loader._pending
    loader._remember_failure.assert_called_once_with('a', (1, 1))
    loader.imageFailed.emit.assert_called_once_with('a')
    loader.imageReady.emit.assert_not_called()


def test_catalog_path_cache_reuses_and_prunes_removed_entries(tmp_path, monkeypatch):
    with Repository(tmp_path / 'db') as repo:
        repo.replace_dolls([Doll(1008, '네메시스', 60, 1)])
        catalog = data.OwnedDollCatalog(repo)
        resolve = Mock(wraps=data.resolve_gacha_art_path)
        monkeypatch.setattr(data, 'resolve_gacha_art_path', resolve)
        first = catalog.entries_with_portraits()
        catalog.entries_with_portraits()
        assert resolve.call_count == len(first)
        repo.replace_dolls([])
        assert catalog.entries_with_portraits() == []
        assert not catalog._portrait_cache and not catalog._gacha_cache
        repo.replace_dolls([Doll(1008, '네메시스', 60, 1)])
        catalog.entries_with_portraits()
        assert resolve.call_count == len(first) * 2
        catalog.invalidate()
        assert not catalog._portrait_cache and not catalog._gacha_cache
