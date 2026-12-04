from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from ..atomic_io import atomic_write_bytes
from .remote_catalog import DEFAULT_STATIC_API_URL


@lru_cache(maxsize=16)
def _program_dolls(path_text: str, revision: tuple[int, int]) -> dict[int, dict]:
    del revision
    path = Path(path_text)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    out: dict[int, dict] = {}
    items = payload.get("items") if isinstance(payload, dict) else None
    for row in items if isinstance(items, list) else []:
        if not isinstance(row, dict):
            continue
        try:
            did = int(row.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if did > 0:
            out[did] = dict(row)
    return out


def _revision(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
        return int(stat.st_mtime_ns), int(stat.st_size)
    except OSError:
        return 0, 0


def _asset_relative_path(data_root: Path, doll_id: int, kind: str) -> str:
    catalog_path = data_root / "reference_data" / "program_dolls.json"
    row = _program_dolls(str(catalog_path), _revision(catalog_path)).get(int(doll_id), {})
    assets = row.get("assets") if isinstance(row.get("assets"), dict) else {}
    key = "gacha" if kind == "gacha" else "portrait"
    return str(assets.get(key) or "").replace("\\", "/").lstrip("/")


def site_asset_cache_path(data_root: str | Path, relative_path: str | Path | None) -> Path | None:
    """Return the local cache target for one asset path advertised by program data."""
    relative = str(relative_path or "").replace("\\", "/").lstrip("/")
    if not relative or relative.startswith("../") or "/../" in f"/{relative}/":
        return None
    return Path(data_root) / "remote-api-cache" / "site" / relative


def remote_asset_cache_path(data_root: str | Path, doll_id: int, *, kind: str = "portrait") -> Path:
    """Return the active package/Pages cache path for a Doll image."""
    root = Path(data_root)
    relative = _asset_relative_path(root, int(doll_id), kind)
    if relative:
        return root / "remote-api-cache" / "site" / relative
    # Compatibility fallback for data created by v0.85-v0.90.
    suffix = "_gacha" if kind == "gacha" else ""
    return root / "master_data" / "illustrations" / f"doll_{int(doll_id)}{suffix}.png"


def request_from_cache_path(path: str | Path) -> tuple[int, str] | None:
    target = Path(path)
    name = target.name.lower()
    if name.startswith("doll_") and name.endswith(".png"):
        stem = target.stem
        body = stem[5:]
        if body.endswith("_gacha"):
            body = body[:-6]
            kind = "gacha"
        else:
            kind = "portrait"
        if body.isdigit() and int(body) > 0:
            return int(body), kind
    # New package paths are resolved through program_dolls.json rather than filename IDs.
    return None


def _data_root_from_site_asset(path: Path) -> Path | None:
    parts = path.parts
    try:
        index = parts.index("remote-api-cache")
    except ValueError:
        return None
    if index + 1 >= len(parts) or parts[index + 1] != "site":
        return None
    if index <= 0:
        return None
    return Path(*parts[:index])


@lru_cache(maxsize=8)
def _image_hash_index(path_text: str, revision: tuple[int, int]) -> dict[str, str]:
    """Index one manifest revision once, shared by individual image requests."""
    del revision
    payload = json.loads(Path(path_text).read_text(encoding="utf-8"))
    items = payload.get("items") if isinstance(payload, dict) else None
    out: dict[str, str] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        path_value = str(item.get("path") or "").replace("\\", "/")
        while path_value.startswith("../"):
            path_value = path_value[3:]
        # Preserve the original first matching entry behavior.
        out.setdefault(path_value, str(item.get("sha256") or "").lower())
    return out


def _expected_sha(data_root: Path, relative: str) -> str:
    index_path = data_root / "remote-api-cache" / "site" / "api/v1/images.json"
    target = relative.replace("\\", "/").lstrip("/")
    try:
        return _image_hash_index(str(index_path), _revision(index_path)).get(target, "")
    except (OSError, UnicodeError, json.JSONDecodeError):
        # A transient read failure must not become a cached empty index.
        return ""


def _has_asset_file(path: str | Path) -> bool:
    try:
        target = Path(path)
        return target.is_file() and target.stat().st_size > 0
    except OSError:
        return False


def ensure_cache_path(path: str | Path, *, timeout_override: int | None = None) -> bool:
    """Ensure one Pages-hosted image is available in the local static-site cache.

    Full Release/offline packages already contain their images, so this returns
    immediately. Archive-only APIs repair the containing verified shard;
    older APIs may fetch an individual image and verify its digest.
    """
    target = Path(path)
    if _has_asset_file(target):
        return True
    data_root = _data_root_from_site_asset(target)
    if data_root is None:
        return False
    try:
        relative = target.relative_to(data_root / "remote-api-cache" / "site").as_posix()
    except ValueError:
        return False
    if not relative.startswith("assets/"):
        return False
    from .asset_bundles import archive_only, install_ui_bundles
    site = data_root / 'remote-api-cache/site'
    if archive_only(site):
        try:
            install_ui_bundles(site, requested=relative)
            return _has_asset_file(target)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return False
    config_path = data_root / "remote-api.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    base = DEFAULT_STATIC_API_URL
    if not base:
        return False
    if not isinstance(config, dict):
        return False
    try:
        timeout = max(3, min(120, int(config.get("timeout_seconds") or 20)))
    except (TypeError, ValueError, OverflowError):
        timeout = 20
    if timeout_override is not None:
        timeout = min(timeout, max(3, int(timeout_override)))
    try:
        request = Request(urljoin(base + "/", relative), headers={"User-Agent": "GF2Tools-program-data/1"})
        with urlopen(request, timeout=timeout) as response:
            payload = response.read()
        if not payload:
            return False
        expected = _expected_sha(data_root, relative)
        if expected and hashlib.sha256(payload).hexdigest().lower() != expected:
            return False
        # atomic_write_bytes already uses a unique staging file and atomic replace.
        atomic_write_bytes(target, payload, durable=False)
        return target.stat().st_size > 0
    except (OSError, ValueError):
        return False


_REMOTE_ASSET_COMPAT_API = (request_from_cache_path,)


@lru_cache(maxsize=8)
def _entity_icon_index(path_text: str, revision: tuple[int, int]) -> dict[tuple[str, int], str]:
    """Use only explicit, unambiguous entity IDs from the API image manifest."""
    del revision
    payload = json.loads(Path(path_text).read_text(encoding="utf-8"))
    candidates = {}
    for row in payload.get("items", []) if isinstance(payload, dict) else []:
        if not isinstance(row, dict) or row.get("category") != "icons":
            continue
        kind = row.get("entity_type")
        entity_id = row.get("entity_id")
        if kind not in {"item", "common_key", "unique_key", "expansion_key", "combined_key", "remolding_core"} or type(entity_id) is not int or entity_id <= 0:
            continue
        relative = str(row.get("path") or "")
        while relative.startswith("../"):
            relative = relative[3:]
        if not relative.startswith("assets/icons/") or any(x in {"", ".", ".."} or ":" in x or "\\" in x for x in relative.split("/")):
            continue
        digest = str(row.get("sha256") or "")
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest.lower()):
            continue
        candidates.setdefault((kind, entity_id), set()).add(relative)
    return {key: next(iter(paths)) for key, paths in candidates.items() if len(paths) == 1}


def entity_icon_path(data_root: str | Path, kind: str, entity_id: int | None) -> Path | None:
    if type(entity_id) is not int or entity_id <= 0:
        return None
    index = Path(data_root) / "remote-api-cache/site/api/v1/images.json"
    try:
        relative = _entity_icon_index(str(index), _revision(index)).get((kind, entity_id))
    except (OSError, UnicodeError, ValueError, TypeError):
        return None
    return site_asset_cache_path(data_root, relative)


@lru_cache(maxsize=8)
def _doll_core_links(path_text: str, revision: tuple[int, int]):
    del revision
    payload = json.loads(Path(path_text).read_text(encoding="utf-8"))
    candidates = {}
    for row in payload.get("core_links", []):
        if not isinstance(row, dict):
            continue
        did, cid = row.get("id"), row.get("core_id")
        if type(did) is int and did > 0 and type(cid) is int and cid > 0:
            candidates.setdefault(did, []).append(cid)
    return {did: ids[0] for did, ids in candidates.items() if len(ids) == 1}


def doll_core_icon_path(data_root, doll_id):
    if type(doll_id) is not int or doll_id <= 0:
        return None
    path = Path(data_root) / "remote-api-cache/site/api/v1/account_reference.json"
    try:
        core_id = _doll_core_links(str(path), _revision(path)).get(doll_id)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None
    return entity_icon_path(data_root, "remolding_core", core_id)


def equipment_icon_path(data_root, kind, model_id):
    """Resolve a model ID in its actual namespace, never an inventory UID."""
    if isinstance(model_id, str) and model_id.isascii() and model_id.isdecimal():
        model_id = int(model_id)
    if type(model_id) is not int or model_id <= 0:
        return None
    if kind == 'keys':
        # Combined and derived keys use distinct typed IDs in the API.
        paths = {p for t in ('common_key', 'combined_key')
                 if (p := entity_icon_path(data_root, t, model_id)) is not None}
        return next(iter(paths)) if len(paths) == 1 else None
    if kind in {'support', 'item'}:
        return entity_icon_path(data_root, 'item', model_id)
    if kind == 'weapon':
        # Weapon art is a distinct namespace; use the explicit default model.
        index = Path(data_root) / 'remote-api-cache/site/api/v1/images.json'
        try:
            weapons = index.with_name("weapons.json")
            relative = _weapon_icon_index(str(index), _revision(index), str(weapons), _revision(weapons)).get(model_id)
        except (OSError, UnicodeError, ValueError, TypeError):
            return None
        return site_asset_cache_path(data_root, relative)
    return None


@lru_cache(maxsize=8)
def _weapon_icon_index(path_text, revision, weapons_text, weapons_revision):
    del revision, weapons_revision
    payload = json.loads(Path(path_text).read_text(encoding='utf-8'))
    candidates = {}
    for row in payload.get('items', []):
        if not isinstance(row, dict) or row.get('category') != 'weapons' or row.get('entity_type') != 'weapon' or row.get('variant') not in {'default', 'icon'}:
            continue
        ident = row.get('entity_id')
        if type(ident) is not int or ident <= 0:
            continue
        relative = str(row.get('path') or '')
        while relative.startswith('../'):
            relative = relative[3:]
        digest = str(row.get('sha256') or '')
        if not relative.startswith('assets/weapons/') or any(x in {'', '.', '..'} or ':' in x or '\\' in x for x in relative.split('/')) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest.lower()):
            continue
        candidates.setdefault(ident, set()).add(relative)
    selected = {k: next(iter(v)) for k,v in candidates.items() if len(v) == 1}
    # When an API model advertises a canonical image, accept it only when
    # the same ID explicitly indexes that path in images.json.
    try:
        models = json.loads(Path(weapons_text).read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError):
        return selected
    for row in models.get('items', []) if isinstance(models, dict) else []:
        if not isinstance(row, dict) or type(row.get('id')) is not int:
            continue
        ident = row['id']
        assets = row.get('assets')
        path = assets.get('image') if isinstance(assets, dict) else None
        if isinstance(path, str) and path in candidates.get(ident, set()):
            selected[ident] = path
    return selected


def ui_asset_warmup_plan(data_root, priority_item_ids=(), *, include_missing=False, include_default_art=False):
    """UI asset index, generic items first and common artwork last.

    Optional missing entries must have an explicit digest. Default character
    art can be included; alternate skins remain on-demand.
    """
    site = Path(data_root) / 'remote-api-cache/site'
    try:
        payload = json.loads((site / 'api/v1/images.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError):
        return []
    priority_item_ids = set(priority_item_ids)
    rows = payload.get('items') if isinstance(payload, dict) else None
    result = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        category, kind = row.get('category'), row.get('entity_type')
        relative = str(row.get('path') or '')
        while relative.startswith('../'):
            relative = relative[3:]
        categories = {'icons', 'portraits', 'weapons'} | ({'gacha'} if include_default_art else set())
        if category not in categories or not relative.startswith(f'assets/{category}/'):
            continue
        if any(x in {'', '.', '..'} or ':' in x or '\\' in x for x in relative.split('/')):
            continue
        if category in {'portraits', 'gacha'} and (kind != 'doll' or row.get('variant') != 'default'):
            continue
        if category == 'weapons' and (kind != 'weapon' or row.get('variant') not in {'default', 'icon'}):
            continue
        path = site / relative
        if not _has_asset_file(path):
            digest = row.get('sha256')
            if not include_missing or not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest.lower()):
                continue
        priority = (category != 'icons' or kind != 'item' or row.get('entity_id') in priority_item_ids
                    or str(row.get('source_name') or '').startswith('Support_'))
        result[str(path)] = bool(result.get(str(path)) or priority)
    return sorted(result.items(), key=lambda pair: (pair[1], pair[0]))


def prefetch_ui_assets(data_root, on_progress=None, *, cancelled=None, on_status=None):
    """Install advertised bulk UI archives; old APIs retain lazy image loading."""
    from .asset_bundles import install_ui_bundles
    site = Path(data_root) / 'remote-api-cache/site'
    try:
        return install_ui_bundles(site, on_progress, cancelled=cancelled, on_status=on_status)
    except FileNotFoundError:
        return 0, 0
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        if on_status:
            on_status(f"이미지 압축 묶음 정보 오류 · {exc}")
        return 0, 1
