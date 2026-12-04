from __future__ import annotations

from dataclasses import dataclass
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Any, Callable
from urllib.request import Request, urlopen
import zipfile
import io

from .. import __version__
from ..atomic_io import atomic_write_json


MAX_UPDATE_BYTES = 1024 * 1024 * 1024
MAX_RELEASE_METADATA_BYTES = 16 * 1024 * 1024
# Limits apply to extracted bytes too: a small ZIP can expand enormously.
MAX_UPDATE_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
MAX_UPDATE_ENTRY_BYTES = 2 * 1024 * 1024 * 1024
MAX_UPDATE_ENTRIES = 20_000
UPDATE_DIR_NAME = ".gfl2_update"
_BINARY_MANIFEST_NAME = "release-binary.json"
_BINARY_ROOTS = {"GF2Tools.exe", "GF2ToolsUpdater.exe", "_internal", "ocr", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_LICENSES", _BINARY_MANIFEST_NAME}
_PROTECTED_ROOTS = {"data", ".gfl2_runtime", ".gfl2_update", ".git"}

_REQUIRED_RELEASE_FILES = {
    "bootstrap.py",
    "start_gfl2_tools.bat",
    "pyproject.toml",
    "src/gfl2tool/_version.py",
    "release-source.json",
}


@dataclass(frozen=True)
class ApplicationUpdateCheck:
    configured: bool
    reachable: bool
    update_available: bool
    message: str
    current_version: str
    latest_version: str = ""
    tag: str = ""
    asset_name: str = ""
    download_url: str = ""
    release_notes: str = ""


@dataclass(frozen=True)
class StagedApplicationUpdate:
    version: str
    tag: str
    asset_name: str
    package_path: Path
    sha256: str
    package_kind: str = "source"


class ApplicationUpdater:
    """Check, validate and stage a source-release update for GF2Tools.

    The running GUI never overwrites its own source tree.  It only stages a
    verified release ZIP.  ``tools/apply_program_update.py`` performs the
    overlay after the GUI process exits, preserving ``data/`` and the local
    runtime directory.
    """

    def __init__(self, project_root: str | Path, *, timeout_seconds: int = 20):
        self.project_root = Path(project_root).resolve()
        self.update_dir = self.project_root / UPDATE_DIR_NAME
        self.timeout_seconds = max(3, min(120, int(timeout_seconds)))

    @staticmethod
    def normalize_release_url(value: str) -> str:
        url = str(value or "").strip().rstrip("/")
        if not url:
            return ""
        if re.fullmatch(r"https?://[^\s]+", url, flags=re.IGNORECASE) is None:
            raise ValueError("프로그램 업데이트 주소는 http:// 또는 https://로 시작해야 합니다.")
        return url

    @staticmethod
    def _github_repo_slug(url: str) -> tuple[str, str] | None:
        match = re.match(r"^https?://github\.com/([^/]+)/([^/?#]+)", str(url or "").strip(), flags=re.IGNORECASE)
        if match is None:
            return None
        owner = match.group(1).strip()
        repo = match.group(2).strip()
        if repo.lower().endswith(".git"):
            repo = repo[:-4]
        return (owner, repo) if owner and repo else None

    @staticmethod
    def _version_key(value: str) -> tuple[tuple[int, ...], int, int]:
        text = str(value or "").strip().lower()
        core_match = re.search(r"(\d+(?:\.\d+)+)", text)
        if core_match is None:
            return (), -1, 0
        core = tuple(int(part) for part in core_match.group(1).split("."))
        suffix = text[core_match.end():]
        prerelease = re.search(r"(?:[-_.]?)\b(alpha|a|beta|b|rc)(\d*)\b", suffix)
        if prerelease is None:
            return core, 3, 0
        label = prerelease.group(1)
        rank = 0 if label in {"alpha", "a"} else 1 if label in {"beta", "b"} else 2
        number = int(prerelease.group(2) or 0)
        return core, rank, number

    @classmethod
    def version_is_newer(cls, latest: str, current: str) -> bool:
        latest_core, latest_rank, latest_pre = cls._version_key(latest)
        current_core, current_rank, current_pre = cls._version_key(current)
        if not latest_core:
            return False
        if not current_core:
            return True
        width = max(len(latest_core), len(current_core))
        latest_core = latest_core + (0,) * (width - len(latest_core))
        current_core = current_core + (0,) * (width - len(current_core))
        return (latest_core, latest_rank, latest_pre) > (current_core, current_rank, current_pre)

    def _download(
        self,
        url: str,
        *,
        accept: str = "application/octet-stream",
        progress: Callable[[str], None] | None = None,
        progress_label: str = "다운로드",
        target: Path | None = None,
    ) -> bytes:
        request = Request(
            url,
            headers={
                "User-Agent": f"GF2Tools/{__version__} application-updater",
                "Accept": accept,
            },
        )
        limit = MAX_RELEASE_METADATA_BYTES if accept == "application/vnd.github+json" else MAX_UPDATE_BYTES
        with urlopen(request, timeout=self.timeout_seconds) as response:
            length = response.headers.get("Content-Length")
            expected = int(length) if length and str(length).isdigit() else 0
            if expected > limit:
                raise ValueError("업데이트 다운로드 크기 제한을 초과했습니다.")
            # ZIP staging writes directly to disk; metadata retains the bytes API.
            stream = target.open("wb") if target is not None else io.BytesIO()
            with stream:
                total = 0
                last_percent = -1
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > limit:
                        raise ValueError("업데이트 다운로드 크기 제한을 초과했습니다.")
                    stream.write(chunk)
                    if progress is not None:
                        if expected > 0:
                            percent = min(100, int(total * 100 / expected))
                            if percent >= last_percent + 5 or percent == 100:
                                last_percent = percent
                                progress(f"{progress_label} {percent}% ({total / (1024 * 1024):.1f} MB)")
                        elif total == len(chunk) or total % (8 * 1024 * 1024) < len(chunk):
                            progress(f"{progress_label} 중… {total / (1024 * 1024):.1f} MB")
                if expected and total != expected:
                    raise ValueError("업데이트 다운로드가 완료되지 않았습니다.")
                if target is not None:
                    stream.flush()
                    os.fsync(stream.fileno())
                    return b""
                return stream.getvalue()

    @staticmethod
    def _release_version(raw: dict[str, Any]) -> tuple[str, str]:
        tag = str(raw.get("tag_name") or "").strip()
        name = str(raw.get("name") or "").strip()
        source = tag or name
        match = re.search(r"(?<!\d)(\d+\.\d+\.\d+(?:\.\d+)?(?:[-_.]?(?:alpha|beta|rc)\d*)?)(?!\d)", source, flags=re.IGNORECASE)
        return (match.group(1) if match else "", tag)

    @classmethod
    def _select_release_asset(cls, raw: dict[str, Any], version: str, *, package_kind: str = "") -> tuple[str, str]:
        """Select a program release, not a data ZIP or an RC patch archive.

        A source ZIP is a valid package for a source installation, but it
        must not win over a Windows binary release merely on a name score.
        Require an exact parsed version to avoid accidentally downgrading or
        picking an unrelated older asset in a release containing many ZIPs.
        """
        candidates: list[tuple[int, str, str]] = []
        for asset in raw.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "").strip()
            download = str(asset.get("browser_download_url") or "").strip()
            lower = name.lower()
            if not lower.endswith(".zip") or not download.startswith("https://"):
                continue
            if not re.search(r"(?:gf2tools|gfl2tools|gfl2-tools)", lower):
                continue
            if any(marker in lower for marker in (
                "changed-files", "patch", "offline-table", "offline-data",
                "table-data", "rest-api", "reference-data", "backup", "dataset",
            )):
                continue
            if version and cls._version_key(cls._version_from_asset_name(name)) != cls._version_key(version):
                continue
            binary = bool(re.search(r"(?:^|[-_])win64(?:[-_.]|$)", lower))
            source = bool(re.search(r"(?:^|[-_])source(?:[-_.]|$)", lower))
            rebuild = lower.startswith("gfl2-tools-rebuild-v")
            if not (binary or source or rebuild):
                continue
            if package_kind and package_kind != ("binary" if binary else "source"):
                continue
            score = (300 if binary else 200 if rebuild else 100)
            candidates.append((score, name, download))
        if not candidates:
            raise ValueError("최신 Release에서 버전에 맞는 GF2Tools 프로그램 ZIP을 찾지 못했습니다.")
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        _, name, download = candidates[0]
        return name, download

    @staticmethod
    def _version_from_asset_name(name: str) -> str:
        """Recognize both conventional v1.0.9-RC1 and v1.0.9-source-RC1."""
        named = re.search(r"(\d+\.\d+\.\d+(?:\.\d+)?)-source-(RC\d+)\.zip$", name, flags=re.IGNORECASE)
        if named:
            return f"{named.group(1)}-{named.group(2).upper()}"
        match = re.search(r"(\d+\.\d+\.\d+(?:\.\d+)?(?:[-_.]?(?:alpha|beta|rc)\d*)?)", name, flags=re.IGNORECASE)
        return match.group(1) if match else ""

    def _latest_release(self, release_url: str) -> dict[str, str]:
        url = self.normalize_release_url(release_url)
        if not url:
            raise ValueError("프로그램 업데이트 Release 주소가 설정되지 않았습니다.")
        if url.lower().endswith(".zip"):
            name = url.rsplit("/", 1)[-1]
            version = self._version_from_asset_name(name)
            return {"version": version, "tag": "", "asset_name": name, "download_url": url, "release_notes": ""}
        slug = self._github_repo_slug(url)
        if slug is None:
            raise ValueError("GitHub Release 주소에서 owner/repo를 확인할 수 없습니다.")
        owner, repo = slug
        api_root = f"https://api.github.com/repos/{owner}/{repo}"
        if re.search(r"(?:alpha|beta|rc)\d+$", __version__, flags=re.IGNORECASE):
            # GitHub's /releases/latest intentionally hides prereleases. RC
            # installs must inspect recent releases to discover RC2 -> RC3.
            api_url = f"{api_root}/releases?per_page=30"
            releases = json.loads(self._download(api_url, accept="application/vnd.github+json").decode("utf-8"))
            if not isinstance(releases, list):
                raise ValueError("GitHub Release 목록 응답이 올바르지 않습니다.")
            choices: list[tuple[tuple[tuple[int, ...], int, int], dict[str, str]]] = []
            for raw in releases:
                if not isinstance(raw, dict) or raw.get("draft"):
                    continue
                version, tag = self._release_version(raw)
                if not version:
                    continue
                try:
                    asset_name, download_url = self._select_release_asset(raw, version, package_kind="binary" if getattr(sys, "frozen", False) else "source")
                except ValueError:
                    continue
                choices.append((self._version_key(version), {
                    "version": version, "tag": tag, "asset_name": asset_name,
                    "download_url": download_url,
                    "release_notes": str(raw.get("body") or "").strip(),
                }))
            if not choices:
                raise ValueError("최근 GitHub Release에서 프로그램 패키지를 찾지 못했습니다.")
            return max(choices, key=lambda choice: choice[0])[1]
        api_url = f"{api_root}/releases/latest"
        raw = json.loads(self._download(api_url, accept="application/vnd.github+json").decode("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("GitHub latest Release 응답이 올바르지 않습니다.")
        version, tag = self._release_version(raw)
        if not version:
            raise ValueError("최신 Release 태그에서 프로그램 버전을 확인하지 못했습니다.")
        asset_name, download_url = self._select_release_asset(raw, version, package_kind="binary" if getattr(sys, "frozen", False) else "source")
        return {
            "version": version,
            "tag": tag,
            "asset_name": asset_name,
            "download_url": download_url,
            "release_notes": str(raw.get("body") or "").strip(),
        }

    def check_for_update(self, release_url: str, *, automatic: bool = False) -> ApplicationUpdateCheck:
        try:
            url = self.normalize_release_url(release_url)
        except ValueError as exc:
            return ApplicationUpdateCheck(True, False, False, str(exc), __version__)
        if not url:
            return ApplicationUpdateCheck(False, False, False, "프로그램 자동 업데이트 주소가 아직 설정되지 않았습니다.", __version__)
        try:
            latest = self._latest_release(url)
            latest_version = str(latest.get("version") or "").strip()
            if not self._valid_version(latest_version):
                raise ValueError("Release 버전 정보가 올바르지 않습니다.")
            available = self.version_is_newer(latest_version, __version__)
            if available and automatic:
                try:
                    failed = json.loads((self.update_dir / "failed.json").read_text(encoding="utf-8"))
                    if isinstance(failed, dict) and self._version_key(str(failed.get("version") or "")) == self._version_key(latest_version):
                        return ApplicationUpdateCheck(True, True, False, "이전 업데이트 실패. 설정에서 다시 시도할 수 있습니다.", __version__, latest_version)
                except (OSError, ValueError):
                    pass
            message = (
                f"새 GFL2 Tools 버전이 있습니다: v{__version__} → v{latest_version}"
                if available
                else f"GFL2 Tools v{__version__}이 최신 버전입니다."
            )
            return ApplicationUpdateCheck(
                True,
                True,
                available,
                message,
                __version__,
                latest_version,
                str(latest.get("tag") or ""),
                str(latest.get("asset_name") or ""),
                str(latest.get("download_url") or ""),
                str(latest.get("release_notes") or ""),
            )
        except Exception as exc:
            return ApplicationUpdateCheck(True, False, False, f"프로그램 업데이트 서버에 접근하지 못했습니다.\n{exc}", __version__)

    @staticmethod
    def _zip_entry_is_safe(name: str) -> bool:
        text = str(name or "")
        if "\\" in text:
            return False
        if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
            return False
        parts = text.rstrip("/").split("/")
        # Windows collapses trailing dots/spaces and recognizes ':' as ADS.
        # Refuse ambiguous names instead of validating one path then extracting another.
        return (parts[0].casefold() not in _PROTECTED_ROOTS
                and all(part not in {"", ".", ".."} and not any(c in part for c in ':<>"|?*')
                        and not any(ord(c) < 32 for c in part)
                        and not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])", part.split(".")[0], re.I)
                        and not part.endswith((".", " ")) for part in parts))

    @classmethod
    def _check_archive_entries(cls, archive: zipfile.ZipFile) -> set[str]:
        infos = archive.infolist()
        if len(infos) > MAX_UPDATE_ENTRIES:
            raise ValueError("업데이트 ZIP의 파일 수가 제한을 초과합니다.")
        seen: set[str] = set()
        regular: set[str] = set()
        total = 0
        for info in infos:
            name = info.filename
            if not cls._zip_entry_is_safe(name):
                raise ValueError(f"업데이트 ZIP에 안전하지 않은 경로가 있습니다: {name}")
            canonical = name.replace("\\", "/").rstrip("/").casefold()
            if canonical in seen:
                raise ValueError(f"업데이트 ZIP에 중복 파일 경로가 있습니다: {name}")
            seen.add(canonical)
            if not info.is_dir():
                regular.add(canonical)
            if stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK:
                raise ValueError(f"업데이트 ZIP에 심볼릭 링크가 있습니다: {name}")
            if info.file_size > MAX_UPDATE_ENTRY_BYTES:
                raise ValueError(f"업데이트 ZIP에 너무 큰 파일이 있습니다: {name}")
            total += info.file_size
            if total > MAX_UPDATE_UNPACKED_BYTES:
                raise ValueError("업데이트 ZIP의 압축 해제 크기가 제한을 초과합니다.")
        for path in seen:
            parts = path.split("/")
            if any("/".join(parts[:i]) in regular for i in range(1, len(parts))):
                raise ValueError("업데이트 ZIP의 파일 및 폴더 경로가 충돌합니다.")
        return {info.filename for info in infos if not info.is_dir()}

    @staticmethod
    def _version_from_source(source: bytes) -> str:
        tree = ast.parse(source.decode("utf-8"), filename="src/gfl2tool/_version.py")
        for node in tree.body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if not any(isinstance(target, ast.Name) and target.id == "__version__" for target in targets):
                continue
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return node.value.value
        return ""

    @staticmethod
    def _read_metadata(archive: zipfile.ZipFile, name: str) -> bytes:
        if archive.getinfo(name).file_size > MAX_RELEASE_METADATA_BYTES:
            raise ValueError("업데이트 메타데이터 크기 제한을 초과했습니다.")
        return archive.read(name)

    @staticmethod
    def _valid_version(value: str) -> bool:
        return re.fullmatch(r"\d+(?:\.\d+){2,3}(?:[-_.]?(?:alpha|beta|rc)\d*)?", value, re.I) is not None

    @classmethod
    def _binary_manifest(cls, archive: zipfile.ZipFile) -> dict[str, Any] | None:
        try:
            payload = json.loads(cls._read_metadata(archive, _BINARY_MANIFEST_NAME).decode("utf-8"))
        except KeyError:
            return None
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("업데이트 ZIP의 release-binary.json이 올바르지 않습니다.") from exc
        if not isinstance(payload, dict):
            raise ValueError("업데이트 ZIP의 binary manifest가 올바르지 않습니다.")
        return payload

    @staticmethod
    def _stream_hash(handle) -> str:
        digest = hashlib.sha256()
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest()

    @classmethod
    def _entry_hash(cls, archive: zipfile.ZipFile, name: str) -> str:
        with archive.open(name) as handle:
            return cls._stream_hash(handle)

    @classmethod
    def _package_hash(cls, payload: bytes | Path) -> str:
        if isinstance(payload, bytes):
            return hashlib.sha256(payload).hexdigest()
        with payload.open("rb") as handle:
            return cls._stream_hash(handle)

    @classmethod
    def validate_release_package(cls, payload: bytes | Path, *, expected_version: str = "") -> tuple[str, str]:
        try:
            archive = zipfile.ZipFile(io.BytesIO(payload) if isinstance(payload, bytes) else payload, "r")
        except zipfile.BadZipFile as exc:
            raise ValueError("다운로드한 프로그램 업데이트 ZIP이 손상되었습니다.") from exc
        with archive:
            names = cls._check_archive_entries(archive)

            binary_manifest = cls._binary_manifest(archive)
            if binary_manifest is not None:
                if int(binary_manifest.get("schema") or 0) != 1 or str(binary_manifest.get("kind") or "") != "gfl2-tools-windows-binary":
                    raise ValueError("지원하지 않는 프로그램 binary manifest입니다.")
                binary_version = str(binary_manifest.get("version") or "").strip()
                if not cls._valid_version(binary_version):
                    raise ValueError("프로그램 binary manifest의 버전이 올바르지 않습니다.")
                if expected_version and cls._version_key(binary_version) != cls._version_key(expected_version):
                    raise ValueError(f"Release 버전(v{expected_version})과 ZIP 내부 버전(v{binary_version})이 다릅니다.")
                required = {"GF2Tools.exe", "GF2ToolsUpdater.exe", "ocr/engine/tesseract.exe", "LICENSE", _BINARY_MANIFEST_NAME}
                missing = sorted(required - names)
                if missing:
                    raise ValueError(f"프로그램 실행형 ZIP에 필수 파일이 없습니다: {', '.join(missing)}")
                files = binary_manifest.get("files")
                if not isinstance(files, dict) or not files:
                    raise ValueError("프로그램 실행형 ZIP의 무결성 목록이 비어 있습니다.")
                roots = binary_manifest.get("owned_roots")
                if not isinstance(roots, list) or any(not isinstance(r, str) or r not in _BINARY_ROOTS for r in roots):
                    raise ValueError("지원하지 않는 실행형 업데이트 경로입니다.")
                if set(files) != names - {_BINARY_MANIFEST_NAME} or any(n.split("/")[0] not in _BINARY_ROOTS for n in names):
                    raise ValueError("실행형 업데이트 무결성 목록이 전체 파일과 일치하지 않습니다.")
                for rel, expected_hash in files.items():
                    rel_text = str(rel or "").replace("\\", "/")
                    if rel_text not in names or not cls._zip_entry_is_safe(rel_text):
                        raise ValueError(f"프로그램 실행형 ZIP의 추적 파일이 누락되었습니다: {rel_text}")
                    actual_hash = cls._entry_hash(archive, rel_text)
                    if actual_hash != str(expected_hash):
                        raise ValueError(f"프로그램 실행형 ZIP의 파일 무결성 검증에 실패했습니다: {rel_text}")
                return binary_version, cls._package_hash(payload)

            missing = sorted(_REQUIRED_RELEASE_FILES - names)
            if missing:
                raise ValueError(f"프로그램 업데이트 ZIP에 필수 파일이 없습니다: {', '.join(missing)}")
            source_version = cls._version_from_source(cls._read_metadata(archive, "src/gfl2tool/_version.py"))
            if not cls._valid_version(source_version):
                raise ValueError("업데이트 ZIP의 프로그램 버전을 읽지 못했습니다.")
            if expected_version and cls._version_key(source_version) != cls._version_key(expected_version):
                raise ValueError(f"Release 버전(v{expected_version})과 ZIP 내부 버전(v{source_version})이 다릅니다.")
            try:
                manifest = json.loads(cls._read_metadata(archive, "release-source.json").decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise ValueError("업데이트 ZIP의 release-source.json이 올바르지 않습니다.") from exc
            if not isinstance(manifest, dict) or int(manifest.get("schema") or 0) != 2:
                raise ValueError("지원하지 않는 release-source manifest입니다.")
            if str(manifest.get("version") or "") != source_version:
                raise ValueError("업데이트 ZIP의 source manifest 버전이 일치하지 않습니다.")
            files = manifest.get("files")
            if not isinstance(files, dict) or not files:
                raise ValueError("업데이트 ZIP의 source 무결성 목록이 비어 있습니다.")
            if not (_REQUIRED_RELEASE_FILES - {"release-source.json"}).issubset(files) or any(n.startswith("src/") and n not in files for n in names):
                raise ValueError("소스 업데이트 필수 파일의 무결성 목록이 누락되었습니다.")
            for rel, expected_hash in files.items():
                rel_text = str(rel or "").replace("\\", "/")
                if rel_text not in names or not cls._zip_entry_is_safe(rel_text):
                    raise ValueError(f"업데이트 ZIP의 추적 파일이 누락되었습니다: {rel_text}")
                actual_hash = cls._entry_hash(archive, rel_text)
                if actual_hash != str(expected_hash):
                    raise ValueError(f"업데이트 ZIP의 파일 무결성 검증에 실패했습니다: {rel_text}")
        return source_version, cls._package_hash(payload)

    @staticmethod
    def _package_kind(payload: bytes | Path) -> str:
        with zipfile.ZipFile(io.BytesIO(payload) if isinstance(payload, bytes) else payload, "r") as archive:
            return "binary" if _BINARY_MANIFEST_NAME in archive.namelist() else "source"

    def _require_no_interrupted_update(self) -> None:
        if (self.update_dir / "active-update.json").exists():
            raise RuntimeError("이전 프로그램 업데이트 복구 후 다시 시도하세요.")

    def stage_latest(
        self,
        release_url: str,
        *,
        progress: Callable[[str], None] | None = None,
        approved: ApplicationUpdateCheck | None = None,
    ) -> StagedApplicationUpdate:
        self._require_no_interrupted_update()
        if progress is not None:
            progress("최신 Release 정보 확인 중…")
        latest = self._latest_release(release_url)
        version = str(latest.get("version") or "").strip()
        if not self.version_is_newer(version, __version__):
            raise ValueError(f"현재 v{__version__}보다 새로운 프로그램 Release가 아닙니다.")
        if approved is not None and (
            not approved.update_available or
            (version, latest.get("tag"), latest.get("asset_name"), latest.get("download_url")) !=
            (approved.latest_version, approved.tag, approved.asset_name, approved.download_url)
        ):
            raise ValueError("확인한 Release가 변경되었습니다. 업데이트를 다시 확인하세요.")
        self.update_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="download-", dir=self.update_dir) as temporary:
            download_path = Path(temporary) / "package.zip"
            if progress is not None:
                progress("업데이트 ZIP 다운로드 시작…")
            self._download(
                str(latest.get("download_url") or ""), progress=progress,
                progress_label="업데이트 다운로드", target=download_path,
            )
            if progress is not None:
                progress("업데이트 ZIP 무결성 검증 중…")
            source_version, digest = self.validate_release_package(download_path, expected_version=version)
            package_kind = self._package_kind(download_path)
            if package_kind != ("binary" if getattr(sys, "frozen", False) else "source"):
                raise ValueError("현재 설치 유형과 업데이트 패키지 유형이 다릅니다.")
            package_path = self.update_dir / f"gfl2-tools-update-v{source_version}.zip"
            if progress is not None:
                progress("검증된 업데이트 파일 저장 중…")
            self._require_no_interrupted_update()
            os.replace(download_path, package_path)
        atomic_write_json(
            self.update_dir / "pending.json",
            {
                "schema": 1,
                "current_version": __version__,
                "version": source_version,
                "tag": str(latest.get("tag") or ""),
                "asset_name": str(latest.get("asset_name") or ""),
                "package": package_path.name,
                "sha256": digest,
                "package_kind": package_kind,
            },
            ensure_ascii=False,
            indent=2,
        )
        if progress is not None:
            progress("업데이트 적용 준비 완료")
        return StagedApplicationUpdate(
            source_version,
            str(latest.get("tag") or ""),
            str(latest.get("asset_name") or ""),
            package_path,
            digest,
            package_kind,
        )

    def launch_staged_update(self, staged: StagedApplicationUpdate, *, parent_pid: int | None = None) -> None:
        self._require_no_interrupted_update()
        package_path = Path(staged.package_path).resolve()
        try:
            package_path.relative_to(self.update_dir.resolve())
        except ValueError as exc:
            raise RuntimeError("업데이트 패키지가 허용된 스테이징 폴더 밖에 있습니다.") from exc

        frozen = bool(getattr(sys, "frozen", False))
        helper_temp_dir: Path | None = None
        if frozen:
            helper = self.project_root / "GF2ToolsUpdater.exe"
            if not helper.is_file():
                raise RuntimeError("프로그램 업데이트 적용 실행 파일이 없습니다.")
            # Do not run the updater from .gfl2_update.  A running Windows EXE
            # cannot be removed reliably, which used to leave stale updater
            # copies in the application's update staging directory after a
            # successful update.  Run a private copy from the OS temp folder
            # instead so the application staging directory can be cleaned in
            # full as soon as installation succeeds.
            helper_temp_dir = Path(tempfile.mkdtemp(prefix="gfl2tools-updater-"))
            staged_helper = helper_temp_dir / "GF2ToolsUpdater.exe"
            try:
                shutil.copy2(helper, staged_helper)
            except BaseException:
                shutil.rmtree(helper_temp_dir, ignore_errors=True)
                raise
            command = [
                str(staged_helper),
                "--root", str(self.project_root),
                "--package", str(package_path),
                "--parent-pid", str(int(parent_pid or os.getpid())),
                "--expected-version", staged.version,
                "--expected-sha256", staged.sha256,
                "--restart",
                "--self-cleanup-dir", str(helper_temp_dir),
            ]
        else:
            helper = self.project_root / "tools" / "apply_program_update.py"
            if not helper.is_file():
                raise RuntimeError("프로그램 업데이트 적용 도구가 없습니다.")
            command = [
                sys.executable, str(helper),
                "--root", str(self.project_root),
                "--package", str(package_path),
                "--parent-pid", str(int(parent_pid or os.getpid())),
                "--expected-version", staged.version,
                "--expected-sha256", staged.sha256,
                "--restart",
            ]

        kwargs: dict[str, Any] = {"cwd": str(self.project_root)}
        if os.name == "nt":
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        else:
            kwargs["start_new_session"] = True
        try:
            subprocess.Popen(command, **kwargs)
        except Exception:
            if helper_temp_dir is not None:
                shutil.rmtree(helper_temp_dir, ignore_errors=True)
            raise
