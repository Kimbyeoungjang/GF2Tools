"""Audit all opcode1/3/8 field30 operands on the reviewed grant closure."""
import argparse
import json
from collections import Counter
from zipfile import ZipFile
from audit_chain_effects import audit as previous_audit
from audit_formula_chain_bridges import roots, reference_candidates, module_rows
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.buff_chains import chain_references

OPS = (1, 3, 8)


def candidates(buffs, seed):
    f,n,r=reference_candidates(buffs,seed)
    reach=seed | {x[4] for x in f if x[2]==5} | {x[3] for x in n|r}
    result=set()
    for bid in reach:
        for j,c in enumerate([c.split(b',') for v in buffs.get(bid,{}).get(30,()) for c in v.split(b';') if c]):
            op=int(c[0])
            if op not in OPS: continue
            assert GRAPH_NODES['buff',bid][2][j]==op
            result.add((bid,j,op,tuple(x.decode('ascii') for x in c[1:])))
    return result


def audit(path):
    previous=previous_audit(path)
    with ZipFile(path) as z: buffs={r[1][0]:r for r in recs(z,'BattleBuffData')}
    totals=Counter(); dolls=[]
    for did,module in BY_DOLL.items():
        if not did: continue
        expected=candidates(buffs,roots(did,range(7)))
        assert expected==module_rows(module,'BUFF_CHAIN_TRANSITION_COMMANDS'),did
        counts=Counter(str(row[2]) for row in expected)
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            actual={(bid,row['command_index'],row['opcode'],row['raw_operands']) for bid,rows in refs['effects'].items() for row in rows if row['opcode'] in OPS}
            assert actual==candidates(buffs,roots(did,[rank])),(did,rank)
            counts.update('rank_'+str(row[2]) for row in actual)
        if expected:
            totals.update(counts);totals['dolls']+=1
            dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(counts)))
    return dict(source_hashes=previous['source_hashes'],counts=dict(totals),dolls=dolls,scope='Exact raw tokens; observed HP, shield, recovery and cooldown transitions only; no automatic trigger or modeled damage.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base_zip')
    print(json.dumps(audit(p.parse_args().base_zip),ensure_ascii=False,indent=2))
