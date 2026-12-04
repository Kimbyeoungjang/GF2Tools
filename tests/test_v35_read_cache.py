"""Cache hits retain account and reference validation gates."""
import json
import os
from pathlib import Path
import shutil

import pytest

from gf2_account_import.reference_data import load_index
from gfl2tool.repository import Repository
from gfl2tool.services import account_v35, panel_research
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.panel_calculation import AccountPanel


def test_reference_cache_checks_current_bytes(tmp_path):
    source = Path(account_v35.__file__).resolve().parents[1] / 'reference_data' / 'approved_reference'
    index = tmp_path / 'reference_data.json'
    shutil.copyfile(source / index.name, index)
    pack = tmp_path / json.loads(index.read_text())['file']
    shutil.copyfile(source / pack.name, pack)
    raw = pack.read_bytes()
    first = load_index(index)
    assert load_index(index) is first
    with pytest.raises(TypeError):
        first.data['invalid'] = b'x'
    stamp = pack.stat()
    pack.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    os.utime(pack, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(ValueError, match='digest mismatch'):
        load_index(index)
    pack.write_bytes(raw)
    assert load_index(index) is first
    pack.unlink()
    with pytest.raises(OSError):
        load_index(index)


@pytest.fixture
def account_path():
    path = os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('external private fixture not supplied')
    return Path(path)


def test_cache_read_isolation_and_revalidation(tmp_path, account_path, monkeypatch):
    with Repository(tmp_path / 'test.db') as repo:
        import_user_csv_bundle(repo, account_path)
        real = account_v35.read_application_session
        calls = []

        def counted(*args):
            calls.append(1)
            return real(*args)

        monkeypatch.setattr(account_v35, 'read_application_session', counted)
        first = account_v35.read_saved_v35(repo)
        second = account_v35.read_saved_v35(repo)
        assert len(calls) == 1 and first == second
        first['rows']['dolls.csv'].clear()
        assert account_v35.read_saved_v35(repo) == second
        with Repository(repo.path) as other:
            assert account_v35.read_saved_v35(other) == second
        assert len(calls) == 2
        target = tmp_path / 'master_data' / 'tactic_equipment_user.json'
        original = target.read_bytes()
        payload = json.loads(original)
        encoded = payload['v35_snapshot']['archive_b64']
        payload['v35_snapshot']['archive_b64'] = ('A' if encoded[0] != 'A' else 'B') + encoded[1:]
        target.write_text(json.dumps(payload))
        with pytest.raises(ValueError, match='무결성'):
            account_v35.read_saved_v35(repo)
        assert not repo.v35_read_cache
        target.write_bytes(original)
        assert account_v35.read_saved_v35(repo) == second
        assert len(calls) == 3
        def unavailable(*args):
            raise ValueError('reference lost')
        with monkeypatch.context() as context:
            context.setattr(account_v35, 'reference_for_identity', unavailable)
            with pytest.raises(ValueError, match='reference lost'):
                account_v35.read_saved_v35(repo)
        assert not repo.v35_read_cache
        assert account_v35.read_saved_v35(repo) == second
        with Repository(repo.path) as other:
            other.replace_dolls([])
        assert account_v35.read_saved_v35(repo) is None
        assert not repo.v35_read_cache
    assert not repo.v35_read_cache


def test_research_cache_is_bounded_and_separate(tmp_path, account_path, monkeypatch):
    with Repository(tmp_path / 'test.db') as repo:
        import_user_csv_bundle(repo, account_path)
        panel = AccountPanel.from_repo(repo)
        real = panel_research._read_research
        calls = []

        def counted(path, root, variant):
            calls.append(variant)
            return real(path, root, variant)

        monkeypatch.setattr(panel_research, '_read_research', counted)
        first = panel_research.PanelResearch.from_repo(repo, panel, 'basic')
        first.result['private_results'].clear()
        second = panel_research.PanelResearch.from_repo(repo, panel, 'basic')
        assert second.result['private_results'] and calls == ['basic']
        panel_research.PanelResearch.from_repo(repo, panel, 'all')
        panel_research.PanelResearch.from_repo(repo, panel, 'basic')
        assert calls == ['basic', 'all', 'basic']
        assert set(repo.v35_read_cache) == {'binding', 'session', 'research'}
        import_user_csv_bundle(repo, account_path)
        assert not repo.v35_read_cache
