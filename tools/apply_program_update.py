from __future__ import annotations

import argparse
import ast
import ctypes
from contextlib import contextmanager
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import stat
import sys
import subprocess
import tempfile
import time
import zipfile


PROTECTED_ROOTS = {"data", ".gfl2_runtime", ".gfl2_update", ".git"}
BINARY_MANIFEST = "release-binary.json"
ACTIVE_RECOVERY = "active-update.json"
UPDATE_LOCK = "apply.lock"
SESSION_LOCK = "session.lock"
DATA_SESSION_LOCK = "data-session.lock"
BINARY_ROOTS = {"GF2Tools.exe", "GF2ToolsUpdater.exe", "_internal", "ocr", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_LICENSES", BINARY_MANIFEST}


class RollbackFailed(RuntimeError):
    """Do not restart an installation whose rollback failed."""

MAX_UPDATE_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
MAX_UPDATE_ENTRY_BYTES = 2 * 1024 * 1024 * 1024
MAX_UPDATE_ENTRIES = 20_000
MAX_RELEASE_METADATA_BYTES = 16 * 1024 * 1024


def _safe_entry(name: str) -> bool:
    text = str(name or "")
    if "\\" in text:
        return False
    if not text or text.startswith("/") or (len(text) >= 2 and text[1] == ":"):
        return False
    parts = text.rstrip("/").split("/")
    return (parts[0].casefold() not in PROTECTED_ROOTS
            and all(part not in {"", ".", ".."} and not any(c in part for c in ':<>"|?*')
                    and not any(ord(c) < 32 for c in part)
                    and not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])", part.split(".")[0], re.I)
                    and not part.endswith((".", " ")) for part in parts))


def _checked_entries(archive: zipfile.ZipFile) -> set[str]:
    infos = archive.infolist()
    if len(infos) > MAX_UPDATE_ENTRIES:
        raise RuntimeError("업데이트 ZIP 파일 수 제한을 초과했습니다.")
    seen: set[str] = set()
    regular: set[str] = set()
    total = 0
    for item in infos:
        if not _safe_entry(item.filename):
            raise RuntimeError(f"안전하지 않은 업데이트 경로입니다: {item.filename}")
        key = item.filename.replace("\\", "/").rstrip("/").casefold()
        if key in seen:
            raise RuntimeError(f"중복 업데이트 경로입니다: {item.filename}")
        seen.add(key)
        if not item.is_dir():
            regular.add(key)
        if stat.S_IFMT(item.external_attr >> 16) == stat.S_IFLNK:
            raise RuntimeError(f"업데이트 ZIP에 심볼릭 링크가 있습니다: {item.filename}")
        if item.file_size > MAX_UPDATE_ENTRY_BYTES:
            raise RuntimeError(f"업데이트 ZIP 파일 크기 제한을 초과했습니다: {item.filename}")
        total += item.file_size
        if total > MAX_UPDATE_UNPACKED_BYTES:
            raise RuntimeError("업데이트 ZIP의 압축 해제 크기가 제한을 초과했습니다.")
    for path in seen:
        parts = path.split("/")
        if any("/".join(parts[:i]) in regular for i in range(1, len(parts))):
            raise RuntimeError("업데이트 ZIP의 파일 및 폴더 경로가 충돌합니다.")
    return {item.filename for item in infos if not item.is_dir()}


def _read_source_version(path: Path) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == "__version__" for target in targets):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return node.value.value
    return ""


def _wait_for_process(pid: int, timeout: float = 60.0) -> bool:
    if pid <= 0:
        return True
    if os.name == "nt":
        synchronize = 0x00100000
        wait_object_0 = 0x00000000
        # Use last-error-aware WinDLL and pointer-sized HANDLE signatures.
        # ACCESS_DENIED is not evidence that the parent has exited.
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(synchronize, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == 87  # ERROR_INVALID_PARAMETER: PID absent.
        try:
            result = kernel.WaitForSingleObject(handle, int(timeout * 1000))
            return result == wait_object_0
        finally:
            kernel.CloseHandle(handle)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            # EPERM and unknown errors do not prove process termination.
            return False
        time.sleep(0.2)
    return False


def _entry_hash(archive: zipfile.ZipFile, name: str) -> str:
    digest = hashlib.sha256()
    with archive.open(name) as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_metadata(archive: zipfile.ZipFile, name: str) -> bytes:
    if archive.getinfo(name).file_size > MAX_RELEASE_METADATA_BYTES:
        raise RuntimeError("업데이트 메타데이터 크기 제한을 초과했습니다.")
    return archive.read(name)


def _validate_archive(package: Path, expected_version: str) -> str:
    with zipfile.ZipFile(package, "r") as archive:
        names = _checked_entries(archive)

        try:
            binary = json.loads(_read_metadata(archive, BINARY_MANIFEST).decode("utf-8"))
        except KeyError:
            binary = None
        if binary is not None:
            if not isinstance(binary, dict) or int(binary.get("schema") or 0) != 1:
                raise RuntimeError("binary update manifest를 검증하지 못했습니다.")
            if str(binary.get("kind") or "") != "gfl2-tools-windows-binary":
                raise RuntimeError("지원하지 않는 binary update package입니다.")
            if str(binary.get("version") or "") != expected_version:
                raise RuntimeError("binary update manifest 버전이 예상 버전과 다릅니다.")
            required = {"GF2Tools.exe", "GF2ToolsUpdater.exe", "ocr/engine/tesseract.exe", "LICENSE", BINARY_MANIFEST}
            if not required.issubset(names):
                raise RuntimeError("binary update ZIP에 필수 실행 파일이 없습니다.")
            files = binary.get("files")
            if not isinstance(files, dict) or not files:
                raise RuntimeError("binary update hash 목록이 없습니다.")
            _owned_binary_roots(binary)
            if set(files) != names - {BINARY_MANIFEST} or any(n.split("/")[0] not in BINARY_ROOTS for n in names):
                raise RuntimeError("실행형 업데이트 무결성 목록이 전체 파일과 일치하지 않습니다.")
            for rel, expected_hash in files.items():
                rel_text = str(rel or "").replace("\\", "/")
                if rel_text not in names or not _safe_entry(rel_text):
                    raise RuntimeError(f"업데이트 추적 파일이 누락되었습니다: {rel_text}")
                if _entry_hash(archive, rel_text) != str(expected_hash):
                    raise RuntimeError(f"업데이트 파일 무결성 검증에 실패했습니다: {rel_text}")
            return "binary"

        required = {"src/gfl2tool/_version.py", "release-source.json", "start_gfl2_tools.bat", "bootstrap.py", "pyproject.toml"}
        if not required.issubset(names):
            raise RuntimeError("업데이트 ZIP에 필수 프로그램 파일이 없습니다.")
        _read_metadata(archive, "src/gfl2tool/_version.py")  # Bound version script size before extraction.
        manifest = json.loads(_read_metadata(archive, "release-source.json").decode("utf-8"))
        if not isinstance(manifest, dict) or int(manifest.get("schema") or 0) != 2:
            raise RuntimeError("release-source manifest를 검증하지 못했습니다.")
        if str(manifest.get("version") or "") != expected_version:
            raise RuntimeError("업데이트 manifest 버전이 예상 버전과 다릅니다.")
        files = manifest.get("files")
        if not isinstance(files, dict) or not (required - {"release-source.json"}).issubset(files) or any(n.startswith("src/") and n not in files for n in names):
            raise RuntimeError("소스 업데이트 필수 파일의 무결성 목록이 누락되었습니다.")
        for rel, expected_hash in files.items():
            rel_text = str(rel or "").replace("\\", "/")
            if rel_text not in names or not _safe_entry(rel_text):
                raise RuntimeError(f"업데이트 추적 파일이 누락되었습니다: {rel_text}")
            if _entry_hash(archive, rel_text) != str(expected_hash):
                raise RuntimeError(f"업데이트 파일 무결성 검증에 실패했습니다: {rel_text}")
        return "source"


def _extract_archive(package: Path, target: Path) -> None:
    with zipfile.ZipFile(package, "r") as archive:
        _checked_entries(archive)
        for item in archive.infolist():
            archive.extract(item, target)


def _overlay_source(
    staging: Path,
    root: Path,
    rollback: Path,
    replaced: list[Path] | None = None,
    created: list[Path] | None = None,
    *, prepared: bool = False,
) -> tuple[list[Path], list[Path]]:
    # Update the caller-owned journals before every destination write. If the
    # third file fails, assignment from this function never returns, so a
    # locally-created journal would be lost and rollback would do nothing.
    if replaced is None:
        replaced = []
    if created is None:
        created = []
    for source in sorted(staging.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(staging)
        if not rel.parts or rel.parts[0].casefold() in PROTECTED_ROOTS:
            continue
        _check_local_path(root, rel)
        destination = root / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            backup = rollback / rel
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not prepared:
                shutil.copy2(destination, backup)
            replaced.append(rel)
        else:
            created.append(rel)
        shutil.copy2(source, destination)
    return replaced, created


def _rollback_source(root: Path, rollback: Path, replaced: list[Path], created: list[Path]) -> None:
    for rel in reversed(created):
        try:
            (root / rel).unlink()
        except FileNotFoundError:
            pass
    for rel in reversed(replaced):
        backup = rollback / rel
        if not backup.is_file():
            raise RuntimeError(f"업데이트 복구 파일 누락: {rel}")
        destination = root / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup, destination)


def _owned_binary_roots(manifest: dict[str, object] | None) -> set[str]:
    if isinstance(manifest, dict):
        raw = manifest.get("owned_roots")
        if not isinstance(raw, list) or any(not isinstance(item, str) or item not in BINARY_ROOTS for item in raw):
            raise RuntimeError("지원하지 않는 실행형 업데이트 경로입니다.")
    return set(BINARY_ROOTS)


def _check_local_path(root: Path, rel: Path) -> None:
    for i in range(1, len(rel.parts) + 1):
        path = root.joinpath(*rel.parts[:i])
        # Windows directory junctions are also reparse points.
        if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400):
            raise RuntimeError("업데이트 대상에 링크가 있습니다.")


def _copy_path(source: Path, destination: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, destination)
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _replace_binary(staging: Path, root: Path, rollback: Path, *, prepared: bool = False) -> None:
    new_manifest = json.loads((staging / BINARY_MANIFEST).read_text(encoding="utf-8"))
    old_manifest = None
    old_manifest_path = root / BINARY_MANIFEST
    if old_manifest_path.is_file():
        try:
            old_manifest = json.loads(old_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old_manifest = None
    owned = _owned_binary_roots(new_manifest) | _owned_binary_roots(old_manifest)

    rollback.mkdir(parents=True, exist_ok=True)
    backed_up: list[str] = []
    # Complete every backup before deleting or overwriting any installed root.
    for name in sorted(owned):
        current = root / name
        _check_local_path(root, Path(name))
        if current.is_dir():
            for child in current.rglob("*"):
                _check_local_path(root, child.relative_to(root))
        if current.exists():
            if not prepared:
                _copy_path(current, rollback / name)
            backed_up.append(name)
    touched: set[str] = set()
    try:
        for name in sorted(owned):
            current = root / name
            touched.add(name)
            if current.is_dir():
                shutil.rmtree(current)
            elif current.exists():
                current.unlink()
        for name in sorted(_owned_binary_roots(new_manifest)):
            source = staging / name
            if source.exists():
                _copy_path(source, root / name)
        if not (root / "GF2Tools.exe").is_file():
            raise RuntimeError("업데이트 후 GF2Tools.exe가 없습니다.")
        installed_manifest = json.loads((root / BINARY_MANIFEST).read_text(encoding="utf-8"))
        if str(installed_manifest.get("version") or "") != str(new_manifest.get("version") or ""):
            raise RuntimeError("업데이트 후 실행형 프로그램 버전 검증에 실패했습니다.")
    except BaseException:
        if prepared:
            raise  # The durable journal handles restoration of all roots.
        failure = None
        for name in sorted(touched):
            try:
                current = root / name
                if current.is_dir():
                    shutil.rmtree(current)
                elif current.exists():
                    current.unlink()
                if name in backed_up:
                    _copy_path(rollback / name, current)
            except BaseException as exc:
                failure = exc
        if failure is not None:
            raise RollbackFailed("실행형 복구 실패; 백업 보존") from failure
        raise


def _remove_path(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
        return
    try:
        path.unlink()
    except FileNotFoundError:
        pass



@contextmanager
def _update_lock(update_root: Path, name: str = UPDATE_LOCK):
    """OS releases the lock even if the updater process is killed."""
    _check_local_path(update_root, Path(name))
    with (update_root / name).open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            # Windows locks a one-byte region, even past EOF.
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _tree_digest(path: Path) -> str:
    """Include path names, file contents, and empty directories in the digest."""
    digest = hashlib.sha256()
    if not path.exists():
        raise RuntimeError("업데이트 복구 파일이 없습니다.")
    for item in [path, *sorted(path.rglob("*"))] if path.is_dir() else [path]:
        _check_local_path(path.parent, item.relative_to(path.parent))
        name = item.relative_to(path).as_posix()
        if not item.is_dir() and not item.is_file():
            raise RuntimeError("지원하지 않는 복구 파일 형식입니다.")
        kind = "d" if item.is_dir() else "f"
        digest.update(json.dumps([kind, name], ensure_ascii=True).encode("ascii") + b"\n")
        if kind == "f":
            file_digest = hashlib.sha256()
            with item.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    file_digest.update(chunk)
            digest.update(file_digest.digest())
    return digest.hexdigest()


def _journal_digest(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _write_recovery_marker(path: Path, payload: dict) -> None:
    payload = {**payload, "journal_sha256": _journal_digest(payload)}
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(payload, handle, ensure_ascii=True)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _prepare_recovery(staging: Path, root: Path, rollback: Path, kind: str, version: str) -> None:
    update_root = rollback.parent
    marker = update_root / ACTIVE_RECOVERY
    if marker.exists():
        raise RollbackFailed("이전 업데이트 복구가 필요합니다.")
    names = sorted(BINARY_ROOTS) if kind == "binary" else sorted(
        p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file()
    )
    originals = rollback / "original"
    originals.mkdir()
    entries = []
    for name in names:
        rel = Path(name)
        if not _safe_entry(name):
            raise RuntimeError("안전하지 않은 복구 경로입니다.")
        _check_local_path(root, rel)
        current = root / rel
        # Reject source overlays over directories or file-valued ancestors before writes.
        if kind == "source" and (current.is_dir() or any((root / parent).is_file() for parent in rel.parents)):
            raise RuntimeError("업데이트 대상 파일/폴더가 충돌합니다.")
        old_hash = None
        if current.exists():
            old_hash = _tree_digest(current)
            _copy_path(current, originals / rel)
            if _tree_digest(originals / rel) != old_hash:
                raise RuntimeError("업데이트 백업 검증에 실패했습니다.")
        entries.append([name, old_hash])
    # Keep a runnable helper outside the files being replaced, even if the main EXE disappears.
    recovery_helper = update_root / ("recover-update.exe" if getattr(sys, "frozen", False) else "recover-update.py")
    _check_local_path(update_root, Path(recovery_helper.name))
    shutil.copy2(Path(sys.executable if getattr(sys, "frozen", False) else __file__), recovery_helper)
    _write_recovery_marker(marker, {"schema": 1, "kind": kind, "version": version,
                                   "rollback": rollback.name, "entries": entries})


def _finish_recovery(update_root: Path, rollback: Path) -> None:
    # Atomic commit point. A crash during cleanup must not roll back a committed installation.
    os.replace(update_root / ACTIVE_RECOVERY, rollback / "finished.json")


def _recover_interrupted_update(root: Path, update_root: Path) -> bool:
    marker = update_root / ACTIVE_RECOVERY
    _check_local_path(update_root, Path(ACTIVE_RECOVERY))
    if not marker.exists():
        return False
    try:
        if marker.stat().st_size > MAX_RELEASE_METADATA_BYTES:
            raise RuntimeError("복구 기록 크기 제한 초과")
        payload = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema") != 1 or payload.get("kind") not in {"source", "binary"}:
            raise RuntimeError("지원하지 않는 복구 기록")
        if payload.pop("journal_sha256", None) != _journal_digest(payload):
            raise RuntimeError("복구 기록 해시 불일치")
        folder = payload.get("rollback")
        if not isinstance(folder, str) or not re.fullmatch(r"rollback-[A-Za-z0-9_.-]+", folder):
            raise RuntimeError("잘못된 복구 폴더")
        rollback = update_root / folder
        _check_local_path(update_root, Path(folder) / "original")
        originals = rollback / "original"
        if not originals.is_dir():
            raise RuntimeError("복구 폴더 누락")
        entries = payload.get("entries")
        if not isinstance(entries, list) or not entries or len(entries) > MAX_UPDATE_ENTRIES:
            raise RuntimeError("잘못된 복구 목록")
        seen = set()
        checked = []
        for entry in entries:
            if not isinstance(entry, list) or len(entry) != 2:
                raise RuntimeError("잘못된 복구 항목")
            name, expected = entry
            if not isinstance(name, str) or not _safe_entry(name) or name.endswith("/") or name.casefold() in seen:
                raise RuntimeError("잘못된 복구 경로")
            if payload["kind"] == "binary" and name not in BINARY_ROOTS:
                raise RuntimeError("잘못된 실행형 복구 경로")
            seen.add(name.casefold())
            rel = Path(name)
            _check_local_path(root, rel)
            _check_local_path(originals, rel)
            current = root / rel
            if payload["kind"] == "source" and (current.is_dir() or any((root / parent).is_file() for parent in rel.parents)):
                raise RuntimeError("복구 대상 경로 충돌")
            if current.is_dir():
                for child in current.rglob("*"):
                    _check_local_path(root, child.relative_to(root))
            if expected is not None:
                if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected) or _tree_digest(originals / rel) != expected:
                    raise RuntimeError("복구 백업 해시 불일치")
            checked.append((rel, expected))
        if payload["kind"] == "binary" and seen != {n.casefold() for n in BINARY_ROOTS}:
            raise RuntimeError("실행형 복구 목록 누락")
        if any("/".join(parts[:i]) in seen
               for name in seen for parts in [name.split("/")] for i in range(1, len(parts))):
            raise RuntimeError("복구 경로 충돌")
        # Preflight ALL backups before touching the installation. Originals remain intact
        # until the commit point, so another interruption during rollback can be retried.
        for rel, expected in checked:
            current = root / rel
            _remove_path(current)
            if expected is not None:
                _copy_path(originals / rel, current)
                if _tree_digest(current) != expected:
                    raise RuntimeError("복구 후 파일 해시 불일치")
        _finish_recovery(update_root, rollback)
        return True
    except Exception as exc:
        raise RollbackFailed("업데이트 복구 실패; 복구 자료를 보존합니다.") from exc

def _cleanup_successful_update(update_root: Path) -> None:
    """Remove staged update artifacts after a verified install succeeds.

    ``update.log`` and the persistent lock inode are retained. Everything
    else inside ``.gfl2_update`` is staging/rollback state and is no longer
    useful once the installed version has been verified.
    """
    # A manually supplied package outside staging is user-owned.
    if not update_root.is_dir():
        return
    for child in list(update_root.iterdir()):
        if child.name in {"update.log", UPDATE_LOCK, SESSION_LOCK, DATA_SESSION_LOCK}:
            continue
        _remove_path(child)


def _schedule_self_cleanup(path: Path | None) -> None:
    """Best-effort removal of the detached updater's private temp folder."""
    if path is None:
        return
    target = path.resolve()
    try:
        target.relative_to(Path(tempfile.gettempdir()).resolve())
    except ValueError:
        return
    if not target.name.startswith("gfl2tools-updater-"):
        return
    if os.name != "nt":
        shutil.rmtree(target, ignore_errors=True)
        return
    # The updater EXE is still mapped until this process exits, so delegate
    # deletion to cmd.exe after a short delay.  The path comes only from the
    # launcher's internally-created tempfile directory.
    command = f'timeout /t 2 /nobreak >nul & rmdir /s /q "{target}"'
    creationflags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    try:
        subprocess.Popen(
            ["cmd.exe", "/d", "/s", "/c", command],
            creationflags=creationflags,
            close_fds=True,
        )
    except OSError:
        pass


def _restart(root: Path, kind: str) -> None:
    executable = root / "GF2Tools.exe"
    if kind == "binary" and executable.is_file():
        if os.name == "nt":
            os.startfile(str(executable))  # type: ignore[attr-defined]
        else:
            subprocess.Popen([str(executable)], cwd=root, start_new_session=True)
        return
    launcher = root / "start_gfl2_tools.bat"
    if kind != "source" or not launcher.is_file():
        return
    if os.name == "nt":
        os.startfile(str(launcher))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["bash", str(launcher)], cwd=root, start_new_session=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--recover-only", action="store_true")
    parser.add_argument("--parent-pid", default=0, type=int)
    parser.add_argument("--expected-version", default="")
    parser.add_argument("--expected-sha256", default="")
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--self-cleanup-dir", type=Path)
    args = parser.parse_args()

    root = args.root.resolve()
    if not args.recover_only and (args.package is None or not args.expected_version):
        parser.error("--package and --expected-version are required for installation")
    package = args.package.resolve() if args.package is not None else None
    update_root = root / ".gfl2_update"
    _check_local_path(root, Path(".gfl2_update"))
    update_root.mkdir(parents=True, exist_ok=True)
    log_path = update_root / "update.log"

    def log(message: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {message}\n")

    phase = "lock"
    lock = _update_lock(update_root)
    locked = False
    session = _update_lock(update_root, SESSION_LOCK)
    session_locked = False
    installed_kind = "binary" if getattr(sys, "frozen", False) or ((root / "GF2Tools.exe").is_file() and not (root / "src/gfl2tool/_version.py").is_file()) else "source"
    try:
        lock.__enter__()
        locked = True
        phase = "wait"
        if not _wait_for_process(args.parent_pid):
            raise RuntimeError("기존 GFL2 Tools 프로세스가 종료되지 않아 업데이트를 적용하지 못했습니다.")
        phase = "session"
        session.__enter__()
        session_locked = True
        phase = "recover"
        if args.recover_only:
            recovered = _recover_interrupted_update(root, update_root)
            log("Interrupted update recovered" if recovered else "No interrupted update")
            return 0
        _check_local_path(update_root, Path(ACTIVE_RECOVERY))
        if (update_root / ACTIVE_RECOVERY).exists():
            raise RollbackFailed("이전 업데이트 복구 후 다시 시도하세요.")
        phase = "validate"
        if not re.fullmatch(r"\d+(?:\.\d+){2,3}(?:[-_.]?(?:alpha|beta|rc)\d*)?", args.expected_version, re.I):
            raise RuntimeError("잘못된 업데이트 버전입니다.")
        if args.expected_sha256:
            digest = hashlib.sha256()
            with package.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != args.expected_sha256:
                raise RuntimeError("스테이징 업데이트 체크섬 불일치")
        package_kind = _validate_archive(package, args.expected_version)
        with tempfile.TemporaryDirectory(prefix="extract-", dir=update_root, ignore_cleanup_errors=True) as tmp_name:
            staging = Path(tmp_name)
            phase = "extract"
            _extract_archive(package, staging)
            phase = "apply"
            rollback = Path(tempfile.mkdtemp(prefix=f"rollback-v{args.expected_version}-", dir=update_root))
            if package_kind == "source":
                staged_version = _read_source_version(staging / "src/gfl2tool/_version.py")
                if staged_version != args.expected_version:
                    raise RuntimeError("압축 해제된 프로그램 버전이 예상 버전과 다릅니다.")
            _prepare_recovery(staging, root, rollback, package_kind, args.expected_version)
            try:
                originals = rollback / "original"
                if package_kind == "binary":
                    _replace_binary(staging, root, originals, prepared=True)
                else:
                    _overlay_source(staging, root, originals, prepared=True)
                    if _read_source_version(root / "src/gfl2tool/_version.py") != args.expected_version:
                        raise RuntimeError("업데이트 적용 후 프로그램 버전 검증에 실패했습니다.")
                _finish_recovery(update_root, rollback)
            except BaseException as exc:
                # A failed rollback retains the marker and the original bytes.
                if not isinstance(exc, RollbackFailed):
                    _recover_interrupted_update(root, update_root)
                raise
        log(f"Updated GF2Tools to v{args.expected_version} ({package_kind})")
        phase = "cleanup"
        try:
            _cleanup_successful_update(update_root)
        except OSError as exc:
            # Installation already committed; cleanup failure must not mark it failed.
            log(f"Update staging cleanup incomplete ({type(exc).__name__})")
        else:
            log("Cleaned successful update staging artifacts")
        phase = "restart"
        if args.restart:
            # A restarted application must be able to acquire its session.
            session.__exit__(None, None, None)
            session_locked = False
            lock.__exit__(None, None, None)
            locked = False
            _restart(root, package_kind)
        return 0
    except BaseException as exc:
        log(f"Update failed: {phase} ({type(exc).__name__})")
        # Suppress only the failed version on automatic startup checks. A manual
        # retry or a different version remains available.
        try:
            if not locked or args.recover_only:
                return 1
            (update_root / "failed.json").write_text(json.dumps({"version": args.expected_version}), encoding="utf-8")
        except OSError:
            pass
        if args.restart and not isinstance(exc, RollbackFailed) and phase not in {"lock", "wait", "session", "recover", "restart"} and not (update_root / ACTIVE_RECOVERY).exists():
            try:
                if session_locked:
                    session.__exit__(None, None, None)
                    session_locked = False
                if locked:
                    lock.__exit__(None, None, None)
                    locked = False
                _restart(root, installed_kind)
            except OSError as restart_error:
                log(f"Restart failed ({type(restart_error).__name__})")
        return 1
    finally:
        if session_locked:
            session.__exit__(None, None, None)
        if locked:
            lock.__exit__(None, None, None)
        _schedule_self_cleanup(args.self_cleanup_dir)


if __name__ == "__main__":
    raise SystemExit(main())
