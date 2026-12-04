"""Run AFTER generating the static API, BEFORE publishing its manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from gfl2tool.services.asset_bundles import MAX_IMAGE_BYTES, MAX_PACK_BYTES, ui_entries
from gfl2tool.atomic_io import atomic_write_json


def build(site: Path, *, target_bytes=48 * 1024 * 1024):
    if not 0 < target_bytes <= 48 * 1024 * 1024:
        raise ValueError('Invalid shard size')
    manifest_path = site / 'api/v1/manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if not isinstance(manifest.get('data_version'), str) or not manifest['data_version']:
        raise ValueError('Missing API data_version')
    entries = ui_entries(site)
    if not entries:
        raise ValueError('No indexed UI images')
    groups, group, size = [], [], 0
    for name in sorted(entries):
        path = site / name
        if not path.is_file() or not 0 < path.stat().st_size <= MAX_IMAGE_BYTES:
            raise ValueError(f'Missing or oversized image: {name}')
        if group and size + path.stat().st_size > target_bytes:
            groups.append(group)
            group, size = [], 0
        group.append(name)
        size += path.stat().st_size
    if group:
        groups.append(group)
    directory = site / 'api/v1/bundles'
    directory.mkdir(parents=True, exist_ok=True)
    parts = []
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        for group in groups:
            target = Path(tmp) / 'part.zip'
            with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
                for name in group:
                    payload = (site / name).read_bytes()
                    if hashlib.sha256(payload).hexdigest() != entries[name]:
                        raise ValueError(f'Image SHA-256 mismatch: {name}')
                    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, payload, compresslevel=3)
            if target.stat().st_size > MAX_PACK_BYTES:
                raise ValueError('Archive exceeds maximum size')
            with target.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            filename = f'ui-assets-{digest}.zip'
            parts.append({'path': f'bundles/{filename}', 'sha256': digest, 'bytes': target.stat().st_size, 'files': group})
            target.replace(directory / filename)
    descriptor = {'schema_version': 1, 'data_version': manifest['data_version'], 'parts': parts}
    manifest.setdefault('bundles', {})['ui_assets'] = descriptor
    atomic_write_json(manifest_path, manifest, ensure_ascii=False, indent=2)
    return descriptor


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site', type=Path, help='Generated API root containing latest.json, api/v1 and assets')
    args = parser.parse_args()
    result = build(args.site)
    print(f"{len(result['parts'])} archives, {sum(len(p['files']) for p in result['parts'])} images, "
          f"{sum(p['bytes'] for p in result['parts']) / 1048576:.1f} MiB")
