"""Rank-bound direct buff commands and search/replay parity."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.active_buffs import DIRECT_GRANT_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_readiness import reviewed_cases
from test_team_survival import m, start, run
from test_team_resources import init, cast
from test_batch_search import single, round_plan, tick

CASES=[(did,rank,sid) for did,rank,sid in reviewed_cases() if sid in getattr(BY_DOLL[did],'DIRECT_GRANT_CASTS',{})]


def grant(index=0,recipient=1,**extra):
    return dict(event=DIRECT_GRANT_EVENT,command_index=index,recipient_id=recipient,
                observed_stacks=1,remaining_confirmed_ticks=2,**extra)


@pytest.mark.parametrize('did,rank,sid',CASES)
@pytest.mark.parametrize('multi',[False,True])
def test_rank_bound_grant_search(did,rank,sid,multi):
    refs=BY_DOLL[did].DIRECT_GRANT_CASTS[sid]
    events=[grant(j) for j,bid in refs]
    args=single(did,rank,sid,events)
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=sid)])]
    original=deepcopy(args)
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert args==original and out['ranked_orders']==1
    row=out['branches'][-1]
    assert row['modeled_delta']['after']==0
    stream=out['best_replay_events'] if multi else args['events']+[cast(3,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],3)
    witness=run(stream,[m(1,did,rank)])
    assert witness['hits']==[]
    assert witness['team_resource_states'][1]['remaining_points']==(2 if multi else 3)
    buffs=witness['team_active_buffs'][0]['active_buffs']
    assert {b['buff_id'] for b in buffs}=={bid for j,bid in refs}
    assert all(b['root_skill_id']==sid and b['source_unit_id']==1 for b in buffs)
    records=[r for r in witness['trace'] if r['event']==DIRECT_GRANT_EVENT]
    assert len(records)==len(refs)*(2 if multi else 1)
    assert all(r['automatic_activation_confirmed'] is False for r in records)
    profile=doll_combat_profile(revision='1216453',doll_id=did,rank=rank)
    p=next(r for r in profile['skills'] if r['skill_id']==sid)
    assert [(r['command_index'],r['buff_id']) for r in p['direct_grant_cast_reference']]==list(refs)


@pytest.mark.parametrize('bad',['no_cast','wrong_unit','wrong_command','old_turn','duplicate','bool','injected_buff','bad_stacks','bad_ticks','wrong_skill'])
def test_invalid_grant(bad):
    sid=10340401
    es=[init(1,1,[(sid,0),(10340101,0)],points=4),start(2),cast(3,1,sid,spent=1,cooldown=0),grant(occurrence=4,unit_id=1,cast_occurrence=3)]
    if bad=='no_cast':es.pop(2)
    elif bad=='wrong_unit':es[-1]['unit_id']=2
    elif bad=='wrong_command':es[-1]['command_index']=100
    elif bad=='old_turn':es.insert(-1,start(4,2));es[-1]['occurrence']=5
    elif bad=='duplicate':es.append(dict(es[-1],occurrence=5))
    elif bad=='bool':es[-1]['command_index']=False
    elif bad=='injected_buff':es[-1]['buff_id']=123
    elif bad=='bad_stacks':es[-1]['observed_stacks']=0
    elif bad=='bad_ticks':es[-1]['remaining_confirmed_ticks']=0
    elif bad=='wrong_skill':es[2]=cast(3,1,10340101,spent=1,cooldown=0)
    with pytest.raises(ValueError):run(es,[m(1,1034)])


def test_no_grant_without_observation():
    out=run([init(1,1,[(10340401,0)]),start(2),cast(3,1,10340401)],[m(1,1034)])
    assert out['team_active_buffs']==[] and out['hits']==[]
