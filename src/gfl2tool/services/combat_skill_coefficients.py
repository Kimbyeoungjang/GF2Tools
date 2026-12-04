"""Pinned direct-argument coefficient candidates and observed tactic entries.

An exact numeric description match is not a complete skill execution rule.
Tactic entries are observed sequence records, not an unlock or casting list.
"""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from gf2_account_import.reference_data import load_index
from .combat_skill_coefficient_catalog import SKILL_COEFFICIENTS
from .combat_skill_command_catalog import SKILL_COMMAND_SUMMARY
from .combat_key_effects import REVISION
from .panel_calculation import VALIDATED_PANEL_REFERENCE


def coefficient_reference(skill_id):
    if type(skill_id) is not int or skill_id <= 0:
        raise ValueError('스킬 ID는 양의 정수 필요')
    source = SKILL_COMMAND_SUMMARY.get(skill_id)
    summary = None if source is None else {
        'field':17, 'command_count':source[0], 'opcode1_count':source[1],
        'literal_attack_arguments':list(source[2]), 'classification':source[3],
        'scope':'structural counts only; no hit count or execution inferred',
    }
    candidate = SKILL_COEFFICIENTS.get(skill_id)
    if candidate is None:
        return {'revision':REVISION,'skill_id':skill_id,'status':'unreviewed','multiplier':None,'source_command_summary':summary}
    raw, command_count = candidate
    return {'revision':REVISION,'skill_id':skill_id,'status':'numeric_crosscheck_candidate','raw_coefficient':raw,
            'attack_percent':Decimal(raw)/10,'multiplier':Decimal(raw)/1000,
            'source_command_count':command_count,'source_command_summary':summary,
            'scope':'one explicit attack coefficient; no hit count, target, variant, runtime conditions or full execution inferred'}


def inspect_skill_coefficients(*, revision, skill_ids):
    if revision != REVISION:
        raise ValueError('스킬 계수 리비전 불일치')
    if (not isinstance(skill_ids,list) or not 1<=len(skill_ids)<=128 or
            any(type(i) is not int or i<=0 for i in skill_ids) or len(set(skill_ids))!=len(skill_ids)):
        raise ValueError('스킬 ID 1~128개, 중복 불가')
    return {'revision':revision,'references':[coefficient_reference(i) for i in skill_ids]}


def current_skill_coefficients(bundle, *, revision, doll_ids, normal_only=False):
    if revision!=REVISION or bundle.manifest.get('reference_data',{}).get('sha256')!=VALIDATED_PANEL_REFERENCE:
        raise ValueError('검증된 리비전의 계정 CSV 필요')
    if (not isinstance(doll_ids,list) or not 1<=len(doll_ids)<=128 or
            any(type(i) is not int or i<=0 for i in doll_ids) or len(set(doll_ids))!=len(doll_ids)):
        raise ValueError('인형 ID 1~128개, 중복 불가')
    snapshot=load_index(Path(__file__).resolve().parents[1]/'reference_data'/'approved_reference'/'reference_data.json')
    if snapshot.sha256!=VALIDATED_PANEL_REFERENCE:
        raise ValueError('스킬 참조 팩 불일치')
    grade, all_ranks, grade_positions = defaultdict(set), defaultdict(set), defaultdict(list)
    data=snapshot.data['static_tables/doll_grade_current_skill_reference.csv']
    for row in csv.DictReader(data.decode('utf-8-sig').splitlines()):
        did,rank,sid=int(row['doll_id']),int(row['rank']),int(row['skill_id'])
        grade[did,rank].add(sid)
        all_ranks[did].add(sid)
        grade_positions[did,sid].append({'rank':rank,'position':int(row['position'])})
    parent_refs = {}
    for row in csv.DictReader(snapshot.data['static_tables/doll_grade_skill_parent_reference.csv'].decode('utf-8-sig').splitlines()):
        sid, parent = int(row['skill_id']), int(row['field10_parent_skill_id'])
        if sid in parent_refs and parent_refs[sid]!=parent:
            raise ValueError('스킬 참조 충돌')
        parent_refs[sid]=parent
    key_refs = defaultdict(list)
    for row in csv.DictReader(snapshot.data['static_tables/doll_grade_key_skill_reference.csv'].decode('utf-8-sig').splitlines()):
        key_refs[int(row['doll_id']),int(row['rank'])].append({'key_id':int(row['key_id']),'skill_id':int(row['skill_id'])})
    ranks={}
    for name in (('dolls.csv',) if normal_only else ('dolls.csv','additional_doll_observations.csv')):
        for row in bundle.rows.get(name,[]):
            did=int(row['doll_id'])
            rank=int(row['rank']) if row['rank'] not in ('',None) else None
            if did in ranks and ranks[did] is not None and rank is not None and ranks[did]!=rank:
                raise ValueError('동일 인형의 돌파 기록 충돌')
            if rank is not None or did not in ranks:
                ranks[did]=rank
    result={str(did):{'observed_tactic_entries':[],'rank':ranks.get(did),'current_rank_key_skill_references':key_refs[did,ranks.get(did)]} for did in doll_ids}
    seen=set()
    for filename in (('doll_skills.csv',) if normal_only else ('doll_skills.csv','additional_doll_skills.csv')):
        for row in bundle.rows.get(filename,[]):
            did=int(row['doll_id'])
            if str(did) not in result:
                continue
            variant=int(row.get('variant_position') or 1)
            position=int(row['position'])
            sid=int(row['skill_id']) if row['skill_id'] not in ('',None) else 0
            identity=(filename,did,variant,position)
            if identity in seen:
                raise ValueError('중복 전술 스킬 위치')
            seen.add(identity)
            if sid==0:
                result[str(did)]['observed_tactic_entries'].append({'source':filename,'variant_position':variant,'position':position,
                    'grade_reference_status':'unobserved','skill_id':None,'status':'unobserved','multiplier':None})
                continue
            rank=ranks.get(did)
            grade_status=('current_rank_reference' if sid in grade.get((did,rank),set()) else
                          'other_rank_reference' if sid in all_ranks.get(did,set()) else 'not_in_grade_reference')
            parent = parent_refs.get(sid)
            parent_status = ('current_rank_reference' if parent in grade.get((did,rank),set()) else
                             'other_rank_reference' if parent in all_ranks.get(did,set()) else 'not_in_grade_reference') if parent is not None else 'no_reviewed_parent_reference'
            result[str(did)]['observed_tactic_entries'].append({'source':filename,'variant_position':variant,'position':position,
                'grade_field10_reference':parent,'grade_field10_reference_status':parent_status,
                'grade_reference_status':grade_status,'rank_position_references':sorted(grade_positions[did,sid],key=lambda item:(item['rank'],item['position'])),**coefficient_reference(sid)})
    for row in result.values():
        entries=row['observed_tactic_entries']
        row['status']='observed_tactics' if entries else 'unobserved_tactics'
    return {'revision':revision,'dolls':result,'scope':'captured tactic sequence only; not all available skills or proof of current variant execution'}
