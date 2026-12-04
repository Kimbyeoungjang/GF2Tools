"""Privacy, isolation, and native-runtime evidence contracts."""
import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import audit_account_loadouts as audit
import check_windows_release_env as preflight


def test_goal_request_order_and_exact_minimum():
    ids, goals, mins = audit.parse_request(['22:attack', '11:crit_pp'], ['2:crit_pp:80.5:required'], 5000)
    assert ids == [22, 11] and list(goals.values()) == ['attack', 'crit_pp']
    assert mins == {'2': (('crit_pp', Fraction(161, 2), False),)}


@pytest.mark.parametrize('dolls,minima,budget', [([], [], 1), (['1:hp','1:attack'], [], 1),
    (['1:bad'], [], 1), (['1:hp'], ['2:hp:5:optional'], 1),
    (['1:hp'], ['1:hp:5:unknown'], 1), (['1:hp'], ['1:hp:0:required'], 1),
    (['1:hp'], [], 1000001)])
def test_invalid_request(dolls,minima,budget):
    with pytest.raises(ValueError):
        audit.parse_request(dolls,minima,budget)


def test_runtime_probe_sanitizes_and_fails_closed():
    def run(command, **kwargs):
        assert command[:3] == [sys.executable, '-I', '-c']
        assert kwargs['stdout'] == kwargs['stderr'] == subprocess.DEVNULL
        assert kwargs['timeout'] == 30
        return SimpleNamespace(returncode=0)
    assert preflight.runtime_probe('optimizer_runtime', runner=run) == {'status':'ok'}
    assert preflight.runtime_probe('qt_runtime', runner=lambda *a, **k: SimpleNamespace(returncode=-1073741819)) == {'status':'runtime_failed'}
    def timeout(*a, **k):
        raise subprocess.TimeoutExpired('private path', 30)
    assert preflight.runtime_probe('qt_runtime', runner=timeout) == {'status':'timeout'}


def test_runtime_gate(monkeypatch):
    checks = {k:{'status':'ok'} for k in ('windows_x64_python','qt','optimizer','font')}
    monkeypatch.setattr(preflight, 'runtime_probe', lambda name: {'status':'ok' if name == 'qt_runtime' else 'runtime_failed'})
    report = preflight.check_runtime({'checks':checks, 'ready':True})
    assert not report['ready'] and report['checks']['qt_runtime']['status']=='ok'
    checks['windows_x64_python']['status']='unsupported'
    assert preflight.check_runtime({'checks':checks})['checks']['optimizer_runtime']['status']=='not_run'


def test_isolated_preview_aggregate_and_cleanup(tmp_path, monkeypatch):
    from gfl2tool.models import Doll
    roots = []
    backup = tmp_path/'private.csv.zip'; backup.write_bytes(b'private')
    package = tmp_path/'private-api.zip'; package.write_bytes(b'api')
    class Installer:
        def __init__(self, root):
            assert root != tmp_path
            roots.append(root)
        def install_offline_package(self, path):
            assert path == package
            return SimpleNamespace(failed=False,changed=True)
    def importer(repo, path, *, replace):
        assert path == backup and replace and repo.path.parent == roots[-1]
        repo.replace_dolls([Doll(1,'secret',60,1)])
    monkeypatch.setattr(audit,'RemoteCatalogBootstrap',Installer)
    monkeypatch.setattr(audit,'import_user_csv_bundle',importer)
    monkeypatch.setattr(audit,'uses_v35_capture',lambda repo: True)
    monkeypatch.setattr(audit,'inspect_preview',lambda *a: {'members_skipped':0,'required_met':1,'required_total':1})
    report = audit.audit(backup,package,['1:hp'],['1:hp:1:required'],100)
    assert report['status']=='verified_preview' and report['stage']=='complete'
    assert not roots[0].exists() and backup.read_bytes()==b'private' and package.read_bytes()==b'api'
    assert 'private' not in json.dumps(report) and 'secret' not in json.dumps(report)
    def fail(*a):
        raise ValueError('secret path')
    monkeypatch.setattr(audit,'inspect_preview',fail)
    report = audit.audit(backup,package,['1:hp'],[],100)
    assert report['status']=='blocked' and report['stage']=='preview'
    assert 'secret' not in json.dumps(report) and not roots[-1].exists()


def test_preview_aggregate_readonly(scenario, monkeypatch):
    repo, svc, pid, engine, baseline, panel = scenario
    monkeypatch.setattr(engine,'current',lambda:baseline)
    result=audit.inspect_preview(repo,pid,{'1':'attack','2':'hp'},{},100000)
    assert result['members_scored']==2 and result['preview_read_only'] and not result['joint_optimal']
    assert result['remolding_allocations']>0
    assert 'loadouts' not in result and 'members' not in result

from test_goal_integrated import scenario
