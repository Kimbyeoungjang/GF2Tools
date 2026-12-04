from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.dummy_state_validation import resource_checkpoints
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import e, m, start, run
from test_team_resources import init, cast, h, receipt, skill_cases
from test_batch_search import single, round_plan, no_numbers, tick

GAIN = 'team_resource_hit_gain'
KILL = 'team_resource_kill_outcome'
GAINS = [(did, rank, sid) for did, rank, sid, rule in skill_cases('SKILL_GAINS') if rule[0]=='per_enemy']
KILLS = [(did, rank, sid, targets[0]) for did, rank, sid, rule in skill_cases('SKILL_OUTCOMES')
         if rule[0]=='kill' for targets in [tuple(x['skill_id'] for x in _rank_catalog()[0][did,rank] if x['skill_id'] in rule[2][0])]]


def finish(n, kind, c, ids, **kw):
    return e(n,kind,unit_id=1,cast_occurrence=c,cast_hit_ids=ids,confirmed_complete=True)|kw


def enemy(n, target):
    return e(n,'enemy_state_start',target_id=target,max_hp=1000,hp=1000,shield=0)


def loss(n, trigger, target, killed):
    return e(n,'enemy_hit_observed',trigger_hit=trigger,target_id=target,hp_lost=1000 if killed else 50,shield_consumed=0)


def gain_events(sid,rank):
    return [init(1,1,[(sid,0)],points=5),start(2),cast(3,1,sid,spent=1),
            h(4,1,sid,rank),h(5,1,sid,rank,target=98),h(6,1,sid,rank),finish(7,GAIN,3,[4,5,6])]


def kill_events(sid,rank,cd,kills):
    rows=[init(1,1,[(sid,0),(cd,4)],points=5),start(2),enemy(3,99),enemy(4,98),cast(5,1,sid,spent=1)]
    stacks=[None if sid==10520501 else 2]
    for index,target in enumerate((99,98)):
        n=6+2*index
        hit=h(n,1,sid,rank,target=target,second_target_stacks=stacks)
        hit['hit']['component_index']=index
        rows.extend((hit,loss(n+1,n,target,index in kills)))
    return rows+[finish(10,KILL,5,[6,8])]


@pytest.mark.parametrize('did,rank,sid', GAINS)
@pytest.mark.parametrize('cap',[5,6,9])
def test_gain_distinct_targets(did,rank,sid,cap):
    es=gain_events(sid,rank); es[0]['point_cap']=cap
    saved=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    state=out['team_resource_states'][1]
    assert state['remaining_points']==min(cap,6)
    assert state['wasted_gain']==max(0,6-cap)
    link=out['team_resource_hit_links'][3]
    assert link['derived_evidence']=={'distinct_target_count':2}
    assert link['target_ids']==[98,99] and not link['automatic_game_activation_confirmed']
    assert es==saved
    assert resource_checkpoints(out['trace'])[-1]['values'][0]['value']==min(cap,6)


@pytest.mark.parametrize('did,rank,sid,cd', KILLS)
@pytest.mark.parametrize('kills',[(),(0,),(1,),(0,1)])
def test_kill_outcome_once(did,rank,sid,cd,kills):
    es=kill_events(sid,rank,cd,kills)
    out=run(es,[m(1,did,rank)])
    state=out['team_resource_states'][1]
    assert state['remaining_points']==4+2*bool(kills)
    assert next(x['remaining'] for x in state['cooldowns'] if x['skill_id']==cd)==4-bool(kills)
    link=out['team_resource_hit_links'][5]
    assert link['derived_evidence']['kill_observations']==[7+2*i for i in kills]
    assert link['derived_evidence']['hit_observations']==[7,9]
    assert not link['automatic_game_activation_confirmed']
    assert out['expected_total']==run(es[:-1],[m(1,did,rank)])['expected_total']


@pytest.mark.parametrize('bad',['incomplete','omitted','duplicate','late','manual_before','manual_after','wrong_kind'])
def test_gain_rejects_bad_link(bad):
    sid=10500501; es=gain_events(sid,0)
    if bad=='incomplete': es[-1]['confirmed_complete']=False
    elif bad=='omitted': es[-1]['cast_hit_ids']=[4,5]
    elif bad=='duplicate': es[-1]['cast_hit_ids']=[4,4,6]
    elif bad=='late': es.append(h(8,1,sid))
    elif bad=='manual_before': es.insert(-1,receipt(7,1,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=3,recipient_count=2)); es[-1]['occurrence']=8
    elif bad=='manual_after': es.append(receipt(8,1,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=3,recipient_count=2))
    else: es[-1]['event']=KILL
    with pytest.raises(ValueError): run(es,[m(1,1050)])


@pytest.mark.parametrize('bad',['missing_observation','missing_component','wrong_component','different_selection','late','manual_after','other_kill'])
def test_kill_rejects_bad_link(bad):
    sid=10520502; cd=10520403; es=kill_events(sid,6,cd,(1,)); members=[m(1,1052,6)]
    if bad=='missing_observation': es.pop(-2)
    elif bad=='missing_component': del es[7:9]; es[-1]['cast_hit_ids']=[6]
    elif bad=='wrong_component': es[7]['hit']['component_index']=0
    elif bad=='different_selection': es[7]['hit']['selection']['second_target_stacks']=[3]
    elif bad=='late': es.insert(-1,start(10,2)); es[-1]['occurrence']=11
    elif bad=='manual_after': es.append(receipt(11,1,'confirmed_skill_outcome',skill_id=sid,cast_occurrence=5,evidence=True))
    else:
        # Another unit kills the second target after the first unit's hit;
        # cannot substitute another unit's receipt for a missing observation.
        es.pop(-2); es.insert(-1,loss(10,8,98,False)); es[-1]['occurrence']=13
        es.insert(-1,h(11,2,10220101,target=98)); es.insert(-1,dict(loss(12,11,98,True),hp_lost=950)); members.append(m(2,1022))
        out=run(es,members)
        assert out['team_resource_states'][1]['remaining_points']==4
        return
    with pytest.raises(ValueError): run(es,members)


@pytest.mark.parametrize('did,rank,sid', GAINS)
@pytest.mark.parametrize('multi',[False,True])
def test_gain_search(did,rank,sid,multi):
    es=gain_events(sid,rank)
    tail=[no_numbers(x) for x in es[3:-1]]+[dict(event=GAIN,confirmed_complete=True)]
    args=single(did,rank,sid,tail); args['events'][0]=es[0]
    if multi:
        a=args.pop('actions'); args.pop('action_count'); args['rounds']=[round_plan(a),round_plan(a,before=[tick(sid=sid)])]
        out=search_team_rounds(**args)
        assert out['branches'][-1]['snapshot']['resources'][1]['points']==6
        assert len(out['branches'][-1]['snapshot']['derived_resource_links'])==2
    else:
        out=search_team_orders(**args)
        assert out['branches'][0]['snapshot']['resource_states'][1]['remaining_points']==6
        assert len(out['branches'][0]['snapshot']['derived_resource_links'])==1


@pytest.mark.parametrize('did,rank,sid,cd', KILLS)
@pytest.mark.parametrize('multi',[False,True])
def test_kill_search(did,rank,sid,cd,multi):
    es=kill_events(sid,rank,cd,(1,))
    tail=[]
    for hit,ob in [(es[5],es[6]),(es[7],es[8])]:
        tail.append(dict(no_numbers(hit),hit_observations=[no_numbers(ob,'trigger_hit')]))
    tail.append(dict(event=KILL,confirmed_complete=True))
    args=single(did,rank,sid,tail,extra=es[2:4]); args['events'][0]=es[0]
    if multi:
        a=args.pop('actions'); args.pop('action_count'); args['rounds']=[round_plan(a)]
        row=search_team_rounds(**args)['branches'][0]
        resource=row['snapshot']['resources'][1]; assert resource['points']==6
    else:
        row=search_team_orders(**args)['branches'][0]
        resource=row['snapshot']['resource_states'][1]; assert resource['remaining_points']==6
    assert next(x['remaining'] for x in resource['cooldowns'] if x['skill_id']==cd)==3


@pytest.mark.parametrize('did,rank,sid', GAINS)
def test_gain_unlocks_next_round(did,rank,sid):
    es=gain_events(sid,rank)
    tail=[no_numbers(x) for x in es[3:5]]+[dict(event=GAIN,confirmed_complete=True)]
    args=single(did,rank,sid,tail)
    args['events'][0]=init(1,1,[(sid,0)],points=2)
    a=args.pop('actions')[0]; args.pop('action_count')
    low=deepcopy(a); low['id']='one-target'; low['events'].pop(1)
    a['id']='two-target'
    next_action=deepcopy(a); next_action['id']='cost-three'; next_action['candidate']['spent_points']=3
    args['rounds']=[round_plan([low,a]),round_plan([next_action],before=[tick(sid=sid)])]
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1
    assert [p['action_id'] for p in result['best_orders'][0]]==['two-target','cost-three']
    assert any(r['status']=='blocked' for r in result['branches'])


@pytest.mark.parametrize('did,rank,sid,cd', KILLS)
def test_kill_unlocks_next_round(did,rank,sid,cd):
    es=kill_events(sid,rank,cd,(1,))
    tail=[dict(no_numbers(hit),hit_observations=[no_numbers(ob,'trigger_hit')]) for hit,ob in [(es[5],es[6]),(es[7],es[8])]]
    tail.append(dict(event=KILL,confirmed_complete=True))
    args=single(did,rank,sid,tail,extra=es[2:4]); args['events'][0]=init(1,1,[(sid,0),(cd,2)],points=5)
    a=args.pop('actions')[0]; args.pop('action_count'); a['id']='kill'
    low=deepcopy(a); low['id']='survive'; low['events'][1]['hit_observations'][0]['hp_lost']=50
    next_action=deepcopy(a); next_action['id']='next'; next_action['candidate']['skill_id']=cd; next_action['events']=[]
    args['rounds']=[round_plan([low,a]),round_plan([next_action],before=[tick(sid=cd)])]
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1
    assert [p['action_id'] for p in result['best_orders'][0]]==['kill','next']
    assert any(r['status']=='blocked' for r in result['branches'])


def test_dummy_compares_derived_resource_not_damage_observation():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare, obs
    args=fixture(kill_events(10520502,6,10520403,(1,)),[m(1,1052,6)])
    out=compare(args,[obs(9,'hp',0)|dict(target_id=98),obs(10,'points',6),obs(10,'cooldown',3,10520403)])
    assert out['matched_count']==3 and out['reviewed_transition_match_count']==2
    assert out['declared_or_mixed_count']==1
    assert out['results'][0]['provenance']=='declared_linked_observation'


def test_kill_same_target_second_hit():
    es=kill_events(10520501,0,10520401,())
    es[7]['hit']['target_id']=99
    es[8].update(target_id=99,hp_lost=950)
    out=run(es,[m(1,1052)])
    assert out['team_resource_states'][1]['remaining_points']==6
    assert out['team_resource_hit_links'][5]['derived_evidence']['kill_observations']==[9]
