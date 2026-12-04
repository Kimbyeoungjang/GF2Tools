"""Direct literal summon and raw opcode13: rank, replay, and search parity."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.summon_source_catalog import SUMMON_RECORDS
from gfl2tool.services.doll_combat.team_resources import OPCODE13_EVENT
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_readiness import reviewed_cases
from test_team_survival import m, start, run
from test_team_resources import init, cast
from test_batch_search import single, round_plan, tick
from test_combat_child_casts import child_grants
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp
from test_observed_damage_callbacks import CTX

SUMMONS=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'DIRECT_SUMMON_CASTS',{})]
RAW=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'OPCODE13_CASTS',{})]


def spawn(did,sid,instance=10):
    j,model=BY_DOLL[did].DIRECT_SUMMON_CASTS[sid]
    return dict(event='summon_spawn_observed',summon_instance_id=instance,root_type='rank_skill',root_id=sid,
                source_type='skill',source_id=sid,summon_command_index=j,summon_model_id=model,
                cast_binding=dict(edge_index=None,activation_observed=True))


def raw(did,sid):
    j,operand=BY_DOLL[did].OPCODE13_CASTS[sid]
    return dict(event=OPCODE13_EVENT,command_index=j,raw_operand=operand,activation_observed=True)


@pytest.mark.parametrize('did,rank,sid',SUMMONS)
@pytest.mark.parametrize('multi',[False,True])
def test_direct_spawn(did,rank,sid,multi):
    s=spawn(did,sid)
    model=s['summon_model_id']
    tail=[s,*child_grants(sid)]
    literal=SUMMON_RECORDS[model][2]
    if literal:
        attack,j,coef,_=literal[0]
        tail.append(dict(event='summon_attack_observed',summon_instance_id=10,target_id=99,skill_id=attack,
                         attack_command_index=j,summon_attack=1000,damage_context=deepcopy(CTX),hit_observations=[hp()]))
    args=single(did,rank,sid,tail,extra=[enemy_start(3,target=99)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    saved=deepcopy(args)
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert args==saved and out['ranked_orders']==1, out.get('branches')
    es=out['best_replay_events'] if multi else args['events']+[cast(4,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],4)
    witness=run(es,[m(1,did,rank)])
    state=witness['observed_summon_states'][10]
    assert state['source']['summon_model_id']==model
    assert state['cast_binding']['edge_index'] is None
    assert state['cast_binding']['cast_occurrence'] in witness['team_resource_casts']
    assert not state['cast_binding']['automatic_activation_confirmed']
    assert not witness['hits'] and witness['expected_total']['after']==0
    if literal:
        assert witness['observed_summon_attacks'][0]['nominal_attack_component']==coef
        assert witness['enemy_survival_states'][99]['hp']==900
    else:
        assert not witness['observed_summon_attacks']
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert p['direct_summon_cast_reference']==dict(command_index=0,summon_model_id=model)


@pytest.mark.parametrize('did,rank,sid',RAW)
@pytest.mark.parametrize('multi',[False,True])
def test_raw_command(did,rank,sid,multi):
    event=raw(did,sid)
    args=single(did,rank,sid,[event,*child_grants(sid)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=sid)])]
    saved=deepcopy(args)
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert out['ranked_orders']==1 and args==saved, out.get('branches')
    snap=out['branches'][-1]['snapshot']
    links=snap['opcode13_links']
    assert len(links)==(2 if multi else 1)
    for link in links.values():
        assert link['raw_operand']==event['raw_operand'] and link['skill_id']==sid and link['opcode']==13
        assert not link['operand_semantics_confirmed'] and not link['damage_confirmed']
    assert not snap['dispatch_links'] and not snap['observed_summon_states']
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert p['opcode13_cast_reference']==dict(command_index=0,raw_operand=event['raw_operand'])


@pytest.mark.parametrize('did,rank,sid',SUMMONS+RAW)
def test_no_automatic_command(did,rank,sid):
    out=run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid)],[m(1,did,rank)])
    assert not out['observed_summon_states'] and not out['team_resource_opcode13_links'] and not out['team_active_buffs']


@pytest.mark.parametrize('bad',['operand','index','unconfirmed','duplicate','old_turn','wrong_cast','wrong_unit','boolean','superseded','extra_skill'])
def test_raw_invalid(bad):
    did,sid=1068,10680501
    event=raw(did,sid)|dict(occurrence=4,unit_id=1,cast_occurrence=3)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid,spent=0,cooldown=0),event]
    if bad=='operand':event['raw_operand']=106805011
    elif bad=='index':event['command_index']=1
    elif bad=='unconfirmed':event['activation_observed']=False
    elif bad=='duplicate':es.append(dict(event,occurrence=5))
    elif bad=='old_turn':es.insert(-1,start(4,2));event['occurrence']=5
    elif bad=='wrong_cast':event['cast_occurrence']=2
    elif bad=='wrong_unit':event['unit_id']=2
    elif bad=='boolean':event['command_index']=False
    elif bad=='superseded':es.insert(-1,cast(4,1,sid,spent=0,cooldown=0));event['occurrence']=5
    else:event['skill_id']=106805011
    with pytest.raises(ValueError):run(es,[m(1,did)])


@pytest.mark.parametrize('bad',['other_model','wrong_source','wrong_edge','wrong_rank','wrong_index','no_cast','old_turn','duplicate'])
def test_direct_spawn_invalid(bad):
    did,sid=1042,10420501
    event=spawn(did,sid)|dict(occurrence=4,unit_id=1)
    event['cast_binding']['cast_occurrence']=3
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid,spent=0,cooldown=0),event]
    rank=0
    if bad=='other_model':event['summon_model_id']=10602
    elif bad=='wrong_source':event['source_id']=10420521
    elif bad=='wrong_edge':event['cast_binding']['edge_index']=0
    elif bad=='wrong_rank':rank=6
    elif bad=='wrong_index':event['summon_command_index']=1
    elif bad=='no_cast':es.pop(2)
    elif bad=='old_turn':es.insert(-1,start(4,2));event['occurrence']=5
    else:es.append(dict(event,occurrence=5))
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])
