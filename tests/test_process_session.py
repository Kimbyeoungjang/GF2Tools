from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from gfl2tool import runtime_paths as sessions
from test_bootstrap import _load_bootstrap
from test_application_update import _load_update_helper, _release_zip

ROOT = Path(__file__).resolve().parents[1]


def _child(code, *args):
    return subprocess.run([sys.executable, '-c', code, *map(str, args)],
                          env=dict(os.environ, PYTHONPATH=str(ROOT / 'src')),
                          capture_output=True, text=True, timeout=20)


def test_installation_lock_across_processes_and_crash(tmp_path):
    root = tmp_path / 'install'
    code = ('from pathlib import Path; import sys, time; '
            'from gfl2tool.runtime_paths import installation_session; '
            'lock=installation_session(Path(sys.argv[1])); lock.__enter__(); '
            'print("ready", flush=True); time.sleep(60)')
    proc = subprocess.Popen([sys.executable, '-u', '-c', code, str(root)],
                            env=dict(os.environ, PYTHONPATH=str(ROOT / 'src')),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == 'ready'
        with pytest.raises(sessions.SessionBusy):
            with sessions.installation_session(root):
                pytest.fail('second session acquired')
        with sessions.installation_session(tmp_path / 'independent'):
            pass
    finally:
        proc.kill()
        proc.communicate(timeout=10)
    lock = root / '.gfl2_update/session.lock'
    assert lock.is_file()
    with sessions.installation_session(root):
        assert lock.is_file()


def test_data_session_survives_directory_swap(tmp_path, monkeypatch):
    root = tmp_path / 'data-parent'
    data = root / 'data'
    data.mkdir(parents=True)
    first = tmp_path / 'first'
    second = tmp_path / 'second'
    monkeypatch.setattr(sessions, 'install_root', lambda: first)
    code = '''from pathlib import Path
import sys
from gfl2tool import runtime_paths as s
s.install_root = lambda: Path(sys.argv[1])
try:
    with s.application_session(Path(sys.argv[2])): pass
except s.SessionBusy: sys.exit(7)
'''
    with sessions.application_session(data / 'gfl2.db'):
        data.rename(root / 'rollback')
        data.mkdir()
        assert _child(code, second, data / 'gfl2.db').returncode == 7
        assert _child(code, second, root / 'other-data/gfl2.db').returncode == 7
        assert _child(code, second, tmp_path / 'elsewhere/data/gfl2.db').returncode == 0
    assert _child(code, second, data / 'gfl2.db').returncode == 0
    assert (root / '.gfl2_update/data-session.lock').is_file()


def test_repository_cli_refuses_before_database_creation(tmp_path):
    root = tmp_path / 'install'
    db = root / 'data/gfl2.db'
    code = '''from pathlib import Path
import sys
from gfl2tool import runtime_paths as s
from gfl2tool import cli
s.install_root = lambda: Path(sys.argv[1])
cli.main(['--db', sys.argv[2], 'init'])
'''
    with sessions.installation_session(root):
        result = _child(code, root, db)
        assert result.returncode != 0
        assert not db.exists()
        assert not db.parent.exists()
    result = _child(code, root, db)
    assert result.returncode == 0, result.stderr
    assert db.is_file()


def test_bootstrap_refuses_before_preparation(tmp_path, monkeypatch):
    boot = _load_bootstrap()
    monkeypatch.setattr(boot, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['bootstrap', '--reset'])
    monkeypatch.setattr(boot, 'source_tree_consistent', lambda: pytest.fail('source check while busy'))
    with sessions.installation_session(tmp_path):
        assert boot.main() == 1


@pytest.mark.parametrize('recover', [False, True])
def test_updater_refuses_while_session_active(tmp_path, recover):
    root = tmp_path / 'install'
    root.mkdir()
    package = tmp_path / 'update.zip'
    package.write_bytes(_release_zip())
    args = ['--recover-only'] if recover else ['--package', str(package), '--expected-version', '1.0.1']
    command = [sys.executable, str(ROOT / 'tools/apply_program_update.py'), '--root', str(root), *args]
    with sessions.installation_session(root):
        assert subprocess.run(command, timeout=20).returncode == 1
        assert not (root / 'src').exists()
        assert 'Update failed: session' in (root / '.gfl2_update/update.log').read_text()
    assert subprocess.run(command, timeout=20).returncode == 0


def test_updater_releases_locks_before_restart_and_preserves_lock_files(tmp_path, monkeypatch):
    helper = _load_update_helper()
    root = tmp_path / 'install'
    root.mkdir()
    package = tmp_path / 'update.zip'
    package.write_bytes(_release_zip())
    monkeypatch.setattr(sessions, 'install_root', lambda: root)
    with sessions.application_session(root / 'data/gfl2.db'):
        pass
    restarted = []
    def restart(target, kind):
        with sessions.application_session(root / 'data/gfl2.db'):
            with helper._update_lock(root / '.gfl2_update'):
                restarted.append((target, kind))
    monkeypatch.setattr(helper, '_restart', restart)
    monkeypatch.setattr(sys, 'argv', ['updater', '--root', str(root), '--package', str(package), '--expected-version', '1.0.1', '--restart'])
    assert helper.main() == 0
    assert restarted == [(root, 'source')]
    assert (root / '.gfl2_update/session.lock').is_file()
    assert (root / '.gfl2_update/data-session.lock').is_file()


def test_linked_lock_file_is_rejected(tmp_path):
    root = tmp_path / 'install'
    update = root / '.gfl2_update'
    update.mkdir(parents=True)
    target = tmp_path / 'target'
    target.write_bytes(b'unchanged')
    try:
        (update / 'session.lock').symlink_to(target)
    except OSError:
        pytest.skip('symlinks unavailable')
    with pytest.raises(sessions.SessionBusy):
        with sessions.installation_session(root):
            pytest.fail('linked lock accepted')
    assert target.read_bytes() == b'unchanged'


def test_cli_refuses_independent_updater_session(tmp_path):
    root = tmp_path / 'install'
    update = root / '.gfl2_update'
    update.mkdir(parents=True)
    helper = _load_update_helper()
    code = '''from pathlib import Path
import sys
from gfl2tool import runtime_paths as s
from gfl2tool import cli
s.install_root = lambda: Path(sys.argv[1])
cli.main(['--db', sys.argv[2], 'init'])
'''
    db = root / 'data/gfl2.db'
    with helper._update_lock(update, helper.SESSION_LOCK):
        result = _child(code, root, db)
        assert result.returncode != 0
        assert not db.exists()
    assert _child(code, root, db).returncode == 0


def test_session_releases_on_exception(tmp_path, monkeypatch):
    root = tmp_path / 'install'
    monkeypatch.setattr(sessions, 'install_root', lambda: root)
    with pytest.raises(ValueError, match='fixture failure'):
        with sessions.application_session(root / 'data/gfl2.db'):
            raise ValueError('fixture failure')
    with sessions.application_session(root / 'data/gfl2.db'):
        pass
