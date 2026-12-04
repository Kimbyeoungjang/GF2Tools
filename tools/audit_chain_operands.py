"""Offline evidence audit; raw references are not formula or action semantics."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import re
from zipfile import ZipFile
from audit_chain_stability import audit as audit_classification
from research_skill_graph import recs
from gfl2tool.services.doll_combat.buff_chains import chain_references
from gfl2tool.services.doll_combat.registry import BY_DOLL

EXTRA_HASHES = {
    'BattleBuffPerformData': 'fc846a3f087e409cc8989de5e008b11740761792b1871612144ab3031422ffcf',
    'BattleConditionData': '9b1f6ca3130273d8347a29c870763d51aa6ee06cef6fc075ae618355826b1cd5',
}
REF = re.compile(r'#[1-9][0-9]*\Z')


def lookup_reference(token, indices):
    """Report every exact ID match, even ambiguous matches; never evaluate a token."""
    if not isinstance(token, str) or REF.fullmatch(token) is None:
        return None
    number = int(token[1:])
    return dict(token=token, matching_tables=sorted(name for name, index in indices.items() if number in index),
                value_confirmed=False)


def action_evidence(bid, operands, tables):
    """Presentation tag and candidate skill IDs only; no movement unit interpretation."""
    tags = tables['BattleBuffPerformData'].get(bid, {}).get(16, ())
    tag = tags[0].decode('ascii') if tags and tags[0] in (b'Buff_MoveAgain', b'Buff_SecondAp') else None
    raw = operands[3]
    ids = [int(x) for x in raw.split('|') if x.isdigit() and int(x)>0]
    return dict(presentation_hint=tag, candidate_skill_ids=ids,
                missing_candidate_skill_ids=[i for i in ids if i not in tables['BattleSkillData']],
                action_semantics_confirmed=False)


def audit(path):
    classification = audit_classification(path)
    with ZipFile(path) as z:
        for name, digest in EXTRA_HASHES.items():
            if sha256(z.read(name+'.bytes')).hexdigest()!=digest:
                raise ValueError(f'Pinned table mismatch: {name}')
        tables = {name:{r[1][0]:r for r in recs(z,name)} for name in
                  ('BattleBuffData','BattleSkillData','BattleBuffPerformData','BattleConditionData')}
    totals = Counter()
    dolls = []
    for did, module in BY_DOLL.items():
        if not did:
            continue
        entries = {}
        for rank in range(7):
            refs = chain_references(module,rank,include_effects=True)
            for group in ('commands','effects','unresolved_effects','extended_removals'):
                for bid,rows in refs[group].items():
                    for row in rows:
                        operands = row.get('raw_operands', row.get('raw_bridge_tail', row.get('raw_removal_tail', ())))
                        references = [result for token in operands if (result:=lookup_reference(token,tables)) is not None]
                        op = row['opcode']
                        action = action_evidence(bid,operands,tables) if op==17 else None
                        if row.get('presentation_hint') is not None:
                            assert action['presentation_hint']==row['presentation_hint'], (did,bid,rank)
                        if not references and action is None:
                            continue
                        key = (bid,row['command_index'],op)
                        item = entries.setdefault(key,dict(buff_id=bid,command_index=key[1],opcode=op,
                            references=references,action_evidence=action,ranks=[]))
                        assert item['references']==references and item['action_evidence']==action
                        item['ranks'].append(rank)
        for item in entries.values():
            for ref in item['references']:
                count = len(ref['matching_tables'])
                totals['reference_occurrences'] += 1
                totals['reference_rank_paths'] += len(item['ranks'])
                totals['reference_no_match' if not count else 'reference_one_match' if count==1 else 'reference_multiple_matches'] += 1
            if item['action_evidence'] is not None:
                evidence = item['action_evidence']
                totals['action_commands'] += 1
                totals['action_rank_paths'] += len(item['ranks'])
                totals[evidence['presentation_hint'] or 'no_action_presentation_hint'] += 1
                totals['action_skill_candidates'] += len(evidence['candidate_skill_ids'])
                totals['action_skill_missing'] += len(evidence['missing_candidate_skill_ids'])
        if entries:
            dolls.append(dict(doll_id=did,name=module.DOLL_NAME_EN,entries=list(entries.values())))
    return dict(source_hashes=classification['source_hashes']|EXTRA_HASHES,
                classification=classification['counts'],evidence_counts=dict(totals),dolls=dolls,
                scope='Exact ID matches and presentation hints only. No inferred formula, target selection, movement distance or extra action.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('base_zip')
    print(json.dumps(audit(p.parse_args().base_zip),ensure_ascii=False,indent=2))
