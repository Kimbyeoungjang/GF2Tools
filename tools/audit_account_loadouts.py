"""Run a local, disposable account loadout preview; emit aggregate evidence only."""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout, redirect_stderr
import os
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from gfl2tool import __version__, reference
from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.formations import FormationService
from gfl2tool.services.formation_loadouts import FormationLoadouts
from gfl2tool.services.integrated_loadouts import preview_goal_integrated_loadouts, uses_v35_capture
from gfl2tool.services.final_panel_joint import normalize_minimum_goals, FIELDS
from gfl2tool.services.integrated_formation_revision import formation_file_token
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap


def parse_request(dolls, minima, budget):
    if not 1 <= len(dolls) <= 6 or not 1 <= budget <= 1000000:
        raise ValueError('invalid member count or budget')
    members, goals, targets = [], {}, {}
    for i, text in enumerate(dolls, 1):
        did, metric = text.split(':')
        if not did.isascii() or not did.isdecimal() or not 0 < int(did) < 2**63 or metric not in FIELDS or int(did) in members:
            raise ValueError('invalid doll selection')
        members.append(int(did))
        goals[str(i)] = metric
    for text in minima:
        pos, metric, value, mode = text.split(':')
        if mode not in ('required', 'optional') or pos not in goals:
            raise ValueError('invalid minimum')
        targets.setdefault(pos, []).append((metric, value, mode == 'optional'))
    return members, goals, normalize_minimum_goals(targets, goals)


def inspect_preview(repo, plan_id, goals, minima, budget):
    service = FormationService(repo)
    engine = FormationLoadouts.from_repo(repo, plan_id)
    baseline = engine.validate(engine.current())
    before = service.get(plan_id)
    token = (repo.state_token(), formation_file_token(repo.path))
    result = preview_goal_integrated_loadouts(repo, plan_id, baseline, goals, list(goals),
                                              minimum_goals=minima, node_budget=budget)
    if (repo.state_token(), formation_file_token(repo.path)) != token or service.get(plan_id) != before:
        raise RuntimeError('preview modified account or plan')
    if result['confirmed'] is not False or result['joint_optimal'] is not False:
        raise RuntimeError('unexpected preview state')
    engine.validate(result['loadouts'])
    if (list(result['order']) != list(goals) or set(result['scores']) & set(result['skipped'])
            or set(result['scores']) | set(result['skipped']) != set(goals)):
        raise RuntimeError('incomplete member disposition')
    targets = [t for rows in result.get('minimum_goals', {}).values() for t in rows]
    if len(targets) != sum(map(len, minima.values())):
        raise RuntimeError('missing minimum goal report')
    required = [t for t in targets if not t['ignore']]
    if result.get('mandatory_met', True) != all(t['met'] for t in required):
        raise RuntimeError('minimum goal mismatch')
    remolding = result['remolding']
    uids = [u for row in remolding['members'].values() for u in row['remolding_uids']]
    if (len(uids) != len(set(uids)) or not set(uids) <= {str(r['uid']) for r in repo.rows('remoldings')}):
        raise RuntimeError('invalid remolding allocation')
    solver = remolding['solver']
    return {'members_requested': len(goals), 'members_scored': len(result['scores']),
            'members_skipped': len(result['skipped']), 'required_total': len(required),
            'required_met': sum(t['met'] for t in required),
            'optional_total': len(targets)-len(required),
            'optional_met': sum(t['met'] for t in targets if t['ignore']),
            'panel_search_optimal': bool(result['optimal']), 'panel_nodes': result['nodes'],
            'panel_node_budget': budget, 'equipment_changes': result['changed'],
            'remolding_allocations': len(uids), 'remolding_search_optimal': bool(solver.get('optimal')),
            'remolding_rules_incomplete': solver.get('rules_complete') is False,
            'joint_optimal': False, 'preview_read_only': True}


def audit(backup, package, dolls, minima, budget):
    members, goals, targets = parse_request(dolls, minima, budget)
    report = {'schema': 1, 'version': __version__, 'scope': 'isolated_current_equipment_preview',
              'status': 'blocked', 'stage': 'install_reference'}
    # The CLI owns this process and this fresh directory. No application data
    # root is accepted, nor is any generated private file exported from it.
    try:
        with tempfile.TemporaryDirectory(prefix='gf2-audit-') as tmp:
            root = Path(tmp)
            try:
                installed = RemoteCatalogBootstrap(root).install_offline_package(package)
                if installed.failed or not installed.changed:
                    raise ValueError('reference not installed')
                report['stage'] = 'import_account'
                with Repository(root/'account.db') as repo:
                    import_user_csv_bundle(repo, backup, replace=True)
                    if not uses_v35_capture(repo):
                        raise ValueError('validated account capture required')
                    report['stage'] = 'prepare_formation'
                    service = FormationService(repo)
                    plan_id = service.create('Audit')
                    for i, did in enumerate(members, 1):
                        service.set_member(plan_id, i, did)
                    report['stage'] = 'preview'
                    report.update(inspect_preview(repo, plan_id, goals, targets, budget))
                report['stage'] = 'complete'
            finally:
                reference.configure_override_root(None)
        report['status'] = ('verified_preview' if not report['members_skipped'] and
                            report['required_met'] == report['required_total'] else 'incomplete_preview')
    except Exception as exc:
        report['failure_kind'] = ('invalid_input_or_reference' if isinstance(exc, (ValueError, KeyError, TypeError))
                                  else 'filesystem_or_cleanup' if isinstance(exc, OSError) else 'execution_error')
        # Never expose path, exception message, doll identifiers or UID values.
        # Cleanup failure must not be reported as a verified preview.
        report['status'] = 'blocked'
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', type=Path, help='private Exporter CSV ZIP')
    parser.add_argument('package', type=Path, help='trusted GF2Tools offline data ZIP')
    parser.add_argument('--doll', action='append', required=True, help='ID:metric (repeat in priority order)')
    parser.add_argument('--minimum', action='append', default=[], help='position:metric:value:required|optional')
    parser.add_argument('--nodes', type=int, default=100000)
    args = parser.parse_args()
    try:
        with open(os.devnull, 'w', encoding='utf-8') as sink, redirect_stdout(sink), redirect_stderr(sink):
            report = audit(args.backup, args.package, args.doll, args.minimum, args.nodes)
    except ValueError:
        parser.error('Invalid member, minimum or node budget')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return {'verified_preview': 0, 'incomplete_preview': 2, 'blocked': 3}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
