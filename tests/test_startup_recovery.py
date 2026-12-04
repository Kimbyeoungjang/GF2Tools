from __future__ import annotations

import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from test_bootstrap import _load_bootstrap


@pytest.fixture
def boot(monkeypatch, tmp_path):
    b = _load_bootstrap()
    runtime = tmp_path / '.gfl2_runtime'
    runtime.mkdir()
    for name, value in {'ROOT': tmp_path, 'RUNTIME_ROOT': runtime,
                        'CURRENT_FILE': runtime / 'current.txt',
                        'CORE_VERIFY_LOG': runtime / 'core-verify.log',
                        'SOURCE_MANIFEST': tmp_path / 'release-source.json',
                        'OCR_FAIL_MARKER': runtime / 'ocr-failure.json'}.items():
        monkeypatch.setattr(b, name, value)
    monkeypatch.setattr(b, 'log', lambda message: None)
    return b


@pytest.mark.parametrize('data', [b'\xff', b'[]', b'null', b'{broken', b'42'])
def test_damaged_bytecode_marker_is_rebuilt(boot, data):
    boot.SOURCE_MANIFEST.write_text('{}')
    cache = boot.ROOT / 'src/gfl2tool/__pycache__'
    cache.mkdir(parents=True)
    (cache / 'old.pyc').write_bytes(b'old')
    marker = boot.RUNTIME_ROOT / boot.SOURCE_BYTECODE_MARKER
    marker.write_bytes(data)
    assert boot.prepare_source_bytecode()
    assert not cache.exists()
    assert json.loads(marker.read_text())['version'] == boot.APP_VERSION


@pytest.mark.parametrize('data', [b'\xff', b'[]', b'null', b'{broken', b'42', b'{"schema":"bad"}'])
def test_damaged_manifest_never_moves_sources(boot, data):
    stale = boot.ROOT / 'src/gfl2tool/old.py'
    stale.parent.mkdir(parents=True)
    stale.write_text('keep me')
    boot.SOURCE_MANIFEST.write_bytes(data)
    assert not boot.source_tree_consistent()
    assert stale.read_text() == 'keep me'
    assert not (boot.RUNTIME_ROOT / 'stale-source').exists()


@pytest.mark.parametrize('bad_path', ['/outside.py', '../outside.py', 'C:/outside.py', 'src//bad.py', 'src/bad.py:stream', 'src/bad.py.'])
def test_invalid_manifest_path_preserves_untracked_files(boot, bad_path):
    stale = boot.ROOT / 'src/gfl2tool/old.py'
    stale.parent.mkdir(parents=True)
    stale.write_text('keep me')
    boot.SOURCE_MANIFEST.write_text(json.dumps({'schema': 2, 'version': boot.APP_VERSION,
                                                'files': {bad_path: 'a'*64}}))
    assert not boot.source_tree_consistent()
    assert stale.read_text() == 'keep me'


def test_incomplete_overlay_preserves_stale_source_until_valid(boot):
    tracked = boot.ROOT / 'src/gfl2tool/current.py'
    tracked.parent.mkdir(parents=True)
    stale = tracked.with_name('old.py')
    stale.write_bytes(b'old')
    tracked.write_bytes(b'wrong')
    manifest = {'schema': 2, 'version': boot.APP_VERSION,
                'files': {'src/gfl2tool/current.py': hashlib.sha256(b'correct').hexdigest()}}
    boot.SOURCE_MANIFEST.write_text(json.dumps(manifest))
    assert not boot.source_tree_consistent()
    assert stale.read_bytes() == b'old'
    tracked.write_bytes(b'correct')
    assert boot.source_tree_consistent()
    assert not stale.exists()
    assert next((boot.RUNTIME_ROOT / 'stale-source').rglob('old.py')).read_bytes() == b'old'


@pytest.mark.parametrize('data', [b'\xff', b'..', b'.', b'other', b'C:env-v401', b'env-v401/other', b'env-v401\\other', b'env-v401.'])
def test_invalid_current_pointer_recovers_known_runtime(boot, monkeypatch, data):
    boot.CURRENT_FILE.write_bytes(data)
    recovered = boot.RUNTIME_ROOT / (boot.RUNTIME_PREFIX + '-recovered')
    recovered.mkdir()
    (recovered / 'python.exe').touch()
    monkeypatch.setattr(boot, 'runtime_python', lambda path: path / 'python.exe')
    monkeypatch.setattr(boot, 'verify_core', lambda path: path == recovered)
    monkeypatch.setattr(boot, 'create_runtime', lambda **kwargs: pytest.fail('must reuse'))
    assert boot.read_current() is None
    assert boot.ensure_runtime() == recovered
    assert boot.read_current() == recovered


@pytest.mark.parametrize('code,payload', [(1, {'gfl2tool': {'ok': True}}), (0, {'gfl2tool': None}), (0, {'gfl2tool': {'ok': 'false'}})])
def test_probe_rejects_nonzero_and_malformed_results(boot, monkeypatch, code, payload):
    py = boot.RUNTIME_ROOT / 'python.exe'
    py.touch()
    monkeypatch.setattr(boot, 'runtime_python', lambda path: py)
    monkeypatch.setattr(boot.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=code, stdout='GFL2_PROBE='+json.dumps(payload)))
    assert not boot._probe_ok(boot._runtime_probe(boot.RUNTIME_ROOT), ('gfl2tool',))


def test_probe_timeout_returns_failure(boot, monkeypatch):
    py = boot.RUNTIME_ROOT / 'python.exe'
    py.touch()
    monkeypatch.setattr(boot, 'runtime_python', lambda path: py)
    def timeout(*args, **kwargs):
        assert kwargs['timeout'] == 30
        raise subprocess.TimeoutExpired(args[0], 30)
    monkeypatch.setattr(boot.subprocess, 'run', timeout)
    assert not boot.verify_core(boot.RUNTIME_ROOT)


@pytest.mark.parametrize('data', [b'[]', b'\xff', b'null', b'{bad'])
def test_optional_optimizer_corrupt_marker_rechecks(boot, monkeypatch, data):
    marker = boot.RUNTIME_ROOT / 'optimizer-install.json'
    marker.write_bytes(data)
    monkeypatch.setattr(boot.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=0))
    assert boot.ensure_optional_optimizer(boot.RUNTIME_ROOT)
    assert json.loads(marker.read_text())['installed'] is True
