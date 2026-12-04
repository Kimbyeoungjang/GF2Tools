"""Verify rank auxiliary and reviewed literal field30 edges in supplied pinned Base ZIP."""
import argparse
import hashlib
import json
from collections import Counter
from zipfile import ZipFile
from research_skill_graph import recs, var
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.buff_chains import chain_references
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_SOURCE_SHA256, GRADE_AUXILIARY_IDS


def audit(path):
    with ZipFile(path) as z:
        names = ('BattleSkillData', 'BattleBuffData', 'GunGradeData')
        hashes = {n: hashlib.sha256(z.read(n+'.bytes')).hexdigest() for n in names}
        assert hashes == GRAPH_SOURCE_SHA256
        skills, buffs, grades = ({r[1][0]:r for r in recs(z,n)} for n in names)
        result = []
        totals = Counter()
        for did,module in BY_DOLL.items():
            rules = getattr(module,'BUFF_CHAIN_COMMANDS',{})
            if not rules:
                continue
            counts = Counter()
            commands = []
            for bid, rows in rules.items():
                raw = [c.split(b',') for v in buffs[bid][30] for c in v.split(b';') if c]
                for j,op,selector,target,quantity in rows:
                    assert target in buffs
                    c = raw[j]
                    assert tuple(map(int,c[:3])) == (op,selector,target)
                    if op==5:
                        assert int(c[3])==quantity and quantity>0 and c[4:]==[b'0',b'0']
                    else:
                        assert op==6 and quantity is None and c[3:]==[b'-1',b'-1',b'0',b'-1',b'0']
                    counts['grant_commands' if op==5 else 'full_removal_commands']+=1
                    commands.append(dict(source_buff_id=bid,command_index=j,opcode=op,raw_selector=selector,buff_id=target,literal_quantity=quantity,raw=[v.decode() for v in c]))
            reachable=set()
            rank_rows=[]
            for rank in range(7):
                grade=grades[_rank_catalog()[0][did,rank][0]['grade_record_id']]
                assert grade[2]==[did]
                aux=[]
                for value in grade.get(5,()):
                    if type(value)==int:
                        aux.append(value)
                    else:
                        p=0
                        while p<len(value):
                            v,p=var(value,p)
                            aux.append(v)
                assert tuple(aux)==GRADE_AUXILIARY_IDS[did,rank]
                refs=chain_references(module,rank,include_observed_bridges=False)
                for root in refs['roots']:
                    sid=root['auxiliary_skill_id']
                    assert sid in aux
                    ids=[int(v) for chunk in skills[sid][8] for v in chunk.split(b',') if v]
                    assert ids[root['reference_index']]==root['buff_id']
                reachable.update(refs['commands'])
                counts['rank_root_paths']+=len(refs['roots'])
                counts['rank_command_paths']+=sum(len(v) for v in refs['commands'].values())
                rank_rows.append(dict(rank=rank,root_paths=refs['roots'],reachable_commands=refs['commands']))
            assert reachable==set(rules)
            counts['source_buffs']=len(rules)
            counts['dolls']=1
            totals.update(counts)
            result.append(dict(doll_id=did,name=module.DOLL_NAME_EN,counts=dict(counts),commands=commands,ranks=rank_rows))
        return dict(source_hashes=hashes,counts=dict(totals),dolls=result,scope='Fixed field30 commands reachable from current rank field5/field8. Explicit activation, recipient and final stack observations only; raw selector and timing semantics not inferred.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_zip')
    print(json.dumps(audit(parser.parse_args().base_zip),ensure_ascii=False,indent=2))
