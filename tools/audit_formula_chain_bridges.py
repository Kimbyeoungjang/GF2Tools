"""Audit observed reference-operand grants and newly reachable field30 paths."""
import argparse
import json
import re
from collections import Counter, defaultdict
from zipfile import ZipFile

from audit_observed_chain_bridges import audit_bridges, observed_candidates
from audit_buff_chain_coverage import candidates
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRADE_AUXILIARY_IDS, GRAPH_NODES
from gfl2tool.services.doll_combat.buff_chains import chain_references


def roots(did, ranks):
    return {bid for rank in ranks for sid in GRADE_AUXILIARY_IDS[did, rank]
            for f, _, kind, bid, _ in GRAPH_NODES.get(('skill', sid), ((),))[0] if f == 8 and kind == 'buff'}


def reference_candidates(buffs, seeds):
    todo = list(seeds)
    seen, fixed, numeric, reference = set(), set(), set(), set()
    while todo:
        bid = todo.pop()
        if bid in seen:
            continue
        seen.add(bid)
        raw = [c.split(b',') for v in buffs.get(bid, {}).get(30, ()) for c in v.split(b';') if c]
        for j, c in enumerate(raw):
            if len(c) < 3:
                continue
            try:
                op, selector, target = map(int, c[:3])
            except ValueError:
                continue
            if target not in buffs or (30,j,'buff',target,op) not in GRAPH_NODES.get(('buff',bid),((),))[0]:
                continue
            if op == 5 and len(c) in (5,6) and c[4:] in ([b'0'],[b'0',b'0'],[b'0',b'1']):
                if c[3].isdigit() and int(c[3]) > 0:
                    if c[4:] == [b'0',b'0']:
                        fixed.add((bid,j,op,selector,target,int(c[3])))
                    else:
                        numeric.add((bid,j,selector,target,tuple(map(int,c[3:]))))
                elif re.fullmatch(rb'#[1-9][0-9]*',c[3]):
                    reference.add((bid,j,selector,target,(c[3].decode('ascii'), *map(int,c[4:]))))
                else:
                    continue
                todo.append(target)
            elif op == 6 and c[3:] == [b'-1',b'-1',b'0',b'-1',b'0']:
                fixed.add((bid,j,op,selector,target,None))
    return fixed,numeric,reference


def group(rows):
    out = defaultdict(list)
    for bid,*row in sorted(rows):
        out[bid].append(tuple(row))
    return {bid:tuple(items) for bid,items in out.items()}


def module_rows(module, attr):
    return {(bid,*row) for bid, rows in getattr(module,attr,{}).items() for row in rows}


def audit_references(path):
    legacy = audit_bridges(path)
    with ZipFile(path) as z:
        buffs = {r[1][0]:r for r in recs(z,'BattleBuffData')}
    totals = Counter()
    dolls = []
    for did,module in BY_DOLL.items():
        if not did:
            continue
        seed = roots(did,range(7))
        old_f,old_n = observed_candidates(buffs,seed)
        f,n,r = reference_candidates(buffs,seed)
        assert f == candidates(buffs,seed,strict=False), did
        assert f-old_f == module_rows(module,'BUFF_CHAIN_REFERENCE_FIXED_COMMANDS'),did
        assert n-old_n == module_rows(module,'BUFF_CHAIN_REFERENCE_NUMERIC_COMMANDS'),did
        assert r == module_rows(module,'BUFF_CHAIN_REFERENCE_COMMANDS'),did
        counts = Counter(fixed=len(f),numeric=len(n),reference=len(r),new_fixed=len(f-old_f),new_numeric=len(n-old_n))
        for rank in range(7):
            rf,rn,rr = reference_candidates(buffs,roots(did,[rank]))
            refs = chain_references(module,rank,include_observed_removals=False)
            actual_f,actual_n,actual_r = set(),set(),set()
            for bid,rows in refs['commands'].items():
                for c in rows:
                    tail = c.get('raw_bridge_tail')
                    if tail is None:
                        actual_f.add((bid,c['command_index'],c['opcode'],c['raw_selector'],c['buff_id'],c['literal_quantity']))
                    else:
                        (actual_r if 'raw_quantity_reference' in c else actual_n).add((bid,c['command_index'],c['raw_selector'],c['buff_id'],tail))
            assert (rf,rn,rr)==(actual_f,actual_n,actual_r),(did,rank)
            counts.update(rank_fixed=len(rf),rank_numeric=len(rn),rank_reference=len(rr))
        if f or n or r:
            totals.update(counts)
            totals['dolls'] += 1
            totals['changed_dolls'] += bool(r or f-old_f or n-old_n)
            dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(counts)))
    return dict(source_hashes=legacy['source_hashes'],counts=dict(totals),dolls=dolls,
                scope='Exact reference tokens and declared final stacks; no expression, selector or automatic trigger interpretation.')


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('base_zip')
    print(json.dumps(audit_references(p.parse_args().base_zip),ensure_ascii=False,indent=2))
