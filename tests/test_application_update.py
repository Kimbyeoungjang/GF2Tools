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
    assert sorted(path.name for path in update_dir.iterdir()) == ["apply.lock", "session.lock", "update.log"]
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


def _load_update_helper():
    import importlib.util
    spec = importlib.util.spec_from_file_location('rc24_update_helper', Path('tools/apply_program_update.py').resolve())
    assert spec and spec.loader
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


def _rewrite_release(payload, manifest_name, change):
    stream = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(payload)) as source:
        entries = {name: source.read(name) for name in source.namelist()}
    manifest = json.loads(entries[manifest_name])
    change(entries, manifest)
    entries[manifest_name] = json.dumps(manifest).encode()
    with zipfile.ZipFile(stream, 'w') as target:
        for name, content in entries.items():
            target.writestr(name, content)
    return stream.getvalue()


@pytest.mark.parametrize('kind', ['source', 'binary'])
def test_update_client_selects_own_installation_kind(monkeypatch, tmp_path, kind):
    monkeypatch.setattr(app_update_module, '__version__', '1.0.9')
    monkeypatch.setattr(app_update_module.sys, 'frozen', kind == 'binary', raising=False)
    updater = ApplicationUpdater(tmp_path)
    release = {'tag_name': 'v2.0.0', 'assets': [
        {'name': 'gfl2-tools-v2.0.0-source.zip', 'browser_download_url': 'https://example.com/source'},
        {'name': 'GF2Tools-v2.0.0-win64.zip', 'browser_download_url': 'https://example.com/binary'},
    ]}
    monkeypatch.setattr(updater, '_download', lambda *a, **k: json.dumps(release).encode())
    result = updater.check_for_update('https://github.com/example/project/releases')
    assert result.update_available and result.download_url.endswith(kind)
    release['assets'] = [a for a in release['assets'] if not a['browser_download_url'].endswith(kind)]
    assert not updater.check_for_update('https://github.com/example/project/releases').update_available


@pytest.mark.parametrize('mode', ['untracked', 'owned', 'protected', 'reserved', 'source_missing_hash'])
def test_both_update_validators_reject_unsafe_or_untracked_payload(tmp_path, mode):
    source = mode == 'source_missing_hash'
    name = 'release-source.json' if source else 'release-binary.json'
    def change(entries, manifest):
        if mode == 'untracked':
            entries['_internal/untracked.dll'] = b'bad'
        elif mode == 'owned':
            manifest['owned_roots'].append('Data')
        elif mode == 'protected':
            entries['DATA/user.txt'] = b'bad'
        elif mode == 'reserved':
            entries['_internal/CON.txt'] = b'bad'
        else:
            del manifest['files']['bootstrap.py']
    payload = _rewrite_release(_release_zip() if source else _binary_release_zip(), name, change)
    with pytest.raises(ValueError):
        ApplicationUpdater.validate_release_package(payload, expected_version='1.0.1')
    package = tmp_path / 'package.zip'
    package.write_bytes(payload)
    with pytest.raises(RuntimeError):
        _load_update_helper()._validate_archive(package, '1.0.1')


@pytest.mark.parametrize('failure_phase', ['backup', 'install', 'rollback'])
def test_binary_backup_and_install_failure_protects_original(tmp_path, monkeypatch, failure_phase):
    helper = _load_update_helper()
    root, staged, rollback = (tmp_path / n for n in ('root', 'staged', 'rollback'))
    for folder in (root, staged, rollback):
        folder.mkdir()
    for name in ('GF2Tools.exe', 'GF2ToolsUpdater.exe', 'LICENSE', '_internal/old.dll', 'data/user.txt'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'old:' + name.encode())
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    with zipfile.ZipFile(io.BytesIO(_binary_release_zip())) as archive:
        archive.extractall(staged)
    copy_path = helper._copy_path
    def fail(source, dest):
        if failure_phase == 'backup' and source == root / 'LICENSE':
            raise OSError('backup failure')
        if failure_phase != 'backup' and source == staged / 'LICENSE':
            raise OSError('install failure')
        if failure_phase == 'rollback' and source == rollback / 'GF2Tools.exe':
            raise OSError('rollback failure')
        return copy_path(source, dest)
    monkeypatch.setattr(helper, '_copy_path', fail)
    with pytest.raises(helper.RollbackFailed if failure_phase == 'rollback' else OSError):
        helper._replace_binary(staged, root, rollback)
    after = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    if failure_phase == 'rollback':
        assert (rollback / 'GF2Tools.exe').read_bytes() == before[Path('GF2Tools.exe')]
        assert after == {k: v for k, v in before.items() if k != Path('GF2Tools.exe')}
    else:
        assert before == after


def test_staged_package_digest_rechecked_before_install(tmp_path):
    import subprocess
    import sys
    root = tmp_path / 'root'
    root.mkdir()
    (root / 'bootstrap.py').write_text('old')
    package = tmp_path / 'manual.zip'
    package.write_bytes(_release_zip())
    command = [sys.executable, str(Path('tools/apply_program_update.py').resolve()), '--root', str(root),
               '--package', str(package), '--parent-pid', '0', '--expected-version', '1.0.1', '--expected-sha256']
    result = subprocess.run([*command, '0' * 64], check=False)
    assert result.returncode == 1 and (root / 'bootstrap.py').read_text() == 'old'
    result = subprocess.run([*command, hashlib.sha256(package.read_bytes()).hexdigest()], check=False)
    assert result.returncode == 0 and package.is_file()
    assert (root / 'bootstrap.py').read_bytes() != b'old'


def test_source_overlay_rejects_linked_destination(tmp_path):
    helper = _load_update_helper()
    root, staged, outside = (tmp_path / n for n in ('root', 'staged', 'outside'))
    for folder in (root, staged, outside):
        folder.mkdir()
    (outside / 'private.txt').write_text('unchanged')
    try:
        (root / 'src').symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('symbolic links unavailable')
    (staged / 'src').mkdir()
    (staged / 'src/private.txt').write_text('changed')
    with pytest.raises(RuntimeError):
        helper._overlay_source(staged, root, tmp_path / 'rollback')
    assert (outside / 'private.txt').read_text() == 'unchanged'


def test_failed_version_suppresses_only_automatic_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(app_update_module, '__version__', '2.0.0-RC23')
    updater = ApplicationUpdater(tmp_path)
    updater.update_dir.mkdir()
    (updater.update_dir / 'failed.json').write_text(json.dumps({'version': '2.0.0-RC24'}))
    latest = {'version': '2.0.0-RC24'}
    monkeypatch.setattr(updater, '_latest_release', lambda _: latest)
    url = 'https://github.com/example/project'
    assert not updater.check_for_update(url, automatic=True).update_available
    assert updater.check_for_update(url).update_available
    latest['version'] = '2.0.0-RC25'
    assert updater.check_for_update(url, automatic=True).update_available


def test_source_restart_does_not_launch_old_binary(tmp_path, monkeypatch):
    helper = _load_update_helper()
    (tmp_path / 'GF2Tools.exe').write_bytes(b'old')
    (tmp_path / 'start_gfl2_tools.bat').write_bytes(b'new')
    calls = []
    monkeypatch.setattr(helper.subprocess, 'Popen', lambda cmd, **kwargs: calls.append(cmd[-1]))
    monkeypatch.setattr(helper.os, 'startfile', lambda name: calls.append(name), raising=False)
    helper._restart(tmp_path, 'source')
    assert calls == [str(tmp_path / 'start_gfl2_tools.bat')]


def test_rollback_failure_keeps_backup_and_skips_restart(tmp_path, monkeypatch):
    import sys
    helper = _load_update_helper()
    package = tmp_path / 'binary.zip'
    package.write_bytes(_binary_release_zip())
    root = tmp_path / 'root'
    root.mkdir()
    def fail(staging, root, rollback, **kwargs):
        (rollback / 'recovery.txt').write_text('original')
        raise helper.RollbackFailed('simulated')
    monkeypatch.setattr(helper, '_replace_binary', fail)
    monkeypatch.setattr(helper, '_restart', lambda *a: pytest.fail('unsafe restart'))
    monkeypatch.setattr(sys, 'argv', ['updater', '--root', str(root), '--package', str(package), '--parent-pid', '0', '--expected-version', '1.0.1', '--restart'])
    assert helper.main() == 1
    assert len(list((root / '.gfl2_update').glob('rollback-*/original/recovery.txt'))) == 1
    assert json.loads((root / '.gfl2_update/failed.json').read_text()) == {'version': '1.0.1'}


def _rc39_latest(version='9.9.9'):
    return dict(version=version, tag=f'v{version}', asset_name=f'gfl2-tools-v{version}-source.zip',
                download_url=f'https://example.com/{version}.zip', release_notes='')


@pytest.mark.parametrize('field,new_value', [('version', '9.9.10'), ('asset_name', 'other.zip'), ('download_url', 'https://example.com/other.zip')])
def test_stage_rejects_release_changed_after_confirmation(tmp_path, monkeypatch, field, new_value):
    updater = ApplicationUpdater(tmp_path)
    latest = _rc39_latest()
    monkeypatch.setattr(updater, '_latest_release', lambda _: latest)
    approved = updater.check_for_update('https://github.com/example/project')
    latest[field] = new_value
    monkeypatch.setattr(updater, '_download', lambda *a, **k: pytest.fail('unapproved download'))
    with pytest.raises(ValueError, match='변경'):
        updater.stage_latest('https://github.com/example/project', approved=approved)
    assert not updater.update_dir.exists()


@pytest.mark.parametrize('fail', [False, True])
def test_stage_downloads_to_temporary_file_and_only_publishes_valid_zip(tmp_path, monkeypatch, fail):
    updater = ApplicationUpdater(tmp_path)
    latest = _rc39_latest()
    monkeypatch.setattr(updater, '_latest_release', lambda _: latest)
    approved = updater.check_for_update('https://github.com/example/project')
    payload = _release_zip('9.9.9')
    def download(url, *, target, **kwargs):
        assert target.parent.parent == updater.update_dir
        target.write_bytes(payload if not fail else b'partial')
        return b''
    monkeypatch.setattr(updater, '_download', download)
    if fail:
        with pytest.raises(ValueError):
            updater.stage_latest('https://github.com/example/project', approved=approved)
        assert not list(updater.update_dir.iterdir())
    else:
        staged = updater.stage_latest('https://github.com/example/project', approved=approved)
        assert staged.package_path.read_bytes() == payload
        assert staged.sha256 == hashlib.sha256(payload).hexdigest()
        assert json.loads((updater.update_dir / 'pending.json').read_text())['sha256'] == staged.sha256
        assert not list(updater.update_dir.glob('download-*'))


@pytest.mark.parametrize('length,content,accept,limit,error', [
    ('8', b'1234', 'application/octet-stream', 100, '완료'),
    ('100', b'1234', 'application/vnd.github+json', 8, '크기'),
    (None, b'123456789', 'application/octet-stream', 8, '크기'),
    ('4', b'1234', 'application/octet-stream', 8, None),
])
def test_download_stream_limits(tmp_path, monkeypatch, length, content, accept, limit, error):
    class Response(io.BytesIO):
        headers = {'Content-Length': length} if length is not None else {}
    monkeypatch.setattr(app_update_module, 'urlopen', lambda *a, **k: Response(content))
    monkeypatch.setattr(app_update_module, 'MAX_UPDATE_BYTES', limit)
    monkeypatch.setattr(app_update_module, 'MAX_RELEASE_METADATA_BYTES', limit)
    target = tmp_path / 'download'
    updater = ApplicationUpdater(tmp_path)
    if error:
        with pytest.raises(ValueError, match=error):
            updater._download('https://example.com/file', accept=accept, target=target)
    else:
        assert updater._download('https://example.com/file', accept=accept, target=target) == b''
        assert target.read_bytes() == content


@pytest.mark.parametrize('name', ['src', 'SRC/GFL2TOOL'])
def test_update_archive_rejects_file_directory_conflict(tmp_path, name):
    stream = io.BytesIO(_release_zip())
    with zipfile.ZipFile(stream, 'a') as archive:
        archive.writestr(name, b'file')
    payload = stream.getvalue()
    with pytest.raises(ValueError, match='충돌'):
        ApplicationUpdater.validate_release_package(payload)
    target = tmp_path / 'conflict.zip'
    target.write_bytes(payload)
    with pytest.raises(RuntimeError, match='충돌'):
        _load_update_helper()._validate_archive(target, '1.0.1')


def test_package_hashes_entries_without_full_read(tmp_path, monkeypatch):
    package = tmp_path / 'package.zip'
    payload = _binary_release_zip()
    package.write_bytes(payload)
    original = zipfile.ZipFile.read
    def bounded_read(self, name, *args, **kwargs):
        assert name == 'release-binary.json'
        return original(self, name, *args, **kwargs)
    monkeypatch.setattr(zipfile.ZipFile, 'read', bounded_read)
    assert ApplicationUpdater.validate_release_package(package) == ('1.0.1', hashlib.sha256(payload).hexdigest())
    assert _load_update_helper()._validate_archive(package, '1.0.1') == 'binary'


def test_invalid_version_cannot_be_used_as_staging_filename():
    with pytest.raises(ValueError, match='버전'):
        ApplicationUpdater.validate_release_package(_release_zip('9.9.9/../../other'), expected_version='9.9.9')


def test_update_cleanup_failure_does_not_mark_installed_version_failed(tmp_path, monkeypatch):
    import sys
    helper = _load_update_helper()
    root = tmp_path / 'root'
    root.mkdir()
    package = tmp_path / 'update.zip'
    package.write_bytes(_release_zip())
    def fail(_):
        raise PermissionError('locked')
    monkeypatch.setattr(helper, '_cleanup_successful_update', fail)
    restarted = []
    monkeypatch.setattr(helper, '_restart', lambda *args: restarted.append(args))
    monkeypatch.setattr(sys, 'argv', ['updater', '--root', str(root), '--package', str(package), '--parent-pid', '0', '--expected-version', '1.0.1', '--restart'])
    assert helper.main() == 0
    assert restarted == [(root, 'source')]
    assert not (root / '.gfl2_update/failed.json').exists()
    assert 'cleanup incomplete' in (root / '.gfl2_update/update.log').read_text()


def test_missing_rollback_file_is_failure(tmp_path):
    helper = _load_update_helper()
    with pytest.raises(RuntimeError, match='누락'):
        helper._rollback_source(tmp_path, tmp_path / 'rollback', [Path('missing.py')], [])


def test_invalid_update_url_returns_structured_failure(tmp_path):
    result = ApplicationUpdater(tmp_path).check_for_update('not-a-url')
    assert result.configured and not result.reachable and not result.update_available


@pytest.mark.parametrize('kind', ['source', 'binary'])
@pytest.mark.parametrize('phase', ['prepared', 'partial', 'committed'])
def test_updater_process_death_recovery(tmp_path, kind, phase):
    import subprocess
    import sys
    root = tmp_path / 'app'
    root.mkdir()
    old_files = {'data/user.txt': b'private', '.gfl2_runtime/keep': b'keep'}
    if kind == 'source':
        old_files.update({'src/gfl2tool/_version.py': b'__version__ = "1.0.0"\n', 'bootstrap.py': b'old'})
        package_bytes = _release_zip()
    else:
        old_files.update({'GF2Tools.exe': b'old main', 'GF2ToolsUpdater.exe': b'old updater', '_internal/old.dll': b'old dll'})
        package_bytes = _binary_release_zip()
    for name, content in old_files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    package = tmp_path / 'package.zip'
    package.write_bytes(package_bytes)
    helper_path = Path('tools/apply_program_update.py').resolve()
    script = r'''
import importlib.util, os, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('helper', sys.argv[1])
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
phase = sys.argv[2]
if phase == 'prepared':
    original = h._prepare_recovery
    def stop(*a, **kw):
        original(*a, **kw); os._exit(42)
    h._prepare_recovery = stop
elif phase == 'partial':
    original = h.shutil.copy2
    target = Path(sys.argv[3]) / ('GF2Tools.exe' if sys.argv[5] == 'binary' else 'bootstrap.py')
    def stop(source, dest, *a, **kw):
        if Path(dest) == target:
            Path(dest).write_bytes(b'partial'); os._exit(42)
        return original(source, dest, *a, **kw)
    h.shutil.copy2 = stop
else:
    original = h._finish_recovery
    def stop(*a, **kw):
        original(*a, **kw); os._exit(42)
    h._finish_recovery = stop
sys.argv = ['updater', '--root', sys.argv[3], '--package', sys.argv[4], '--expected-version', '1.0.1']
sys.exit(h.main())
'''
    result = subprocess.run([sys.executable, '-c', script, str(helper_path), phase, str(root), str(package), kind])
    assert result.returncode == 42
    update = root / '.gfl2_update'
    assert (update / 'active-update.json').exists() == (phase != 'committed')
    recovery = update / 'recover-update.py'
    assert recovery.is_file()
    subprocess.run([sys.executable, str(recovery), '--root', str(root), '--recover-only'], check=True)
    assert not (update / 'active-update.json').exists()
    if phase == 'committed':
        with zipfile.ZipFile(package) as archive:
            for name in archive.namelist():
                assert (root / name).read_bytes() == archive.read(name)
    else:
        actual = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*')
                  if p.is_file() and p.relative_to(root).parts[0] != '.gfl2_update'}
        assert actual == old_files
    assert (root / 'data/user.txt').read_bytes() == b'private'
    assert (root / '.gfl2_runtime/keep').read_bytes() == b'keep'
    # Idempotent recovery.
    subprocess.run([sys.executable, str(recovery), '--root', str(root), '--recover-only'], check=True)


def test_recovery_checks_all_backups_before_writes(tmp_path):
    helper = _load_update_helper()
    root, staging = tmp_path / 'root', tmp_path / 'staging'
    root.mkdir(); staging.mkdir()
    update = root / '.gfl2_update'; update.mkdir()
    rollback = update / 'rollback-test'; rollback.mkdir()
    for name in ('a', 'b'):
        (root / name).write_bytes(b'old')
        (staging / name).write_bytes(b'new')
    helper._prepare_recovery(staging, root, rollback, 'source', '1.0.1')
    (root / 'a').write_bytes(b'partial')
    (rollback / 'original/b').write_bytes(b'corrupt')
    with pytest.raises(helper.RollbackFailed):
        helper._recover_interrupted_update(root, update)
    assert (root / 'a').read_bytes() == b'partial'
    assert (update / 'active-update.json').is_file()
    (rollback / 'original/b').write_bytes(b'old')
    assert helper._recover_interrupted_update(root, update)
    assert (root / 'a').read_bytes() == b'old'


def test_interrupted_recovery_is_retryable(tmp_path, monkeypatch):
    helper = _load_update_helper()
    root, staging = tmp_path / 'root', tmp_path / 'staging'
    root.mkdir(); staging.mkdir()
    update = root / '.gfl2_update'; update.mkdir()
    rollback = update / 'rollback-test'; rollback.mkdir()
    (root / 'old').write_bytes(b'original'); (staging / 'old').write_bytes(b'new')
    helper._prepare_recovery(staging, root, rollback, 'source', '1.0.1')
    (root / 'old').write_bytes(b'partial')
    original = helper._copy_path
    def fail(source, dest):
        if dest == root / 'old':
            raise OSError('locked')
        original(source, dest)
    monkeypatch.setattr(helper, '_copy_path', fail)
    with pytest.raises(helper.RollbackFailed):
        helper._recover_interrupted_update(root, update)
    assert (rollback / 'original/old').read_bytes() == b'original'
    assert (update / 'active-update.json').exists()
    monkeypatch.setattr(helper, '_copy_path', original)
    assert helper._recover_interrupted_update(root, update)
    assert (root / 'old').read_bytes() == b'original'


def test_concurrent_updater_is_rejected(tmp_path):
    import subprocess
    import sys
    helper = _load_update_helper()
    root = tmp_path / 'root'; root.mkdir()
    update = root / '.gfl2_update'; update.mkdir()
    with helper._update_lock(update):
        result = subprocess.run([sys.executable, str(Path('tools/apply_program_update.py').resolve()),
                                 '--root', str(root), '--recover-only'])
        assert result.returncode == 1
    result = subprocess.run([sys.executable, str(Path('tools/apply_program_update.py').resolve()),
                             '--root', str(root), '--recover-only'])
    assert result.returncode == 0


def test_recovery_guard_uses_install_root(tmp_path, monkeypatch):
    from gfl2tool import runtime_paths
    monkeypatch.setattr(runtime_paths, 'install_root', lambda: tmp_path)
    assert runtime_paths.interrupted_update_message() == ''
    update = tmp_path / '.gfl2_update'; update.mkdir()
    (update / 'active-update.json').write_text('broken')
    assert '--recover-only' in runtime_paths.interrupted_update_message()


def test_journal_corruption_blocks_recovery_and_new_update(tmp_path):
    helper = _load_update_helper()
    root, staging = tmp_path / 'root', tmp_path / 'staging'
    root.mkdir(); staging.mkdir()
    update = root / '.gfl2_update'; update.mkdir()
    rollback = update / 'rollback-test'; rollback.mkdir()
    (root / 'a').write_bytes(b'old'); (staging / 'a').write_bytes(b'new')
    helper._prepare_recovery(staging, root, rollback, 'source', '1.0.1')
    marker = update / 'active-update.json'
    journal = json.loads(marker.read_text())
    journal['entries'][0][1] = None
    marker.write_text(json.dumps(journal))
    with pytest.raises(helper.RollbackFailed):
        helper._recover_interrupted_update(root, update)
    assert (root / 'a').read_bytes() == b'old'
    assert marker.exists()
    with pytest.raises(RuntimeError, match='복구'):
        ApplicationUpdater(root).stage_latest('https://example.invalid')
