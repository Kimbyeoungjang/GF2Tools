"""RC296: isolated resource/stack transitions and source-bound gains."""
from copy import deepcopy
import pytest
from test_combat_makiatto_sequence import ev, start, run
from test_combat_makiatto_alva_counter import counter
from test_combat_makiatto_alva_echo import echo
from test_combat_makiatto_alva_multi import multi
from test_combat_makiatto_variant import run as vitals_run


def initial(rank, points=0, stacks=0, cap=12, stack_cap=999, keys=()):
    return [ev(1,'turn_start',turn=1),ev(2,'alva_resource_state',provider_id=1,provider_rank=rank,point_cap=cap,before=None,after=points),
            ev(3,'alva_cycle_init',provider_id=1,provider_rank=rank,stack_cap=stack_cap,stacks=stacks,key_ids=list(keys))]


def gain(n,rank,reason,ref,pb,pa,sb,sa):
    buff={'action_end':106508011,'counter_end':106508012,'battle_start_key':10650902}[reason]
    return ev(n,'alva_cycle_gain',provider_id=1,provider_rank=rank,reason=reason,source_id=ref,source_buff_id=buff,
              points_before=pb,points_after=pa,stacks_before=sb,stacks_after=sa,isolated_observed=True)


def cast(n,rank,points,stacks,after,cap=12,observed_gain=None):
    p=echo(rank,points,stacks,count=0,raw=points-1,cap=cap)
    p['stack_transition'].update(after=after,points_after=(min(cap,6) if rank and stacks-after==3 else 0) if observed_gain is None else observed_gain)
    return ev(n,'alva_echo',provider_rank=rank,provider_hp=1000,receipt=p,target_afters=[])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('cap',[2,6,12])
@pytest.mark.parametrize('stack_cap',[3,999])
@pytest.mark.parametrize('keys',[(),(206502,206504)])
def test_full_cycle(rank,cap,stack_cap,keys):
    es=initial(rank,cap=cap,stack_cap=stack_cap,keys=keys)
    points=stacks=0
    if keys:
        points,stacks=min(cap,3),3
        es.append(gain(4,rank,'battle_start_key',3,0,points,0,stacks))
    for i in range(3):
        newp,news=min(cap,points+3),min(stack_cap,stacks+1)
        es.append(gain(len(es)+1,rank,'action_end',100+i,points,newp,stacks,news))
        points,stacks=newp,news
    es.append(cast(len(es)+1,rank,points,stacks,stacks-3,cap))
    saved=deepcopy(es)
    out=run(es,0); last=out['observations'][-1]['echo']; cycle=out['alva_bridge']['cycle']
    assert cycle['current_stacks']==stacks-3
    assert out['alva_bridge']['resource']['current_points']==(min(cap,6) if rank else 0)
    assert ('key_attack_stack_candidate' in last)==bool(keys)
    if keys: assert last['key_attack_stack_candidate']['nominal_stack_cap']==6
    assert all(r['alva_cycle']['observed_points_minus_nominal']==0 and r['alva_cycle']['observed_stacks_minus_nominal']==0 for r in out['observations'] if r['event']=='alva_cycle_gain')
    assert es==saved and not cycle['automatic_activation'] and not cycle['observation_complete']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,11,12])
def test_counter_gain(rank,points):
    es=initial(rank,points,2)+[start(4,active=False),counter(5,rank),gain(6,rank,'counter_end',5,points,min(12,points+1),2,2),ev(7,'enemy_action_end',action_id=1,outcome='executed')]
    out=run(es,0); assert out['alva_bridge']['resource']['current_points']==min(12,points+1)
    assert out['alva_bridge']['cycle']['current_stacks']==2
    assert out['observations'][5]['alva_cycle']['source_action_independently_verified']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('consume',[True,False])
def test_over_three_observation(rank,consume):
    es=initial(rank,4,5)+[cast(4,rank,4,5,2 if consume else 5)]
    out=run(es,0); assert out['alva_bridge']['cycle']['current_stacks']==(2 if consume else 5)
    assert out['alva_bridge']['resource']['current_points']==(6 if consume and rank else 0)


@pytest.mark.parametrize('bad',['no_init','provider','rank','buff','before','stack_before','negative','stack_decrease','unisolated','duplicate','key_missing','key_late','counter_missing','counter_wrong_action','counter_stale','cast_stacks','cast_consumption','unknown_key','bool','missing_field'])
def test_reject(bad):
    es=initial(6,4,3,keys=(206502,))+[gain(4,6,'action_end',100,4,7,3,4)]
    if bad=='no_init': es.pop(2)
    elif bad=='provider': es[-1]['provider_id']=3
    elif bad=='rank': es[-1]['provider_rank']=5
    elif bad=='buff': es[-1]['source_buff_id']=106508012
    elif bad=='before': es[-1]['points_before']=3
    elif bad=='stack_before': es[-1]['stacks_before']=2
    elif bad=='negative': es[-1]['points_after']=3
    elif bad=='stack_decrease': es[-1]['stacks_after']=2
    elif bad=='unisolated': es[-1]['isolated_observed']=False
    elif bad=='duplicate': es.append(gain(5,6,'action_end',100,7,10,4,5))
    elif bad=='key_missing': es=initial(6)+[gain(4,6,'battle_start_key',3,0,3,0,3)]
    elif bad=='key_late': es.append(gain(5,6,'battle_start_key',3,7,10,4,7))
    elif bad=='counter_missing': es[-1]=gain(4,6,'counter_end',100,4,5,3,3)
    elif bad=='counter_wrong_action': es=initial(6)+[start(4,active=False),counter(5,6),ev(6,'enemy_action_end',action_id=1,outcome='executed'),start(7,action=2,active=False),gain(8,6,'counter_end',5,0,1,0,0)]
    elif bad=='counter_stale': es=initial(6)+[start(4,active=False),counter(5,6),ev(6,'enemy_action_end',action_id=1,outcome='executed'),gain(7,6,'counter_end',5,0,1,0,0)]
    elif bad=='cast_stacks': es.append(cast(5,6,7,3,0))
    elif bad=='cast_consumption': es.append(cast(5,6,7,4,2))
    elif bad=='unknown_key': es[2]['key_ids']=[203401]
    elif bad=='bool': es[-1]['points_before']=True
    elif bad=='missing_field': es[-1].pop('provider_id')
    with pytest.raises(ValueError): run(es,0)


def test_observed_mismatch_retained():
    es=initial(6,1,1)+[gain(4,6,'action_end',100,1,2,1,1)]
    out=run(es,0); row=out['observations'][-1]['alva_cycle']
    assert (row['observed_points_minus_nominal'],row['observed_stacks_minus_nominal'])==(-2,-1)
    assert out['alva_bridge']['resource']['current_points']==2


def test_multi_source_warning():
    out=vitals_run(multi(6),6,points=3)['observations'][-1]['ultimate_multi']
    assert out['source_single_target'] and not out['multi_target_runtime_confirmed']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('before,after',[(10,6),(3,0),(2,0),(0,0),(10,8),(10,11)])
def test_stability_key(rank,before,after):
    from test_combat_makiatto_targets import state, values
    from test_combat_makiatto_alva_echo import direct
    es=initial(rank,4,0,keys=(206506,))+[cast(4,rank,4,0,0),state(5,91,values(700,100,before)),
        ev(6,'alva_direct_attack',provider_rank=rank,provider_hp=1000,receipt=direct(rank),target_after=values(200,0,after)),
        ev(7,'alva_stability_key_observation',provider_id=1,provider_rank=rank,hit_occurrence=6,target_id=91,
           summon_instance_id=101,distance=4,command_buff_id=106509062,active_observed=True)]
    out=run(es,0)['observations'][-1]['alva_cycle']
    assert out['baseline_clamped']==min(before,2) and out['with_key_clamped']==min(before,4)
    assert out['with_key_error']==before-after-min(before,4)
    assert out['distinguishable']==(before>2) and out['comparable']==(before>0 and before>=after)
    assert not out['stability_formula_confirmed']


@pytest.mark.parametrize('bad',['key','target','summon','distance','buff','activation','stale','duplicate','removed'])
def test_stability_reject(bad):
    from test_combat_makiatto_targets import state, values
    from test_combat_makiatto_alva_echo import direct
    es=initial(6,4,0,keys=(206506,))+[cast(4,6,4,0,0),state(5,91,values(700,100,10)),
        ev(6,'alva_direct_attack',provider_rank=6,provider_hp=1000,receipt=direct(6),target_after=values(200,0,6)),
        ev(7,'alva_stability_key_observation',provider_id=1,provider_rank=6,hit_occurrence=6,target_id=91,
           summon_instance_id=101,distance=4,command_buff_id=106509062,active_observed=True)]
    if bad=='key': es[2]['key_ids']=[]
    elif bad=='target': es[-1]['target_id']=92
    elif bad=='summon': es[-1]['summon_instance_id']=102
    elif bad=='distance': es[-1]['distance']=5
    elif bad=='buff': es[-1]['command_buff_id']=106509061
    elif bad=='activation': es[-1]['active_observed']=False
    elif bad=='stale': es[-1]['hit_occurrence']=5
    elif bad=='duplicate': es.append(dict(es[-1],occurrence=8))
    elif bad=='removed':
        es[-1]['occurrence']=8
        es.insert(-1,ev(7,'alva_thorn_remove',summon_instance_id=101,reason='removed'))
    with pytest.raises(ValueError): run(es,0)


def test_repeated_cycle_only():
    from test_combat_makiatto_trials import trial, run as repeated
    a=initial(6,4,3)+[gain(4,6,'action_end',100,4,7,3,4)]
    b=initial(6,4,3)+[gain(4,6,'action_end',100,4,6,3,4)]
    out=repeated([trial(1,a),trial(2,b)])
    assert len(out['alva_cycle_samples'])==2
    assert out['alva_cycle_cohorts'][0]['exact_points_mae']=='1/2'
    assert out['alva_cycle_cohorts'][0]['points_exact_matches']==1
    assert out['alva_cycle_cohorts'][0]['stacks_exact_matches']==2
