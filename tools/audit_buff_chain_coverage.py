"""Audit literal field30 coverage and excluded paths against the pinned Base tables."""
import argparse
import json
from collections import Counter
from zipfile import ZipFile

from audit_buff_chain_edges import audit
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRADE_AUXILIARY_IDS, GRAPH_NODES


def candidates(buffs, roots, *, strict):
    todo = list(roots)
    seen = set()
    found = set()
    while todo:
        bid = todo.pop()
        if bid in seen:
            continue
        seen.add(bid)
        raw = [c.split(b',') for v in buffs.get(bid, {}).get(30, ()) for c in v.split(b';') if c]
        for j, c in enumerate(raw):
            try:
                op, selector, target = map(int, c[:3])
            except ValueError:
                continue
            if target not in buffs or (30, j, 'buff', target, op) not in GRAPH_NODES.get(('buff', bid), ((),))[0]:
                continue
            grant = op == 5 and len(c) == 6 and c[3].isdigit() and int(c[3]) > 0 and c[4:] == [b'0', b'0']
            remove = op == 6 and c[3:] == [b'-1', b'-1', b'0', b'-1', b'0']
            if op == 5 and (grant or not strict):
                todo.append(target)
            if grant or remove:
                found.add((bid, j, op, selector, target, int(c[3]) if grant else None))
    return found


def audit_coverage(path):
    result = audit(path)
    with ZipFile(path) as z:
        buffs = {r[1][0]: r for r in recs(z, 'BattleBuffData')}
    totals = Counter()
    excluded = []
    for did, module in BY_DOLL.items():
        if not did:
            continue
        roots = {bid for rank in range(7) for sid in GRADE_AUXILIARY_IDS[did, rank]
                 for f, _, kind, bid, _ in GRAPH_NODES.get(('skill', sid), ((),))[0] if f == 8 and kind == 'buff'}
        rules = getattr(module, 'BUFF_CHAIN_COMMANDS', {})
        actual = {(bid, *row) for bid, rows in rules.items() for row in rows}
        strict = candidates(buffs, roots, strict=True)
        broad = candidates(buffs, roots, strict=False)
        assert actual == strict <= broad, did
        totals.update(candidate_commands=len(broad), reachable_fixed_commands=len(strict), excluded_commands=len(broad-strict))
        for bid in rules:
            raw = tuple(int(x.split(b',')[0]) for v in buffs[bid].get(23, ()) for x in v.split(b'|') if x)
            assert raw == GRAPH_NODES['buff', bid][5]
            totals['condition_opcode_records'] += 1
        for bid, j, op, selector, target, quantity in sorted(broad-strict):
            excluded.append(dict(doll_id=did, source_buff_id=bid, command_index=j, opcode=op, raw_selector=selector,
                                 target_buff_id=target, literal_quantity=quantity, reason='not reachable using reviewed literal grant edges'))
    assert totals['reachable_fixed_commands'] == result['counts']['grant_commands'] + result['counts']['full_removal_commands']
    result.update(coverage=dict(totals), excluded=excluded)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_zip')
    print(json.dumps(audit_coverage(parser.parse_args().base_zip), ensure_ascii=False, indent=2))
