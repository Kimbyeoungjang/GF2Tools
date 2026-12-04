"""A missing, interrupted or mismatched suite cannot certify a release."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from _release_test_report import ReleaseTestReport

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import run_release_suites as split


def evidence(suite, **changes):
    data = {'schema': 1, 'version': 'test', 'scope': 'pytest_aggregate_only',
            'collection_only': False, 'suites_requested': [suite], 'exit_code': 0,
            'selected_items': 3, 'outcomes': {'call_passed': 2}, 'skip_reports': 2,
            'skips': [{'phase': 'setup', 'category': 'qt_dependency', 'count': 1},
                      {'phase': 'collection', 'category': 'qt_dependency', 'count': 1}]}
    data.update(changes)
    return data


def write_report(cmd, data):
    path = Path(cmd[cmd.index('--gf2-report') + 1])
    path.write_text(json.dumps(data), encoding='utf-8')


def test_all_suites(tmp_path):
    def runner(cmd, **kwargs):
        suite = cmd[cmd.index('--gf2-suite') + 1]
        assert kwargs['env']['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] == '1'
        assert kwargs['env']['PYTHONPATH'].startswith(str(split.ROOT / 'src'))
        write_report(cmd, evidence(suite))
        return subprocess.CompletedProcess(cmd, 0)
    result = split.run_suites(tmp_path / 'new', 'test', runner=runner)
    assert result['all_release_suites_passed']
    assert not result['automated_checks_complete']
    assert result['source_unchanged'] and len(result['source_snapshot_sha256']) == 64
    assert result['outcomes'] == {'call_passed': 14}
    assert result['skip_reports'] == 14
    assert result['manual_windows_and_account_checks'] == 'not_assessed'
    with pytest.raises(FileExistsError):
        split.run_suites(tmp_path / 'new', 'test', runner=runner)


@pytest.mark.parametrize('changes', [
    {'version': 'old'}, {'collection_only': True}, {'suites_requested': ['ui']},
    {'exit_code': 1}, {'skip_reports': 3}, {'selected_items': 4},
    {'outcomes': {'call_passed': 2, 'unexpected_pass': 1}},
    {'skips': [{'phase': 'setup', 'category': 'private path', 'count': 2}]},
])
def test_invalid_evidence(tmp_path, changes):
    path = tmp_path / 'report.json'
    path.write_text(json.dumps(evidence('account', **changes)), encoding='utf-8')
    assert split.read_evidence(path, 'account', 'test', 0) is None


def test_failed_and_interrupted_continue(tmp_path):
    def runner(cmd, **_):
        suite = cmd[cmd.index('--gf2-suite') + 1]
        if suite == 'account':
            write_report(cmd, evidence(suite))
            raise subprocess.TimeoutExpired(cmd, 1)
        if suite == 'application':
            return subprocess.CompletedProcess(cmd, 0)
        if suite == 'loadout':
            write_report(cmd, evidence(suite, exit_code=1, outcomes={'call_failed': 1}))
            return subprocess.CompletedProcess(cmd, 1)
        write_report(cmd, evidence(suite))
        return subprocess.CompletedProcess(cmd, 0)
    result = split.run_suites(tmp_path / 'new', 'test', runner=runner)
    assert not result['all_release_suites_passed']
    assert [r['status'] for r in result['suites']][:4] == ['timeout', 'missing_or_invalid_evidence', 'failed', 'passed']
    assert result['outcomes'] == {'call_failed': 1, 'call_passed': 8}


def test_subtest_reports_are_not_parent_items(tmp_path):
    class SubtestReport:
        def __init__(self, outcome):
            self.passed = outcome == 'passed'
            self.failed = outcome == 'failed'
            self.skipped = outcome == 'skipped'
            self.when = 'call'

    plugin = ReleaseTestReport(tmp_path / 'report.json')
    for outcome in ('passed', 'passed', 'skipped', 'failed'):
        plugin.pytest_runtest_logreport(SubtestReport(outcome))
    assert plugin.outcomes == {'subtest_passed': 2, 'subtest_skipped': 1, 'subtest_failed': 1}
    path = tmp_path / 'evidence.json'
    path.write_text(json.dumps(evidence('account', outcomes={'call_passed': 2, 'subtest_passed': 3})), encoding='utf-8')
    assert split.read_evidence(path, 'account', 'test', 0) is not None
    path.write_text(json.dumps(evidence('account', outcomes={'call_passed': 2, 'subtest_failed': 1})), encoding='utf-8')
    assert split.read_evidence(path, 'account', 'test', 0) is None


@pytest.mark.parametrize('mode', ['complete', 'all_skipped', 'changed', 'xfail', 'subtest_skipped'])
def test_release_completeness(tmp_path, monkeypatch, mode):
    snapshots = iter(['a' * 64, ('b' if mode == 'changed' else 'a') * 64])
    monkeypatch.setattr(split, 'source_snapshot', lambda: next(snapshots))
    def runner(cmd, **kwargs):
        suite = cmd[cmd.index('--gf2-suite') + 1]
        changes = {'outcomes': {'call_passed': 3}, 'skip_reports': 0, 'skips': []}
        if suite == 'ui':
            if mode == 'all_skipped':
                changes = {'outcomes': {}, 'skip_reports': 3, 'skips': [{'phase': 'setup', 'category': 'qt_dependency', 'count': 3}]}
            elif mode == 'xfail':
                changes['outcomes'] = {'call_passed': 2, 'expected_failure': 1}
            elif mode == 'subtest_skipped':
                changes['outcomes']['subtest_skipped'] = 1
        write_report(cmd, evidence(suite, **changes))
        return subprocess.CompletedProcess(cmd, 0)
    result = split.run_suites(tmp_path / 'new', 'test', runner=runner)
    assert result['automated_checks_complete'] is (mode == 'complete')
    assert result['all_release_suites_passed'] is (mode not in ('all_skipped', 'changed'))
    assert result['release_status'] == ('manual_checks_pending' if mode == 'complete' else 'automated_checks_incomplete')
    assert result['manual_windows_and_account_checks'] == 'not_assessed'
