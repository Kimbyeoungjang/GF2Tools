"""Versioned static API UI image packs. No archive member is trusted by name alone."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import tempfile
from time import monotonic
from threading import RLock
import zipfile
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from .remote_catalog import DEFAULT_STATIC_API_URL, _safe_relative
from ..atomic_io import atomic_write_bytes

MAX_PACK_BYTES = 64 * 1024 * 1024
MAX_IMAGE_BYTES = 32 * 1024 * 1024
HEX = re.compile(r'[0-9a-f]{64}')


def ui_entries(site: Path, *, all_images=False) -> dict[str, str]:
    payload = json.loads((site / 'api/v1/images.json').read_text(encoding='utf-8'))
    entries = {}
    folded = set()
    for row in payload['items']:
        if not isinstance(row, dict):
            continue
        category, kind, variant = (row.get(k) for k in ('category', 'entity_type', 'variant'))
        if not all_images and category not in {'icons', 'portraits', 'gacha', 'weapons'}:
            continue
        if not all_images and category in {'portraits', 'gacha'} and (kind != 'doll' or variant != 'default'):
            continue
        if not all_images and category == 'weapons' and (kind != 'weapon' or variant not in {'default', 'icon'}):
            continue
        rel = str(row.get('path') or '')
        while rel.startswith('../'):
            rel = rel[3:]
        if not rel.startswith(f'assets/{category}/') or (all_images and rel != f"assets/{category}/{row.get('filename')}"):
            if all_images:
                raise ValueError('Invalid indexed image path')
            continue
        digest = str(row.get('sha256') or '').lower()
        if not HEX.fullmatch(digest):
            if all_images:
                raise ValueError('Missing indexed image digest')
            continue
        rel = _safe_relative(rel)
        if rel in entries and entries[rel] == digest:
            continue
        if rel.casefold() in folded:
            raise ValueError('Duplicate or conflicting UI image path')
        entries[rel] = digest
        folded.add(rel.casefold())
    return entries


def bundle_plan(site: Path):
    manifest = json.loads((site / 'api/v1/manifest.json').read_text(encoding='utf-8'))
    descriptor = manifest.get('bundles', {}).get('ui_assets')
    if descriptor is None:
        return None, {}
    if not isinstance(descriptor, dict) or descriptor.get('schema_version') != 1 or descriptor.get('data_version') != manifest.get('data_version'):
        raise ValueError('Invalid UI asset bundle version')
    if descriptor.get('coverage') not in (None, 'all') or descriptor.get('storage') not in (None, 'archive_only'):
        raise ValueError('Invalid image bundle policy')
    if descriptor.get('storage') == 'archive_only' and descriptor.get('coverage') != 'all':
        raise ValueError('Archive-only export must cover all images')
    entries = ui_entries(site, all_images=descriptor.get('coverage') == 'all')
    parts = descriptor.get('parts')
    if not isinstance(parts, list) or len(parts) > 2048:
        raise ValueError('Invalid UI asset bundle parts')
    seen, archive_paths = set(), set()
    for part in parts:
        rel = _safe_relative(part['path'])
        if not rel.startswith('bundles/ui-assets-') or not rel.endswith('.zip') or rel.casefold() in archive_paths:
            raise ValueError('Invalid UI asset archive path')
        archive_paths.add(rel.casefold())
        if type(part['bytes']) is not int or not 0 < part['bytes'] <= MAX_PACK_BYTES or not HEX.fullmatch(part['sha256']):
            raise ValueError('Invalid UI asset archive metadata')
        files = part['files']
        if not isinstance(files, list) or not files:
            raise ValueError('Empty UI asset archive')
        for name in files:
            if name not in entries or name in seen:
                raise ValueError('Invalid or duplicate UI asset member')
            seen.add(name)
    if seen != set(entries):
        raise ValueError('Incomplete UI asset bundle index')
    return parts, entries


def _present(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def needs_bundle_repair(site: Path) -> bool:
    try:
        parts, entries = bundle_plan(site)
        return parts is not None and any(not _present(site / name) for name in entries)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


_install_lock = RLock()
_failed_shards = {}

def archive_only(site: Path) -> bool:
    try:
        manifest = json.loads((site/'api/v1/manifest.json').read_text(encoding='utf-8'))
        return manifest.get('bundles', {}).get('ui_assets', {}).get('storage') == 'archive_only'
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def install_ui_bundles(site: Path, on_progress=None, *, cancelled=None, on_status=None, requested=None):
    # Serialize on-demand repairs and initial prefetch to avoid duplicate shard requests.
    with _install_lock:
        return _install_ui_bundles(site, on_progress, cancelled=cancelled, on_status=on_status, requested=requested)


def _install_ui_bundles(site: Path, on_progress=None, *, cancelled=None, on_status=None, requested=None):
    """Fetch only shards with missing members. Verify entire shard before publishing any member."""
    parts, entries = bundle_plan(site)
    if parts is None:
        return 0, 0
    missing = {name for name in entries if not _present(site / name)}
    total, installed = len(missing), 0
    if requested is not None:
        if requested not in missing:
            return 0, 0
        members = {name for part in parts if requested in part['files'] for name in part['files']}
        missing.intersection_update(members)
        total = len(missing)
    if on_progress:
        on_progress(0, total)
    if not total:
        return 0, 0
    pending = [p for p in parts if missing.intersection(p['files'])]
    def stopped():
        return bool(cancelled and cancelled())
    for i, part in enumerate(pending, 1):
        if stopped():
            break
        failure_key = (str(site), part['path'])
        if requested is not None and monotonic() - _failed_shards.get(failure_key, -1e9) < 30:
            break
        try:
            with tempfile.TemporaryDirectory(prefix='gf2-ui-assets-') as tmp:
                root = Path(tmp)
                archive_path = root / 'part.zip'
                digest = hashlib.sha256()
                received = 0
                last = 0.0
                label = f'이미지 압축 묶음 {i}/{len(pending)}'
                if on_status:
                    on_status(f'{label} · 다운로드 시작')
                request = Request(urljoin(DEFAULT_STATIC_API_URL + '/api/v1/', part['path']), headers={'User-Agent': 'GF2Tools-program-data/1'})
                with urlopen(request, timeout=20) as response, archive_path.open('wb') as stream:
                    while True:
                        if stopped():
                            return installed, total
                        chunk = response.read(256 * 1024)
                        if not chunk:
                            break
                        received += len(chunk)
                        if received > part['bytes']:
                            raise ValueError('UI archive exceeds declared size')
                        digest.update(chunk)
                        stream.write(chunk)
                        if on_status and (monotonic() - last >= 0.25 or received == part["bytes"]):
                            on_status(f'{label} · {received / 1048576:.1f}/{part["bytes"] / 1048576:.1f} MiB ({received * 100 // part["bytes"]}%)')
                            last = monotonic()
                if received != part['bytes'] or digest.hexdigest() != part['sha256']:
                    raise ValueError('UI archive SHA-256 or size mismatch')
                if on_status:
                    on_status(f'{label} · 이미지 검증 및 압축 해제 중')
                with zipfile.ZipFile(archive_path) as archive:
                    infos = archive.infolist()
                    if len(infos) != len(part['files']) or {x.filename for x in infos} != set(part['files']):
                        raise ValueError('UI archive member mismatch')
                    if sum(x.file_size for x in infos) > MAX_PACK_BYTES:
                        raise ValueError('UI archive expanded size exceeds limit')
                    for info in infos:
                        if stopped():
                            return installed, total
                        if info.is_dir() or not 0 < info.file_size <= MAX_IMAGE_BYTES:
                            raise ValueError('Invalid UI image size')
                        payload = archive.read(info)
                        if hashlib.sha256(payload).hexdigest() != entries[info.filename]:
                            raise ValueError('UI image SHA-256 mismatch')
                        if info.filename in missing:
                            target = root / 'verified' / info.filename
                            target.parent.mkdir(parents=True, exist_ok=True)
                            atomic_write_bytes(target, payload, durable=False)
                for name in part['files']:
                    if stopped():
                        return installed, total
                    if name in missing:
                        atomic_write_bytes(site / name, (root / 'verified' / name).read_bytes(), durable=False)
                        installed += 1
                _failed_shards.pop(failure_key, None)
                if on_progress:
                    on_progress(installed, total)
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as exc:
            _failed_shards[failure_key] = monotonic()
            if on_status:
                on_status(f'이미지 압축 묶음 설치 실패 · {exc}')
            break  # no hundreds of individual requests on failure
    return installed, total
