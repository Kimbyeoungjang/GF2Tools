"""Pinned field30 gauge and dispatch operands on the reviewed grant closure."""
import argparse
import json
import re
from collections import Counter
from zipfile import ZipFile
from audit_formula_chain_bridges import roots, reference_candidates, group, module_rows
from audit_observed_chain_removals import audit_removals
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.buff_chains import chain_references


def candidates(buffs, seed):
    f,n,r=reference_candidates(buffs,seed)
    reach=seed | {x[4] for x in f if x[2]==5} | {x[3] for x in n|r}
    result=set()
    for bid in reach:
        for j,c in enumerate([c.split(b',') for v in buffs.get(bid,{}).get(30,()) for c in v.split(b';') if c]):
            if c[0]==b'7' and len(c)==4 and re.fullmatch(rb'(?:-?[0-9]+|#[1-9][0-9]*)',c[1]) and all(x.isdigit() for x in c[2:]):
                op=7
            elif c[0]==b'24' and len(c)==7 and all(x.isdigit() for x in c[1:]):
                op=24
            else:
                continue
            assert GRAPH_NODES['buff',bid][2][j]==op
            tail=tuple(x.decode('ascii') if x.startswith(b'#') else int(x) for x in c[1:])
            result.add((bid,j,op,tail))
    return result


def audit(path):
    previous=audit_removals(path)
    with ZipFile(path) as z:
        buffs={r[1][0]:r for r in recs(z,'BattleBuffData')}
    counts=Counter(); dolls=[]
    for did,module in BY_DOLL.items():
        if not did:continue
        expected=candidates(buffs,roots(did,range(7)))
        assert expected==module_rows(module,'BUFF_CHAIN_EFFECT_COMMANDS'),did
        c=Counter(gauge=sum(x[2]==7 for x in expected),dispatch=sum(x[2]==24 for x in expected))
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            actual={(bid,row['command_index'],row['opcode'],row['raw_operands']) for bid,rows in refs['effects'].items() for row in rows if row['opcode'] in (7,24)}
            assert actual==candidates(buffs,roots(did,[rank])),(did,rank)
            c.update(rank_gauge=sum(x[2]==7 for x in actual),rank_dispatch=sum(x[2]==24 for x in actual))
        if expected:
            counts.update(c);counts['dolls']+=1;dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(c)))
    return dict(source_hashes=previous['source_hashes'],counts=dict(counts),dolls=dolls,scope='Observed gauge delta and opaque dispatch, no inferred quantity, actor, target, damage or activation.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base_zip')
    print(json.dumps(audit(p.parse_args().base_zip),ensure_ascii=False,indent=2))
