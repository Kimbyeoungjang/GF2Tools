from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def _load_packager():
    spec = importlib.util.spec_from_file_location("gfl2_packager", ROOT / "tools/package_release.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_release_archive_is_overlay_root_and_contains_source_integrity_manifest(tmp_path):
    packager = _load_packager()
    version = packager.package_version()
    archive, _, _ = packager.package(version, tmp_path)

    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        assert "pyproject.toml" in names
        assert "bootstrap.py" in names
        assert "src/gfl2tool/_version.py" in names
        assert "release-source.json" in names
        assert not any(name.startswith(f"gfl2-tools-rebuild-v{version}/") for name in names)
        payload = json.loads(zf.read("release-source.json"))
        assert payload["schema"] == 2
        assert payload["version"] == version
        assert "remove" not in payload
        for rel in ("bootstrap.py", "pyproject.toml", "src/gfl2tool/_version.py", "src/gfl2tool/__init__.py"):
            expected = payload["files"][rel]
            actual = hashlib.sha256(zf.read(rel)).hexdigest()
            assert actual == expected


def test_overlaying_release_replaces_tracked_source_identity(tmp_path):
    packager = _load_packager()
    version = packager.package_version()
    archive, _, _ = packager.package(version, tmp_path / "release")

    target = tmp_path / "existing-project"
    package_dir = target / "src" / "gfl2tool"
    package_dir.mkdir(parents=True)
    (target / "pyproject.toml").write_text('[project]\nname="gfl2-tools"\nversion="0.51.0"\n', encoding="utf-8")
    (package_dir / "__init__.py").write_text('__version__ = "0.40.0"\n', encoding="utf-8")
    (package_dir / "old_only.py").write_text("OLD = True\n", encoding="utf-8")

    # A normal overlay replaces tracked files. Removed stale modules are detected
    # separately by the release source integrity check instead of being silently used.
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(target)

    assert (package_dir / "_version.py").is_file()
    assert f'__version__ = "{version}"' in (package_dir / "_version.py").read_text(encoding="utf-8")
    assert "from ._version import __version__" in (package_dir / "__init__.py").read_text(encoding="utf-8")
    assert (target / "release-source.json").is_file()


def test_release_package_excludes_build_metadata_and_test_artifacts(tmp_path):
    packager = _load_packager()
    version = packager.package_version()

    fake_egg = ROOT / "src" / "temporary-test.egg-info"
    fake_egg.mkdir(exist_ok=True)
    (fake_egg / "PKG-INFO").write_text("temporary", encoding="utf-8")
    try:
        archive, _, _ = packager.package(version, tmp_path)
        with zipfile.ZipFile(archive) as zf:
            names = zf.namelist()
        assert not any(".egg-info/" in name or ".dist-info/" in name for name in names)
        assert ".coverage" not in names
        assert "coverage.xml" not in names
        assert not any(name.startswith("data/") for name in names)
    finally:
        for child in fake_egg.iterdir():
            child.unlink()
        fake_egg.rmdir()


def test_release_audit_enforces_single_version_literal():
    packager = _load_packager()
    report = packager.audit(packager.package_version())
    assert report["version_literal_duplicates"] == []
    assert report["failures"] == []


def test_release_zip_timestamp_is_reproducible_but_changes_between_versions():
    packager = _load_packager()
    current = packager.package_version()
    assert packager._release_zip_datetime(current) == packager._release_zip_datetime(current)
    assert packager._release_zip_datetime(current) != packager._release_zip_datetime("0.52.0")


def test_release_test_batches_cover_every_file_and_continue_after_failure(tmp_path, monkeypatch):
    import pytest
    from types import SimpleNamespace

    packager = _load_packager()
    monkeypatch.setattr(packager, "ROOT", tmp_path)
    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    paths = ["test_a.py", "test_b.py", "test_c.py", "z_test.py"]
    for name in paths:
        (test_dir / name).touch()
    (test_dir / "helper.py").touch()
    (test_dir / "test_groups.json").write_text('{"account":["test_a.py","test_b.py"],"release":["test_c.py","z_test.py"]}')
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=1 if len(calls) == 2 else 0)

    monkeypatch.setattr(packager.subprocess, "run", run)
    with pytest.raises(RuntimeError, match=r"\(1, 1\)"):
        packager.run_tests(shard_size=2)
    assert calls[0][1]["check"] is True
    assert len(calls) == 3
    assert [file for cmd, _ in calls[1:] for file in cmd if file.startswith("tests/")] == [
        f"tests/{name}" for name in paths
    ]
    for cmd, kwargs in calls[1:]:
        assert "--assert=plain" in cmd and cmd[cmd.index("-W") + 1] == "error"
        assert kwargs["env"]["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
        assert kwargs["check"] is False


def test_coverage_batches_use_isolated_data_and_combine_only_success(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import pytest

    packager = _load_packager()
    root = tmp_path / 'source'
    (root / 'tests').mkdir(parents=True)
    for name in ('test_a.py', 'test_b.py'):
        (root / 'tests' / name).touch()
    (root / 'tests/test_groups.json').write_text('{"release":["test_a.py","test_b.py"]}')
    monkeypatch.setattr(packager, 'ROOT', root)
    calls = []
    fail = False

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=int(fail and 'pytest' in command))

    monkeypatch.setattr(packager.subprocess, 'run', run)
    report = tmp_path / 'coverage.json'
    packager.run_tests(shard_size=1, coverage_report=report)
    assert len(calls) == 5
    for cmd, kwargs in calls[1:3]:
        assert cmd[2:8] == ['coverage', 'run', '--parallel-mode', '--branch', '--source=src', '-m']
        assert kwargs['env']['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] == '1'
    assert calls[1][1]['env']['COVERAGE_FILE'] == calls[4][1]['env']['COVERAGE_FILE']
    assert calls[3][0][-2:] == ['coverage', 'combine']
    assert calls[4][0][-3:] == ['json', '-o', str(report)]
    calls.clear()
    fail = True
    with pytest.raises(RuntimeError, match='Release test batches failed'):
        packager.run_tests(shard_size=1, coverage_report=report)
    assert len(calls) == 3
    with pytest.raises(ValueError, match='outside'):
        packager.run_tests(coverage_report=root / 'coverage.json')


def test_failed_staging_preserves_previous_release(tmp_path):
    import pytest
    packager = _load_packager()
    names = ('archive.zip', 'archive.sha256', 'archive.release.json')
    for name in names:
        (tmp_path / name).write_bytes(b'old')

    def prepare(stage):
        (stage / names[0]).write_bytes(b'new')
        raise OSError('disk full')

    with pytest.raises(OSError, match='disk full'):
        packager.stage_release(tmp_path, names, prepare)
    assert all((tmp_path / name).read_bytes() == b'old' for name in names)
    assert not list(tmp_path.glob('.gfl2-release-*'))


def test_publication_failure_restores_previous_release(tmp_path, monkeypatch):
    import pytest
    packager = _load_packager()
    names = ('archive.zip', 'archive.sha256', 'archive.release.json')
    for name in names[:2]:
        (tmp_path / name).write_bytes(b'old')
    original_replace = Path.replace

    def fail_replace(self, target):
        if self.name == names[1] and self.parent.name.startswith('.gfl2-release-'):
            raise PermissionError('locked')
        return original_replace(self, target)

    def prepare(stage):
        for name in names:
            (stage / name).write_bytes(b'new')

    monkeypatch.setattr(Path, 'replace', fail_replace)
    with pytest.raises(PermissionError, match='locked'):
        packager.stage_release(tmp_path, names, prepare)
    assert all((tmp_path / name).read_bytes() == b'old' for name in names[:2])
    assert not (tmp_path / names[2]).exists()
    assert not list(tmp_path.glob('.gfl2-release-*'))


def test_archive_verifier_rejects_changed_payload_and_extra_member(tmp_path):
    import pytest
    packager = _load_packager()
    archive = tmp_path / 'test.zip'
    hashes = {'main.py': hashlib.sha256(b'original').hexdigest()}
    manifest = json.dumps({'files': hashes})
    with zipfile.ZipFile(archive, 'w') as zf:
        zf.writestr('main.py', b'changed')
        zf.writestr('manifest.json', manifest)
    with pytest.raises(RuntimeError, match='hash mismatch'):
        packager.verify_archive(archive, {'main.py', 'manifest.json'}, 'manifest.json', hashes)
    with zipfile.ZipFile(archive, 'a') as zf:
        zf.writestr('extra', b'!')
    with pytest.raises(RuntimeError, match='member set mismatch'):
        packager.verify_archive(archive, {'main.py', 'manifest.json'}, 'manifest.json', hashes)


def test_source_manifest_tracks_build_and_diagnostic_wrappers():
    packager = _load_packager()
    payload = json.loads(packager.source_manifest(packager.package_version(), packager.release_files()))
    for name in ('build_release.bat', 'diagnose_python.bat'):
        assert payload['files'][name] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def test_release_inventory_requires_explicit_review_of_new_python_files(tmp_path, monkeypatch):
    import pytest
    packager = _load_packager()
    monkeypatch.setattr(packager, "ROOT", tmp_path)
    inventory = tmp_path / "tools/source_release_files.json"
    inventory.parent.mkdir()
    approved = ["tools/source_release_files.json"]
    inventory.write_text(json.dumps(approved), encoding="utf-8")
    for rel in ("src/gfl2tool/new_module.py", "tests/test_new_module.py"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("pass\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="Unreviewed Python source or test"):
            packager.release_files()
        approved.append(rel)
        inventory.write_text(json.dumps(approved), encoding="utf-8")
        assert path in packager.release_files()
    # Local files outside the source/test trees remain excluded, not auto-added.
    (tmp_path / "private.py").write_text("pass\n", encoding="utf-8")
    assert tmp_path / "private.py" not in packager.release_files()
