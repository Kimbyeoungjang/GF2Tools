"""Read-only Windows release readiness checks; no installation or game access."""
from __future__ import annotations

import argparse
import importlib
from importlib import metadata
import json
import sys
import struct
import subprocess
import os

import build_executable
import package_release
from install_pretendard import DESTINATION, validate_font


DEPENDENCIES = (
    ('qt', 'PySide6-Essentials', 'PySide6.QtWidgets'),
    ('pillow', 'Pillow', 'PIL.Image'),
    ('optimizer', 'ortools', 'ortools.sat.python.cp_model'),
    ('builder', 'pyinstaller', 'PyInstaller'),
)


def dependency_status(distribution, module, *, isolated=False):
    try:
        version = metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return {'status': 'missing'}
    try:
        if isolated:
            result = subprocess.run([sys.executable, '-I', '-c',
                                     'import importlib,sys; importlib.import_module(sys.argv[1])', module],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=30, check=False)
            if result.returncode:
                return {'status': 'import_failed'}
        else:
            importlib.import_module(module)
    except Exception:
        # Do not export exception text, which can contain account-local paths.
        return {'status': 'import_failed'}
    # Only conventional version characters are suitable for portable evidence.
    if not version or len(version) > 80 or not all(c.isascii() and (c.isalnum() or c in '.+-!_') for c in version):
        return {'status': 'invalid_version_metadata'}
    return {'status': 'ok', 'version': version}


def font_status():
    try:
        with DESTINATION.open('rb') as stream:
            validate_font(stream.read(30 * 1024 * 1024 + 1))
    except FileNotFoundError:
        return {'status': 'missing'}
    except (OSError, ValueError, struct.error):
        return {'status': 'invalid'}
    return {'status': 'ok'}


def check_environment(*, include_tests=False, isolated=False):
    try:
        build_executable._require_windows_x64()
    except RuntimeError:
        host = 'unsupported'
    else:
        host = 'ok'
    dependencies = list(DEPENDENCIES)
    if include_tests:
        dependencies.append(('pytest', 'pytest', 'pytest'))
    checks = {'windows_x64_python': {'status': host}, 'font': font_status()}
    checks.update({key: (dependency_status(dist, module, isolated=True) if isolated else dependency_status(dist, module))
                   for key, dist, module in dependencies})
    return {'schema': 1, 'version': package_release.package_version(),
            'scope': 'environment_preflight_only', 'python': '.'.join(map(str, sys.version_info[:3])),
            'checks': checks, 'ready': all(row['status'] == 'ok' for row in checks.values())}



# Native crashes are contained in independent interpreter processes. Suppress
# subprocess output: Qt and native loaders can print private local paths.
RUNTIME_PROBES = {
    'qt_runtime': """from PySide6.QtWidgets import QApplication, QWidget, QComboBox
app = QApplication([])
window = QWidget()
combo = QComboBox(window)
combo.addItems(['one', 'two'])
combo.setCurrentIndex(1)
window.show()
app.processEvents()
if combo.currentText() != 'two' or not window.isVisible():
    raise RuntimeError('Qt smoke failed')
window.close()
app.processEvents()
""",
    'optimizer_runtime': """from ortools.sat.python import cp_model
m = cp_model.CpModel()
x = m.NewIntVar(0, 5, 'x')
m.Add(x <= 3)
m.Maximize(x)
s = cp_model.CpSolver()
s.parameters.max_time_in_seconds = 5
s.parameters.num_search_workers = 1
if s.Solve(m) != cp_model.OPTIMAL or s.Value(x) != 3:
    raise RuntimeError('CP-SAT smoke failed')
""",
}


def runtime_probe(name, *, runner=subprocess.run):
    env = os.environ.copy()
    # Test the native Windows platform, not an inherited headless override.
    env.pop('QT_QPA_PLATFORM', None)
    try:
        result = runner([sys.executable, '-I', '-c', RUNTIME_PROBES[name]],
                        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=30, check=False)
    except subprocess.TimeoutExpired:
        return {'status': 'timeout'}
    except OSError:
        return {'status': 'launch_failed'}
    return {'status': 'ok' if result.returncode == 0 else 'runtime_failed'}


def check_runtime(report):
    checks = dict(report['checks'])
    for name, dependency in (('qt_runtime', 'qt'), ('optimizer_runtime', 'optimizer')):
        checks[name] = (runtime_probe(name) if checks['windows_x64_python']['status'] == 'ok'
                        and checks[dependency]['status'] == 'ok' else {'status': 'not_run'})
    return {**report, 'checks': checks, 'scope': 'environment_and_runtime_smoke',
            'ready': all(row['status'] == 'ok' for row in checks.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--include-tests', action='store_true', help='Also check pytest import')
    parser.add_argument('--runtime-smoke', action='store_true', help='Create native Qt widgets and solve a small CP-SAT model')
    args = parser.parse_args()
    report = check_environment(include_tests=args.include_tests, isolated=args.runtime_smoke)
    if args.runtime_smoke:
        report = check_runtime(report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ready'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
