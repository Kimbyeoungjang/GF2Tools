from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_resources import COMMAND_GAIN_EVENT
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import e, m, start, run
from test_team_resources import init, cast, receipt, skill_cases
from test_batch_search import single, round_plan, no_numbers, tick

FIXED = [(did, rank, sid, rule[1]) for did, rank, sid, rule in skill_cases('SKILL_GAINS') if rule[0]=='fixed']
ALLY = [(did, rank, sid, rule[1]) for did, rank, sid, rule in skill_cases('SKILL_GAINS') if rule[0]=='per_ally']


def gain(n,did,sid,cast_id=3):
    mod=BY_DOLL[did]
    row=e(n,COMMAND_GAIN_EVENT,unit_id=1,cast_occurrence=cast_id,
          command_index=mod.SKILL_GAIN_COMMANDS[sid],activation_observed=True)
    if mod.SKILL_GAINS[sid][0]=='per_ally':
        row['confirmed_recipient_equivalence']=True
    return row


def grant(n,did,sid,target):
    j,bid=BY_DOLL[did].SKILL_GAIN_RECIPIENT_GRANTS[sid]
    return e(n,'observe_apply',skill_id=sid,source_skill_id=sid,command_index=j,buff_id=bid,
             source_unit_id=1,recipient_id=target,observed_stacks=1,remaining_confirmed_ticks=2)


def events(did,sid,targets=(),points=3,cap=6):
    es=[init(1,1,[(sid,0)],points=points,cap=cap),start(2),cast(3,1,sid,spent=1)]
    es.extend(grant(4+i,did,sid,t) for i,t in enumerate(targets))
    return es+[gain(4+len(targets),did,sid)]


@pytest.mark.parametrize('did,rank,sid,amount',FIXED)
@pytest.mark.parametrize('cap',[6,9])
def test_fixed_command(did,rank,sid,amount,cap):
    es=events(did,sid,points=5,cap=cap); original=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    assert es==original
    state=out['team_resource_states'][1]
    assert state['remaining_points']==min(cap,4+amount)
    assert state['wasted_gain']==max(0,4+amount-cap)
    link=out['team_resource_gain_links'][3]
    assert link['derived_evidence']['command_index']==BY_DOLL[did].SKILL_GAIN_COMMANDS[sid]
    assert link['automatic_game_activation_confirmed'] is False


@pytest.mark.parametrize('did,rank,sid,amount',ALLY)
@pytest.mark.parametrize('targets',[(),(2,),(1,2,3)])
def test_recipient_gain(did,rank,sid,amount,targets):
    es=events(did,sid,targets,points=5)
    out=run(es,[m(1,did,rank),m(2,1022),m(3,1039)])
    state=out['team_resource_states'][1]
    assert state['remaining_points']==min(6,4+amount*len(targets))
    assert state['wasted_gain']==max(0,4+amount*len(targets)-6)
    ev=out['team_resource_gain_links'][3]['derived_evidence']
    assert ev['recipient_ids']==list(targets)
    assert ev['grant_occurrences']==list(range(4,4+len(targets)))


@pytest.mark.parametrize('did,rank,sid,amount',FIXED+ALLY)
@pytest.mark.parametrize('multi',[False,True])
def test_search_command_gain(did,rank,sid,amount,multi):
    per_ally=BY_DOLL[did].SKILL_GAINS[sid][0]=='per_ally'
    es=events(did,sid,(2,) if per_ally else ())
    tail=[no_numbers(row,'unit_id','cast_occurrence') for row in es[3:]]
    args=single(did,rank,sid,tail)
    args['members'].append(m(2,1022)); args['events'][0]=es[0]
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=sid)])]
        row=search_team_rounds(**args)['branches'][-1]
        assert row['snapshot']['resources'][1]['points']==min(6,min(6,2+amount)-1+amount)
        assert len(row['snapshot']['derived_resource_gain_links'])==2
    else:
        row=search_team_orders(**args)['branches'][0]
        assert row['snapshot']['resource_states'][1]['remaining_points']==min(6,2+amount)
        assert len(row['snapshot']['derived_resource_gain_links'])==1


@pytest.mark.parametrize('bad',['command','activation','equivalence','other_target','duplicate_grant','late_grant','late_turn','manual_before','manual_after','double','other_cast','other_unit'])
def test_reject_inconsistent_evidence(bad):
    did,sid=1017,10170701
    es=events(did,sid,(2,)); members=[m(1,did),m(2,1022)]
    if bad=='command': es[-1]['command_index']+=1
    elif bad=='activation': es[-1]['activation_observed']=1
    elif bad=='equivalence': es[-1]['confirmed_recipient_equivalence']=False
    elif bad=='other_target': es[3]['recipient_id']=99
    elif bad=='duplicate_grant': es.insert(-1,grant(5,did,sid,2));es[-1]['occurrence']=6
    elif bad=='late_grant': es.append(grant(6,did,sid,1))
    elif bad=='late_turn': es.insert(-1,start(5,2));es[-1]['occurrence']=6
    elif bad=='manual_before': es.insert(-1,receipt(5,1,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=3,recipient_count=1));es[-1]['occurrence']=6
    elif bad=='manual_after': es.append(receipt(6,1,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=3,recipient_count=1))
    elif bad=='double': es.append(gain(6,did,sid))
    elif bad=='other_cast': es[-1]['cast_occurrence']=2
    else: es[-1]['unit_id']=2
    with pytest.raises(ValueError): run(es,members)


def test_dummy_checkpoint():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare, obs
    args=fixture(events(1017,10170701,(2,)),[m(1,1017),m(2,1022)])
    out=compare(args,[obs(5,'points',3)])
    assert out['reviewed_transition_match_count']==1


@pytest.mark.parametrize('did,rank,sid,amount',ALLY)
def test_recipient_gain_unlocks_next_round(did,rank,sid,amount):
    es=events(did,sid,(2,3),points=2)
    tail=[no_numbers(row,'unit_id','cast_occurrence') for row in es[3:]]
    args=single(did,rank,sid,tail)
    args['members'] += [m(2,1022),m(3,1039)]
    args['events'][0]=es[0]
    actions=args.pop('actions');args.pop('action_count')
    high=actions[0]; high['id']='two-allies'
    low=deepcopy(high); low['id']='one-ally'; low['events'].pop(1)
    next_action=deepcopy(high); next_action['id']='costly'; next_action['candidate']['spent_points']=1+2*amount
    args['rounds']=[round_plan([low,high]),round_plan([next_action],before=[tick(sid=sid)])]
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1
    assert [r['action_id'] for r in result['best_orders'][0]]==['two-allies','costly']
    assert any(r['status']=='blocked' for r in result['branches'])


@pytest.mark.parametrize('did,rank,sid,amount',FIXED+ALLY)
def test_profile_exposes_gain_evidence(did,rank,sid,amount):
    from gfl2tool.services.doll_combat.profile import doll_combat_profile
    module=BY_DOLL[did]
    row=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert row['skill_gain_rule']['points']==amount
    ref=row['skill_gain_command_reference']
    assert ref['field']==17 and ref['command_index']==module.SKILL_GAIN_COMMANDS[sid]
    assert ref['activation_observation_required'] is True
    marker=getattr(module,'SKILL_GAIN_RECIPIENT_GRANTS',{}).get(sid)
    assert ref['recipient_grant_reference']==(None if marker is None else dict(command_index=marker[0],buff_id=marker[1],confirmed_recipient_equivalence_required=True))


def test_previous_cast_grants_not_reused():
    did,sid=1017,10170701
    es=events(did,sid,(2,))
    es.extend([start(6,2),receipt(7,1,'confirmed_cooldown_elapsed',skill_id=sid,units=4),cast(8,1,sid,spent=1),gain(9,did,sid,cast_id=8)])
    out=run(es,[m(1,did),m(2,1022)])
    assert out['team_resource_gain_links'][8]['derived_evidence']['recipient_ids']==[]
    assert out['team_resource_states'][1]['remaining_points']==2


def test_fixed_gain_can_coexist_with_hit_link():
    from test_team_resources import h, link
    did,sid=1055,10550701
    es=events(did,sid)+[h(5,1,sid),link(6,1,3,[5])]
    out=run(es,[m(1,did)])
    assert out['team_resource_states'][1]['remaining_points']==4
    assert out['team_resource_hit_links'][3]['cast_hit_ids']==[5]
    assert out['team_resource_gain_links'][3]['derived_evidence']['mode']=='fixed'
