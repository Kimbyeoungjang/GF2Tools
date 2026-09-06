from __future__ import annotations

import ast
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest

import gfl2tool.services.app_update as app_update_module
from gfl2tool.services.app_update import ApplicationUpdater, StagedApplicationUpdate


def _release_zip(version: str = "1.0.1") -> bytes:
    files = {
        "bootstrap.py": b"print('bootstrap')\n",
        "start_gfl2_tools.bat": b"@echo off\r\n",
        "pyproject.toml": b"[project]\nname='gfl2-tools'\n",
        "src/gfl2tool/_version.py": f'__version__ = "{version}"\n'.encode(),
    }
    manifest = {
        "schema": 2,
        "version": version,
        "files": {name: hashlib.sha256(payload).hexdigest() for name, payload in files.items()},
        "owned": ["src/gfl2tool/_version.py"],
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
        archive.writestr("release-source.json", json.dumps(manifest).encode())
    return stream.getvalue()


def test_application_update_version_comparison_is_numeric():
    assert ApplicationUpdater.version_is_newer("1.0.1", "1.0.0") is True
    assert ApplicationUpdater.version_is_newer("1.10.0", "1.9.9") is True
    assert ApplicationUpdater.version_is_newer("1.0.0", "1.0.0") is False
    assert ApplicationUpdater.version_is_newer("0.99.9", "1.0.0") is False


def test_application_update_release_asset_prefers_program_package():
    release = {
        "assets": [
            {"name": "gfl2-gf2tools-offline-table.123.zip", "browser_download_url": "https://example/data.zip"},
            {"name": "gfl2-tools-rebuild-v1.0.1.zip", "browser_download_url": "https://example/app.zip"},
        ]
    }
    name, url = ApplicationUpdater._select_release_asset(release, "1.0.1")
    assert name == "gfl2-tools-rebuild-v1.0.1.zip"
    assert url.endswith("app.zip")


def test_application_update_release_package_validates_source_manifest():
    payload = _release_zip("1.0.1")
    version, digest = ApplicationUpdater.validate_release_package(payload, expected_version="1.0.1")
    assert version == "1.0.1"
    assert digest == hashlib.sha256(payload).hexdigest()


def test_application_update_rejects_version_mismatch():
    with pytest.raises(ValueError, match="Release 버전"):
        ApplicationUpdater.validate_release_package(_release_zip("1.0.2"), expected_version="1.0.1")


def test_application_update_rejects_tampered_tracked_file():
    payload = _release_zip("1.0.1")
    src = io.BytesIO(payload)
    out = io.BytesIO()
    with zipfile.ZipFile(src, "r") as original, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as modified:
        for item in original.infolist():
            data = original.read(item.filename)
            if item.filename == "bootstrap.py":
                data = b"tampered\n"
            modified.writestr(item.filename, data)
    with pytest.raises(ValueError, match="무결성"):
        ApplicationUpdater.validate_release_package(out.getvalue(), expected_version="1.0.1")


def test_update_helper_has_no_project_data_overlay_path():
    helper = Path("tools/apply_program_update.py").read_text(encoding="utf-8")
    tree = ast.parse(helper)
    assert "PROTECTED_ROOTS" in {node.targets[0].id for node in tree.body if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}
    assert '"data"' in helper
    assert '".gfl2_runtime"' in helper


def test_update_helper_applies_verified_overlay(tmp_path):
    import subprocess
    import sys

    root = tmp_path / "app"
    (root / "src/gfl2tool").mkdir(parents=True)
    (root / "tools").mkdir(parents=True)
    (root / "data").mkdir(parents=True)
    (root / "src/gfl2tool/_version.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (root / "bootstrap.py").write_text("old\n", encoding="utf-8")
    (root / "start_gfl2_tools.bat").write_text("@echo off\n", encoding="utf-8")
    (root / "data/user.txt").write_text("keep", encoding="utf-8")

    package = tmp_path / "update.zip"
    package.write_bytes(_release_zip("1.0.1"))
    helper = Path("tools/apply_program_update.py").resolve()
    subprocess.run(
        [
            sys.executable,
            str(helper),
            "--root", str(root),
            "--package", str(package),
            "--parent-pid", "0",
            "--expected-version", "1.0.1",
        ],
        check=True,
    )
    assert (root / "src/gfl2tool/_version.py").read_text(encoding="utf-8").strip().endswith('"1.0.1"')
    assert (root / "data/user.txt").read_text(encoding="utf-8") == "keep"


def _binary_release_zip(version: str = "1.0.1") -> bytes:
    files = {
        "GF2Tools.exe": b"new-main-exe",
        "GF2ToolsUpdater.exe": b"new-updater-exe",
        "LICENSE": b"GPLv3",
        "THIRD_PARTY_NOTICES.md": b"notices",
        "_internal/runtime.bin": b"runtime-v2",
        "ocr/engine/tesseract.exe": b"tesseract",
        "ocr/engine/tessdata/kor.traineddata": b"kor",
        "ocr/engine/tessdata/eng.traineddata": b"eng",
    }
    manifest = {
        "schema": 1,
        "kind": "gfl2-tools-windows-binary",
        "version": version,
        "architecture": "win64",
        "entrypoint": "GF2Tools.exe",
        "updater": "GF2ToolsUpdater.exe",
        "owned_roots": ["GF2Tools.exe", "GF2ToolsUpdater.exe", "_internal", "ocr", "LICENSE", "THIRD_PARTY_NOTICES.md", "release-binary.json"],
        "files": {name: hashlib.sha256(payload).hexdigest() for name, payload in files.items()},
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
        archive.writestr("release-binary.json", json.dumps(manifest).encode())
    return stream.getvalue()


def test_application_update_release_asset_prefers_win64_binary():
    release = {
        "assets": [
            {"name": "gfl2-tools-v1.0.1-source.zip", "browser_download_url": "https://example/source.zip"},
            {"name": "GF2Tools-v1.0.1-win64.zip", "browser_download_url": "https://example/win64.zip"},
            {"name": "gfl2-gf2tools-offline-table.123.zip", "browser_download_url": "https://example/data.zip"},
        ]
    }
    name, url = ApplicationUpdater._select_release_asset(release, "1.0.1")
    assert name == "GF2Tools-v1.0.1-win64.zip"
    assert url.endswith("win64.zip")


def test_application_update_release_package_validates_binary_manifest():
    payload = _binary_release_zip("1.0.1")
    version, digest = ApplicationUpdater.validate_release_package(payload, expected_version="1.0.1")
    assert version == "1.0.1"
    assert digest == hashlib.sha256(payload).hexdigest()
    assert ApplicationUpdater._package_kind(payload) == "binary"


def test_update_helper_replaces_binary_bundle_and_preserves_data(tmp_path):
    import subprocess
    import sys

    root = tmp_path / "binary-app"
    (root / "_internal").mkdir(parents=True)
    (root / "data").mkdir(parents=True)
    (root / "GF2Tools.exe").write_bytes(b"old-main")
    (root / "GF2ToolsUpdater.exe").write_bytes(b"old-updater")
    (root / "LICENSE").write_text("old", encoding="utf-8")
    (root / "_internal/runtime.bin").write_bytes(b"runtime-v1")
    (root / "data/user.txt").write_text("keep", encoding="utf-8")
    (root / "release-binary.json").write_text(
        json.dumps({"schema": 1, "kind": "gfl2-tools-windows-binary", "version": "1.0.0", "owned_roots": ["GF2Tools.exe", "GF2ToolsUpdater.exe", "_internal", "LICENSE", "release-binary.json"]}),
        encoding="utf-8",
    )

    package = tmp_path / "binary-update.zip"
    package.write_bytes(_binary_release_zip("1.0.1"))
    helper = Path("tools/apply_program_update.py").resolve()
    subprocess.run(
        [
            sys.executable,
            str(helper),
            "--root", str(root),
            "--package", str(package),
            "--parent-pid", "0",
            "--expected-version", "1.0.1",
        ],
        check=True,
    )
    assert (root / "GF2Tools.exe").read_bytes() == b"new-main-exe"
    assert (root / "_internal/runtime.bin").read_bytes() == b"runtime-v2"
    assert (root / "data/user.txt").read_text(encoding="utf-8") == "keep"
    installed = json.loads((root / "release-binary.json").read_text(encoding="utf-8"))
    assert installed["version"] == "1.0.1"


def test_application_update_check_carries_release_notes(monkeypatch, tmp_path):
    updater = ApplicationUpdater(tmp_path)
    monkeypatch.setattr(
        updater,
        "_latest_release",
        lambda _url: {
            "version": "9.9.9",
            "tag": "v9.9.9",
            "asset_name": "GF2Tools-v9.9.9-win64.zip",
            "download_url": "https://example/app.zip",
            "release_notes": "- added checklist fixes\n- improved OCR",
        },
    )
    result = updater.check_for_update("https://github.com/example/project/releases")
    assert result.update_available is True
    assert "checklist fixes" in result.release_notes



def test_update_helper_cleans_successful_staging_artifacts(tmp_path):
    import subprocess
    import sys

    root = tmp_path / "app"
    (root / "src/gfl2tool").mkdir(parents=True)
    (root / "tools").mkdir(parents=True)
    (root / "data").mkdir(parents=True)
    (root / "src/gfl2tool/_version.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (root / "bootstrap.py").write_text("old\n", encoding="utf-8")
    (root / "start_gfl2_tools.bat").write_text("@echo off\n", encoding="utf-8")
    (root / "data/user.txt").write_text("keep", encoding="utf-8")

    update_dir = root / ".gfl2_update"
    update_dir.mkdir()
    package = update_dir / "gfl2-tools-update-v1.0.1.zip"
    package.write_bytes(_release_zip("1.0.1"))
    (update_dir / "pending.json").write_text("{}", encoding="utf-8")
    (update_dir / "GF2ToolsUpdater.exe").write_bytes(b"stale-updater")
    (update_dir / "rollback-v0.9.9").mkdir()
    (update_dir / "rollback-v0.9.9/old.txt").write_text("old", encoding="utf-8")

    helper = Path("tools/apply_program_update.py").resolve()
    subprocess.run(
        [
            sys.executable,
            str(helper),
            "--root", str(root),
            "--package", str(package),
            "--parent-pid", "0",
            "--expected-version", "1.0.1",
        ],
        check=True,
    )

    assert (root / "data/user.txt").read_text(encoding="utf-8") == "keep"
    assert sorted(path.name for path in update_dir.iterdir()) == ["update.log"]
    log = (update_dir / "update.log").read_text(encoding="utf-8")
    assert "Updated GF2Tools to v1.0.1" in log
    assert "Cleaned successful update staging artifacts" in log


def test_update_helper_preserves_staging_artifacts_on_failure(tmp_path):
    import subprocess
    import sys

    root = tmp_path / "app"
    root.mkdir()
    update_dir = root / ".gfl2_update"
    update_dir.mkdir()
    package = update_dir / "broken.zip"
    package.write_bytes(b"not a zip")
    (update_dir / "pending.json").write_text('{"version":"9.9.9"}', encoding="utf-8")
    (update_dir / "diagnostic.tmp").write_text("keep for diagnostics", encoding="utf-8")

    helper = Path("tools/apply_program_update.py").resolve()
    result = subprocess.run(
        [
            sys.executable,
            str(helper),
            "--root", str(root),
            "--package", str(package),
            "--parent-pid", "0",
            "--expected-version", "9.9.9",
        ],
        check=False,
    )

    assert result.returncode == 1
    assert package.is_file()
    assert (update_dir / "pending.json").is_file()
    assert (update_dir / "diagnostic.tmp").is_file()
    assert "Update failed:" in (update_dir / "update.log").read_text(encoding="utf-8")


def test_frozen_update_helper_runs_outside_application_staging_dir(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    (root / "GF2ToolsUpdater.exe").write_bytes(b"helper")
    updater = ApplicationUpdater(root)
    updater.update_dir.mkdir()
    package = updater.update_dir / "gfl2-tools-update-v1.0.6.zip"
    package.write_bytes(b"package")
    staged = StagedApplicationUpdate(
        version="1.0.6",
        tag="v1.0.6",
        asset_name=package.name,
        package_path=package,
        sha256="dummy",
        package_kind="binary",
    )

    helper_temp = tmp_path / "system-temp" / "gfl2tools-updater-test"

    def fake_mkdtemp(*, prefix: str):
        assert prefix == "gfl2tools-updater-"
        helper_temp.mkdir(parents=True)
        return str(helper_temp)

    launched: dict[str, object] = {}

    class DummyProcess:
        pass

    def fake_popen(command, **kwargs):
        launched["command"] = list(command)
        launched["kwargs"] = dict(kwargs)
        return DummyProcess()

    monkeypatch.setattr(app_update_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(app_update_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(app_update_module.subprocess, "Popen", fake_popen)

    updater.launch_staged_update(staged, parent_pid=1234)

    command = launched["command"]
    assert isinstance(command, list)
    helper_path = Path(command[0])
    assert updater.update_dir.resolve() not in helper_path.parents
    assert helper_path == helper_temp / "GF2ToolsUpdater.exe"
    assert command[command.index("--self-cleanup-dir") + 1] == str(helper_temp)
    assert command[command.index("--parent-pid") + 1] == "1234"


def test_update_dialog_explicitly_tells_user_to_wait_for_restart():
    source = Path("src/gfl2tool/qtui/mainwindow.py").read_text(encoding="utf-8")
    assert "업데이트가 완료되면 자동으로 재시작" in source
    assert "다시 실행될 때까지 잠시 기다려 주세요" in source
