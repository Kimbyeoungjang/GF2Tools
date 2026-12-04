"""Read-only release artifact verification against the current approved source."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import zipfile

import package_release


BINARY_MANIFEST = 'release-binary.json'
BINARY_ROOTS = {'GF2Tools.exe', 'GF2ToolsUpdater.exe', '_internal', 'ocr',
                'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md',
                'THIRD_PARTY_LICENSES', BINARY_MANIFEST}
BINARY_REQUIRED = {'GF2Tools.exe', 'GF2ToolsUpdater.exe', 'README.md', 'LICENSE',
                   'THIRD_PARTY_NOTICES.md', BINARY_MANIFEST,
                   'ocr/engine/tesseract.exe', 'ocr/engine/tessdata/kor.traineddata',
                   'ocr/engine/tessdata/eng.traineddata',
                   '_internal/gfl2tool/resources/fonts/PretendardVariable.ttf',
                   'THIRD_PARTY_LICENSES/Pretendard-OFL-1.1.txt'}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sidecars(directory, stem, version, kind):
    archive = directory / (stem + '.zip')
    checksum = directory / (stem + '.sha256')
    meta = json.loads((directory / (stem + '.release.json')).read_text(encoding='utf-8'))
    digest = package_release.sha256(archive)
    _require(checksum.read_text(encoding='utf-8').strip() == f'{digest}  {archive.name}', 'Checksum sidecar mismatch')
    _require(all(meta.get(k) == v for k, v in {'version': version, 'kind': kind,
             'archive': archive.name, 'sha256': digest}.items()), 'Release sidecar mismatch')
    return archive, meta


def _members(zf):
    names = set()
    folded = set()
    for entry in zf.infolist():
        name = entry.filename
        parts = name.split('/')
        _require(not entry.is_dir() and not stat.S_ISLNK(entry.external_attr >> 16)
                 and not any(p in ('', '.', '..') or p.endswith((' ', '.')) for p in parts)
                 and not any(c in name for c in '\\:\x00<>\"|?*')
                 and not any(re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]', p.split('.')[0], re.I) for p in parts)
                 and not any(ord(c) < 32 for c in name)
                 and name.casefold() not in folded, 'Unsafe or duplicate archive member')
        names.add(name)
        folded.add(name.casefold())
    _require(not any('/'.join(n.split('/')[:i]).casefold() in folded
                     for n in names for i in range(1, len(n.split('/')))), 'Archive member is also a parent directory')
    return names


def _verify_hashes(zf, hashes):
    for name, expected in hashes.items():
        _require(isinstance(expected, str) and re.fullmatch(r'[0-9a-f]{64}', expected) is not None,
                 'Invalid manifest digest')
        digest = hashlib.sha256()
        with zf.open(name) as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        _require(digest.hexdigest() == expected, 'Archive content hash mismatch')


def verify_source(directory, version):
    archive, meta = _sidecars(directory, package_release._source_release_stem(version), version, 'source')
    files = package_release.release_files()
    hashes = {p.relative_to(package_release.ROOT).as_posix(): package_release.sha256(p) for p in files}
    with zipfile.ZipFile(archive) as zf:
        names = _members(zf)
        _require(names == set(hashes) | {'release-source.json'}, 'Source member set mismatch')
        _require(meta.get('file_count') == len(names) and meta.get('source_integrity_manifest') == 'release-source.json',
                 'Source metadata mismatch')
        _require(json.loads(zf.read('release-source.json')) == json.loads(package_release.source_manifest(version, files)),
                 'Source integrity manifest mismatch')
        _verify_hashes(zf, hashes)
    return {'archive': archive.name, 'members': len(names)}


def verify_binary(directory, version):
    archive, meta = _sidecars(directory, f'GF2Tools-v{version}-win64', version, 'windows-binary')
    _require(meta.get('schema') == 1 and meta.get('entrypoint') == 'GF2Tools.exe'
             and meta.get('binary_manifest') == BINARY_MANIFEST, 'Binary metadata mismatch')
    with zipfile.ZipFile(archive) as zf:
        names = _members(zf)
        _require(BINARY_REQUIRED <= names and all(n.split('/')[0] in BINARY_ROOTS for n in names), 'Binary member set mismatch')
        manifest = json.loads(zf.read(BINARY_MANIFEST))
        _require(all(manifest.get(k) == v for k, v in {'schema': 1, 'kind': 'gfl2-tools-windows-binary',
                 'version': version, 'architecture': 'win64', 'entrypoint': 'GF2Tools.exe',
                 'updater': 'GF2ToolsUpdater.exe'}.items()), 'Binary integrity metadata mismatch')
        roots = manifest.get('owned_roots')
        _require(isinstance(roots, list) and len(roots) == len(BINARY_ROOTS) and set(roots) == BINARY_ROOTS,
                 'Binary owned roots mismatch')
        hashes = manifest.get('files')
        _require(isinstance(hashes, dict) and set(hashes) == names - {BINARY_MANIFEST}, 'Binary hash coverage mismatch')
        _require(all(zf.getinfo(n).file_size > 0 for n in BINARY_REQUIRED), 'Empty required binary member')
        _verify_hashes(zf, hashes)
    return {'archive': archive.name, 'members': len(names)}


def verify_pair(directory, version):
    return {'version': version, 'source': verify_source(directory / 'source', version),
            'binary': verify_binary(directory, version), 'scope': 'artifact_integrity_only'}


def build_summary(directory, version, report):
    """Check the built launchers and report paths without cmd.exe substitution."""
    bundle = directory / f'GF2Tools-v{version}-win64'
    archive = directory / report['binary']['archive']
    with zipfile.ZipFile(archive) as zf:
        hashes = json.loads(zf.read(BINARY_MANIFEST))['files']
    for name in ('GF2Tools.exe', 'GF2ToolsUpdater.exe'):
        target = bundle / name
        _require(target.is_file(), f'Missing built launcher: {name}')
        _require(package_release.sha256(target) == hashes[name], f'Built launcher hash mismatch: {name}')
    return {
        'Run': bundle / 'GF2Tools.exe',
        'GitHub Release asset': archive,
        'GPLv3 corresponding source': directory / 'source' / report['source']['archive'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=package_release.ROOT / 'release')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--source-only', action='store_true', help='Verify source artifacts directly in --output')
    mode.add_argument('--source-stem', action='store_true', help='Print canonical source archive stem')
    mode.add_argument('--build-summary', action='store_true', help='Check built launchers and print verified release paths')
    args = parser.parse_args()
    try:
        version = package_release.package_version()
        if args.source_stem:
            print(package_release._source_release_stem(version))
            return 0
        report = verify_source(args.output, version) if args.source_only else verify_pair(args.output, version)
        paths = build_summary(args.output, version, report) if args.build_summary else {}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        for label, path in paths.items():
            print(f'[GFL2 Tools] {label}: {path}')
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, zipfile.BadZipFile) as exc:
        print(f'Release verification failed: {exc}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
