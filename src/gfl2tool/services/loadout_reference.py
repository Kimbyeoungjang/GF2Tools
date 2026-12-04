"""Derive equipment compatibility from the approved, version-matched API mirror.

Never infer slot compatibility from a model number or an account backup.
The publisher's account_reference dataset is the authority for raw slot types.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
from importlib.resources import files
from pathlib import Path

from ..atomic_io import atomic_write_bytes

DATASETS = ('dolls', 'weapons', 'account_reference', 'common_keys')
MAX_DATASET = 16 * 1024 * 1024


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _id(value):
    if type(value) is not int or value <= 0:
        raise ValueError('invalid compatibility ID')
    return value


def _index(rows):
    if not isinstance(rows, list):
        raise ValueError('invalid compatibility rows')
    out = {}
    for row in rows:
        key = _id(row['id'])
        if key in out:
            raise ValueError('duplicate compatibility ID')
        out[key] = row
    return out


def _name(row):
    value = row.get('name_ko')
    return value if isinstance(value, str) and value else str(row['id'])


def _pack_ids(snapshot, name, key):
    raw = snapshot.data['static_tables/' + name + '.csv']
    return {int(r[key]) for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))}


def bundled_compatibility():
    return json.loads(files('gfl2tool').joinpath('reference_data/loadout_compatibility.json').read_text(encoding='utf-8'))


def derive_compatibility(snapshot, manifest, payloads):
    """Inputs must originate from a validated publisher mirror, not a user CSV."""
    version = manifest['source_table_version']
    latest = manifest['exporter_reference']
    if latest.get('status') != 'approved' or latest.get('reference_sha256') != snapshot.sha256 or latest.get('source_table_version') != version:
        raise ValueError('compatibility approval mismatch')
    decoded = {}
    for key in DATASETS:
        meta = manifest['files'][key]
        raw = payloads[key]
        if meta['path'] != key + '.json' or len(raw) > MAX_DATASET or meta['bytes'] != len(raw) or meta['sha256'] != _sha(raw):
            raise ValueError('compatibility dataset digest mismatch: ' + key)
        data = json.loads(raw)
        if data.get('schema_version') != 1 or data.get('source_table_version') != version or data.get('count') != len(data['items']):
            raise ValueError('compatibility dataset version mismatch: ' + key)
        decoded[key] = data
    a = decoded['account_reference']
    dolls = _index(decoded['dolls']['items'])
    weapons = _index(decoded['weapons']['items'])
    parts = _index(a['part_models'])
    keys = _index(decoded['common_keys']['items'])
    items = _index(a['items'])
    # Equality prevents a partial or differently versioned API from silently
    # making a known model disappear. Other account CSV semantics stay unchanged.
    for rows, name, col in ((dolls, 'doll_stat_model_reference', 'doll_id'),
                            (weapons, 'weapon_growth_limits', 'model_id'),
                            (parts, 'attachment_set_model_reference', 'part_model_id'),
                            (keys, 'common_key_model_reference', 'key_id')):
        if set(rows) != _pack_ids(snapshot, name, col):
            raise ValueError('compatibility model inventory mismatch: ' + name)
    weapon_models = _index(a['weapon_models'])
    if set(weapon_models) != set(weapons) or any(r['weapon_type_id'] != weapon_models[k]['weapon_type_id'] for k, r in weapons.items()):
        raise ValueError('compatibility weapon type mismatch')
    doll_types = {str(k): _id(r['weapon_type_id']) for k, r in dolls.items()}
    weapon_types = {str(k): [_id(r['weapon_type_id']), _name(r)] for k, r in weapons.items()}
    types = {}
    pairs = set()
    for k, row in _index(a['part_types']).items():
        weapon, slot = row['weapon_type_id'], row['slot_type_raw']
        if weapon is None and slot is None:
            continue
        pair = (_id(weapon), _id(slot))
        if pair in pairs:
            raise ValueError('ambiguous compatibility slot')
        pairs.add(pair)
        types[str(k)] = [*pair, _name(row)]
    # The existing editor supports exactly four slots per weapon type.
    for weapon in set(doll_types.values()) | {r[0] for r in weapon_types.values()}:
        if sum(w == weapon for w, _ in pairs) != 4:
            raise ValueError('unsupported compatibility slot count')
    part_models = {}
    for k, row in parts.items():
        typ = row['part_type_id']
        if typ is None:
            continue
        if str(_id(typ)) not in types or k not in items:
            raise ValueError('unknown compatibility part type')
        part_models[str(k)] = [typ, _name(items[k])]
    return {'schema': 1, 'reference_sha256': snapshot.sha256, 'source_table_version': version,
            'dolls': doll_types, 'weapons': weapon_types, 'parts': part_models,
            'types': types, 'key_names': {str(k): _name(r) for k, r in keys.items()}}


def _target(cache, identity):
    return Path(cache) / identity / 'loadout-catalog' / 'catalog.json'


def _read_cache(path, identity):
    with path.open('rb') as handle:
        raw = handle.read(MAX_DATASET + 1)
    if len(raw) > MAX_DATASET:
        raise ValueError('compatibility cache too large')
    envelope = json.loads(raw)
    catalog = envelope['catalog']
    if envelope['sha256'] != _sha(_encode(catalog)) or catalog['schema'] != 1 or catalog['reference_sha256'] != identity:
        raise ValueError('compatibility cache mismatch')
    return catalog


def resolve_compatibility(snapshot, cache):
    path = _target(cache, snapshot.sha256)
    if path.exists():
        return _read_cache(path, snapshot.sha256)
    bundled = bundled_compatibility()
    if bundled['reference_sha256'] == snapshot.sha256:
        return bundled
    raise ValueError('계정 참조와 일치하는 장비 호환성 데이터가 없습니다. 해당 버전의 승인된 API 데이터를 설치하세요.')


def stage_compatibility(api, cache, snapshot, manifest):
    """Save an immutable per-reference catalog; never replace a conflicting one."""
    payloads = {}
    for key in DATASETS:
        with (Path(api) / (key + '.json')).open('rb') as handle:
            payloads[key] = handle.read(MAX_DATASET + 1)
    catalog = derive_compatibility(snapshot, manifest, payloads)
    path = _target(cache, snapshot.sha256)
    bundled = bundled_compatibility()
    def equivalent(previous):
        return {k: v for k, v in previous.items() if k != 'source_table_version'} == {k: v for k, v in catalog.items() if k != 'source_table_version'}
    if bundled['reference_sha256'] == snapshot.sha256 and not equivalent(bundled):
        raise ValueError('compatibility conflicts with bundled reference')
    if path.exists():
        if not equivalent(_read_cache(path, snapshot.sha256)):
            raise ValueError('compatibility conflicts with installed reference')
        return
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.loadout-', dir=path.parent.parent) as directory:
        stage = Path(directory) / 'catalog'
        stage.mkdir()
        atomic_write_bytes(stage / path.name, _encode({'catalog': catalog, 'sha256': _sha(_encode(catalog))}))
        try:
            stage.rename(path.parent)
        except OSError:
            if not path.is_file() or not equivalent(_read_cache(path, snapshot.sha256)):
                raise
