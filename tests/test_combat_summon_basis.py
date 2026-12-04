from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.summon_sources import BASIS_COMPONENTS, observed_summon_basis_component, node_summon_references
from gfl2tool.services.doll_combat.team_search import search_team_orders, _prepare_templates
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
from test_team_survival import m, run, start
from test_batch_search import single, round_plan
from test_summon_resource_callbacks import local
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp
from test_observed_damage_callbacks import CTX

REV='1216453'
CASES=[(did,r) for did in (1047,1061,1064) for r in range(7)]


def source(did,rank):
    if did==1047:
        return dict(root_type='key',root_id=921047,source_type='skill',source_id=104709082,summon_command_index=0,summon_model_id=10470908),1047090801,10470101
    if did==1061:
        n=1 if rank==0 else 2 if rank<=3 else 3
        return dict(root_type='rank_skill',root_id=10610700+n,source_type='skill',source_id=106107001+10*n,summon_command_index=0,summon_model_id=106110+n),106110101+1000*n,10610101
    n=1 if rank==0 else 2 if rank==1 else 3 if rank<6 else 4
    return dict(root_type='rank_auxiliary',root_id=106404002+10*n,source_type='skill',source_id=106404002+10*n,summon_command_index=0,summon_model_id=10640+n),106410101 if n<3 else 106410102,10640101


def observation(sid,n=2,value='1234.567'):
    _,prop,fid,_,inputs,_=BASIS_COMPONENTS[sid]
    return dict(property=prop,value=value,formula_id=fid,inputs={k:n for k,_ in inputs},confirmed=True)


def events(did,rank,n=2,value='1234.567'):
    src,sid,_=source(did,rank)
    return [start(1),dict(event='summon_spawn_observed',occurrence=2,unit_id=1,summon_instance_id=10,**src),
            dict(event='summon_attack_observed',occurrence=3,unit_id=1,summon_instance_id=10,target_id=99,skill_id=sid,
                 attack_command_index=BASIS_COMPONENTS[sid][0],basis_observation=observation(sid,n,value))]


@pytest.mark.parametrize('did,rank',CASES)
@pytest.mark.parametrize('n',[0,1,5])
def test_basis_replay(did,rank,n):
    es=events(did,rank,n); saved=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    r=out['summon_basis_component_receipts'][0]
    coeff=500+50*n if did==1047 else 1000 if did==1061 else 800*(n+1)
    assert r['raw_basis_coefficient']==coeff
    assert Fraction(r['nominal_basis_component'])==Fraction('1234.567')*coeff/1000
    assert 'modeled_damage' not in r and 'nominal_attack_component' not in r
    assert out['expected_total']['after']==out['summon_nominal_attack_total']==0
    assert out['observed_attack_damage_summary']['missing_damage_context_occurrences']==[3]
    assert out['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled'] is None
    assert es==saved
    src,sid,_=source(did,rank)
    refs=node_summon_references(src['source_type'],src['source_id'])[0]['basis_attack_references']
    assert refs[0]['skill_id']==sid and not refs[0]['final_damage_confirmed']


@pytest.mark.parametrize('did,rank',CASES)
@pytest.mark.parametrize('multi',[False,True])
def test_basis_search(did,rank,multi):
    es=events(did,rank); src,sid,cast_sid=source(did,rank)
    tail=[local(es[1]),local(es[2])|dict(hit_observations=[hp()])]
    args=single(did,rank,cast_sid,tail,extra=[enemy_start(3,target=99)])
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
    assert out['ranked_orders']==1
    snap=out['branches'][-1]['snapshot']
    assert snap['summon_basis_component_receipts'][0]['skill_id']==sid
    assert snap['enemy_survival_states'][99]['hp']==900
    assert snap['enemy_hit_receipts'][0]['summon_instance_id']==10
    assert out['branches'][-1]['modeled_delta']['after']==0


@pytest.mark.parametrize('bad',['property','formula','missing','extra','negative','bool','float','nan','negative_basis','false','command','both','damage','removed','wrong_model'])
def test_invalid_basis(bad):
    es=events(1047,0); a=es[-1]; row=a['basis_observation']
    if bad=='property':row['property']='pow'
    elif bad=='formula':row['formula_id']=1047090802
    elif bad=='missing':row['inputs']={}
    elif bad=='extra':row['inputs']['2:1:1047090843']=1
    elif bad=='negative':row['inputs']['1:1:1047090843']=-1
    elif bad=='bool':row['inputs']['1:1:1047090843']=True
    elif bad=='float':row['inputs']['1:1:1047090843']=2.5
    elif bad=='nan':row['value']='NaN'
    elif bad=='negative_basis':row['value']=-1
    elif bad=='false':row['confirmed']=False
    elif bad=='command':a['attack_command_index']=True
    elif bad=='both':a['summon_attack']=1000
    elif bad=='damage':a['damage_context']=CTX
    elif bad=='removed':es.insert(2,dict(event='summon_remove_observed',occurrence=3,unit_id=1,summon_instance_id=10));a['occurrence']=4
    elif bad=='wrong_model':es[1]['summon_model_id']=104700
    with pytest.raises(ValueError):run(es,[m(1,1047)])


def test_basis_ledger_and_separate_instances():
    es=events(1047,0); es.insert(1,enemy_start(2,target=99));es[2]['occurrence']=3;es[3]['occurrence']=4
    es.append(dict(event='enemy_hit_observed',occurrence=5,target_id=99,trigger_hit=4,hp_lost=100,shield_consumed=50))
    es.append(dict(es[2],occurrence=6,summon_instance_id=11))
    es.append(dict(es[3],occurrence=7,summon_instance_id=11,basis_observation=observation(1047090801,5,2000)))
    ledger=replay_damage_ledger(revision=REV,members=[m(1,1047)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert [r['summon_instance_id'] for r in ledger['hits']]==[10,11]
    assert ledger['hits'][1]['nominal_basis_component']==1500
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['total']['missing_occurrences']==[4,7]


def test_liushih_upgrade_is_not_spawn_evidence():
    refs=node_summon_references('skill',107208011)[0]['basis_attack_references']
    assert len(refs[0]['input_references'])==5
    with pytest.raises(ValueError):
        observed_summon_basis_component(revision=REV,doll_id=1072,rank=0,root_type='rank_upgrade',root_id=10720801,
           source_type='skill',source_id=107208011,summon_command_index=0,summon_model_id=10721,skill_id=10721101,
           attack_command_index=0,basis_observation=observation(10721101))
