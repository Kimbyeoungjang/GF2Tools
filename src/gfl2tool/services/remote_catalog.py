from __future__ import annotations

from dataclasses import dataclass, replace
from contextvars import ContextVar
from time import monotonic
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any
from urllib.parse import urljoin
from urllib.request import Request, urlopen
import zipfile

from .data_operation_guard import exclusive_data_operation
from .. import reference
from ..atomic_io import atomic_write_bytes, atomic_write_json


REMOTE_CONFIG_NAME = "remote-api.json"
REMOTE_CACHE_DIR = "remote-api-cache"
ACTIVE_SITE_DIR = "site"
_RECOVERY_TARGETS = frozenset({REMOTE_CONFIG_NAME, "account_reference.json", "program_version.json",
                               "dolls.json", "doll_asset_aliases.json", "program_dolls.json",
                               "program_remolding_catalog.json", "tactic_equipment_catalog.json"})
PACKAGE_SCHEMA_ID = "gfl2-tools-offline-data-package"
PACKAGE_SCHEMA_VERSION = 2
_DATASET_KEY_RE = re.compile(r"^[a-z0-9_]+$")
PAGES_SUPPLEMENTAL_DATASETS = ("unclassified_polarity_plans", "account_reference")
DEFAULT_GITHUB_RELEASE_URL = ""  # Legacy configuration key; no network release provider.
DEFAULT_STATIC_API_URL = "https://raw.githubusercontent.com/Kimbyeoungjang/GF2Tools-api/main"

DEFAULT_REMOTE_API_CONFIG: dict[str, Any] = {
    "schema": 5,
    "enabled": True,
    "github_release_url": DEFAULT_GITHUB_RELEASE_URL,
    "pages_base_url": DEFAULT_STATIC_API_URL,
    # Compatibility alias for the static API root.
    "base_url": DEFAULT_STATIC_API_URL,
    "timeout_seconds": 20,
    "active_provider": "",
    "data_version": "",
    "game_version": "",
    "github_release_tag": "",
}


@dataclass(frozen=True)
class RemoteCatalogStartupResult:
    configured: bool
    config_path: Path
    cache_dir: Path
    message: str


@dataclass(frozen=True)
class RemoteCatalogSyncResult:
    configured: bool
    changed: bool
    message: str
    provider: str = ""
    data_version: str = ""
    game_version: str = ""
    failed: bool = False
    cancelled: bool = False


@dataclass(frozen=True)
class RemoteCatalogUpdateCheck:
    configured: bool
    reachable: bool
    update_available: bool
    message: str
    provider: str = ""
    current_game_version: str = ""
    latest_game_version: str = ""
    current_data_version: str = ""
    latest_data_version: str = ""


def _compact_reference_path(manifest, entry):
    compact = manifest['exporter_reference'].get('compact_path')
    if compact is None:
        return None
    table = manifest.get('source_table_version')
    if not isinstance(table, str) or not re.fullmatch(r'[0-9]{1,16}', table):
        raise ValueError('invalid compact table version')
    expected = f'exporter-reference/table/{table}/{entry["sha256"][:16]}/'
    if compact != expected:
        raise ValueError('invalid compact archive path')
    return expected


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _verified_json_bytes(payload: bytes, metadata: dict, label: str) -> bytes:
    """Recover publisher newline bytes only when the declared digest matches.

    Git text normalization can turn CRLF into LF after manifest generation.
    Never relax SHA-256 or byte count; the returned bytes are the declared ones.
    """
    expected = str(metadata.get('sha256') or '').lower()
    size = metadata.get('bytes')
    if not expected:
        return payload
    candidates = [payload]
    lf = payload.replace(b'\r\n', b'\n')
    for alternative in (lf, lf.replace(b'\n', b'\r\n')):
        if alternative not in candidates:
            candidates.append(alternative)
    for candidate in candidates:
        if (size is None or size == len(candidate)) and _sha256_bytes(candidate) == expected:
            return candidate
    raise ValueError(f'{label} SHA-256 검증에 실패했습니다.')


def _sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _matching_bundle_json(payload, metadata):
    if not isinstance(payload, dict) or not isinstance(metadata, dict):
        return None
    for options in ({"separators": (",", ":")}, {"indent": 2}):
        text = json.dumps(payload, ensure_ascii=False, **options)
        for suffix in ("\n", ""):
            raw = (text + suffix).encode("utf-8")
            if len(raw) == metadata.get("bytes") and _sha256_bytes(raw) == metadata.get("sha256"):
                return raw
    return None


def _safe_relative(value: object) -> str:
    text = str(value or "").replace("\\", "/")
    parts = text.split("/")
    if (
        not text or text.startswith("/") or
        any(part in {"", ".", ".."} or part.endswith((" ", "."))
            or re.search(r'[<>:"|?*#%\x00-\x1f]', part)
            or re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)',
                            part.split(".", 1)[0].rstrip(), re.IGNORECASE)
            for part in parts)
    ):
        raise ValueError(f"안전하지 않은 패키지 경로입니다: {value}")
    return text


def _dataset_items(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    return [dict(item) for item in payload.get("items") or [] if isinstance(item, dict)]


class CatalogCancelled(RuntimeError):
    """Cancellation before the atomic installation boundary."""


# Context-local callbacks preserve independent service calls and the existing
# download/activation interfaces used by offline and test providers.
_sync_callbacks = ContextVar("catalog_sync_callbacks", default=(None, None))


def _checkpoint(message=None):
    progress, cancelled = _sync_callbacks.get()
    if cancelled and cancelled():
        raise CatalogCancelled("프로그램 데이터 다운로드를 취소했습니다.")
    if message and progress:
        progress(message)


class CatalogRecoveryError(RuntimeError):
    """An interrupted installation requires recovery before data is used."""


class RemoteCatalogBootstrap:
    """Official static API delivery; offline ZIP is an explicit local import."""

    def __init__(self, data_root: str | Path):
        self.data_root = Path(data_root)
        self.config_path = self.data_root / REMOTE_CONFIG_NAME
        from .account_reference_bridge import _io_path
        self.cache_dir = _io_path(self.data_root / REMOTE_CACHE_DIR)
        self.site_dir = self.cache_dir / ACTIVE_SITE_DIR

    @exclusive_data_operation("self", attribute="data_root")
    def ensure_placeholder(self) -> RemoteCatalogStartupResult:
        return self._ensure_placeholder()

    def _ensure_placeholder(self) -> RemoteCatalogStartupResult:
        self._require_program_restore_recovered()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._recover_interrupted_install()
        original = self._read_config()
        payload = dict(original) if original is not None else dict(DEFAULT_REMOTE_API_CONFIG)
        for key, default in DEFAULT_REMOTE_API_CONFIG.items():
            payload.setdefault(key, default)
        payload.update(schema=5, enabled=True, github_release_url="",
                       pages_base_url=DEFAULT_STATIC_API_URL, base_url=DEFAULT_STATIC_API_URL)
        # The old release tag is not an identity of the static API.
        payload["github_release_tag"] = ""
        if payload != original:
            atomic_write_json(self.config_path, payload, ensure_ascii=False, indent=2)
        configured = True
        version = str(payload.get("data_version") or "").strip()
        message = (
            f"프로그램 데이터 {version} · 다운로드 주소 설정됨" if configured and version
            else "프로그램 데이터 다운로드 주소 설정됨" if configured
            else "프로그램 데이터 다운로드 주소가 설정되지 않았습니다."
        )
        return RemoteCatalogStartupResult(configured, self.config_path, self.cache_dir, message)

    def _read_config(self) -> dict[str, Any] | None:
        try:
            payload = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def load_config(self) -> dict[str, Any]:
        payload = self._read_config()
        return payload if payload is not None else dict(DEFAULT_REMOTE_API_CONFIG)

    def pages_base_url(self) -> str:
        return DEFAULT_STATIC_API_URL

    @exclusive_data_operation("self", attribute="data_root")
    def startup_sync(self) -> RemoteCatalogStartupResult:
        # This method only prepares/migrates local state. MainWindow schedules
        # sync_now() on a worker after the first frame when a provider is configured.
        return self._ensure_placeholder()

    def _timeout(self) -> int:
        try:
            return max(3, min(120, int(self.load_config().get("timeout_seconds") or 20)))
        except (TypeError, ValueError, OverflowError):
            return 20

    def _download(self, url: str) -> bytes:
        request = Request(url, headers={"User-Agent": "GF2Tools-program-data/1", "Accept": "application/vnd.github+json"})
        label = url.rsplit("/", 1)[-1]
        _checkpoint(f"다운로드 · {label}")
        with urlopen(request, timeout=self._timeout()) as response:
            if _sync_callbacks.get() == (None, None):
                return response.read()
            chunks = []
            received = 0
            last = monotonic()
            while True:
                _checkpoint()
                chunk = response.read(128 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
                received += len(chunk)
                if monotonic() - last >= 0.5:
                    _checkpoint(f"다운로드 · {label} · {received / 1048576:.1f} MiB")
                    last = monotonic()
            _checkpoint(f"다운로드 완료 · {label} · {received / 1048576:.1f} MiB")
            return b"".join(chunks)

    @staticmethod
    def _version_tuple(value: str) -> tuple[int, ...]:
        values = [int(part) for part in re.findall(r"\d+", str(value or ""))]
        return tuple(values)

    @classmethod
    def _version_is_newer(cls, latest: str, current: str) -> bool:
        latest_parts = cls._version_tuple(latest)
        current_parts = cls._version_tuple(current)
        if not latest_parts:
            return False
        if not current_parts:
            return True
        width = max(len(latest_parts), len(current_parts))
        return latest_parts + (0,) * (width - len(latest_parts)) > current_parts + (0,) * (width - len(current_parts))

    @classmethod
    def _catalog_update_available(cls, *, current_game, latest_game, current_data="", latest_data=""):
        if current_data and latest_data:
            return cls._version_is_newer(latest_data, current_data)
        return cls._version_is_newer(latest_game, current_game)

    def _installed_version_info(self) -> dict[str, str]:
        payload: dict[str, Any] = {}
        local = self.data_root / "reference_data" / "program_version.json"
        if local.is_file():
            try:
                raw = json.loads(local.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    payload = raw
            except (OSError, UnicodeError, json.JSONDecodeError):
                payload = {}
        if not payload:
            try:
                payload = reference.program_version()
            except Exception:
                payload = {}
        config = self.load_config()
        return {
            "game_version": str(payload.get("game_version") or config.get("game_version") or "").strip(),
            "data_version": str(payload.get("data_version") or config.get("data_version") or "").strip(),
        }

    def _latest_static_info(self, base_url: str) -> dict[str, str]:
        root = str(base_url or "").strip().rstrip("/") + "/"
        _checkpoint("기본 데이터 · 최신 버전 확인 중")
        latest_raw = self._download(urljoin(root, "latest.json"))
        latest = json.loads(latest_raw.decode("utf-8"))
        if not isinstance(latest, dict):
            raise ValueError("정적 API latest.json 형식이 올바르지 않습니다.")
        game_version = str(latest.get("game_version") or "").strip()
        if not game_version:
            try:
                game = json.loads(self._download(urljoin(root, "api/v1/game_version.json")).decode("utf-8"))
            except Exception:
                game = {}
            if isinstance(game, dict):
                game_version = str(game.get("game_version") or "").strip()

        manifest_rel = _safe_relative(latest.get("manifest") or "api/v1/manifest.json")
        manifest_raw = self._download(urljoin(root, manifest_rel))
        self._validate_manifest_version(latest, manifest_raw)
        return {
            "game_version": game_version,
            "data_version": str(latest.get("data_version") or "").strip(),
            "manifest_sha256": _sha256_bytes(manifest_raw),
        }

    @staticmethod
    def _validate_manifest_version(latest: dict, manifest_raw: bytes) -> dict:
        data_version = latest.get("data_version")
        if not isinstance(data_version, str) or not data_version.strip():
            raise ValueError("latest.json의 data_version이 없습니다.")
        manifest = json.loads(manifest_raw.decode("utf-8"))
        if not isinstance(manifest, dict) or manifest.get("data_version") != data_version:
            raise ValueError("latest.json과 manifest의 data_version이 일치하지 않습니다.")
        return manifest

    def _installed_static_manifest_sha256(self) -> str:
        path = self.site_dir / "api/v1/manifest.json"
        try:
            return _sha256_bytes(path.read_bytes()) if path.is_file() else ""
        except OSError:
            return ""

    def _installed_catalog_complete(self) -> bool:
        # The site manifest alone cannot establish that activation output exists.
        reference_dir = self.data_root / "reference_data"
        try:
            self._validate_core_site(self.site_dir)
            for name in _RECOVERY_TARGETS - {REMOTE_CONFIG_NAME}:
                self._read_site_json(reference_dir, name)
        except (OSError, ValueError, TypeError, OverflowError):
            return False
        return True

    def installed_display_version(self) -> str:
        """Return the concise version label users should see for installed data."""
        current = self._installed_version_info()
        return str(current.get("game_version") or current.get("data_version") or "").strip()

    def installed_identity(self) -> str:
        current = self._installed_version_info()
        return "|".join((current["game_version"], current["data_version"], self._installed_static_manifest_sha256())) if any(current.values()) else ""

    @exclusive_data_operation("self", attribute="data_root")
    def check_for_update(self, *, progress=None, cancelled=None) -> RemoteCatalogUpdateCheck:
        token = _sync_callbacks.set((progress, cancelled))
        try:
            _checkpoint("기본 데이터 · 최신 버전 확인 중")
            return self._check_for_update()
        finally:
            _sync_callbacks.reset(token)

    def _check_for_update(self) -> RemoteCatalogUpdateCheck:
        self._ensure_placeholder()
        pages = self.pages_base_url()
        current = self._installed_version_info()
        errors: list[str] = []
        if pages:
            try:
                latest = self._latest_static_info(pages)
                latest_game = str(latest.get("game_version") or "").strip()
                latest_data = str(latest.get("data_version") or "").strip()
                available = self._catalog_update_available(
                    current_game=current["game_version"],
                    latest_game=latest_game,
                    current_data=current["data_version"],
                    latest_data=latest_data,
                )
                latest_manifest = str(latest.get("manifest_sha256") or "").strip()
                installed_manifest = self._installed_static_manifest_sha256()
                if not available and latest_manifest and latest_manifest != installed_manifest:
                    # Static mirrors can receive a corrected export without a
                    # game/table version bump.  Comparing the manifest content
                    # gives that revision a stable one-shot identity as well.
                    available = True
                if latest_manifest and installed_manifest and not self._installed_catalog_complete():
                    available = True
                if not available:
                    from .asset_bundles import needs_bundle_repair
                    available = needs_bundle_repair(self.site_dir)
                current_display = current["game_version"] or current["data_version"]
                message = (
                    f"새 프로그램 데이터가 있습니다: {current_display or '미설치'} → {latest_game or current_display or '버전 미상'}"
                    if available else f"현재 데이터가 최신입니다: {current_display or latest_game or '버전 미상'}"
                )
                return RemoteCatalogUpdateCheck(True, True, available, message, "정적 API", current_display, latest_game, current["data_version"], latest_data)
            except Exception as exc:
                errors.append(f"정적 API: {exc}")
        configured = bool(pages)
        message = "프로그램 데이터 서버에 접근하지 못했습니다. 데이터 동기화에서 오프라인 패키지를 직접 가져와 주세요."
        if errors:
            message += "\n" + "\n".join(errors)
        return RemoteCatalogUpdateCheck(configured, False, False, message, "", current["game_version"], "", current["data_version"], "")

    @exclusive_data_operation("self", attribute="data_root")
    def sync_now(self, *, prepare_images=False, progress=None, cancelled=None) -> RemoteCatalogSyncResult:
        token = _sync_callbacks.set((progress, cancelled))
        try:
            _checkpoint("기본 데이터 · 설치 준비 중")
            self._require_no_pending_full_restore()
            self._ensure_placeholder()
            result = self._sync_pages(self.pages_base_url())
        except CatalogCancelled as exc:
            return RemoteCatalogSyncResult(True, False, str(exc), cancelled=True)
        except Exception as exc:
            return RemoteCatalogSyncResult(True, False, f"프로그램 데이터 다운로드 실패: {exc}", failed=True)
        finally:
            _sync_callbacks.reset(token)
        # The catalog is already committed. Cancelling optional image work must
        # not claim that the installed data was rolled back.
        if cancelled and cancelled():
            return replace(result, cancelled=True, message=result.message + " · 이미지 준비 생략")
        if prepare_images and not result.failed:
            from .remote_assets import prefetch_ui_assets
            def image_progress(done, total):
                if progress:
                    progress(f"기본 데이터 설치 완료 · 이미지 준비 {done:,}/{total:,} ({done * 100 // max(total, 1)}%)")
            try:
                if progress is None and cancelled is None:
                    fetched, missing = prefetch_ui_assets(self.data_root)
                else:
                    fetched, missing = prefetch_ui_assets(self.data_root, image_progress, cancelled=cancelled, on_status=progress)
            except (OSError, ValueError, RuntimeError):
                fetched, missing = 0, 1
            if missing:
                result = replace(result, changed=result.changed or fetched > 0,
                                 message=result.message + f' · 미다운로드 이미지 {fetched}/{missing} 준비')
            if cancelled and cancelled():
                result = replace(result, cancelled=True, message=result.message + " · 이미지 준비 취소")
        return result

    @exclusive_data_operation("self", attribute="data_root")
    def install_offline_package(
        self,
        package_path: str | Path,
        *,
        provider: str = "오프라인 패키지",
    ) -> RemoteCatalogSyncResult:
        self._require_no_pending_full_restore()
        self._recover_interrupted_install()
        package_path = Path(package_path)
        if not package_path.is_file():
            raise ValueError("오프라인 데이터 패키지를 찾을 수 없습니다.")
        with zipfile.ZipFile(package_path, "r") as archive:
            if "gfl2tools-package.json" not in archive.namelist():
                raise ValueError("gfl2tools-package.json이 없는 GF2Tools 오프라인 패키지입니다.")
            package = json.loads(archive.read("gfl2tools-package.json").decode("utf-8"))
            if not isinstance(package, dict) or package.get("schema_id") != PACKAGE_SCHEMA_ID:
                raise ValueError("지원하지 않는 오프라인 패키지 schema입니다.")
            if int(package.get("schema_version") or 0) != PACKAGE_SCHEMA_VERSION:
                raise ValueError("지원하지 않는 오프라인 패키지 schema version입니다.")
            files = package.get("files") or []
            if not isinstance(files, list) or not files:
                raise ValueError("오프라인 패키지 파일 manifest가 비어 있습니다.")
            names = set(archive.namelist())
            if len(names) != len(archive.namelist()):
                raise ValueError('오프라인 패키지에 중복 파일이 있습니다.')
            declared = {"gfl2tools-package.json"}
            for entry in files:
                if not isinstance(entry, dict):
                    raise ValueError("오프라인 패키지 파일 manifest가 올바르지 않습니다.")
                rel = _safe_relative(entry.get("path"))
                if rel.casefold() in declared:
                    raise ValueError('오프라인 패키지 manifest에 중복 경로가 있습니다.')
                declared.add(rel.casefold())
                if rel not in names:
                    raise ValueError(f"패키지 파일이 누락되었습니다: {rel}")
                info = archive.getinfo(rel)
                if type(entry.get("bytes")) is not int or entry["bytes"] != info.file_size or info.is_dir():
                    raise ValueError(f"패키지 파일 크기가 일치하지 않습니다: {rel}")
                raw = archive.read(rel)
                if entry["bytes"] != len(raw):
                    raise ValueError(f"패키지 파일 크기가 일치하지 않습니다: {rel}")
                if str(entry.get("sha256") or "").lower() != _sha256_bytes(raw):
                    raise ValueError(f"패키지 SHA-256 검증에 실패했습니다: {rel}")

            with tempfile.TemporaryDirectory(prefix="gfl2-program-data-") as temp:
                from .account_reference_bridge import _io_path
                staging = _io_path(Path(temp) / "site")
                staging.mkdir(parents=True)
                for entry in files:
                    rel = _safe_relative(entry.get("path"))
                    target = staging / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_bytes(target, archive.read(rel), durable=False)
                # Keep package metadata alongside the mirror for diagnostics/version display.
                atomic_write_json(
                    staging / "gfl2tools-package.json", package, ensure_ascii=False, indent=2, durable=False
                )
                return self._activate_site(
                    staging,
                    provider=provider,
                    data_version=str(package.get("data_version") or ""),
                    pages_base_url="",
                )

    def _sync_pages(self, base_url: str) -> RemoteCatalogSyncResult:
        root = base_url.rstrip("/") + "/"
        _checkpoint("기본 데이터 · 최신 버전 확인 중")
        latest_raw = self._download(urljoin(root, "latest.json"))
        latest = json.loads(latest_raw.decode("utf-8"))
        if not isinstance(latest, dict):
            raise ValueError("latest.json 형식이 올바르지 않습니다.")
        data_version = str(latest.get("data_version") or "").strip()
        manifest_rel = _safe_relative(latest.get("manifest") or "api/v1/manifest.json")
        manifest_raw = self._download(urljoin(root, manifest_rel))
        manifest = self._validate_manifest_version(latest, manifest_raw)

        current = str(self.load_config().get("data_version") or "")
        remote_manifest_sha256 = _sha256_bytes(manifest_raw)
        installed_manifest_sha256 = self._installed_static_manifest_sha256()
        if (
            current == data_version
            and self._installed_catalog_complete()
            and installed_manifest_sha256
            and installed_manifest_sha256 == remote_manifest_sha256
        ):
            # Old GF2Tools installs may already have the same manifest but
            # lack the archived reference files. Re-download in that case.
            from .account_reference_bridge import application_reference_cache, stage_reference_archive
            try:
                stage_reference_archive(self.site_dir, application_reference_cache(self.data_root))
            except (OSError, ValueError, KeyError):
                pass
            else:
                return RemoteCatalogSyncResult(True, False, "현재 데이터가 최신입니다.", "정적 API", data_version)

        bundles = manifest.get("bundles") if isinstance(manifest.get("bundles"), dict) else {}
        core = bundles.get("core_gzip") if isinstance(bundles, dict) else None
        if not isinstance(core, dict):
            raise ValueError("manifest에서 권장 core_gzip bundle을 찾지 못했습니다.")
        core_rel = _safe_relative(core.get("path"))
        # Bundle paths are relative to api/v1/, matching the exported static tree.
        core_url = urljoin(root, "api/v1/" + core_rel)
        _checkpoint("기본 데이터 · 압축 묶음 다운로드 중")
        core_raw = self._download(core_url)
        _checkpoint("기본 데이터 · 압축 검증 및 해제 중")
        if str(core.get("sha256") or "").lower() != _sha256_bytes(core_raw):
            raise ValueError("core-data SHA-256 검증에 실패했습니다.")
        decoded = json.loads(gzip.decompress(core_raw).decode("utf-8"))
        if not isinstance(decoded, dict) or str(decoded.get("data_version") or "") != data_version:
            raise ValueError("core-data 형식 또는 data_version이 올바르지 않습니다.")
        datasets = decoded.get("datasets")
        if not isinstance(datasets, dict):
            raise ValueError("core-data datasets가 없습니다.")

        with tempfile.TemporaryDirectory(prefix="gfl2-pages-data-") as temp:
            from .account_reference_bridge import _io_path
            staging = _io_path(Path(temp) / "site")
            api = staging / "api/v1"
            api.mkdir(parents=True)
            atomic_write_bytes(staging / "latest.json", latest_raw, durable=False)
            atomic_write_bytes(api / "manifest.json", manifest_raw, durable=False)
            bundle_target = api / core_rel
            bundle_target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(bundle_target, core_raw, durable=False)
            for index, (key, payload) in enumerate(datasets.items(), 1):
                _checkpoint(f"기본 데이터 · 파일 준비 {index:,}/{len(datasets):,}")
                dataset_key = str(key or "").strip().lower()
                if _DATASET_KEY_RE.fullmatch(dataset_key) is None or not isinstance(payload, dict):
                    continue
                atomic_write_json(api / f"{dataset_key}.json", payload, ensure_ascii=False, indent=2)

            manifest_files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
            for dataset_key in PAGES_SUPPLEMENTAL_DATASETS:
                _checkpoint(f"추가 참조 자료 · {dataset_key}")
                if (api / f"{dataset_key}.json").is_file():
                    continue
                metadata = manifest_files.get(dataset_key) if isinstance(manifest_files, dict) else None
                if not isinstance(metadata, dict):
                    continue
                relative = _safe_relative(metadata.get("path") or f"{dataset_key}.json")
                if not relative.endswith(".json"):
                    continue
                payload = self._download(urljoin(root, "api/v1/" + relative))
                payload = _verified_json_bytes(payload, metadata, dataset_key)
                atomic_write_bytes(api / relative, payload, durable=False)

            if manifest.get('exporter_reference', {}).get('status') == 'approved':
                from .account_reference_bridge import HEX, MAX_META
                from gf2_account_import.reference_data import parse_index, MAX_PACK
                identity = manifest['exporter_reference'].get('reference_sha256')
                if not isinstance(identity, str) or not HEX.fullmatch(identity):
                    raise ValueError('invalid approved reference identity')
                from .loadout_reference import DATASETS, MAX_DATASET
                # Core JSON is re-serialized locally; verify the publisher's
                # original bytes for compatibility derivation instead.
                for key in DATASETS:
                    _checkpoint(f"계정 참조 자료 · {key}")
                    metadata = manifest_files[key]
                    relative = key + '.json'
                    if metadata.get('path') != relative:
                        raise ValueError('invalid compatibility dataset path')
                    # Recover publisher bytes from the verified core when hashes match.
                    # Older publishers still use the individually verified fallback.
                    raw = _matching_bundle_json(datasets.get(key), metadata)
                    if raw is None:
                        raw = self._download(urljoin(root, 'api/v1/' + relative))
                    if len(raw) > MAX_DATASET or not metadata.get('sha256'):
                        raise ValueError('compatibility dataset digest mismatch')
                    raw = _verified_json_bytes(raw, metadata, key)
                    if len(raw) > MAX_DATASET or metadata.get('bytes') != len(raw):
                        raise ValueError('compatibility dataset digest mismatch')
                    atomic_write_bytes(api / relative, raw, durable=False)
                prefix = 'exporter-reference/'
                from .account_reference_bridge import _reference_base, _check_reference_base
                base = _reference_base(manifest, identity)
                for relative in (prefix + 'latest.json', prefix + 'approval.json', base + 'reference_data.json'):
                    _checkpoint("계정 참조 자료 · 승인 정보 확인 중")
                    raw = self._download(urljoin(root, 'api/v1/' + relative))
                    if len(raw) > MAX_META:
                        raise ValueError('reference metadata too large')
                    atomic_write_bytes(api / relative, raw, durable=False)
                entry = parse_index((api / base / 'reference_data.json').read_bytes())
                _check_reference_base(manifest, identity, entry, base)
                relative = base + entry['file']
                download_relative = relative
                compact = _compact_reference_path(manifest, entry)
                if compact is not None and compact != base:
                    alias_raw = self._download(urljoin(root, 'api/v1/' + compact + 'reference_data.json'))
                    alias = parse_index(alias_raw)
                    if alias != {**entry, 'file': 'pack.zip'}:
                        raise ValueError('compact reference index mismatch')
                    download_relative = compact + 'pack.zip'
                raw = self._download(urljoin(root, 'api/v1/' + download_relative))
                if len(raw) > MAX_PACK:
                    raise ValueError('reference pack too large')
                atomic_write_bytes(api / relative, raw, durable=False)
            _checkpoint("기본 데이터 · 기존 이미지 재사용 검사 중")
            self._reuse_cached_assets(staging)
            _checkpoint("기본 데이터 · 설치 자료 검증 중")
            return self._activate_site(staging, provider="정적 API", data_version=data_version, pages_base_url=root.rstrip("/"))

    def _reuse_cached_assets(self, staging: Path) -> None:
        """Reuse unchanged declared images across a static catalog replacement."""
        try:
            payload = json.loads((staging / 'api/v1/images.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, UnicodeError):
            return
        rows = payload.get('items') if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            return
        for row in rows:
            _checkpoint()
            if not isinstance(row, dict):
                continue
            relative = str(row.get('path') or '')
            while relative.startswith('../'):
                relative = relative[3:]
            digest = row.get('sha256')
            if not relative.startswith('assets/') or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', digest):
                continue
            try:
                relative = _safe_relative(relative)
                source, target = self.site_dir / relative, staging / relative
                if not target.exists() and source.is_file() and _sha256_file(source) == digest.lower():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
                    if _sha256_file(target) != digest.lower():
                        target.unlink()
            except (OSError, ValueError):
                # A missing/changed cache file must not block data installation.
                continue

    def _activate_site(
        self,
        staging: Path,
        *,
        provider: str,
        data_version: str,
        pages_base_url: str,
    ) -> RemoteCatalogSyncResult:
        self._validate_core_site(staging)
        normalized = self._normalized_reference_payloads(staging)
        from .account_reference_bridge import application_reference_cache, stage_reference_archive
        stage_reference_archive(staging, application_reference_cache(self.data_root))
        reference_dir = self.data_root / "reference_data"
        reference_dir.mkdir(parents=True, exist_ok=True)

        config = self.load_config()
        config["schema"] = int(DEFAULT_REMOTE_API_CONFIG["schema"])
        config["enabled"] = True
        config["active_provider"] = provider
        config["data_version"] = data_version
        config["github_release_url"] = ""
        config["github_release_tag"] = ""
        version_payload = normalized.get("program_version.json") if isinstance(normalized, dict) else {}
        if isinstance(version_payload, dict):
            config["game_version"] = str(version_payload.get("game_version") or "")
        if pages_base_url:
            config["pages_base_url"] = DEFAULT_STATIC_API_URL
            config["base_url"] = DEFAULT_STATIC_API_URL
        _checkpoint("기본 데이터 · 안전하게 설치 중 (이 단계는 완료 후 취소됩니다)")
        self._commit_site(staging, reference_dir, normalized, config)
        reference.configure_override_root(self.data_root)
        game_version = str(config.get("game_version") or "")
        display_version = str(game_version or data_version).strip().lstrip("vV")
        message = f"프로그램 데이터 {display_version} 설치 완료" if display_version else "프로그램 데이터 설치 완료"
        return RemoteCatalogSyncResult(True, True, message, provider, data_version, game_version)

    @exclusive_data_operation("self", attribute="data_root")
    def recover_interrupted_install(self) -> bool:
        """Recover before loading any active reference data (no network)."""
        return self._recover_interrupted_install()

    def _retire_recovery(self, recovery: Path) -> None:
        # Rename first so interruption during deletion cannot destroy an active
        # journal. A retired directory never contains needed recovery state.
        retired = self.cache_dir / "site.retired"
        if retired.exists():
            shutil.rmtree(retired)
        os.replace(recovery, retired)
        shutil.rmtree(retired, ignore_errors=True)

    def _require_no_pending_full_restore(self) -> None:
        from .data_backup import pending_restore_info
        if pending_restore_info(self.data_root) is not None:
            raise CatalogRecoveryError("예약된 전체 복원을 먼저 처리하세요.")

    def _require_program_restore_recovered(self) -> None:
        from .data_backup import PROGRAM_RESTORE_MARKER
        marker = self.data_root / PROGRAM_RESTORE_MARKER
        if marker.exists() or marker.is_symlink():
            raise CatalogRecoveryError("프로그램 데이터 복구가 필요합니다. 프로그램을 다시 실행하세요.")

    def _recover_interrupted_install(self) -> bool:
        self._require_program_restore_recovered()
        recovery = self.cache_dir / "site.rollback"
        incoming = self.cache_dir / "site.new"
        preparing = self.cache_dir / "site.prepare"
        retired = self.cache_dir / "site.retired"
        if (self.cache_dir / "site.old").exists():
            raise CatalogRecoveryError(f"이전 데이터 설치 복구 자료를 확인하세요: {self.cache_dir}")
        if not recovery.exists():
            # Preparation never changes active files; retired state is already resolved.
            for path in (preparing, incoming, retired):
                if path.exists():
                    shutil.rmtree(path)
            return False
        try:
            journal = json.loads((recovery / "journal.json").read_text(encoding="utf-8"))
            if (not isinstance(journal, dict) or journal.get("schema") != 1
                    or journal.get("phase") not in {"prepared", "committed"}
                    or type(journal.get("had_site")) is not bool
                    or not isinstance(journal.get("targets"), list)):
                raise ValueError("invalid recovery journal")
            if journal["phase"] == "prepared":
                snapshots = []
                seen = set()
                for index, entry in enumerate(journal["targets"]):
                    if not isinstance(entry, dict):
                        raise ValueError("invalid recovery target")
                    name = entry.get("name")
                    if not isinstance(name, str) or name not in _RECOVERY_TARGETS:
                        raise ValueError("invalid recovery target name")
                    key = name.casefold()
                    if key in seen:
                        raise ValueError("duplicate recovery target")
                    seen.add(key)
                    path = self.config_path if name == REMOTE_CONFIG_NAME else self.data_root / "reference_data" / name
                    digest = entry.get("sha256")
                    snapshot = None
                    if digest is not None:
                        snapshot = recovery / f"{index}-{name}"
                        if _sha256_file(snapshot) != digest:
                            raise ValueError(f"invalid recovery snapshot: {name}")
                    snapshots.append((path, snapshot, digest))
                if REMOTE_CONFIG_NAME not in seen:
                    raise ValueError("missing configuration recovery target")
                previous = recovery / "site"
                if journal["had_site"] and not previous.is_dir() and not self.site_dir.is_dir():
                    raise ValueError("missing previous site")
                if not journal["had_site"] and previous.exists():
                    raise ValueError("unexpected previous site")
                # Validate all snapshots before touching any active file. Keep
                # snapshots until the whole rollback finishes; retry is safe.
                for path, snapshot, digest in reversed(snapshots):
                    if snapshot is None:
                        path.unlink(missing_ok=True)
                    elif not path.is_file() or _sha256_file(path) != digest:
                        # Load only one snapshot at a time and recheck its
                        # bytes before writing, including on a recovery retry.
                        raw = snapshot.read_bytes()
                        if _sha256_bytes(raw) != digest:
                            raise ValueError(f"invalid recovery snapshot: {path.name}")
                        atomic_write_bytes(path, raw)
                        del raw
                if previous.is_dir():
                    if self.site_dir.exists():
                        shutil.rmtree(self.site_dir)
                    os.replace(previous, self.site_dir)
                elif not journal["had_site"] and self.site_dir.exists():
                    shutil.rmtree(self.site_dir)
                reference.clear_caches()
            self._retire_recovery(recovery)
            for path in (incoming, preparing):
                if path.exists():
                    shutil.rmtree(path)
            return True
        except Exception as exc:
            raise CatalogRecoveryError(f"데이터 설치 복구 실패 · 복구 자료 확인 ({recovery}): {exc}") from exc

    def _commit_site(self, staging, reference_dir, normalized, config):
        """Journal active-file changes before activation; recover on next start.

        Covers interrupted processes on a functioning filesystem, not an
        atomic multi-file or power-loss transaction. Guard is process-local.
        """
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        recovery = self.cache_dir / "site.rollback"
        preparing = self.cache_dir / "site.prepare"
        incoming = self.cache_dir / "site.new"
        if recovery.exists() or (self.cache_dir / "site.old").exists():
            raise CatalogRecoveryError(f"이전 데이터 설치 복구 자료를 확인하세요: {self.cache_dir}")
        self._recover_interrupted_install()
        if not set(normalized) <= _RECOVERY_TARGETS - {REMOTE_CONFIG_NAME}:
            raise ValueError("invalid normalized recovery targets")
        targets = [(reference_dir / name, payload) for name, payload in normalized.items()]
        targets.append((self.config_path, config))
        preparing.mkdir()
        journal = {"schema": 1, "phase": "prepared", "had_site": self.site_dir.exists(), "targets": []}
        try:
            for index, (path, _) in enumerate(targets):
                digest = None
                if path.exists():
                    snapshot = preparing / f"{index}-{path.name}"
                    shutil.copy2(path, snapshot)
                    digest = _sha256_file(snapshot)
                journal["targets"].append({"name": path.name, "sha256": digest})
            shutil.copytree(staging, incoming)
            atomic_write_json(preparing / "journal.json", journal)
            os.replace(preparing, recovery)
            if journal["had_site"]:
                os.replace(self.site_dir, recovery / "site")
            os.replace(incoming, self.site_dir)
            for path, payload in targets:
                atomic_write_json(path, payload, ensure_ascii=False, indent=2)
            journal["phase"] = "committed"
            atomic_write_json(recovery / "journal.json", journal)
        except Exception:
            self._recover_interrupted_install()
            raise
        # The commit marker is authoritative even if cleanup is interrupted.
        self._recover_interrupted_install()

    @staticmethod
    def _read_site_json(site: Path, relative: str) -> dict[str, Any]:
        path = site / relative
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"프로그램 데이터 JSON을 읽을 수 없습니다: {relative}") from exc
        if not isinstance(payload, dict):
            raise ValueError(f"프로그램 데이터 JSON 형식이 올바르지 않습니다: {relative}")
        return payload

    def _validate_core_site(self, site: Path) -> None:
        dolls = self._read_site_json(site, "api/v1/dolls.json")
        weapons = self._read_site_json(site, "api/v1/weapons.json")
        if int(dolls.get("count") or 0) != len(_dataset_items(dolls)) or not _dataset_items(dolls):
            raise ValueError("인형 데이터 count가 올바르지 않습니다.")
        if int(weapons.get("count") or 0) != len(_dataset_items(weapons)) or not _dataset_items(weapons):
            raise ValueError("무기 데이터 count가 올바르지 않습니다.")
        for rel in ("api/v1/common_keys.json", "api/v1/unique_keys.json", "api/v1/expansion_keys.json", "api/v1/remolding.json"):
            self._read_site_json(site, rel)
        combined_path = site / "api/v1/combined_keys.json"
        if combined_path.is_file():
            combined = self._read_site_json(site, "api/v1/combined_keys.json")
            if "count" in combined and int(combined.get("count") or 0) != len(_dataset_items(combined)):
                raise ValueError("결합키 데이터 count가 올바르지 않습니다.")
        # The current static API splits the old remolding umbrella into focused
        # datasets. Older packages remain readable, while new packages are
        # validated when those files are advertised/present.
        for rel in (
            "api/v1/weapon_part_effects.json",
            "api/v1/weapon_part_power_map.json",
            "api/v1/weapon_part_types.json",
            "api/v1/item_ranks.json",
            "api/v1/unclassified_polarity_plans.json",
        ):
            if (site / rel).is_file():
                payload = self._read_site_json(site, rel)
                if "count" in payload and int(payload.get("count") or 0) != len(_dataset_items(payload)):
                    raise ValueError(f"프로그램 데이터 count가 올바르지 않습니다: {rel}")

    def _normalized_reference_payloads(self, site: Path) -> dict[str, object]:
        dolls_payload = self._read_site_json(site, "api/v1/dolls.json")
        dolls = _dataset_items(dolls_payload)
        doll_names = {str(int(item["id"])): str(item.get("name_ko") or item.get("resource_name") or f"인형 {item['id']}") for item in dolls if int(item.get("id") or 0) > 0}
        aliases: dict[str, list[str]] = {}
        for item in dolls:
            did = int(item.get("id") or 0)
            if did <= 0:
                continue
            values = [str(item.get("resource_name") or "")]
            assets = item.get("assets") if isinstance(item.get("assets"), dict) else {}
            for key in ("portrait", "gacha", "fullbody"):
                path = str(assets.get(key) or "")
                if path:
                    values.append(Path(path).stem.split("--", 1)[0])
            aliases[str(did)] = list(dict.fromkeys(value for value in values if value))

        def catalog_rows(name: str, kind: str) -> list[dict[str, Any]]:
            payload = self._read_site_json(site, f"api/v1/{name}.json")
            rows = []
            for item in _dataset_items(payload):
                row = {
                    "id": int(item.get("id") or 0),
                    "name": str(item.get("name_ko") or ""),
                    "description": str(item.get("description_ko") or item.get("stat_description_ko") or ""),
                    "source": str(item.get("category_ko") or "GF2Tools program data"),
                }
                if kind == "weapon":
                    row.update({
                        "weapon_type": str(item.get("weapon_type_ko") or ""),
                        "weapon_type_code": str(item.get("weapon_type_code") or ""),
                        "rarity": int(item.get("rarity") or 0),
                        "resource_name": str(item.get("resource_name") or ""),
                        "image": str(((item.get("assets") or {}).get("image") if isinstance(item.get("assets"), dict) else "") or ""),
                    })
                elif item.get("gun_id") is not None:
                    row["doll_id"] = int(item.get("gun_id") or 0)
                if name in {"common_keys", "combined_keys"}:
                    row["key_family"] = "combined" if name == "combined_keys" else "derived"
                rows.append(row)
            return rows

        # The backup exporter's common_keys.csv contains both ordinary and
        # combined keys. Omitting combined_keys.json silently leaves owned
        # 911xxx keys as unnamed IDs even when Table contains their names.
        combined_keys_path = site / "api/v1/combined_keys.json"
        combined_keys = (
            catalog_rows("combined_keys", "key")
            if combined_keys_path.is_file() else []
        )
        equipment = {
            "schema": 1,
            "weapons": catalog_rows("weapons", "weapon"),
            # Combine them for callers that already consume `common_keys`.
            "common_keys": catalog_rows("common_keys", "key") + combined_keys,
            "fixed_keys": catalog_rows("unique_keys", "key"),
            "expansion_keys": catalog_rows("expansion_keys", "key"),
            "verified_name_counts": {},
            "needs_refresh": False,
        }
        equipment["verified_name_counts"] = {
            key: len(equipment[key]) for key in ("weapons", "common_keys", "fixed_keys", "expansion_keys")
        }

        def optional_items(name: str) -> list[dict[str, Any]]:
            path = site / f"api/v1/{name}.json"
            if not path.is_file():
                return []
            return _dataset_items(self._read_site_json(site, f"api/v1/{name}.json"))

        remolding_payload = self._read_site_json(site, "api/v1/remolding.json")
        if "items" in remolding_payload:
            program_remolding = {
                "schema_version": 2,
                "source_table_version": str(remolding_payload.get("source_table_version") or ""),
                "property_definitions": _dataset_items(remolding_payload),
                "power_effects": optional_items("weapon_part_effects"),
                "power_map": optional_items("weapon_part_power_map"),
                "mod_types": optional_items("weapon_part_types"),
                "ranks": optional_items("item_ranks"),
                "polarity_plans": optional_items("unclassified_polarity_plans"),
            }
        else:
            # Compatibility with the pre-split static API.
            program_remolding = {
                "schema_version": 1,
                "source_table_version": str(remolding_payload.get("source_table_version") or ""),
                "property_definitions": list(remolding_payload.get("property_definitions") or []),
                "power_effects": list(remolding_payload.get("power_effects") or []),
                "power_map": list(remolding_payload.get("power_map") or []),
                "mod_types": list(remolding_payload.get("mod_types") or []),
                "ranks": list(remolding_payload.get("ranks") or []),
                "polarity_plans": list(remolding_payload.get("polarity_plans") or []),
            }

        game_version_payload: dict[str, Any] = {}
        game_version_path = site / "api/v1/game_version.json"
        if game_version_path.is_file():
            game_version_payload = self._read_site_json(site, "api/v1/game_version.json")
        manifest_payload: dict[str, Any] = {}
        manifest_path = site / "api/v1/manifest.json"
        if manifest_path.is_file():
            manifest_payload = self._read_site_json(site, "api/v1/manifest.json")
        latest_payload: dict[str, Any] = {}
        latest_path = site / "latest.json"
        if latest_path.is_file():
            latest_payload = self._read_site_json(site, "latest.json")
        program_version = {
            "schema_version": 1,
            "game_version": str(game_version_payload.get("game_version") or manifest_payload.get("game_version") or latest_payload.get("game_version") or ""),
            "data_version": str(manifest_payload.get("data_version") or latest_payload.get("data_version") or ""),
            "source_table_version": str(game_version_payload.get("source_table_version") or manifest_payload.get("source_table_version") or latest_payload.get("source_table_version") or ""),
            "bv_version": str(game_version_payload.get("bv_version") or manifest_payload.get("bv_version") or latest_payload.get("bv_version") or ""),
        }

        from .account_reference import empty_reference, validate_account_reference
        account_ref = empty_reference()
        if (site / "api/v1/account_reference.json").is_file():
            account_ref = self._read_site_json(site, "api/v1/account_reference.json")
            validate_account_reference(account_ref)
            if account_ref["source_table_version"] != program_version["source_table_version"]:
                raise ValueError("계정 계산 기준의 Table 버전이 일치하지 않습니다.")
        return {
            "account_reference.json": account_ref,
            "program_version.json": program_version,
            "dolls.json": doll_names,
            "doll_asset_aliases.json": aliases,
            "program_dolls.json": {
                "schema_version": int(dolls_payload.get("schema_version") or 1),
                "source_table_version": str(dolls_payload.get("source_table_version") or ""),
                "items": dolls,
            },
            "program_remolding_catalog.json": program_remolding,
            "tactic_equipment_catalog.json": equipment,
        }
