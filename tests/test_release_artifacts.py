from pathlib import Path
import hashlib
import json
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_executable as builder
import package_release as packager
import verify_release_artifacts as verifier


@pytest.fixture
def release_pair(tmp_path, monkeypatch):
    project = tmp_path / 'project'
    project.mkdir()
    (project / 'tools').mkdir()
    inventory = project / 'tools/source_release_files.json'
    inventory.write_text(json.dumps(['README.md', 'tools/source_release_files.json']))
    (project / 'README.md').write_text('approved source')
    monkeypatch.setattr(packager, 'ROOT', project)
    output = tmp_path / 'release'
    version = '2.0.0-RC42'
    source = packager.package(version, output / 'source')[0]
    bundle = tmp_path / 'bundle'
    for name in sorted(verifier.BINARY_REQUIRED - {verifier.BINARY_MANIFEST}):
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'synthetic test payload')
    builder._write_binary_manifest(bundle, version)
    binary = builder._zip_bundle(bundle, output, version)[0]
    return output, version, source, binary, project


def rewrite_zip(path, mutate):
    with zipfile.ZipFile(path) as archive:
        data = [(name, archive.read(name)) for name in archive.namelist()]
    with zipfile.ZipFile(path, 'w') as archive:
        for name, payload in mutate(data):
            archive.writestr(name, payload)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix('.sha256').write_text(f'{digest}  {path.name}\n')
    meta_path = path.with_suffix('.release.json')
    meta = json.loads(meta_path.read_text())
    meta['sha256'] = digest
    meta_path.write_text(json.dumps(meta))


def test_valid_pair_and_rc_filename(release_pair):
    output, version, source, binary, _ = release_pair
    assert source.name == 'gfl2-tools-v2.0.0-source-RC42.zip'
    assert binary.name == 'GF2Tools-v2.0.0-RC42-win64.zip'
    assert verifier.verify_pair(output, version)['scope'] == 'artifact_integrity_only'


@pytest.mark.parametrize('version,expected', [('2.0.0', 'gfl2-tools-v2.0.0-source'),
                                             ('2.0.0-RC42', 'gfl2-tools-v2.0.0-source-RC42')])
def test_source_stem(version, expected):
    assert packager._source_release_stem(version) == expected


def test_source_detects_same_version_modified_local_readme(release_pair):
    output, version, _, _, project = release_pair
    (project / 'README.md').write_text('different source')
    with pytest.raises(ValueError, match='hash mismatch'):
        verifier.verify_pair(output, version)


@pytest.mark.parametrize('kind', ['source', 'binary'])
def test_checksum_mismatch(release_pair, kind):
    output, version, source, binary, _ = release_pair
    (source if kind == 'source' else binary).with_suffix('.sha256').write_text('invalid')
    with pytest.raises(ValueError, match='Checksum'):
        verifier.verify_pair(output, version)


def test_sidecar_version_mismatch(release_pair):
    output, version, _, binary, _ = release_pair
    meta_path = binary.with_suffix('.release.json')
    meta = json.loads(meta_path.read_text())
    meta['version'] = '0.0.1'
    meta_path.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match='sidecar'):
        verifier.verify_pair(output, version)


@pytest.mark.parametrize('name', ['../evil', '_internal/../evil', '_internal/Foo.', 'data/private.csv', '_internal\\evil'])
def test_unsafe_or_unapproved_binary_member(release_pair, name):
    output, version, _, binary, _ = release_pair
    rewrite_zip(binary, lambda data: data + [(name, b'injected')])
    with pytest.raises(ValueError, match='member'):
        verifier.verify_pair(output, version)


def test_binary_case_collision(release_pair):
    output, version, _, binary, _ = release_pair
    rewrite_zip(binary, lambda data: data + [('gf2tools.exe', b'duplicate')])
    with pytest.raises(ValueError, match='duplicate'):
        verifier.verify_pair(output, version)


def test_binary_missing_ocr(release_pair):
    output, version, _, binary, _ = release_pair
    rewrite_zip(binary, lambda data: [(n, p) for n, p in data if not n.endswith('kor.traineddata')])
    with pytest.raises(ValueError, match='member set'):
        verifier.verify_pair(output, version)


def test_binary_rehashed_sidecar_still_fails_inner_hash(release_pair):
    output, version, _, binary, _ = release_pair
    rewrite_zip(binary, lambda data: [(n, b'modified' if n == 'GF2Tools.exe' else p) for n, p in data])
    with pytest.raises(ValueError, match='hash mismatch'):
        verifier.verify_pair(output, version)


def test_source_untracked_document_still_checked(release_pair):
    output, version, source, _, _ = release_pair
    rewrite_zip(source, lambda data: [(n, b'modified' if n == 'README.md' else p) for n, p in data])
    with pytest.raises(ValueError, match='hash mismatch'):
        verifier.verify_pair(output, version)


def test_wrapper_validates_python_before_pip_and_after_build():
    batch = (ROOT / 'build_release.bat').read_text()
    assert 'for %%V in (3.13 3.12 3.11)' in batch
    assert batch.index(':check_env\n') < batch.index('-m pip install')
    assert batch.index('--output release --build-summary\nif errorlevel 1 goto :fail\necho [GFL2 Tools] Release build complete.') > batch.index('tools\\build_executable.py')


@pytest.mark.parametrize('name', ['_internal/CON.txt', '_internal/invalid?.dll', 'README.md/child'])
def test_windows_invalid_path(release_pair, name):
    output, version, _, binary, _ = release_pair
    rewrite_zip(binary, lambda data: data + [(name, b'injected')])
    with pytest.raises(ValueError, match='member'):
        verifier.verify_pair(output, version)


@pytest.mark.parametrize('version,machine,maxsize,allowed', [
    ((3, 11), 'AMD64', 2**63-1, True), ((3, 13), 'x86_64', 2**63-1, True),
    ((3, 14), 'AMD64', 2**63-1, False), ((3, 10), 'AMD64', 2**63-1, False),
    ((3, 13), 'ARM64', 2**63-1, False), ((3, 13), 'AMD64', 2**31-1, False)])
def test_direct_builder_preflight(monkeypatch, version, machine, maxsize, allowed):
    from types import SimpleNamespace
    monkeypatch.setattr(builder, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(builder, 'sys', SimpleNamespace(version_info=version, maxsize=maxsize))
    monkeypatch.setattr(builder, 'platform', SimpleNamespace(machine=lambda: machine))
    if allowed:
        builder._require_windows_x64()
    else:
        with pytest.raises(RuntimeError):
            builder._require_windows_x64()


def test_build_summary_checks_actual_launchers_and_canonical_paths(release_pair):
    output, version, source, binary, _ = release_pair
    bundle = output / f'GF2Tools-v{version}-win64'
    bundle.mkdir()
    with zipfile.ZipFile(binary) as zf:
        for name in ('GF2Tools.exe', 'GF2ToolsUpdater.exe'):
            (bundle / name).write_bytes(zf.read(name))
    report = verifier.verify_pair(output, version)
    paths = verifier.build_summary(output, version, report)
    assert paths == {'Run': bundle / 'GF2Tools.exe', 'GitHub Release asset': binary,
                     'GPLv3 corresponding source': source}
    (bundle / 'GF2ToolsUpdater.exe').unlink()
    with pytest.raises(ValueError, match='Missing built launcher'):
        verifier.build_summary(output, version, report)
    (bundle / 'GF2ToolsUpdater.exe').write_bytes(b'changed')
    with pytest.raises(ValueError, match='Built launcher hash mismatch'):
        verifier.build_summary(output, version, report)
