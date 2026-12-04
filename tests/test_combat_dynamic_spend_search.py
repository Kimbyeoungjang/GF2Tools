"""Search-only binding of reviewed spend-all hits and explicit round resources."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import run
from test_team_resources import init, cast, h, skill_cases
from test_batch_search import single, round_plan, tick, no_numbers

CASES = [(did, rank, sid) for did, rank, sid, rule in skill_cases('SKILL_TERMS') if rule[0]=='spend_all']


def scenario(did, rank, sid, points=3):
    attack = no_numbers(h(1, 1, sid, rank=rank, spent_points=None))
    args = single(did, rank, sid, [attack])
    args['events'][0] = init(1,1,[(sid,0)],points=points)
    args['actions'][0]['candidate']['spent_points'] = None
    return args


def multi(args, before):
    actions = args.pop('actions'); args.pop('action_count')
    args['rounds'] = [round_plan(actions),round_plan(actions,before=before)]
    return args


@pytest.mark.parametrize('did,rank,sid',CASES)
@pytest.mark.parametrize('points',[1,3,6])
def test_single_matches_explicit_replay(did,rank,sid,points):
    args = scenario(did,rank,sid,points)
    original = deepcopy(args)
    out = search_team_orders(**args)
    assert args == original and out['ranked_orders'] == 1
    row = out['branches'][0]
    witness = run(args['events']+[cast(3,1,sid,spent=points,cooldown=1),h(4,1,sid,rank=rank,spent_points=points)],args['members'])
    assert row['modeled_delta'] == witness['expected_total']
    assert row['snapshot']['resource_states'][1]['remaining_points'] == 0


@pytest.mark.parametrize('did,rank,sid',CASES)
def test_two_turn_current_points_and_replay(did,rank,sid):
    args = multi(scenario(did,rank,sid),[dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[sid]),dict(event='external_gain',unit_id=1,points=5)])
    original = deepcopy(args)
    result = search_team_rounds(**args)
    assert args == original and result['ranked_orders'] == 1
    witness = result['best_replay_events']
    assert [r['hit']['selection']['spent_points'] for r in witness if r['event']=='confirmed_hit'] == [3,5]
    assert result['branches'][-1]['modeled_delta'] == run(witness,args['members'])['expected_total']
    assert result['branches'][-1]['snapshot']['resources'][1]['points'] == 0


@pytest.mark.parametrize('did,rank,sid',CASES)
def test_empty_points_do_not_create_cast(did,rank,sid):
    assert search_team_orders(**scenario(did,rank,sid,0))['ranked_orders']==0


def test_boundary_batch_equivalence_and_cap():
    sid=10650401
    args=scenario(1065,0,sid)
    second_sid=10650701
    args['events'][0]=init(1,1,[(sid,0),(second_sid,2)],points=3)
    gain=dict(event='external_gain',unit_id=1,points=10)
    explicit=multi(deepcopy(args),[tick(sid=sid),tick(sid=second_sid),gain])
    batch=multi(args,[dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[sid,second_sid]),gain])
    a,b=search_team_rounds(**explicit),search_team_rounds(**batch)
    assert a['best_replay_events']==b['best_replay_events']
    final=run(b['best_replay_events'],batch['members'])['team_resource_states'][1]
    assert final['wasted_gain']==4
    assert final['remaining_points']==0
    assert final['cooldowns']==[dict(skill_id=sid,remaining=1),dict(skill_id=second_sid,remaining=1)]


@pytest.mark.parametrize('before',[
    [dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[10650401,10650401])],
    [tick(sid=10650401),dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[10650401])],
    [dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[10650401]),tick(sid=10650401)],
    [dict(event='cooldown_tick_batch',unit_id=99,skill_ids=[10650401])],
    [dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[])],
    [dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[True])],
    [dict(event='external_gain',unit_id=1,points=1)]*2,
    [dict(event='external_gain',unit_id=99,points=1)],
    [dict(event='external_gain',unit_id=1,points=True)],
    [dict(event='external_gain',unit_id=1,points=-1)],
])
def test_bad_boundary(before):
    with pytest.raises(ValueError):
        search_team_rounds(**multi(scenario(1065,0,10650401),before))


def test_unknown_cooldown_does_not_invent_state():
    args=multi(scenario(1065,0,10650401),[dict(event='cooldown_tick_batch',unit_id=1,skill_ids=[10650401,10650701])])
    result=search_team_rounds(**args)
    assert result['ranked_orders']==0 and result['boundary_failure_count']==1


def test_missing_gain_blocks_second_cast():
    result=search_team_rounds(**multi(scenario(1065,0,10650401),[tick(sid=10650401)]))
    assert result['ranked_orders']==0 and result['branches'][-1]['status']=='blocked'


def test_fixed_hit_not_rewritten():
    args=scenario(1065,0,10650401)
    args['actions'][0]['events'][0]['hit']['selection']['spent_points']=2
    assert search_team_orders(**args)['ranked_orders']==0


def test_non_spend_all_null_not_rewritten():
    args=scenario(1021,0,10210701)
    args['actions'][0]['candidate']['spent_points']=1
    assert search_team_orders(**args)['ranked_orders']==0


def test_sibling_paths_bind_independent_points():
    from test_batch_search import cast_action
    sid=10650401
    args=scenario(1065,0,sid,points=3)
    args['events'][0]=init(1,1,[(sid,0),(10650101,0)],points=3)
    spender=args.pop('actions')[0]; args.pop('action_count')
    spender['id']='spend'
    hold=cast_action(10650101,[],cost=0,cooldown=0,name='hold')
    args['rounds']=[round_plan([spender,hold]),round_plan([spender],before=[tick(sid=sid),dict(event='external_gain',unit_id=1,points=2)])]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==2
    leaves=[r for r in out['branches'] if len(r['path'])==2]
    assert {r['path'][0]['action_id']:r['snapshot']['resources'][1]['points'] for r in leaves}=={'spend':0,'hold':0}
    # Different first-round action means 2 vs 5 points for the second cast.
    for leaf in leaves:
        chosen=search_team_rounds(**args,selected_path=leaf['path'])['selected_path']
        hits=[e['hit']['selection']['spent_points'] for e in chosen['replay_events'] if e['event']=='confirmed_hit']
        assert hits==([3,2] if leaf['path'][0]['action_id']=='spend' else [5])


def test_zero_external_gain_rejected():
    with pytest.raises(ValueError):
        search_team_rounds(**multi(scenario(1065,0,10650401),[dict(event='external_gain',unit_id=1,points=0)]))
