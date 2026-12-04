"""Rank-scoped parent/child buff receipts and mixed-format duplicate checks."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.active_buffs import DIRECT_GRANT_EVENT, DIRECT_REMOVE_EVENT
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_readiness import reviewed_cases
from test_team_survival import m, start, run
from test_team_resources import init, cast
from test_batch_search import single, round_plan, tick
from test_combat_direct_grant_casts import grant

CASES = [(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d], 'PARTIAL_BUFF_CASTS', {})]


def child(edge, source):
    return dict(edge_index=edge, source_skill_id=source, activation_observed=True)


def grant_rows(did, sid):
    result=[(sid,j,bid,{}) for j,bid,op in BY_DOLL[did].PARTIAL_BUFF_CASTS[sid] if op==5]
    for f,i,k,s,tag in GRAPH_NODES['skill',sid][0]:
        if f==3 and k=='skill':
            result.extend((s,j,bid,dict(child_activation=child(i,s))) for f2,j,k2,bid,op in GRAPH_NODES['skill',s][0] if f2==17 and k2=='buff' and op==5)
    return result


@pytest.mark.parametrize('did,rank,sid',CASES)
@pytest.mark.parametrize('multi',[False,True])
def test_parent_child_grants(did,rank,sid,multi):
    rows=grant_rows(did,sid)
    actions=[grant(j,**extra) for _,j,_,extra in rows]
    args=single(did,rank,sid,actions)
    if multi:
        templates=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(templates),round_plan(templates,before=[tick(sid=sid)])]
    orig=deepcopy(args)
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert out['ranked_orders']==1 and args==orig, out.get('branches')
    stream=out['best_replay_events'] if multi else args['events']+[cast(3,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],3)
    witness=run(stream,[m(1,did,rank)])
    assert not witness['hits']
    assert witness['team_resource_states'][1]['remaining_points']==(2 if multi else 3)
    records=[r for r in witness['trace'] if r['event']==DIRECT_GRANT_EVENT]
    assert [(r['source_skill_id'],r['command_index'],r['buff_id']) for r in records]==[(s,j,b) for s,j,b,_ in rows]*(2 if multi else 1)
    assert all(r['automatic_activation_confirmed'] is False for r in records)
    profile=doll_combat_profile(revision='1216453',doll_id=did,rank=rank)
    p=next(r for r in profile['skills'] if r['skill_id']==sid)
    assert [(r['command_index'],r['buff_id'],r['opcode']) for r in p['partial_buff_cast_reference']]==list(BY_DOLL[did].PARTIAL_BUFF_CASTS[sid])


def bound(n,kind=DIRECT_GRANT_EVENT,index=0,**extra):
    event=dict(event=kind,occurrence=n,unit_id=1,cast_occurrence=3,command_index=index,recipient_id=1,**extra)
    if kind==DIRECT_GRANT_EVENT:event.update(observed_stacks=1,remaining_confirmed_ticks=2)
    return event


def manual(n,sid,source,index,bid,kind='observe_apply'):
    event=dict(event=kind,occurrence=n,source_unit_id=1,skill_id=sid,source_skill_id=source,command_index=index,recipient_id=1,buff_id=bid)
    if kind!='observe_skill_remove':event.update(observed_stacks=1,remaining_confirmed_ticks=2)
    return event


@pytest.mark.parametrize('rank',range(7))
def test_ots_14_removal_roundtrip(rank):
    # Derive actual rank selection rather than infer a grade threshold.
    sid=next(s for d,r,s in CASES if d==1074 and r==rank and s in (10740701,10740702))
    source=next(c for f,j,k,c,op in GRAPH_NODES['skill',sid][0] if f==3)
    original=next(b for j,b,op in BY_DOLL[1074].PARTIAL_BUFF_CASTS[sid] if op==6)
    replacement=next(b for j,b,op in BY_DOLL[1074].PARTIAL_BUFF_CASTS[sid] if op==5)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),
        manual(4,sid,source,1,original),bound(5,DIRECT_REMOVE_EVENT),bound(6,index=1),
        bound(7,DIRECT_REMOVE_EVENT,child_activation=child(0,source))]
    out=run(es,[m(1,1074,rank)])
    assert out['team_active_buffs']==[]
    assert [r['buff_id'] for r in out['trace'] if r['event']==DIRECT_REMOVE_EVENT]==[original,replacement]


@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.parametrize('did,sid,source,index,bid,extra',[(1034,10340401,10340401,0,103404001,{}),(1054,10540401,10540401,0,212102,{}),(1054,10540401,10540411,0,10540401,dict(child_activation=child(0,10540411)))])
def test_mixed_duplicates(did,sid,source,index,bid,extra,reverse):
    a=bound(4,index=index,**extra);b=manual(5,sid,source,index,bid)
    if reverse:a,b=dict(b,occurrence=4),dict(a,occurrence=5)
    with pytest.raises(ValueError,match='중복'):
        run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid),a,b],[m(1,did)])


@pytest.mark.parametrize('bad',['wrong_edge','wrong_child','unconfirmed','wrong_opcode','category_remove','no_active','prior_turn','duplicate_child'])
def test_invalid_child_or_removal(bad):
    did,sid,source=1054,10540401,10540411
    if bad=='category_remove':did,sid=1064,10640701
    if bad=='no_active':did,sid=1074,10740701
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid)]
    a=bound(4,child_activation=child(0,source))
    if bad=='wrong_edge':a['child_activation']['edge_index']=1
    if bad=='wrong_child':a['child_activation']['source_skill_id']=10540412
    if bad=='unconfirmed':a['child_activation']['activation_observed']=False
    if bad=='wrong_opcode':a=bound(4,DIRECT_REMOVE_EVENT,child_activation=child(0,source))
    if bad in ('category_remove','no_active'):a=bound(4,DIRECT_REMOVE_EVENT)
    if bad=='prior_turn':es.append(start(4,2));a['occurrence']=5
    es.append(a)
    if bad=='duplicate_child':es.append(dict(a,occurrence=5))
    with pytest.raises(ValueError):run(es,[m(1,did)])


@pytest.mark.parametrize('did,rank,sid',[x for x in CASES if x[0]==1022])
@pytest.mark.parametrize('multi',[False,True])
def test_sharkry_dispatch(did,rank,sid,multi):
    from gfl2tool.services.doll_combat.team_resources import DISPATCH_EVENT
    dispatch=dict(event=DISPATCH_EVENT,command_index=0,raw_actor_operand=1022,activation_observed=True)
    args=single(did,rank,sid,[dispatch,grant(1)])
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=sid)])]
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert out['ranked_orders']==1
    links=out['branches'][-1]['snapshot']['dispatch_links']
    assert len(links)==(2 if multi else 1)
    assert all(x['actual_skill_id']==sid and x['raw_actor_operand']==1022 and not x['summon_creation_confirmed'] and not x['damage_confirmed'] for x in links.values())
    assert out['branches'][-1]['snapshot']['observed_summon_states']=={}
    p=doll_combat_profile(revision='1216453',doll_id=did,rank=rank)
    assert next(r for r in p['skills'] if r['skill_id']==sid)['dispatch_command_reference']['raw_actor_operand']==1022


@pytest.mark.parametrize('bad',['operand','index','duplicate','unconfirmed'])
def test_sharkry_invalid_dispatch(bad):
    from gfl2tool.services.doll_combat.team_resources import DISPATCH_EVENT
    sid=10220401
    row=dict(event=DISPATCH_EVENT,occurrence=4,unit_id=1,cast_occurrence=3,command_index=0,raw_actor_operand=1022,activation_observed=True)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row]
    if bad=='operand':row['raw_actor_operand']=104700
    if bad=='index':row['command_index']=1
    if bad=='unconfirmed':row['activation_observed']=False
    if bad=='duplicate':es.append(dict(row,occurrence=5))
    with pytest.raises(ValueError):run(es,[m(1,1022)])


@pytest.mark.parametrize('multi',[False,True])
def test_remove_search(multi):
    sid=10740701
    actions=[grant(1),dict(event=DIRECT_REMOVE_EVENT,command_index=0,recipient_id=1,child_activation=child(0,107407011))]
    args=single(1074,0,sid,actions)
    if multi:
        templates=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(templates),round_plan(templates,before=[tick(sid=sid)])]
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert out['ranked_orders']==1
    stream=out['best_replay_events'] if multi else args['events']+[cast(3,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],3)
    witness=run(stream,[m(1,1074)])
    assert witness['team_active_buffs']==[]
    assert len([r for r in witness['trace'] if r['event']==DIRECT_REMOVE_EVENT])==(2 if multi else 1)


def test_legacy_refresh_without_bound_receipt_preserved():
    sid=10340401
    a=manual(4,sid,sid,0,103404001)
    b=manual(5,sid,sid,0,103404001,kind='observe_refresh')
    b['observed_stacks']=2
    out=run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid),a,b],[m(1,1034)])
    assert out['team_active_buffs'][0]['active_buffs'][0]['stacks']==2


def test_same_command_new_cast_is_not_duplicate():
    sid=10340401
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid,spent=0,cooldown=0),bound(4),cast(5,1,sid,spent=0,cooldown=0),manual(6,sid,sid,0,103404001)]
    out=run(es,[m(1,1034)])
    assert out['team_active_buffs'][0]['active_buffs'][0]['stacks']==1
