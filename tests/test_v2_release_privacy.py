from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f'tools/{name}.py')
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_release_inventory_excludes_unreviewed_local_files(tmp_path, monkeypatch):
    packager = _load('package_release')
    monkeypatch.setattr(packager, 'ROOT', tmp_path)
    inventory = tmp_path / 'tools/source_release_files.json'
    inventory.parent.mkdir()
    inventory.write_text(json.dumps(['README.md', 'tools/source_release_files.json']))
    (tmp_path / 'README.md').write_text('approved')
    for name in ('private-account.zip', 'trace.log', 'private.json', 'private.md', 'private.csv', 'private.py'):
        (tmp_path / name).write_text('synthetic private fixture')
    archive, _, _ = packager.package('2.0.0-RC99', tmp_path / 'release')
    with zipfile.ZipFile(archive) as zf:
        assert set(zf.namelist()) == {'README.md', 'tools/source_release_files.json', 'release-source.json'}
        assert all(b'synthetic private fixture' not in zf.read(n) for n in zf.namelist())


def test_release_inventory_rejects_missing_unsafe_duplicate_and_linked_files(tmp_path, monkeypatch):
    packager = _load('package_release')
    monkeypatch.setattr(packager, 'ROOT', tmp_path)
    inventory = tmp_path / 'tools/source_release_files.json'
    inventory.parent.mkdir()
    for paths in (['../outside'], ['C:/outside'], ['a', 'A'], ['missing.md']):
        inventory.write_text(json.dumps(['tools/source_release_files.json', *paths]))
        with pytest.raises(RuntimeError):
            packager.release_files()
    target = tmp_path / 'target.md'
    target.write_text('synthetic private fixture')
    link = tmp_path / 'README.md'
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip('symbolic links unavailable')
    inventory.write_text(json.dumps(['tools/source_release_files.json', 'README.md']))
    with pytest.raises(RuntimeError, match='Unsafe'):
        packager.release_files()


def test_update_failure_log_does_not_write_exception_payload(tmp_path, monkeypatch):
    updater = _load('apply_program_update')
    root = tmp_path / 'app'
    root.mkdir()
    sentinel = 'synthetic-private-uid-900000000000000099'
    def fail(*args):
        raise ValueError(sentinel)
    monkeypatch.setattr(updater, '_wait_for_process', lambda _: True)
    monkeypatch.setattr(updater, '_validate_archive', fail)
    monkeypatch.setattr(sys, 'argv', ['updater', '--root', str(root), '--package', str(root / 'secret.zip'),
                                     '--parent-pid', '0', '--expected-version', '2.0.0'])
    assert updater.main() == 1
    log = (root / '.gfl2_update/update.log').read_text()
    assert 'Update failed: validate (ValueError)' in log
    assert sentinel not in log and str(root) not in log and 'secret.zip' not in log


def test_reviewed_nested_archive_digest_matches():
    packager = _load('package_release')
    archives = [p for p in packager.release_files() if p.suffix == '.zip']
    assert len(archives) == 1
    assert archives[0].name.startswith('gf2-reference-')
    with zipfile.ZipFile(archives[0]) as zf:
        assert zf.testzip() is None


def test_launcher_discovery_log_omits_paths_and_username():
    # Source contract only: actual PowerShell execution is a Windows gate.
    source = (ROOT / 'launcher.ps1').read_text(encoding='utf-8')
    records = [line for line in source.splitlines() if 'Write-Discovery("' in line]
    assert len(records) == 4
    for record in records:
        assert all(field not in record for field in ('$Executable', '$resolved', '$realExe', 'Exception.Message'))
    header = source.split('GFL2 Tools Python discovery', 1)[1].split('Set-Content', 1)[0]
    assert '$env:USERNAME' not in header and '$PSScriptRoot' not in header
    assert 'Python $version ${bits}-bit' in source
