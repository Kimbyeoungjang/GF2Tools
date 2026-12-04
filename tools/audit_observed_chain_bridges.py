"""Audit exact numeric field30 bridge shapes from the supplied pinned Base ZIP.

A bridge is a declared observed grant, never a decoded quantity or trigger.
"""
import argparse
import json
from collections import Counter
from zipfile import ZipFile

from audit_buff_chain_coverage import candidates
from audit_buff_chain_edges import audit
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRADE_AUXILIARY_IDS, GRAPH_NODES
from gfl2tool.services.doll_combat.buff_chains import chain_references


def observed_candidates(buffs, roots):
    todo = list(roots)
    seen, fixed, bridges = set(), set(), set()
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
            if op == 5 and len(c) in (5, 6) and c[3].isdigit() and int(c[3]) > 0:
                if c[4:] == [b'0', b'0']:
                    fixed.add((bid, j, op, selector, target, int(c[3])))
                    todo.append(target)
                elif c[4:] in ([b'0'], [b'0', b'1']):
                    bridges.add((bid, j, selector, target, tuple(map(int, c[3:]))))
                    todo.append(target)
            elif op == 6 and c[3:] == [b'-1', b'-1', b'0', b'-1', b'0']:
                fixed.add((bid, j, op, selector, target, None))
    return fixed, bridges


def audit_bridges(path):
    legacy = audit(path)
    with ZipFile(path) as z:
        buffs = {r[1][0]: r for r in recs(z, 'BattleBuffData')}
    totals = Counter()
    dolls = []
    for did, module in BY_DOLL.items():
        if not did:
            continue
        roots = {bid for rank in range(7) for sid in GRADE_AUXILIARY_IDS[did, rank]
                 for f, _, kind, bid, _ in GRAPH_NODES.get(('skill', sid), ((),))[0] if f == 8 and kind == 'buff'}
        fixed, bridges = observed_candidates(buffs, roots)
        strict = candidates(buffs, roots, strict=True)
        broad = candidates(buffs, roots, strict=False)
        actual_fixed = {(bid, *row) for bid, rows in getattr(module, 'BUFF_CHAIN_BRIDGED_FIXED_COMMANDS', {}).items() for row in rows}
        actual_bridges = {(bid, *row) for bid, rows in getattr(module, 'BUFF_CHAIN_BRIDGE_COMMANDS', {}).items() for row in rows}
        assert actual_fixed == fixed - strict and actual_bridges == bridges and strict <= fixed <= broad, did
        counts = Counter(fixed=len(fixed), bridges=len(bridges), newly_reachable_fixed=len(actual_fixed), excluded_fixed=len(broad-fixed))
        by_rank = []
        for rank in range(7):
            rank_roots = {bid for sid in GRADE_AUXILIARY_IDS[did,rank] for f,_,kind,bid,_ in GRAPH_NODES.get(('skill',sid),((),))[0] if f==8 and kind=='buff'}
            f, b = observed_candidates(buffs, rank_roots)
            refs = chain_references(module, rank, include_reference_bridges=False)
            found_fixed = {(bid,c['command_index'],c['opcode'],c['raw_selector'],c['buff_id'],c['literal_quantity'])
                           for bid, rows in refs['commands'].items() for c in rows if 'raw_bridge_tail' not in c}
            found_bridges = {(bid,c['command_index'],c['raw_selector'],c['buff_id'],c['raw_bridge_tail'])
                             for bid,rows in refs['commands'].items() for c in rows if 'raw_bridge_tail' in c}
            assert f == found_fixed and b == found_bridges, (did,rank)
            counts.update(rank_fixed=len(f),rank_bridges=len(b))
            by_rank.append(dict(rank=rank,fixed=len(f),bridges=len(b)))
        if fixed or bridges:
            totals.update(counts)
            totals['dolls'] += 1
            dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(counts),ranks=by_rank,
                              bridges=sorted(bridges),newly_reachable_fixed=sorted(actual_fixed),excluded_fixed=sorted(broad-fixed)))
    return dict(source_hashes=legacy['source_hashes'],counts=dict(totals),dolls=dolls,
                scope='Only exact observed grant target and final state; numeric tail not interpreted, no trigger inference.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_zip')
    print(json.dumps(audit_bridges(parser.parse_args().base_zip), ensure_ascii=False, indent=2))
