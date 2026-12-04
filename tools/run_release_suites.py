"""Run the seven release suites separately and retain aggregate evidence for each."""
import argparse
from collections import Counter
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUITES = ('account', 'application', 'loadout', 'panel', 'release', 'tools', 'ui')
OUTCOMES = {'call_passed', 'collection_failed', 'setup_failed', 'call_failed', 'teardown_failed', 'expected_failure', 'unexpected_pass', 'subtest_passed', 'subtest_failed', 'subtest_skipped'}
CATEGORIES = {'qt_dependency', 'optimization_dependency', 'local_font', 'filesystem_capability', 'external_reference', 'private_or_historical_fixture', 'other_unclassified'}


def read_evidence(path, suite, version, returncode):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if (data['schema'] != 1 or data['version'] != version or
                data['scope'] != 'pytest_aggregate_only' or data['collection_only'] is not False or
                data['suites_requested'] != [suite] or data['exit_code'] != returncode):
            return None
        if type(data['selected_items']) is not int or data['selected_items'] <= 0:
            return None
        if not isinstance(data['outcomes'], dict) or set(data['outcomes']) - OUTCOMES or any(type(v) is not int or v < 0 for v in data['outcomes'].values()):
            return None
        if type(data['skip_reports']) is not int or data['skip_reports'] < 0:
            return None
        skips = data['skips']
        if not isinstance(skips, list) or any(r['category'] not in CATEGORIES or r['phase'] not in ('collection', 'setup', 'call', 'teardown') or type(r['count']) is not int or r['count'] <= 0 for r in skips):
            return None
        if sum(r['count'] for r in skips) != data['skip_reports']:
            return None
        if returncode == 0 and (any(data['outcomes'].get(k, 0) for k in OUTCOMES - {'call_passed', 'expected_failure', 'subtest_passed', 'subtest_skipped'}) or
                                data['outcomes'].get('call_passed', 0) + data['outcomes'].get('expected_failure', 0) + sum(r['count'] for r in skips if r['phase'] != 'collection') != data['selected_items']):
            return None
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError, UnicodeError):
        return None


def source_snapshot():
    """Bind evidence to the entire approved source, including regression tests."""
    import package_release
    digest = hashlib.sha256()
    for path in sorted(package_release.release_files(), key=lambda p: p.relative_to(ROOT).as_posix()):
        name = path.relative_to(ROOT).as_posix().encode('utf-8')
        digest.update(len(name).to_bytes(4, 'big'))
        digest.update(name)
        digest.update(bytes.fromhex(package_release.sha256(path)))
    return digest.hexdigest()


def run_suites(output, version, *, suites=SUITES, timeout=300, runner=subprocess.run):
    snapshot = source_snapshot()
    output.mkdir(parents=False, exist_ok=False)
    results = []
    outcomes = Counter()
    skips = Counter()
    groups = json.loads((ROOT / 'tests/test_groups.json').read_text(encoding='utf-8'))
    env = os.environ.copy()
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    env['PYTHONPATH'] = str(ROOT / 'src') + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    for suite in suites:
        report = output / f'{suite}.json'
        command = [sys.executable, '-m', 'pytest', '-q', '--assert=plain', '-W', 'error',
                   '--gf2-suite', suite, '--gf2-report', str(report.resolve())]
        command.extend('tests/' + p for p in sorted(groups[suite]))
        code = None
        status = 'interrupted'
        try:
            completed = runner(command, cwd=ROOT, env=env, check=False, timeout=timeout)
            code = completed.returncode
            status = 'missing_or_invalid_evidence'
        except subprocess.TimeoutExpired:
            status = 'timeout'
        except OSError:
            status = 'launch_failed'
        data = read_evidence(report, suite, version, code) if code is not None else None
        if data is not None:
            status = ('passed' if data['outcomes'].get('call_passed', 0) else 'no_executed_passes') if code == 0 else 'failed'
            outcomes.update(data['outcomes'])
            for item in data['skips']:
                skips[item['category']] += item['count']
        results.append({'suite': suite, 'status': status, 'exit_code': code,
                        'selected_items': data['selected_items'] if data else None,
                        'skip_reports': data['skip_reports'] if data else None,
                        'expected_failures': data['outcomes'].get('expected_failure', 0) if data else None})
    try:
        unchanged = source_snapshot() == snapshot
    except (OSError, ValueError, RuntimeError):
        unchanged = False
    passed = unchanged and tuple(suites) == SUITES and all(r['status'] == 'passed' for r in results)
    complete = passed and not skips and not outcomes.get('expected_failure') and not outcomes.get('subtest_skipped')
    summary = {'schema': 1, 'version': version, 'scope': 'split_release_suites',
               'all_release_suites_passed': passed,
               'source_snapshot_sha256': snapshot, 'source_unchanged': unchanged,
               'automated_checks_complete': complete,
               'release_status': 'manual_checks_pending' if complete else 'automated_checks_incomplete',
               'suites': results, 'outcomes': dict(sorted(outcomes.items())),
               'skip_reports': sum(skips.values()), 'skips': dict(sorted(skips.items())),
               'manual_windows_and_account_checks': 'not_assessed'}
    with (output / 'summary.json').open('x', encoding='utf-8') as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New evidence directory outside the source tree')
    parser.add_argument('--timeout', type=int, default=300, help='Seconds per suite')
    parser.add_argument('--require-complete', action='store_true', help='Exit 2 if suites pass but checks were skipped or expected to fail')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('Timeout must be positive')
    if args.output.resolve().is_relative_to(ROOT):
        parser.error('Evidence directory must be outside the source tree')
    sys.path.insert(0, str(ROOT / 'src'))
    from gfl2tool import __version__
    try:
        summary = run_suites(args.output, __version__, timeout=args.timeout)
    except OSError:
        parser.error('Cannot create new evidence directory or summary')
    if not summary['all_release_suites_passed']:
        return 1
    return 2 if args.require_complete and not summary['automated_checks_complete'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
