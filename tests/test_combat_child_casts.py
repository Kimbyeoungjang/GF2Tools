"""Rank-scoped actual child summon and attack observations."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.observed_followups import CHILD_ATTACK_EVENT
from test_team_readiness import reviewed_cases
from test_team_survival import m, start, run
from test_team_resources import init, cast
from test_batch_search import single, round_plan
from test_combat_direct_grant_casts import grant
from test_combat_summon_basis import observation
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp
from test_observed_damage_callbacks import CTX

SUMMON_CASES=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'CHILD_SUMMON_CASTS',{})]
ATTACK_CASES=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'CHILD_ATTACK_CASTS',{})]


def spawn(did,sid,instance=10):
    edge,source,j,model=BY_DOLL[did].CHILD_SUMMON_CASTS[sid]
    return dict(event='summon_spawn_observed',summon_instance_id=instance,root_type='rank_skill',root_id=sid,
                source_type='skill',source_id=source,summon_command_index=j,summon_model_id=model,
                cast_binding=dict(edge_index=edge,activation_observed=True))


def child_grants(sid):
    return [grant(j,child_activation=dict(edge_index=edge,source_skill_id=source,activation_observed=True))
            for f,edge,k,source,tag in GRAPH_NODES['skill',sid][0] if f==3 and k=='skill'
            for f2,j,k2,bid,op in GRAPH_NODES['skill',source][0] if f2==17 and k2=='buff' and op==5]


def child_attack(did,sid,target=99,modeled=True):
    edge,source,j,raw,_,_=BY_DOLL[did].CHILD_ATTACK_CASTS[sid]
    event=dict(event=CHILD_ATTACK_EVENT,edge_index=edge,skill_id=source,attack_command_index=j,target_id=target,effective_attack=1000,activation_observed=True)
    if modeled:event['damage_context']=deepcopy(CTX)
    return event


@pytest.mark.parametrize('did,rank,sid',SUMMON_CASES)
@pytest.mark.parametrize('multi',[False,True])
def test_summon_and_child_grants(did,rank,sid,multi):
    s=spawn(did,sid)
    tail=[s,*child_grants(sid)]
    model=s['summon_model_id']
    if model>=106111:
        attack_skill=model*1000+101
        tail.append(dict(event='summon_attack_observed',summon_instance_id=10,target_id=99,skill_id=attack_skill,
                         attack_command_index=0,basis_observation=observation(attack_skill,value='1000'),hit_observations=[hp()]))
    args=single(did,rank,sid,tail,extra=[enemy_start(3,target=99)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    saved=deepcopy(args)
    result=(search_team_rounds if multi else search_team_orders)(**args)
    assert result['ranked_orders']==1 and args==saved
    events=result['best_replay_events'] if multi else args['events']+[cast(4,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],4)
    out=run(events,[m(1,did,rank)])
    assert out['observed_summon_states'][10]['source']['summon_model_id']==model
    assert out['observed_summon_states'][10]['cast_binding']['cast_occurrence']==next(iter(out['team_resource_casts']))
    assert len(out['team_active_buffs'][0]['active_buffs'])==len(child_grants(sid))
    assert not out['hits'] and out['expected_total']['after']==0
    if model>=106111:
        assert out['summon_basis_component_receipts'][0]['nominal_basis_component']==1000
        assert out['enemy_survival_states'][99]['hp']==900
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert p['child_summon_cast_reference']['summon_model_id']==model


@pytest.mark.parametrize('did,rank,sid',ATTACK_CASES)
@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('modeled',[False,True])
def test_child_attack(did,rank,sid,multi,modeled):
    tail=[child_attack(did,sid,modeled=modeled)|dict(hit_observations=[hp()]),*child_grants(sid)]
    args=single(did,rank,sid,tail,extra=[enemy_start(3,target=99)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    result=(search_team_rounds if multi else search_team_orders)(**args)
    assert result['ranked_orders']==1
    events=result['best_replay_events'] if multi else args['events']+[cast(4,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],4)
    out=run(events,[m(1,did,rank)])
    a=out['observed_callback_attacks'][0]
    assert a['nominal_attack_component']==((800 if rank<5 else 1300) if did==1054 else (600 if rank<2 else 750))
    assert a['cast_child_reference']['parent_skill_id']==sid and a['trigger_hit'] is None
    assert out['enemy_survival_states'][99]['hp']==900
    assert not out['hits'] and out['expected_total']['after']==0
    assert ('modeled_damage' in a)==modeled
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert p['child_attack_cast_reference']['raw_pow']==a['raw_pow']


@pytest.mark.parametrize('did,rank,sid',[(1061,0,10610501),(1054,0,10540701)])
@pytest.mark.parametrize('bad',['no_cast','wrong_cast','old_turn','wrong_edge','wrong_source','wrong_command','unconfirmed','wrong_unit','superseded','duplicate'])
def test_invalid_bound_child(did,rank,sid,bad):
    is_summon=did==1061
    e=(spawn(did,sid) if is_summon else child_attack(did,sid))|dict(unit_id=1,occurrence=4)
    if is_summon:e['cast_binding']['cast_occurrence']=3
    else:e['cast_occurrence']=3
    binding=e['cast_binding'] if is_summon else e
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid,spent=0,cooldown=0),e]
    if bad=='no_cast':es.pop(2)
    elif bad=='wrong_cast':binding['cast_occurrence']=2
    elif bad=='old_turn':es.insert(-1,start(4,2));e['occurrence']=5
    elif bad=='wrong_edge':binding['edge_index']=1
    elif bad=='wrong_source':e['source_id' if is_summon else 'skill_id']+=10
    elif bad=='wrong_command':e['summon_command_index' if is_summon else 'attack_command_index']=1
    elif bad=='unconfirmed':binding['activation_observed']=False
    elif bad=='wrong_unit':e['unit_id']=2
    elif bad=='superseded':es.insert(-1,cast(4,1,sid,spent=0,cooldown=0));e['occurrence']=5
    elif bad=='duplicate':es.append(dict(deepcopy(e),occurrence=5))
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])


@pytest.mark.parametrize('did,rank,sid',SUMMON_CASES)
def test_no_automatic_spawn(did,rank,sid):
    out=run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid)],[m(1,did,rank)])
    assert out['observed_summon_states']=={} and out['team_active_buffs']==[]


@pytest.mark.parametrize('did,rank,sid',ATTACK_CASES)
def test_no_automatic_attack(did,rank,sid):
    out=run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid)],[m(1,did,rank)])
    assert out['observed_callback_attacks']==[]
