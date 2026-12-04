"""Optional aggregate pytest evidence; never serialize node IDs, paths or raw reasons."""
from collections import Counter
import json
from pathlib import Path

import pytest


def skip_category(reason):
    value = str(reason).casefold()
    if 'pyside6' in value or 'qt ui test' in value:
        return 'qt_dependency'
    if 'ortools' in value or 'or-tools' in value:
        return 'optimization_dependency'
    if 'pretendard' in value or 'font is local-only' in value:
        return 'local_font'
    if 'symlink' in value or 'symbolic link' in value:
        return 'filesystem_capability'
    if 'approved api' in value or 'pages fixture' in value:
        return 'external_reference'
    if any(term in value for term in ('private', 'user-owned', 'real account', 'real user zip',
                                       'conversation fixture', 'optional r3 replay', 'v35 capture')):
        return 'private_or_historical_fixture'
    return 'other_unclassified'


class ReleaseTestReport:
    def __init__(self, target):
        self.target = target
        self.outcomes = Counter()
        self.skips = Counter()

    def record_skip(self, report, phase):
        reason = report.longrepr
        if isinstance(reason, tuple) and len(reason) == 3:
            reason = reason[2]
        category = skip_category(reason)
        self.skips[(phase, category)] += 1

    def pytest_collectreport(self, report):
        if report.skipped:
            self.record_skip(report, 'collection')
        elif report.failed:
            self.outcomes['collection_failed'] += 1

    def pytest_runtest_logreport(self, report):
        # Pytest 9 built-in subtests (and pytest-subtests on older versions)
        # emit separate reports for the parent item and its subtests.
        if type(report).__name__.casefold() == 'subtestreport':
            if report.failed:
                self.outcomes['subtest_failed'] += 1
            elif report.skipped:
                self.outcomes['subtest_skipped'] += 1
            elif report.passed:
                self.outcomes['subtest_passed'] += 1
            return
        if hasattr(report, 'wasxfail'):
            self.outcomes['expected_failure' if report.skipped else 'unexpected_pass'] += 1
        elif report.skipped:
            self.record_skip(report, report.when)
        elif report.failed:
            self.outcomes[f'{report.when}_failed'] += 1
        elif report.passed and report.when == 'call':
            self.outcomes['call_passed'] += 1

    def pytest_sessionfinish(self, session, exitstatus):
        from gfl2tool import __version__
        data = {
            'schema': 1, 'version': __version__, 'scope': 'pytest_aggregate_only',
            'exit_code': int(exitstatus), 'selected_items': session.testscollected,
            'suites_requested': session.config.getoption('--gf2-suite', default=[]),
            'collection_only': bool(session.config.getoption('collectonly')),
            'outcomes': dict(sorted(self.outcomes.items())),
            'skip_reports': sum(self.skips.values()),
            'skips': [{'phase': phase, 'category': category, 'count': count}
                      for (phase, category), count in sorted(self.skips.items())],
        }
        # Never overwrite existing evidence or unrelated user data.
        with self.target.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')


def pytest_addoption(parser):
    parser.getgroup('gf2tools').addoption('--gf2-report', help='Write a new aggregate JSON evidence file')


def pytest_configure(config):
    value = config.getoption('--gf2-report')
    if not value:
        return
    target = Path(value)
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise pytest.UsageError('Evidence file must be new and its parent must exist')
    config.pluginmanager.register(ReleaseTestReport(target), 'gf2-release-test-report')
