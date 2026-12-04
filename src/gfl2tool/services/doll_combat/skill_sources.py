"""Read-only, revision-pinned source diagnostics, never a cast or rank resolver."""
from collections import defaultdict
from functools import lru_cache

from .skill_source_catalog import (RAW_SKILL_FIELDS, REPLACEMENT_FIELD_PAIRS,
                                   SPECIAL_KEY_STAGE_LINKS)


@lru_cache(maxsize=1)
def _indexes():
    from .profile import _rank_catalog
    grades, links = _rank_catalog()
    ranks = defaultdict(set)
    for (did, rank), rows in grades.items():
        for row in rows:
            sid = row['skill_id']
            if sid not in RAW_SKILL_FIELDS:
                raise ValueError('원본 스킬 참조 누락')
            ranks[did, sid].add(rank)
    pairs = defaultdict(list)
    for did, gid, field, before, after in REPLACEMENT_FIELD_PAIRS:
        if not any((did,sid) in ranks for sid in before):
            raise ValueError('교체 참조 인형 불일치')
        if any(sid not in RAW_SKILL_FIELDS for sid in before+after):
            raise ValueError('교체 스킬 참조 누락')
        pairs[did].append((gid, field, before, after))
    return grades, links, ranks, pairs


def raw_skill_source(skill_id):
    """Wire presence only; never turn absent fields into zero."""
    if type(skill_id) is not int or skill_id <= 0:
        raise ValueError('원본 스킬 ID 필요')
    row = RAW_SKILL_FIELDS.get(skill_id)
    if row is None:
        return None
    return {**{f'field{f}': v for f, v in zip((5,6,10,31,34),row,strict=True)},
            'cost_confirmed': False, 'cooldown_confirmed': False}


def replacement_references(doll_id, rank):
    grades, _, _, pairs = _indexes()
    if type(doll_id) is not int or type(rank) is not int or (doll_id,rank) not in grades:
        raise ValueError('인형 돌파 참조 불일치')
    allowed = {r['skill_id'] for r in grades[doll_id,rank]}
    result = []
    for gid, field, before, after in pairs.get(doll_id, ()):
        matched = sorted(allowed.intersection(before))
        if not matched:
            continue
        # The arrays may contain different numbers of subskills. A field10
        # relation is independent evidence, not a positional pairing.
        parent_links = [{'source_skill_id': source, 'variant_skill_id': target}
                        for source in matched for target in after
                        if RAW_SKILL_FIELDS[target][2] == source]
        result.append(dict(record_id=gid, source_field=field, variant_field=field+1,
                           source_skill_ids=list(before), variant_skill_ids=list(after),
                           current_rank_source_ids=matched, field10_links=parent_links,
                           activation_confirmed=False))
    return result


def direct_skill_category(doll_id, rank, selection):
    """Only the actual current-rank direct skill, never a parent or slot guess."""
    if (not isinstance(selection, dict) or type(selection.get('rank')) is not int
            or selection['rank'] != rank or type(selection.get('skill_id')) is not int):
        return None
    sid = selection['skill_id']
    grades = _indexes()[0]
    if 'replacement_record_id' in selection:
        eligible = (selection.get('replacement_confirmed') is True
                    and any(ref['record_id'] == selection['replacement_record_id'] and
                            {'source_skill_id': selection.get('source_skill_id'), 'variant_skill_id': sid} in ref['field10_links']
                            for ref in replacement_references(doll_id, rank)))
    else:
        eligible = sid in {row['skill_id'] for row in grades[doll_id, rank]}
    if not eligible:
        return None
    raw = raw_skill_source(sid)
    return raw['field5'] if raw is not None else None


def special_key_stage_reference(key_id):
    for kid,parent,stage,sid in SPECIAL_KEY_STAGE_LINKS:
        if kid==key_id:
            return dict(parent_key_id=parent, stage_field=stage, skill_id=sid,
                        runtime_activation_confirmed=False)
    return None


def rank_tactic_evidence(doll_id, entries, observed_rank=None):
    """Intersect static compatibility sets; no claim about captured runtime rank.

    Unmapped skills are reported, not silently converted to rank zero. A single
    candidate is still a candidate, and explicit rank remains authoritative.
    """
    grades, links, ranks, pairs = _indexes()
    if type(doll_id) is not int or (doll_id,0) not in grades:
        raise ValueError('원본 인형 참조 필요')
    if observed_rank is not None and (type(observed_rank) is not int or (doll_id,observed_rank) not in grades):
        raise ValueError('돌파 참조 불일치')
    possibilities = set(range(7))
    evidence = []
    seen = set()
    for entry in entries:
        sid = entry.get('skill_id')
        if sid is None:
            continue
        if type(sid) is not int or sid<0:
            raise ValueError('전술 스킬 ID 오류')
        if sid == 0:
            continue
        if sid in seen:
            continue
        seen.add(sid)
        direct = set(ranks.get((doll_id,sid), ()))
        parent = RAW_SKILL_FIELDS.get(sid, (None,)*5)[2]
        parent_ranks = set(ranks.get((doll_id,parent), ()))
        variant = set()
        for _,_,before,after in pairs.get(doll_id, ()):
            if sid in after:
                variant.update(r for source in before for r in ranks.get((doll_id,source), ()))
        key = {r for r in range(7) if any(x['skill_id']==sid for x in links.get((doll_id,r),()))}
        candidates = direct | parent_ranks | variant | key
        if candidates:
            possibilities.intersection_update(candidates)
        evidence.append(dict(skill_id=sid, direct_ranks=sorted(direct), field10_ranks=sorted(parent_ranks),
                             replacement_ranks=sorted(variant), key_reference_ranks=sorted(key),
                             compatible_ranks=sorted(candidates)))
    mapped = sum(bool(e['compatible_ranks']) for e in evidence)
    unresolved = len(evidence)-mapped
    status = ('no_mapped_evidence' if not mapped else 'conflicting_references' if not possibilities
              else 'partial_evidence' if unresolved else 'unique_candidate' if len(possibilities)==1 else 'multiple_candidates')
    return dict(observed_rank=observed_rank, rank_candidates=sorted(possibilities), status=status,
                observed_rank_matches_mapped_evidence=(observed_rank in possibilities if observed_rank is not None and mapped else None),
                mapped_skill_count=mapped, unmapped_skill_count=unresolved, evidence=evidence,
                rank_confirmed_from_tactics=False)


def skill_resource_evidence(revision, doll_id, rank):
    """Rank-scoped numeric references, not executable cooldown/cost defaults."""
    from .profile import _identity
    from .resources import base_gauge_reference
    module = _identity(revision, doll_id, rank)
    grades, _, _, _ = _indexes()
    result = []
    for row in grades[doll_id,rank]:
        sid = row['skill_id']
        raw = raw_skill_source(sid)
        term = module.SKILL_TERMS.get(sid)
        spend_all = term is not None and term[0] == 'spend_all'
        result.append(dict(skill_id=sid, field31=raw['field31'], field34=raw['field34'],
                           spend_all_damage_rule=spend_all,
                           fixed_cost_from_field34_allowed=False,
                           cooldown_from_field31_allowed=False))
    return dict(doll_id=doll_id, rank=rank, base_gauge=base_gauge_reference(doll_id),
                skills=result, runtime_cost_or_cooldown_confirmed=False)
