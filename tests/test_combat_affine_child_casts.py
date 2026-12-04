"""Explicit affine child coefficients and mixed-opcode numeric buff observations."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.observed_followups import CHILD_ATTACK_EVENT
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_readiness import reviewed_cases
from test_team_survival import m, start, run
from test_team_resources import init, cast
from test_batch_search import single, round_plan
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp
from test_observed_damage_callbacks import CTX
from test_combat_partial_buff_casts import bound
from gfl2tool.services.doll_combat.active_buffs import DIRECT_REMOVE_EVENT
from test_combat_child_casts import child_attack, child_grants

CASES=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'CHILD_FORMULA_ATTACK_CASTS',{})]
PARTIAL=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'PARTIAL_UNRESOLVED_OPCODES',{})]


def event(did,sid,n,modeled=True):
    edge,source,j,fid,_,terms,_,_=BY_DOLL[did].CHILD_FORMULA_ATTACK_CASTS[sid]
    row=dict(event=CHILD_ATTACK_EVENT,edge_index=edge,skill_id=source,attack_command_index=j,target_id=99,
             effective_attack='1234.5',activation_observed=True,
             formula_observation=dict(formula_id=fid,inputs={ref:n+i for i,(ref,_) in enumerate(terms)},confirmed_inputs=True))
    if modeled:row['damage_context']=deepcopy(CTX)
    return row


@pytest.mark.parametrize('did,rank,sid',CASES)
@pytest.mark.parametrize('n',[0,1,3])
@pytest.mark.parametrize('multi',[False,True])
def test_affine_child(did,rank,sid,n,multi):
    row=event(did,sid,n,modeled=bool(n))
    args=single(did,rank,sid,[row|dict(hit_observations=[hp()]),*child_grants(sid)],extra=[enemy_start(3,target=99)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    saved=deepcopy(args)
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert args==saved and out['ranked_orders']==1,out.get('branches')
    es=out['best_replay_events'] if multi else args['events']+[cast(4,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],4)
    witness=run(es,[m(1,did,rank)])
    a=witness['observed_callback_attacks'][0]
    expected=(900 if rank<2 else 1200)+2000*n if did==1060 else 1200+100*(3*n+3)
    assert a['raw_pow']==expected
    assert a['nominal_attack_component']==Decimal('1234.5')*expected/1000
    assert a['formula_observation']['inputs']==row['formula_observation']['inputs']
    assert not a['formula_observation']['input_semantics_confirmed']
    assert ('modeled_damage' in a)==bool(n)
    assert witness['enemy_survival_states'][99]['hp']==900
    assert not witness['hits'] and witness['expected_total']['after']==0
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert p['child_formula_attack_cast_reference']['formula_id']==row['formula_observation']['formula_id']


@pytest.mark.parametrize('did,rank,sid',[(1060,0,10600501),(1073,0,10730401)])
@pytest.mark.parametrize('bad',['missing','wrong_id','missing_input','extra_input','bool','negative','fraction','overflow','unconfirmed','wrong_child','duplicate','old_turn'])
def test_invalid_formula(did,rank,sid,bad):
    row=event(did,sid,1)|dict(occurrence=4,unit_id=1,cast_occurrence=3)
    obs=row['formula_observation']; ref=next(iter(obs['inputs']))
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row]
    if bad=='missing':row.pop('formula_observation')
    elif bad=='wrong_id':obs['formula_id']+=1
    elif bad=='missing_input':obs['inputs'].pop(ref)
    elif bad=='extra_input':obs['inputs']['fake']=0
    elif bad in ('bool','negative','fraction','overflow'):obs['inputs'][ref]={'bool':True,'negative':-1,'fraction':1.5,'overflow':1000001}[bad]
    elif bad=='unconfirmed':obs['confirmed_inputs']=False
    elif bad=='wrong_child':row['skill_id']+=1
    elif bad=='duplicate':es.append(dict(row,occurrence=5))
    elif bad=='old_turn':es.insert(-1,start(4,2));row['occurrence']=5
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])


@pytest.mark.parametrize('did,rank,sid',PARTIAL)
def test_partial_unknown_not_executed(did,rank,sid):
    out=run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid)],[m(1,did,rank)])
    assert not out['team_active_buffs'] and not out['hits']
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    unknown=p['partial_unresolved_opcodes']
    assert unknown=={1041:[7],1059:[37],1070:[19]}[did]
    # An unresolved command cannot be submitted as a known numeric grant.
    index={1041:0,1059:1,1070:6}[did]
    with pytest.raises(ValueError):run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid),bound(4,index=index)],[m(1,did,rank)])


@pytest.mark.parametrize('rank',range(7))
def test_cheyanne_specific_remove_and_regrant(rank):
    sid=next(s for d,r,s in PARTIAL if d==1070 and r==rank)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),bound(4,index=4),bound(5,DIRECT_REMOVE_EVENT,index=3),bound(6,index=5)]
    out=run(es,[m(1,1070,rank)])
    assert {r['buff_id'] for r in out['team_active_buffs'][0]['active_buffs']}=={10700531}


def test_literal_rejects_formula_input():
    sid=10680501
    row=child_attack(1068,sid)|dict(occurrence=4,unit_id=1,cast_occurrence=3,formula_observation=dict(formula_id=1,inputs={},confirmed_inputs=True))
    with pytest.raises(ValueError):run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row],[m(1,1068)])


@pytest.mark.parametrize('did,rank,sid',[(1060,0,10600501),(1060,6,10600502),(1073,6,10730403)])
@pytest.mark.parametrize('modeled',[False,True])
def test_formula_damage_ledger(did,rank,sid,modeled):
    from fractions import Fraction
    from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
    from test_observed_damage_callbacks import independent
    from test_team_survival import REV, SEQUENCE_MODEL
    row=event(did,sid,2,modeled)|dict(occurrence=4,unit_id=1,cast_occurrence=3)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row]
    ledger=replay_damage_ledger(revision=REV,members=[m(1,did,rank)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    hit=ledger['hits'][0]; coeff=(900 if rank==0 else 1200)+4000 if did==1060 else 2100
    assert hit['nominal_attack_component']==Decimal('1234.5')*coeff/1000
    assert hit['formula_observation']['formula_id']==row['formula_observation']['formula_id']
    if modeled:
        assert tuple(Fraction(hit[k]) for k in ('normal_hit','critical_hit','expected_damage'))==independent('1234.5',coeff,CTX)
    else:
        assert hit['expected_damage'] is None and ledger['total']['all_recorded_expected'] is None


def model_spawn(sid,model):
    return dict(event='summon_spawn_observed',summon_instance_id=10,root_type='rank_skill',root_id=sid,
                source_type='skill',source_id=sid,summon_command_index=0,summon_model_id=model,
                cast_binding=dict(edge_index=None,activation_observed=True),
                model_formula_observation=dict(formula_id=10790401,
                    inputs={f'2:1:{107902000+i}':int(model==10790200+i) for i in range(7)},confirmed_inputs=True))


@pytest.mark.parametrize('did,rank,sid',[x for x in reviewed_cases() if x[2] in (10790401,10790402)])
@pytest.mark.parametrize('model',range(10790200,10790207))
@pytest.mark.parametrize('multi',[False,True])
def test_koleda_formula_spawn(did,rank,sid,model,multi):
    args=single(did,rank,sid,[model_spawn(sid,model)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    saved=deepcopy(args)
    out=(search_team_rounds if multi else search_team_orders)(**args)
    assert args==saved and out['ranked_orders']==1,out.get('branches')
    es=out['best_replay_events'] if multi else args['events']+[cast(3,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],3)
    witness=run(es,[m(1,did,rank)])
    result=witness['observed_summon_states'][10]
    assert result['source']['summon_model_id']==model
    assert result['model_formula_observation']['resolved_model_id']==model
    assert not result['model_formula_observation']['input_semantics_confirmed']
    assert not result['cast_binding']['automatic_activation_confirmed']
    assert not witness['observed_summon_attacks'] and not witness['hits']
    p=next(r for r in doll_combat_profile(revision='1216453',doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert p['model_formula_cast_reference']['supported_models']==list(range(10790200,10790207))
    es.append(dict(event='summon_remove_observed',occurrence=es[-1]['occurrence']+1,unit_id=1,summon_instance_id=10))
    assert run(es,[m(1,did,rank)])['observed_summon_states'][10]['active'] is False


@pytest.mark.parametrize('did,rank,sid',[(1079,0,10790401),(1079,6,10790402)])
@pytest.mark.parametrize('bad',['no_formula','no_binding','wrong_model','wrong_id','missing_input','extra_input','zero','multiple','negative','bool','unconfirmed','wrong_edge','wrong_source','no_cast','old_turn','attack'])
def test_invalid_koleda_formula(did,rank,sid,bad):
    row=model_spawn(sid,10790200)|dict(occurrence=4,unit_id=1)
    row['cast_binding']['cast_occurrence']=3
    obs=row['model_formula_observation']; key='2:1:107902000'
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row]
    if bad=='no_formula':row.pop('model_formula_observation')
    elif bad=='no_binding':row.pop('cast_binding')
    elif bad=='wrong_model':row['summon_model_id']+=1
    elif bad=='wrong_id':obs['formula_id']+=1
    elif bad=='missing_input':obs['inputs'].pop(key)
    elif bad=='extra_input':obs['inputs']['invalid']=0
    elif bad=='zero':obs['inputs'][key]=0
    elif bad=='multiple':obs['inputs']['2:1:107902001']=1
    elif bad=='negative':obs['inputs'][key]=-1
    elif bad=='bool':obs['inputs'][key]=True
    elif bad=='unconfirmed':obs['confirmed_inputs']=False
    elif bad=='wrong_edge':row['cast_binding']['edge_index']=0
    elif bad=='wrong_source':row['source_id']+=10
    elif bad=='no_cast':es.pop(2)
    elif bad=='old_turn':es.insert(-1,start(4,2));row['occurrence']=5
    else:es.append(dict(event='summon_attack_observed',occurrence=5,unit_id=1,summon_instance_id=10,
                        target_id=99,skill_id=107902001,attack_command_index=0,summon_attack=1000))
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])
