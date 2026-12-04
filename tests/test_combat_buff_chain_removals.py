"""Exact-target opaque removal: exhaustive rank paths and explicit stack changes."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, CHAIN_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.profile import _rank_catalog
from test_combat_buff_chains import seed,events
from test_combat_buff_chain_bridges import action,run
from test_team_survival import m
from test_team_resources import cast
from test_batch_search import single,round_plan


def cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS',{}):continue
        for rank in range(7):
            refs=chain_references(module,rank)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            queue=list(paths)
            while queue:
                bid=queue.pop(0)
                for cmd in refs['commands'].get(bid,()):
                    if cmd['opcode']==5 and cmd['buff_id'] not in paths:
                        paths[cmd['buff_id']]=paths[bid]+[action(bid,cmd)]
                        queue.append(cmd['buff_id'])
            for bid,cmds in refs['commands'].items():
                for cmd in cmds:
                    if 'raw_removal_tail' in cmd:
                        yield pytest.param(did,rank,bid,cmd,paths[bid],paths.get(cmd['buff_id']),id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')

CASES=list(cases())


def target_rows(path):
    rows=[dict(row,recipient_id=2,**({'source_recipient_id':2} if row['event']==CHAIN_EVENT else {})) for row in path]
    rows[-1]['observed_stacks']=4
    return rows


@pytest.mark.parametrize('did,rank,bid,cmd,path,target_path',CASES)
def test_observed_removal_paths(did,rank,bid,cmd,path,target_path):
    ms=[m(1,did,rank),m(2,1039)]
    row=action(bid,cmd,recipient=2)|dict(observed_remaining_stacks=2)
    with pytest.raises(ValueError,match='제거 대상 활성 버프 없음'):
        run(events(*path,row),ms)
    if target_path is None:return
    prefix=path+target_rows(target_path)
    missing=dict(row);missing.pop('observed_remaining_stacks')
    for bad in (missing,row|dict(observed_remaining_stacks=True),row|dict(observed_remaining_stacks=-1),row|dict(observed_remaining_stacks=4),row|dict(observed_remaining_stacks=5)):
        with pytest.raises(ValueError):run(events(*prefix,bad),ms)
    for remaining in (0,2):
        es=events(*prefix,row|dict(observed_remaining_stacks=remaining)); original=deepcopy(es)
        out=run(es,ms)
        assert es==original
        change=out['trace'][-1]['buff_changes'][0]
        assert change['buff_id']==cmd['buff_id'] and change['recipient_id']==2
        assert change['before']['stacks']==4
        assert change['after']==(dict(change['before'],stacks=remaining) if remaining else None)
        evidence=change['chain_reference']
        assert evidence['raw_removal_tail']==cmd['raw_removal_tail']
        assert evidence['literal_quantity'] is None and not evidence['quantity_semantics_confirmed'] and not evidence['automatic_activation_confirmed']
        assert evidence['source_grant_occurrence']==len(path)+1
        assert not out['hits'] and out['expected_total']==dict(before=0,after=0)
    with pytest.raises(ValueError,match='중복'):
        run(events(*prefix,row,row|dict(observed_remaining_stacks=1)),ms)


def test_removal_scope():
    assert len(CASES)==668
    assert len({case.values[0] for case in CASES})==39
    assert any(case.values[-1] is not None for case in CASES)


def example():
    for case in CASES:
        did,rank,bid,cmd,path,target=case.values
        if target is not None and did not in (1025,1027,1039):
            # Single-recipient search needs independent paths without overlapping grants.
            if len(path)==1 and target==path:
                row=action(bid,cmd)|dict(observed_remaining_stacks=1)
                path=[dict(path[0],observed_stacks=4)]
                return did,rank,cmd,path+[row]
    raise AssertionError('self-removal case missing')


@pytest.mark.parametrize('multi',[False,True])
def test_removal_search(multi):
    did,rank,cmd,rows=example()
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    args=single(did,rank,sid,rows)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args); replay=out['best_replay_events']
    else:
        out=search_team_orders(**args);n=args['events'][-1]['occurrence']+1
        replay=args['events']+[cast(n,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    assert out['ranked_orders']==1
    assert run(replay,[m(1,did,rank)])['trace'][-1]['buff_changes'][0]['after']['stacks']==1


@pytest.mark.parametrize('did',[1025,1027])
def test_removal_dedicated_search(did):
    from test_combat_dedicated_followup_observations import scenario,replay
    refdid,rank,cmd,rows=example()
    args,entries=scenario(did,0);args['members'][1]=m(2,refdid,rank)
    entries[0]['followups']=[dict(row,unit_id=2,recipient_id=2,**({'source_recipient_id':2} if row['event']==CHAIN_EVENT else {})) for row in rows]
    out=search_team_rounds(**args);state=replay(args,out)
    assert any(b['buff_id']==cmd['buff_id'] and b['stacks']==1 for row in state['team_active_buffs'] for b in row['active_buffs'])
