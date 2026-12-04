"""Reference-operand grants: exhaustive rank-bound replay and search."""
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, CHAIN_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile, _rank_catalog
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from test_combat_buff_chains import events
import test_combat_buff_chain_bridges as shared
from test_team_survival import m, REV
from test_team_resources import cast
from test_batch_search import single, round_plan

CASES=list(shared.cases(reference=True))

@pytest.mark.parametrize('did,rank,bid,cmd,path,target_path',CASES)
def test_reference_paths(did,rank,bid,cmd,path,target_path):
    shared.test_every_new_observed_bridge_path(did,rank,bid,cmd,path,target_path)
    if 'raw_quantity_reference' in cmd:
        rows=path+[shared.action(bid,cmd,recipient=2,stacks=7)]
        ms=[m(1,did,rank),m(2,1039)]
        change=shared.run(events(*rows),ms)['trace'][-1]['buff_changes'][0]
        assert change['chain_reference']['raw_quantity_reference']==cmd['raw_bridge_tail'][0]
        assert change['after']['stacks']==7
        rows[-1].pop('bridge_grant_observed')
        with pytest.raises(ValueError,match='명시 관측'):
            shared.run(events(*rows),ms)


def test_catalog_scope_and_rank_profiles():
    assert len(CASES)==218
    modules=[(did,module) for did,module in BY_DOLL.items() if getattr(module,'BUFF_CHAIN_REFERENCE_COMMANDS',{}) or getattr(module,'BUFF_CHAIN_REFERENCE_FIXED_COMMANDS',{})]
    assert len(modules)==21
    assert sum(len(rows) for _,module in modules for rows in getattr(module,'BUFF_CHAIN_REFERENCE_COMMANDS',{}).values())==50
    for did,module in modules:
        for rank in range(7):
            assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_references']==chain_references(module,rank)


def example():
    for case in CASES:
        did,rank,bid,cmd,path,_=case.values
        if did==1039 and rank==6 and 'raw_quantity_reference' in cmd:
            return did,rank,cmd,path+[shared.action(bid,cmd,stacks=5)]
    raise AssertionError('reference case missing')


@pytest.mark.parametrize('multi',[False,True])
def test_reference_search(multi):
    did,rank,cmd,rows=example()
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    args=single(did,rank,sid,rows)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))]
        args.pop('action_count')
        out=search_team_rounds(**args)
        replay=out['best_replay_events']
    else:
        out=search_team_orders(**args)
        n=args['events'][-1]['occurrence']+1
        replay=args['events']+[cast(n,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    assert out['ranked_orders']==1
    change=shared.run(replay,[m(1,did,rank)])['trace'][-1]['buff_changes'][0]
    assert change['buff_id']==cmd['buff_id'] and change['after']['stacks']==5


@pytest.mark.parametrize('did',[1025,1027])
def test_reference_dedicated_search(did):
    from test_combat_dedicated_followup_observations import scenario,replay
    refdid,rank,cmd,rows=example()
    args,entries=scenario(did,0)
    args['members'][1]=m(2,refdid,rank)
    entries[0]['followups']=[dict(row,unit_id=2,recipient_id=2,**({'source_recipient_id':2} if row['event']==CHAIN_EVENT else {})) for row in rows]
    out=search_team_rounds(**args)
    state=replay(args,out)
    assert any(b['buff_id']==cmd['buff_id'] for row in state['team_active_buffs'] for b in row['active_buffs'])
