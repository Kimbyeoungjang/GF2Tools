from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.skill_graph import inspect_doll_skill_graph
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_combat_summon_basis import events, observation, REV
from test_team_survival import m, run, start
from test_batch_search import single, round_plan
from test_summon_resource_callbacks import local


def pegasus(rank, basis='1234.567', count=3):
    root = 10720801 if rank == 0 else 10720802 if rank < 5 else 10720803
    src = 107208011 if rank == 0 else 107208021
    model = 10721 if rank == 0 else 10722
    row = observation(10721101,0,basis)
    row['inputs']['2:1:107208013'] = 10
    row['inputs']['2:1:10720501' if rank < 3 else '2:1:10720502'] = count
    return [start(1),dict(event='summon_spawn_observed',occurrence=2,unit_id=1,summon_instance_id=10,
                           root_type='reviewed_passive_spawn',root_id=root,source_type='skill',source_id=src,
                           summon_command_index=0,summon_model_id=model),
            dict(event='summon_attack_observed',occurrence=3,unit_id=1,summon_instance_id=10,target_id=99,
                 skill_id=10721101,attack_command_index=0,basis_observation=row)]

@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[0,1,3,999])
def test_pegasus_replay(rank,count):
    es=pegasus(rank,count=count); saved=deepcopy(es)
    out=run(es,[m(1,1072,rank)])
    receipt=out['summon_basis_component_receipts'][0]
    coeff=1600+(100 if rank<3 else 200)*count
    assert receipt['raw_basis_coefficient']==coeff
    assert Fraction(receipt['nominal_basis_component'])==Fraction('1234.567')*coeff/1000
    assert out['expected_total']['after']==out['summon_nominal_attack_total']==0
    assert not receipt['runtime_activation_confirmed'] and es==saved
    profile=doll_combat_profile(revision=REV,doll_id=1072,rank=rank)['reviewed_passive_spawn_reference']
    for k in ('root_id','source_id','summon_model_id','root_type','source_type','summon_command_index'):
        assert profile[k]==es[1][k]

@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('multi',[False,True])
def test_pegasus_search(rank,multi):
    es=pegasus(rank)
    es[-1]['basis_observation']['paired_stats']=dict(owner_value=2000,summon_value='1234.567',basis_role='summon')
    # Initial spawn before candidate cast; attack remains an explicit tail observation.
    spawn=dict(es[1],occurrence=3)
    args=single(1072,rank,10720101,[local(es[2])],extra=[spawn])
    if multi:
        actions=args.pop('actions'); args.pop('action_count'); args['rounds']=[round_plan(actions)]
        out=search_team_rounds(**args)
    else: out=search_team_orders(**args)
    assert out['ranked_orders']==1
    receipt=out['branches'][-1]['snapshot']['summon_basis_component_receipts'][0]
    assert receipt['raw_basis_coefficient']==(1900 if rank<3 else 2200)
    assert receipt['paired_stat_comparison']['observed_ratio']==dict(numerator=1234567,denominator=2000000)
    assert out['branches'][-1]['modeled_delta']['after']==0

@pytest.mark.parametrize('bad',['root','old_root','model','callback','command','bool','owner','late','duplicate','removed','cap','single_cap','cast'])
def test_pegasus_rejections(bad):
    es=pegasus(5); members=[m(1,1072,5)]
    if bad=='root': es[1]['root_type']='rank_upgrade'
    elif bad=='old_root': es[1]['root_id']=10720802
    elif bad=='model': es[1]['summon_model_id']=10721
    elif bad=='callback': es[1]['source_id']=107208011
    elif bad=='command': es[1]['summon_command_index']=1
    elif bad=='bool': es[1]['summon_command_index']=False
    elif bad=='owner': members=[m(1,1047,5)]
    elif bad=='late': es=[es[0],start(2,2),dict(es[1],occurrence=3),dict(es[2],occurrence=4)]
    elif bad=='duplicate': es.append(dict(es[1],occurrence=4,summon_instance_id=11))
    elif bad=='removed': es.insert(2,dict(event='summon_remove_observed',occurrence=3,unit_id=1,summon_instance_id=10)); es[-1]['occurrence']=4
    elif bad=='cap': es[-1]['basis_observation']['inputs']['2:1:107208013']=11
    elif bad=='single_cap': es[-1]['basis_observation']['inputs']['2:1:10720502']=1000
    elif bad=='cast': es[1]['cast_binding']=dict(edge_index=None,cast_occurrence=1,activation_observed=True)
    with pytest.raises(ValueError): run(es,members)

@pytest.mark.parametrize('did',[1047,1061,1064,1072])
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('role',['owner','summon'])
def test_paired_stats(did,rank,role):
    es=pegasus(rank) if did==1072 else events(did,rank)
    row=es[-1]['basis_observation']
    row['paired_stats']=dict(owner_value='1600',summon_value='1280',basis_role=role)
    row['value']=row['paired_stats'][role+'_value']
    out=run(es,[m(1,did,rank)])
    receipt=out['summon_basis_component_receipts'][0]
    pair=receipt['paired_stat_comparison']
    assert pair['observed_ratio']==dict(numerator=4,denominator=5)
    assert pair['basis_role']==role and not pair['inheritance_rule_confirmed']
    assert pair['property']==row['property']
    if did==1061: assert pair['raw_model_property_operand']==(800 if rank<=3 else 1000)
    if did==1072: assert pair['raw_model_property_operand'] is None
    ledger=replay_damage_ledger(revision=REV,members=[m(1,did,rank)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert ledger['hits'][0]['paired_stat_comparison']==pair
    assert ledger['total']['all_recorded_expected'] is None

@pytest.mark.parametrize('bad',['basis','role','negative','nan','missing','extra','bool'])
def test_paired_rejections(bad):
    es=pegasus(0); row=es[-1]['basis_observation']; row['value']=1200
    p=row['paired_stats']=dict(owner_value=1500,summon_value=1200,basis_role='summon')
    if bad=='basis': row['value']=1201
    elif bad=='role': p['basis_role']='target'
    elif bad=='negative': p['owner_value']=-1
    elif bad=='nan': p['owner_value']='nan'
    elif bad=='missing': del p['owner_value']
    elif bad=='extra': p['inheritance']=True
    elif bad=='bool': p['summon_value']=True
    with pytest.raises(ValueError): run(es,[m(1,1072)])


def test_zero_owner_and_new_checkpoint():
    es=pegasus(0,basis=1200); row=es[-1]['basis_observation']
    row['paired_stats']=dict(owner_value=0,summon_value=1200,basis_role='summon')
    es.append(dict(es[-1],occurrence=4,basis_observation=deepcopy(row)))
    es[-1]['basis_observation']['paired_stats']['owner_value']=2400
    receipts=run(es,[m(1,1072)])['summon_basis_component_receipts']
    assert receipts[0]['paired_stat_comparison']['observed_ratio'] is None
    assert receipts[1]['paired_stat_comparison']['observed_ratio']==dict(numerator=1,denominator=2)


@pytest.mark.parametrize('rank',range(7))
def test_passive_graph_profile(rank):
    e=pegasus(rank)[1]
    result=inspect_doll_skill_graph(revision=REV,doll_id=1072,rank=rank,root_type=e['root_type'],root_id=e['root_id'])
    assert [(r['reference_id'],s['summon_model_id']) for r in result['nodes'] for s in r['summon_references']]==[(e['source_id'],e['summon_model_id'])]
    assert not result['runtime_activation_confirmed']
    with pytest.raises(ValueError):
        inspect_doll_skill_graph(revision=REV,doll_id=1072,rank=rank,root_type=e['root_type'],root_id=10720802 if rank==0 else 10720801)


def test_two_pegasus_owners():
    first=pegasus(0); second=pegasus(6)
    es=first+[dict(second[1],occurrence=4,unit_id=2,summon_instance_id=11),dict(second[2],occurrence=5,unit_id=2,summon_instance_id=11)]
    receipts=run(es,[m(1,1072,0),m(2,1072,6)])['summon_basis_component_receipts']
    assert [(r['unit_id'],r['summon_instance_id'],r['raw_basis_coefficient']) for r in receipts]==[(1,10,1900),(2,11,2200)]
