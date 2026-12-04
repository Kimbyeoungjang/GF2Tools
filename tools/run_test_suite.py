"""List or run categorized GF2Tools tests without collecting unrelated suites."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    groups = json.loads((ROOT / 'tests/test_groups.json').read_text(encoding='utf-8'))
    dolls = sorted(p.stem.removeprefix('test_') for p in (ROOT / 'tests/dolls').glob('test_*.py'))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', action='store_true', help='List suites and English doll module names')
    parser.add_argument('--suite', action='append', choices=sorted(groups), default=[])
    parser.add_argument('--doll', action='append', choices=dolls, default=[])
    parser.add_argument('--collect-only', action='store_true')
    parser.add_argument('--report', type=Path, help='New aggregate JSON evidence file (no raw paths/reasons)')
    args = parser.parse_args()
    if args.list:
        for group, files in sorted(groups.items()):
            print(f'{group}: {len(files)} files')
        print('\nDoll modules:')
        print('\n'.join(dolls))
        return 0
    manual = json.loads((ROOT / 'tests/doll_legacy_cases.json').read_text(encoding='utf-8'))
    # Include manually indexed tests regardless of their primary group. Narrow
    # the dedicated files to the selected dolls; common files retain item filter.
    explicit = {path.split('::')[0] for path, owners in manual.items() if set(args.doll) & set(owners)}
    suites = set(args.suite or (groups if not args.doll else ('combat_doll', 'combat_team', 'combat_formula')))
    paths = {p for g in suites for p in groups[g]}
    if args.doll:
        if not args.suite:
            paths |= explicit
        paths = {p for p in paths if not p.startswith('dolls/') or Path(p).stem.removeprefix('test_') in args.doll}
    if not paths:
        parser.error('No test files selected')
    cmd = [sys.executable, '-m', 'pytest', '-q', '--assert=plain', '-W', 'error']
    if args.collect_only:
        cmd.append('--collect-only')
    if args.report is not None:
        if args.report.exists() or args.report.is_symlink() or not args.report.parent.is_dir():
            parser.error('Evidence file must be new and its parent must exist')
        cmd.extend(['--gf2-report', str(args.report.resolve())])
    for doll in args.doll:
        cmd.extend(['--gf2-doll', doll])
    for suite in args.suite:
        cmd.extend(['--gf2-suite', suite])
    cmd.extend('tests/' + p for p in sorted(paths))
    env = os.environ.copy()
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    return subprocess.run(cmd, cwd=ROOT, env=env, check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
