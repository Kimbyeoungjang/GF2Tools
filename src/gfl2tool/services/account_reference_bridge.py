"""GF2Tools 2.0 local account/reference bridge. No game or network access.

Only the caller's explicitly trusted API package or bundled publisher mirror
may seed reference caches. Account backups never supply trusted reference data.
"""
from __future__ import annotations
import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path
from collections import defaultdict
from ..atomic_io import atomic_write_bytes
from gf2_account_import.account_import_session import _read_account_session
from gf2_account_import.reference_data import baseline, use_snapshot
from gf2_account_import.bundle_import import archive_snapshot, MAX_MEMBER
from gf2_account_import.reference_data import BASELINE_SHA256, SCHEMA, parse_index, load_index

PREFIX = 'api/v1/exporter-reference/'
HEX = re.compile(r'[0-9a-f]{64}')
MAX_PACKAGE = 512 * 1024 * 1024
MAX_META = 2 * 1024 * 1024

class ReferenceUnavailable(ValueError):
    """A matching trusted reference is not installed."""


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError('duplicate JSON field')
        result[k] = v
    return result


def _json(raw):
    return json.loads(raw, object_pairs_hook=_unique)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _read(z, name, limit):
    info = z.getinfo(name)
    if info.is_dir() or info.flag_bits & 1 or info.file_size > limit:
        raise ValueError('invalid archive member')
    with z.open(info) as f:
        raw = f.read(limit + 1)
    if len(raw) != info.file_size or len(raw) > limit:
        raise ValueError('invalid archive member size')
    return raw


def backup_reference(path):
    """Untrusted manifest hint only; importer validates the complete ZIP later."""
    raw = archive_snapshot(path)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            raise ValueError('duplicate backup member')
        m = _json(_read(z, 'manifest.json', MAX_MEMBER))
    if 'reference_data' not in m:
        return BASELINE_SHA256, _sha(raw)
    ref = m['reference_data']
    if not isinstance(ref, dict) or set(ref) != {'schema', 'sha256'} or ref['schema'] != SCHEMA or not isinstance(ref['sha256'], str) or not HEX.fullmatch(ref['sha256']):
        raise ValueError('invalid backup reference hint')
    return ref['sha256'], _sha(raw)


def _io_path(path):
    """Use extended absolute Win32 paths independently of LongPathsEnabled."""
    path = Path(path)
    if os.name != 'nt':
        return path
    value = os.path.abspath(path)
    if value.startswith('\\\\?\\'):
        return Path(value)
    if value.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + value[2:])
    return Path('\\\\?\\' + value)


def _store(root, index_raw, pack):
    entry = parse_index(index_raw)
    if len(pack) != entry['bytes'] or _sha(pack) != entry['sha256']:
        raise ValueError('reference archive mismatch')
    entry = {**entry, 'file': 'pack.zip'}
    index_raw = (json.dumps(entry, sort_keys=True, indent=2) + '\n').encode('utf-8')
    parent = _io_path(root) / 'v3'
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / entry['sha256']
    if target.exists():
        index = target / 'reference_data.json'
        if load_index(index).sha256 != entry['reference_sha256'] or index.read_bytes() != index_raw:
            raise ValueError('existing reference cache mismatch')
        return index
    with tempfile.TemporaryDirectory(prefix='.s-', dir=parent) as tmp:
        stage = Path(tmp) / 'p'
        stage.mkdir()
        index = stage / 'reference_data.json'
        atomic_write_bytes(index, index_raw)
        atomic_write_bytes(stage / entry['file'], pack)
        if load_index(index).sha256 != entry['reference_sha256']:
            raise ValueError('reference identity mismatch')
        # Concurrent installs may win; revalidate the winner, never overwrite.
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
        index = target / 'reference_data.json'
        if load_index(index).sha256 != entry['reference_sha256'] or index.read_bytes() != index_raw:
            raise ValueError('reference cache mismatch')
        return index


def _reference_base(manifest, identity):
    """Resolve an exact content identity from the compact manifest or legacy layout."""
    paths = manifest.get('exporter_reference_packs')
    if paths is None:
        return 'exporter-reference/' + identity + '/'
    if not isinstance(paths, dict):
        raise ValueError('invalid reference archive path map')
    relative = paths.get(identity)
    if relative is None:
        raise ReferenceUnavailable('matching reference absent from archive')
    if not isinstance(relative, str) or not re.fullmatch(r'exporter-reference/table/(?:[0-9]{1,16}|history)/[0-9a-f]{16}/', relative):
        raise ValueError('invalid compact reference path')
    return relative


def _check_reference_base(manifest, identity, entry, relative):
    if entry['reference_sha256'] != identity:
        raise ValueError('reference index identity mismatch')
    if manifest.get('exporter_reference_packs') is not None:
        if entry['file'] != 'pack.zip' or relative.split('/')[-2] != entry['sha256'][:16]:
            raise ValueError('compact reference digest mismatch')
        latest = manifest.get('exporter_reference') or {}
        if latest.get('status') == 'approved' and latest.get('reference_sha256') == identity:
            expected = f"exporter-reference/table/{manifest['source_table_version']}/{entry['sha256'][:16]}/"
            if relative != expected or latest.get('compact_path') != relative:
                raise ValueError('compact reference approval path mismatch')


def install_from_offline_package(package, root, identity):
    """Install one exact snapshot from a user-designated trusted API package.

    Verifies the package inventory entries used here, not unrelated images.
    Hash consistency is not publisher authentication. No bulk extraction.
    """
    if not isinstance(identity, str) or not HEX.fullmatch(identity):
        raise ValueError('invalid reference identity')
    path = Path(package)
    if path.stat().st_size > MAX_PACKAGE:
        raise ValueError('offline package too large')
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if len(names) > 20000 or len(names) != len(set(names)):
            raise ValueError('invalid package inventory')
        pm = _json(_read(z, 'gfl2tools-package.json', MAX_META))
        if pm.get('schema_id') != 'gfl2-tools-offline-data-package' or pm.get('schema_version') != 2:
            raise ValueError('unsupported offline package')
        files = {}
        for row in pm['files']:
            if row['path'] in files:
                raise ValueError('duplicate package path')
            files[row['path']] = row
        def checked(name, limit=MAX_META):
            raw = _read(z, name, limit)
            entry = files[name]
            if entry['bytes'] != len(raw) or entry['sha256'] != _sha(raw):
                raise ValueError('offline package member mismatch')
            return raw
        manifest = _json(checked('api/v1/manifest.json'))
        if manifest['data_version'] != pm['data_version'] or manifest['source_table_version'] != pm['source_table_version']:
            raise ValueError('package version mismatch')
        if manifest.get('exporter_reference_archive') != 'exporter-reference/':
            raise ReferenceUnavailable('reference archive absent')
        relative = _reference_base(manifest, identity)
        base = 'api/v1/' + relative
        if base + 'reference_data.json' not in files:
            raise ReferenceUnavailable('matching reference absent from offline package')
        index_raw = checked(base + 'reference_data.json', 8192)
        entry = parse_index(index_raw)
        _check_reference_base(manifest, identity, entry, relative)
        latest = manifest.get('exporter_reference', {})
        if latest.get('reference_sha256') == identity:
            approval = _json(checked(PREFIX + 'approval.json'))
            if (latest.get('status') != 'approved' or latest.get('source_table_version') != manifest['source_table_version']
                or approval.get('schema') != 'gf2-reference-approval-1' or approval.get('status') != 'approved'
                or approval.get('reference_sha256') != identity or approval.get('source_table_version') != manifest['source_table_version']
                or approval.get('reference_input') != manifest.get('reference_input')
                or parse_index(checked(PREFIX + 'latest.json', 8192)) != entry):
                raise ValueError('reference approval mismatch')
        pack = checked(base + entry['file'], 16 * 1024 * 1024)
    return _store(root, index_raw, pack)


def resolve_reference(identity, root, *, trusted_package=None, bundled_index=None):
    """Return the verified index path for callers that need the path."""
    index, _ = _resolve_reference_snapshot(identity, root, trusted_package=trusted_package,
                                           bundled_index=bundled_index)
    return index


def _resolve_reference_snapshot(identity, root, *, trusted_package=None, bundled_index=None):
    """Return the verified path and immutable snapshot from the same read."""
    if not isinstance(identity, str) or not HEX.fullmatch(identity):
        raise ValueError('invalid reference identity')
    if identity == BASELINE_SHA256:
        return None, baseline()
    root = _io_path(root)
    for index in sorted((root / 'v3').glob('*/reference_data.json')):
        try:
            with index.open('rb') as stream:
                entry = parse_index(stream.read(8193))
            if entry['reference_sha256'] != identity or entry['sha256'] != index.parent.name:
                continue
            snapshot = load_index(index)
            return index, snapshot
        except (OSError, ValueError):
            continue
    # Legacy paths can exceed MAX_PATH even when the new cache fits. Use the
    # extended Windows syntax for the migration read, not for publisher names.
    legacy_root = root.absolute()
    if os.name == 'nt':
        value = str(legacy_root)
        if not value.startswith('\\\\?\\'):
            value = ('\\\\?\\UNC\\' + value[2:] if value.startswith('\\\\')
                     else '\\\\?\\' + value)
        legacy_root = Path(value)
    for index in sorted((legacy_root / 'v2').glob('*/reference_data.json')) + sorted((legacy_root / identity).glob('*/reference_data.json')):
        try:
            with index.open('rb') as stream:
                raw = stream.read(8193)
            entry = parse_index(raw)
            if entry['reference_sha256'] != identity or entry['sha256'] != index.parent.name:
                continue
            snapshot = load_index(index)
            with (index.parent / entry['file']).open('rb') as stream:
                pack = stream.read(16 * 1024 * 1024 + 1)
        except (OSError, ValueError):
            continue
        # Leave the old cache intact; migration never changes active data.
        try:
            migrated = _store(root, raw, pack)
            return migrated, load_index(migrated)
        except (OSError, ValueError):
            # A read-only old installation can still use its verified snapshot.
            return index, snapshot
    if bundled_index is not None:
        index = Path(bundled_index)
        snapshot = load_index(index)
        if snapshot.sha256 == identity:
            return index, snapshot
    if trusted_package is not None:
        index = install_from_offline_package(trusted_package, root, identity)
        snapshot = load_index(index)
        if snapshot.sha256 != identity:
            raise ValueError('reference identity mismatch')
        return index, snapshot
    raise ReferenceUnavailable('matching trusted reference not installed')


def import_account(path, root, *, trusted_package=None, bundled_index=None, require_sidecars=False, include_bundle=False):
    """Read locally, with exact reference identity and no implicit newest fallback."""
    identity, digest = backup_reference(path)
    _, snapshot = _resolve_reference_snapshot(identity, root, trusted_package=trusted_package,
                                               bundled_index=bundled_index)
    with use_snapshot(snapshot):
        result = _read_account_session(path, require_sidecars=require_sidecars,
                                       include_bundle=include_bundle)
    session = result[0] if include_bundle else result
    if session['bundle_sha256'] != digest or session['reference_data']['sha256'] != identity:
        raise ValueError('backup changed during reference selection')
    return result


def saved_formations(session):
    """Position-preserving UI projection; never fill an empty slot or guess codes."""
    rows = session['rows']
    groups = []
    tables = ('formation_slot_equipment_refs.csv', 'formation_slot_key_ids.csv', 'formation_slot_skill_variants.csv', 'formation_slot_skills.csv')
    by_group = defaultdict(list)
    detail = {name: defaultdict(list) for name in tables}
    for slot in rows.get('formation_slots.csv', []):
        by_group[slot['formation_position']].append(dict(slot))
    for name in tables:
        for row in rows.get(name, []):
            detail[name][(row['formation_position'], row['slot_position'])].append(dict(row))
    for group in sorted(rows.get('formation_saved_groups.csv', []), key=lambda r: int(r['formation_position'])):
        slots = sorted(by_group[group['formation_position']], key=lambda r: int(r['slot_position']))
        for slot in slots:
            key = (group['formation_position'], slot['slot_position'])
            slot['details'] = {name: detail[name][key] for name in tables}
        groups.append({'group': dict(group), 'slots': slots})
    return groups


def support_formations(session):
    """Preserve observed support slots and candidate/status fields without calculation."""
    rows = session['rows']
    tables = ('support_frame_slots.csv', 'support_special_slots.csv')
    details = {name: defaultdict(list) for name in tables}
    for name in tables:
        for row in rows.get(name, []):
            details[name][row['formation_position']].append(dict(row))
    return [
        {'formation': dict(row), 'frame_slots': sorted(details[tables[0]][row['position']], key=lambda r: (int(r['frame_id']), int(r['slot_position']))),
         'special_slots': sorted(details[tables[1]][row['position']], key=lambda r: int(r['slot_position']))}
        for row in sorted(rows.get('support_formations.csv', []), key=lambda r: int(r['position']))
    ]


def account_preview(session):
    """Small read-only summary for a local import confirmation screen."""
    rows = session['rows']
    counts = {}
    for key, filename in (('dolls', 'dolls.csv'), ('weapons', 'weapons.csv'),
                          ('attachments', 'attachments.csv'), ('common_keys', 'common_keys.csv'),
                          ('items', 'items.csv'), ('remolding', 'remolding_details.csv'),
                          ('saved_formations', 'formation_saved_groups.csv'), ('support_formations', 'support_formations.csv')):
        # Absent dataset differs from a present but empty dataset.
        counts[key] = len(rows[filename]) if filename in rows else None
    return {'reference_data': dict(session['reference_data']),
            'sidecar_status': dict(session['sidecar_status']), 'counts': counts}


def application_reference_cache(data_root):
    return Path(data_root) / 'reference_data' / 'account_packs'


def reference_for_identity(identity, data_root=None):
    """Resolve a verified archive identity without reopening its account ZIP."""
    cache, bundled = _application_reference_locations(data_root)
    try:
        return resolve_reference(identity, cache, bundled_index=bundled)
    except ReferenceUnavailable as exc:
        raise ReferenceUnavailable('백업에 대응하는 참조 팩이 없습니다. 공식 프로그램 데이터 ZIP을 설치하세요.') from exc


def read_application_bundle(path, data_root=None):
    from gf2_account_import.bundle_import import read_bundle
    snapshot, digest = application_snapshot(path, data_root)
    with use_snapshot(snapshot):
        bundle = read_bundle(path)
    if bundle.archive_sha256 != digest:
        raise ValueError('backup changed during reference selection')
    return bundle


def application_snapshot(path, data_root=None):
    """Resolve once; bind the verified snapshot to the original archive digest."""
    identity, digest = backup_reference(path)
    cache, bundled = _application_reference_locations(data_root)
    try:
        _, snapshot = _resolve_reference_snapshot(identity, cache, bundled_index=bundled)
    except ReferenceUnavailable as exc:
        raise ReferenceUnavailable('백업에 대응하는 참조 팩이 없습니다. 공식 프로그램 데이터 ZIP을 설치하세요.') from exc
    return snapshot, digest


def _application_reference_locations(data_root):
    bundled = Path(__file__).resolve().parents[1] / 'reference_data' / 'approved_reference' / 'reference_data.json'
    cache = application_reference_cache(data_root) if data_root is not None else bundled.parent / '.no-cache'
    return cache, bundled if bundled.is_file() else None


def read_application_session(path, data_root=None, *, include_bundle=False):
    cache, bundled = _application_reference_locations(data_root)
    try:
        return import_account(path, cache, bundled_index=bundled, include_bundle=include_bundle)
    except ReferenceUnavailable as exc:
        raise ReferenceUnavailable('백업에 대응하는 참조 팩이 없습니다. 공식 프로그램 데이터 ZIP을 설치하세요.') from exc


def stage_reference_archive(site, cache):
    """Validate/install public immutable archives before activating a mirror.

    A previously approved historical archive is accepted from a trusted mirror;
    a current pointer additionally requires matching approval metadata.
    Cache additions are non-destructive; they do not select an active snapshot.
    """
    api = _io_path(site) / 'api/v1'
    manifest = _json((api / 'manifest.json').read_bytes())
    latest = manifest.get('exporter_reference') or {}
    if not isinstance(latest, dict):
        raise ValueError('invalid reference pointer')
    approved = latest.get('status') == 'approved'
    if manifest.get('exporter_reference_archive') != 'exporter-reference/':
        if approved:
            raise ValueError('approved reference archive missing')
        return 0
    archive = api / 'exporter-reference'
    if approved:
        identity = latest.get('reference_sha256')
        if not isinstance(identity, str) or not HEX.fullmatch(identity):
            raise ValueError('invalid approved reference identity')
        approval = _json((archive / 'approval.json').read_bytes())
        pointer = parse_index((archive / 'latest.json').read_bytes())
        if (latest.get('source_table_version') != manifest['source_table_version']
                or approval.get('schema') != 'gf2-reference-approval-1'
                or approval.get('status') != 'approved'
                or approval.get('reference_sha256') != identity
                or approval.get('source_table_version') != manifest['source_table_version']
                or approval.get('reference_input') != manifest.get('reference_input')
                or pointer['reference_sha256'] != identity
                or parse_index((api / _reference_base(manifest, identity) / 'reference_data.json').read_bytes()) != pointer):
            raise ValueError('reference approval mismatch')
    elif (archive / 'latest.json').exists() or (archive / 'approval.json').exists():
        # Older approved pointers can remain in API generated with newer Table.
        # Preserve exact archives, do not treat pointer as a current approval.
        pass
    count = 0
    paths = manifest.get('exporter_reference_packs')
    indices = sorted(archive.glob('*/reference_data.json')) if paths is None else sorted(archive.glob('table/*/*/reference_data.json'))
    for index in indices:
        raw = index.read_bytes()
        entry = parse_index(raw)
        relative = index.parent.relative_to(api).as_posix() + '/'
        if relative != _reference_base(manifest, entry['reference_sha256']):
            raise ValueError('reference directory mismatch')
        _check_reference_base(manifest, entry['reference_sha256'], entry, relative)
        pack_path = index.parent / entry['file']
        if pack_path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError('reference archive too large')
        _store(cache, raw, pack_path.read_bytes())
        count += 1
    if approved:
        from .loadout_reference import stage_compatibility
        index = resolve_reference(identity, cache)
        if index is not None:
            stage_compatibility(api, cache, load_index(index), manifest)
    return count
