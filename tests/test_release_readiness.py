"""Verify the preflight and privacy-minimized aggregate test evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from _release_test_report import skip_category

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import check_windows_release_env as preflight


@pytest.mark.parametrize('reason,category', [
    ('could not import PySide6.QtWidgets', 'qt_dependency'),
    ('OR-Tools not installed', 'optimization_dependency'),
    ('Actual font is local-only', 'local_font'),
    ('symbolic links unavailable', 'filesystem_capability'),
    ('external approved API not provided', 'external_reference'),
    ('external private fixture not supplied', 'private_or_historical_fixture'),
    ('unexpected local path C:\\Users\\secret', 'other_unclassified'),
])
def test_skip_classification(reason, category):
    assert skip_category(reason) == category


def test_dependency_missing_and_import_failure(monkeypatch):
    def missing(_):
        raise preflight.metadata.PackageNotFoundError('secret')
    def broken(_):
        raise ImportError('private path')
    monkeypatch.setattr(preflight.metadata, 'version', missing)
    assert preflight.dependency_status('sample', 'sample') == {'status': 'missing'}
    monkeypatch.setattr(preflight.metadata, 'version', lambda _: '6.12.0')
    monkeypatch.setattr(preflight.importlib, 'import_module', broken)
    assert preflight.dependency_status('sample', 'sample') == {'status': 'import_failed'}
    monkeypatch.setattr(preflight.importlib, 'import_module', lambda _: object())
    assert preflight.dependency_status('sample', 'sample') == {'status': 'ok', 'version': '6.12.0'}
    monkeypatch.setattr(preflight.metadata, 'version', lambda _: 'secret/path')
    assert preflight.dependency_status('sample', 'sample') == {'status': 'invalid_version_metadata'}


def test_font_status_read_only(tmp_path, monkeypatch):
    path = tmp_path / 'private.ttf'
    monkeypatch.setattr(preflight, 'DESTINATION', path)
    assert preflight.font_status() == {'status': 'missing'}
    path.write_bytes(b'bad')
    assert preflight.font_status() == {'status': 'invalid'}
    assert path.read_bytes() == b'bad'
    monkeypatch.setattr(preflight, 'validate_font', lambda _: {})
    assert preflight.font_status() == {'status': 'ok'}


def test_preflight_host_and_dependency_gate(monkeypatch):
    monkeypatch.setattr(preflight.build_executable, '_require_windows_x64', lambda: None)
    monkeypatch.setattr(preflight, 'font_status', lambda: {'status': 'ok'})
    monkeypatch.setattr(preflight, 'dependency_status', lambda *_: {'status': 'ok'})
    report = preflight.check_environment(include_tests=True)
    assert report['ready'] and report['checks']['pytest']['status'] == 'ok'
    assert report['scope'] == 'environment_preflight_only'
    def unsupported():
        raise RuntimeError('private path')
    monkeypatch.setattr(preflight.build_executable, '_require_windows_x64', unsupported)
    report = preflight.check_environment()
    assert not report['ready'] and report['checks']['windows_x64_python']['status'] == 'unsupported'
    assert 'private path' not in json.dumps(report) and 'pytest' not in report['checks']
    monkeypatch.setattr(preflight.build_executable, '_require_windows_x64', lambda: None)
    monkeypatch.setattr(preflight, 'dependency_status', lambda *_: {'status': 'missing'})
    assert not preflight.check_environment()['ready']


def invoke(tmp_path, *args):
    env = os.environ.copy()
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    env['PYTHONPATH'] = os.pathsep.join(str(ROOT / p) for p in ('tests', 'src'))
    return subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', '_release_test_report', *args],
                          cwd=tmp_path, env=env, capture_output=True, text=True, check=False)


def test_report_records_real_pytest_outcomes_without_private_values(tmp_path):
    (tmp_path / 'test_sample.py').write_text('''import pytest

def test_pass():
    assert True

def test_secret():
    pytest.skip('external private fixture not supplied: SecretUser123')

@pytest.mark.skip(reason='OR-Tools not installed')
def test_setup_skip():
    pass

@pytest.mark.xfail(reason='known issue')
def test_xfail():
    assert False

def test_fail():
    assert False
''')
    (tmp_path / 'test_collection.py').write_text("import pytest\npytest.skip('PySide6 not installed', allow_module_level=True)\n")
    path = tmp_path / 'report.json'
    run = invoke(tmp_path, '--gf2-report', str(path))
    assert run.returncode == 1, run.stdout
    raw = path.read_text()
    data = json.loads(raw)
    assert data['exit_code'] == 1 and data['selected_items'] == 5 and data['skip_reports'] == 3
    assert data['outcomes'] == {'call_failed': 1, 'call_passed': 1, 'expected_failure': 1}
    assert {(r['phase'], r['category'], r['count']) for r in data['skips']} == {
        ('collection', 'qt_dependency', 1), ('setup', 'optimization_dependency', 1),
        ('call', 'private_or_historical_fixture', 1)}
    assert all(value not in raw for value in ('SecretUser123', 'test_secret', str(tmp_path)))
    assert invoke(tmp_path, '--gf2-report', str(path)).returncode == 4
    assert path.read_text() == raw


def test_collection_only_is_not_execution(tmp_path):
    (tmp_path / 'test_sample.py').write_text('def test_pass():\n    assert True\n')
    path = tmp_path / 'report.json'
    assert invoke(tmp_path, '--collect-only', '--gf2-report', str(path)).returncode == 0
    report = json.loads(path.read_text())
    assert report['collection_only'] and report['selected_items'] == 1 and not report['outcomes']


def test_build_preflight_order():
    batch = (ROOT / 'build_release.bat').read_text()
    assert batch.index('-m pip install --disable-pip-version-check -e') < batch.index('tools\\check_windows_release_env.py') < batch.index('tools\\build_executable.py')
    assert 'tools\\check_windows_release_env.py --runtime-smoke\nif errorlevel 1 goto :fail' in batch
