"""Audit stability and unclassified field30 operands on the reviewed grant closure."""
import argparse
import json
from collections import Counter
from zipfile import ZipFile
from audit_chain_transitions import audit as previous_audit
from audit_formula_chain_bridges import roots, reference_candidates, module_rows
from audit_observed_chain_removals import removal_candidates
from research_skill_graph import recs
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.buff_chains import chain_references

STABILITY = (2, 4)
UNRESOLVED = (6, 11, 12, 17, 19, 34, 35, 38, 40, 49)


def candidates(buffs, seed, ops):
    f,n,r = reference_candidates(buffs,seed)
    reach = seed | {x[4] for x in f if x[2]==5} | {x[3] for x in n|r}
    covered_removals = {(row[0],row[1]) for row in f if row[2]==6}
    if 6 in ops:
        covered_removals.update((row[0],row[1]) for row in removal_candidates(buffs,seed))
    result = set()
    for bid in reach:
        for j,c in enumerate([c.split(b',') for v in buffs.get(bid,{}).get(30,()) for c in v.split(b';') if c]):
            op = int(c[0])
            if op in ops and not (op==6 and (bid,j) in covered_removals):
                assert GRAPH_NODES['buff',bid][2][j] == op
                result.add((bid,j,op,tuple(x.decode('ascii') for x in c[1:])))
    return result


def audit(path):
    previous = previous_audit(path)
    with ZipFile(path) as z:
        buffs = {r[1][0]:r for r in recs(z,'BattleBuffData')}
    totals = Counter()
    dolls = []
    for did,module in BY_DOLL.items():
        if not did:
            continue
        expected = candidates(buffs,roots(did,range(7)),STABILITY)
        opaque = candidates(buffs,roots(did,range(7)),UNRESOLVED)
        assert expected == module_rows(module,'BUFF_CHAIN_STABILITY_COMMANDS'),did
        extended = {row for row in opaque if row[2]==6 and
                    (not row[3][1] or (row[3][1].isdigit() and int(row[3][1]) in buffs and row[3][2].startswith('#')))}
        assert extended == module_rows(module,'BUFF_CHAIN_EXTENDED_REMOVALS'),did
        assert opaque - extended == module_rows(module,'BUFF_CHAIN_UNRESOLVED_COMMANDS'),did
        totals['extended_removal_commands'] += len(extended)
        promoted = {row for row in opaque if (row[0],row[1]) in getattr(module,'BUFF_CHAIN_ACTION_HINTS',{})}
        assert all(row[2]==17 for row in promoted)
        totals['action_observation_commands'] += len(promoted)
        totals['remaining_unresolved_commands'] += len(opaque - extended - promoted)
        totals['remaining_unresolved_dolls'] += bool(opaque - extended - promoted)
        counts = Counter(str(row[2]) for row in expected|opaque)
        for rank in range(7):
            seed = roots(did,[rank])
            refs = chain_references(module,rank,include_effects=True)
            f,n,r = reference_candidates(buffs,seed)
            reach = seed | {x[4] for x in f if x[2]==5} | {x[3] for x in n|r}
            raw_indices = {(bid,j,int(c.split(b',')[0])) for bid in reach
                           for j,c in enumerate([c for v in buffs.get(bid,{}).get(30,()) for c in v.split(b';') if c])}
            registered = [(bid,row['command_index'],row['opcode']) for key in ('commands','effects','unresolved_effects','extended_removals')
                          for bid,rows in refs[key].items() for row in rows]
            assert len(registered)==len(set(registered)) and set(registered)==raw_indices,(did,rank)
            totals['classified_rank_paths'] += len(registered)
            for key,ops in [('effects',STABILITY),('unresolved_effects',UNRESOLVED)]:
                actual = {(bid,row['command_index'],row['opcode'],row['raw_operands']) for bid,rows in refs[key].items() for row in rows if row['opcode'] in ops}
                expected_rank = candidates(buffs,roots(did,[rank]),ops)
                if key=='unresolved_effects':
                    actual_extended = {(bid,row['command_index'],row['opcode'],row['raw_operands'])
                                       for bid,rows in refs['extended_removals'].items() for row in rows}
                    assert actual_extended == expected_rank & extended,(did,rank)
                    totals['extended_removal_rank_paths'] += len(actual_extended)
                    expected_rank -= actual_extended
                    actual_actions = {(bid,row['command_index'],row['opcode'],row['raw_operands'])
                                      for bid,rows in refs['effects'].items() for row in rows if row['opcode']==17}
                    assert actual_actions == expected_rank & promoted,(did,rank)
                    expected_rank -= actual_actions
                    totals['action_observation_rank_paths'] += len(actual_actions)
                    totals['remaining_unresolved_rank_paths'] += len(expected_rank)
                assert actual == expected_rank,(did,rank,key)
                counts.update('rank_'+str(row[2]) for row in actual)
        if counts:
            totals.update(counts)
            totals['stability_dolls'] += bool(expected)
            totals['unresolved_dolls'] += bool(opaque)
            dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(counts)))
    return dict(source_hashes=previous['source_hashes'],counts=dict(totals),dolls=dolls,
                scope='RC232 stability, RC233 extended removals and RC234 action observation classification; remaining unresolved commands reference-only.')

if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base_zip')
    print(json.dumps(audit(p.parse_args().base_zip),ensure_ascii=False,indent=2))
