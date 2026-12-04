"""Bounded, rank-scoped source diagnostics; not an executable combat graph."""
from collections import Counter, deque
from .skill_graph_catalog import (GRADE_AUXILIARY_IDS, GRADE_UPGRADE_IDS, KEY_ROOT_SKILLS, GRAPH_NODES,
                                  MISSING_RAW_NODES, VARIANT_FIELD_CHANGES, SKILL_OPCODE2_OPERANDS)
from .skill_sources import raw_skill_source, replacement_references
from .buff_reference_data import BUFF_SCALARS
from .summon_sources import node_summon_references, node_dispatch_references
from ..combat_key_catalog import KEY_CATALOG


def _status(kind, sid):
    if (kind, sid) in GRAPH_NODES:
        return 'catalogued'
    return 'no_raw_record' if (kind, sid) in MISSING_RAW_NODES else 'outside_catalogue'


def grade_auxiliary_references(doll_id, rank):
    """Field5 references, not a claim that all are active or castable."""
    if type(doll_id) is not int or type(rank) is not int or (doll_id, rank) not in GRADE_AUXILIARY_IDS:
        raise ValueError('인형 돌파 참조 불일치')
    return [dict(reference_id=sid, record_types=[kind for kind in ('skill','buff') if (kind,sid) in GRAPH_NODES],
                 runtime_activation_confirmed=False) for sid in GRADE_AUXILIARY_IDS[doll_id,rank]]


def grade_upgrade_references(doll_id, rank):
    """Field4 records through the selected rank, not an active-skill list."""
    if type(doll_id) is not int or type(rank) is not int or (doll_id, rank) not in GRADE_UPGRADE_IDS:
        raise ValueError('인형 돌파 참조 불일치')
    return [dict(reference_id=sid, introduced_rank=r, current_grade_row=r==rank,
                 record_types=[k for k in ('skill','buff') if (k,sid) in GRAPH_NODES],
                 runtime_activation_confirmed=False)
            for r in range(rank+1) for sid in GRADE_UPGRADE_IDS[doll_id,r]]


def _edge(row):
    field,index,kind,sid,tag=row
    return dict(field=field,index=index,target_type=kind,target_id=sid,raw_tag=tag,
                record_status=_status(kind,sid), traversable=tag!=6 or field not in (17,30))


def _node(kind,sid,depth):
    edges,unresolved,ops,attack,gain,conditions=GRAPH_NODES[kind,sid]
    return dict(record_type=kind,reference_id=sid,depth=depth,
                edges=[_edge(row) for row in edges],
                unresolved=[dict(field=f,index=i,raw_tag=t) for f,i,t in unresolved],
                command_opcodes=list(ops),condition_opcodes=list(conditions),
                summon_references=node_summon_references(kind,sid),
                dispatch_references=node_dispatch_references(kind,sid),
                literal_pow_arguments=[dict(command_index=i,raw_value=v) for i,v in attack],
                opcode7_operands=[dict(command_index=i,raw_value=v) for i,v in gain],
                opcode2_operands=[dict(command_index=i,raw_value=v) for i,v in SKILL_OPCODE2_OPERANDS.get(sid,())] if kind=='skill' else [],
                reviewed_scalar_operands=[dict(property_index=k,property_name=name,operand_slot=slot,raw_value=v)
                    for k,name,slot,v in BUFF_SCALARS.get(sid,())] if kind=='buff' else [])


def variant_difference(source,variant):
    """Direct parent-link pair only. Equal commands need not mean equal effects."""
    if type(source) is not int or type(variant) is not int or (source,variant) not in VARIANT_FIELD_CHANGES:
        raise ValueError('검토된 직접 교체 참조 필요')
    changed,commands_equal=VARIANT_FIELD_CHANGES[source,variant]
    a,b=GRAPH_NODES['skill',source],GRAPH_NODES['skill',variant]
    # Compare references without indices; reordering is reflected separately by
    # the exact field17 comparison. Counts are retained for repeated commands.
    def counts(row):
        return Counter((field,kind,sid,tag) for field,_,kind,sid,tag in row[0])
    def rows(counter):
        return [dict(field=f,target_type=k,target_id=s,raw_tag=t,count=n)
                for (f,k,s,t),n in sorted(counter.items(),key=lambda x:repr(x[0]))]
    before,after=counts(a),counts(b)
    return dict(source_skill_id=source,variant_skill_id=variant,
                differing_raw_fields=list(changed),field17_commands_equal=commands_equal,
                added_references=rows(after-before),removed_references=rows(before-after),
                before_literal_pow_arguments=[v for _,v in a[3]],after_literal_pow_arguments=[v for _,v in b[3]],
                before_source_fields=raw_skill_source(source),after_source_fields=raw_skill_source(variant),
                runtime_equivalence_confirmed=False)


def inspect_doll_skill_graph(*,revision,doll_id,rank,root_type,root_id,max_depth=3):
    from .profile import _identity,_rank_catalog
    _identity(revision,doll_id,rank)
    if type(root_id) is not int or root_id<=0 or type(max_depth) is not int or not 0<=max_depth<=3:
        raise ValueError('참조 ID 및 깊이 0~3 필요')
    allowed={r['skill_id'] for r in _rank_catalog()[0][doll_id,rank]}
    if root_type=='rank_skill' and root_id in allowed:
        roots=[('skill',root_id)]
    elif root_type=='rank_auxiliary' and root_id in GRADE_AUXILIARY_IDS[doll_id,rank]:
        roots=[(k,root_id) for k in ('skill','buff') if (k,root_id) in GRAPH_NODES]
    elif root_type=='reviewed_passive_spawn' and doll_id==1072:
        from .sentinel_liushih import PEGASUS_PASSIVE_SPAWN
        passive,introduced,_,_=PEGASUS_PASSIVE_SPAWN[rank]
        if root_id != passive or passive not in GRADE_UPGRADE_IDS[doll_id,introduced]:
            raise ValueError('현재 돌파의 검토된 패시브 참조 필요')
        roots=[(k,root_id) for k in ('skill','buff') if (k,root_id) in GRAPH_NODES]
    elif root_type=='rank_upgrade' and root_id in GRADE_UPGRADE_IDS[doll_id,rank]:
        roots=[(k,root_id) for k in ('skill','buff') if (k,root_id) in GRAPH_NODES]
    elif root_type=='rank_upgrade_history' and any(root_id in GRADE_UPGRADE_IDS[doll_id,r] for r in range(rank)):
        roots=[(k,root_id) for k in ('skill','buff') if (k,root_id) in GRAPH_NODES]
    elif root_type=='key' and root_id in KEY_ROOT_SKILLS and KEY_CATALOG[root_id][3]==doll_id:
        roots=[('skill',KEY_ROOT_SKILLS[root_id])]
    elif root_type=='replacement_variant' and any(root_id in r['variant_skill_ids'] for r in replacement_references(doll_id,rank)):
        roots=[('skill',root_id)]
    else:
        raise ValueError('현재 인형·돌파의 원본 참조 필요')
    q=deque((k,s,0) for k,s in roots)
    visited=set()
    nodes=[]
    frontier=[]
    while q:
        k,s,d=q.popleft()
        if (k,s) in visited:continue
        visited.add((k,s))
        if (k,s) not in GRAPH_NODES:
            frontier.append(dict(record_type=k,reference_id=s,reason=_status(k,s)))
            continue
        row=_node(k,s,d)
        nodes.append(row)
        for edge in row['edges']:
            if not edge['traversable']:continue
            target=(edge['target_type'],edge['target_id'])
            if d<max_depth:q.append((*target,d+1))
            else:frontier.append(dict(record_type=target[0],reference_id=target[1],reason='depth_limit'))
    # Boundary records that were already reached via a shorter path are not missing.
    unique={(r['record_type'],r['reference_id'],r['reason']):r for r in frontier if r['reason']!='depth_limit' or (r['record_type'],r['reference_id']) not in visited}
    return dict(revision=revision,doll_id=doll_id,rank=rank,root_type=root_type,root_id=root_id,
                max_depth=max_depth,nodes=nodes,frontier=list(unique.values()),runtime_activation_confirmed=False,
                scope='Static typed references only. No target, order, duration, costs, automatic triggers or complete hit counts inferred.')


def resource_field_evidence(doll_id,rank,skill_id):
    """Known spend-all rules disprove interpreting field34 as total spend."""
    from .profile import _rank_catalog
    from .registry import BY_DOLL
    if type(doll_id) is not int or type(rank) is not int or type(skill_id) is not int or skill_id not in {r['skill_id'] for r in _rank_catalog()[0].get((doll_id,rank),())}:
        raise ValueError('현재 돌파 스킬 참조 필요')
    raw=raw_skill_source(skill_id)
    spend_all=BY_DOLL[doll_id].SKILL_TERMS.get(skill_id,(None,))[0]=='spend_all'
    return dict(field31=raw['field31'],field34=raw['field34'],reviewed_spend_all=spend_all,
                field34_is_total_cost_disproved=spend_all and raw['field34'] is not None,
                cost_confirmed=False,cooldown_confirmed=False)


def compare_variant_graph(*,revision,doll_id,rank,source_skill_id,variant_skill_id,max_depth=3):
    """Compare bounded rank-bound closures, never treating new refs as fired effects."""
    from .profile import _identity
    _identity(revision,doll_id,rank)
    if type(source_skill_id) is not int or type(variant_skill_id) is not int:
        raise ValueError('스킬 ID 필요')
    pairs={(x['source_skill_id'],x['variant_skill_id']) for r in replacement_references(doll_id,rank) for x in r['field10_links']}
    if (source_skill_id,variant_skill_id) not in pairs:
        raise ValueError('현재 돌파의 직접 교체 참조 필요')
    args=dict(revision=revision,doll_id=doll_id,rank=rank,max_depth=max_depth)
    before=inspect_doll_skill_graph(**args,root_type='rank_skill',root_id=source_skill_id)
    after=inspect_doll_skill_graph(**args,root_type='replacement_variant',root_id=variant_skill_id)
    def index(graph):
        return {(n['record_type'],n['reference_id']):n for n in graph['nodes']}
    a,b=index(before),index(after)
    # The roots necessarily differ; report them through direct_difference only.
    a.pop(('skill',source_skill_id))
    b.pop(('skill',variant_skill_id))
    def records(keys, nodes):
        return [nodes[k] for k in sorted(keys)]
    return dict(doll_id=doll_id,rank=rank,max_depth=max_depth,
                direct_difference=variant_difference(source_skill_id,variant_skill_id),
                removed_reachable_nodes=records(a.keys()-b.keys(),a),
                added_reachable_nodes=records(b.keys()-a.keys(),b),
                shared_reachable_nodes=[dict(record_type=k,reference_id=i,before_depth=a[k,i]['depth'],after_depth=b[k,i]['depth']) for k,i in sorted(a.keys()&b.keys())],
                before_frontier=before['frontier'],after_frontier=after['frontier'],
                runtime_equivalence_confirmed=False,
                scope='Bounded static reachability difference only. Changed reachability is not an added or removed actual effect.')
