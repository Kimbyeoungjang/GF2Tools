"""Audit numeric-tail exact-target removal candidates from pinned tables."""
import argparse
import json
import re
from collections import Counter
from zipfile import ZipFile
from audit_formula_chain_bridges import roots, reference_candidates, group, module_rows, audit_references
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.buff_chains import chain_references


def removal_candidates(buffs, seed):
    f,n,r=reference_candidates(buffs,seed)
    reachable=seed | {x[4] for x in f if x[2]==5} | {x[3] for x in n|r}
    found=set()
    for bid in reachable:
        for j,c in enumerate([c.split(b',') for v in buffs.get(bid,{}).get(30,()) for c in v.split(b';') if c]):
            if len(c) not in (7,8) or c[0]!=b'6' or c[3:]==[b'-1',b'-1',b'0',b'-1',b'0']:
                continue
            if not all(re.fullmatch(rb'-?[0-9]+',x) for x in c[1:]):
                continue
            selector,target=map(int,c[1:3])
            if target not in buffs or (30,j,'buff',target,6) not in GRAPH_NODES.get(('buff',bid),((),))[0]:
                continue
            found.add((bid,j,selector,target,tuple(map(int,c[3:]))))
    return found


def audit_removals(path):
    previous=audit_references(path)
    with ZipFile(path) as z:
        buffs={r[1][0]:r for r in recs(z,'BattleBuffData')}
    totals=Counter(); dolls=[]
    for did,module in BY_DOLL.items():
        if not did:continue
        expected=removal_candidates(buffs,roots(did,range(7)))
        assert expected==module_rows(module,'BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS'),did
        counts=Counter(commands=len(expected))
        for rank in range(7):
            actual={(bid,c['command_index'],c['raw_selector'],c['buff_id'],c['raw_removal_tail'])
                    for bid,rows in chain_references(module,rank)['commands'].items() for c in rows if 'raw_removal_tail' in c}
            assert actual==removal_candidates(buffs,roots(did,[rank])),(did,rank)
            counts['rank_paths']+=len(actual)
        if expected:
            totals.update(counts);totals['dolls']+=1
            dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(counts)))
    return dict(source_hashes=previous['source_hashes'],counts=dict(totals),dolls=dolls,
                scope='Exact target and observed decrease only; numeric tail opaque; no category or automatic removal.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base_zip')
    print(json.dumps(audit_removals(p.parse_args().base_zip),ensure_ascii=False,indent=2))
