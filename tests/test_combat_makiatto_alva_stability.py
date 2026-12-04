"""Counter key projection and incoming allied stability observations."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_makiatto_alva_cycle import initial, cast
from test_combat_makiatto_alva_keys import grant, proof, KEY
from test_combat_makiatto_alva_counter import counter, damage, shield_state
from test_combat_makiatto_alva_targets import own_state
from test_combat_makiatto_sequence import ev, start, run
from test_combat_makiatto_trials import trial, run as repeated


def counter_case(rank, stacks=3, ice=False):
    es=initial(rank,4,3,keys=(206504,))+[cast(4,rank,4,3,0),grant(5,rank,after=stacks),own_state(6,rank),start(7)]
    c=counter(8,rank)
    c['receipt']['effective_attack']=1200
    c[KEY]=dict(proof(stacks),base_attack=1000)
    if ice:
        c['receipt']['ice_effect_observation']=dict(confirmed_pre_effect_inputs=True,target_shield_type_observed=True,
            target_command_buff_id=106505012,self_crit_command_buff_id=106505014 if rank<4 else 106505024,
            vulnerability_command_buff_id=None,shield_stacks=dict(key_count=0,damage_stacks=2,
                crit_stacks=2 if rank>=3 else None,confirmed_mapping=True))
    return es+[c,ev(9,'alva_counter_damage',counter_occurrence=8,target_id=91,damage=damage(600,500,100,False)),
               ev(10,'enemy_action_end',action_id=1,outcome='executed')]


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',[0,1,3])
@pytest.mark.parametrize('ice',[False,True])
def test_counter_projection(rank,stacks,ice):
    es=counter_case(rank,stacks,ice); original=deepcopy(es)
    out=run(es,0); hit=out['alva_bridge']['counters'][0]; p=hit[KEY]
    attack=1200+30*stacks
    rate=1+Fraction(20+(6 if rank==6 else 3),100) if ice else 1
    assert hit['effective_attack']==attack
    assert hit['research_damage']['normal_hit']==ceil(Fraction(attack*attack,attack+1000)*Fraction(3,5)*rate)
    assert p['baseline_damage']['normal_hit']==ceil(Fraction(1200*1200,2200)*Fraction(3,5)*rate)
    row=out['observations'][-2]
    assert Fraction(row['before_attack_key_comparison']['exact_observed_minus_selected'])==600-p['baseline_damage']['normal_hit']
    assert hit['used_this_turn']==1 and es==original
    assert ('baseline_ice_projection' in p)==ice


@pytest.mark.parametrize('bad',['no_key','wrong_stack','overlap','pre','missing_base','zero_base','negative_base','bool_base','no_context','negative_effective','invalid_buff'])
def test_counter_reject(bad):
    es=counter_case(6); c=es[-3]
    if bad=='no_key': es[2]['key_ids']=[]
    elif bad=='wrong_stack': c[KEY]['stacks']=2
    elif bad=='overlap': c[KEY]['already_applied_buff_ids']=[106509041]
    elif bad=='pre': c[KEY]['confirmed_pre_effect_inputs']=False
    elif bad=='missing_base': del c[KEY]['base_attack']
    elif bad=='zero_base': c[KEY]['base_attack']=0
    elif bad=='negative_base': c[KEY]['base_attack']=-1
    elif bad=='bool_base': c[KEY]['base_attack']=True
    elif bad=='no_context': del c['receipt']['damage_context']
    elif bad=='negative_effective': c['receipt']['effective_attack']=-1
    elif bad=='invalid_buff': c[KEY]['buff_id']=106509031
    with pytest.raises(ValueError): run(es,0)


def test_counter_trials():
    out=repeated([trial(1,counter_case(6,1)),trial(2,counter_case(6,3,True))])
    assert {g['alva_attack_key_stacks'] for g in out['damage_cohorts']}=={1,3}
    assert all('without_attack_key_counter' in s['predictions'] for s in out['damage_samples'])


def stability_case(rank=6,recipient=2,before=10,nominal=4,active=True,after=None):
    es=initial(rank,4,0,keys=(206503,) if active else ())+[own_state(4,rank),shield_state(5,rank),
        ev(6,'ally_stability_state',recipient_id=recipient,before=None,after=before,cap=20),start(7,target=recipient)]
    if after is None:
        after=max(0,before-max(0,nominal-int(active)))
    es.extend([ev(8,'ally_stability_damage',recipient_id=recipient,before=before,after=after,cap=20,
        enemy_action_id=1,nominal_damage=nominal,isolated_observed=True,command_buff_id=106509031 if active else None,
        active_observed=active,shield_instance_id=(1 if recipient==2 else 21) if active else None),
        ev(9,'enemy_action_end',action_id=1,outcome='executed')])
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('recipient',[1,2])
@pytest.mark.parametrize('before,nominal',[(10,4),(1,4),(0,4),(10,0),(10,1)])
@pytest.mark.parametrize('active',[False,True])
def test_stability(rank,recipient,before,nominal,active):
    es=stability_case(rank,recipient,before,nominal,active); original=deepcopy(es)
    out=run(es,0); s=out['observations'][-2]['ally_stability']
    expected=min(before,max(0,nominal-int(active)))
    assert s['observed_decrease']==s['key_clamped']==expected
    assert s['baseline_clamped']==min(before,nominal)
    assert s['distinguishable']==(active and expected!=min(before,nominal))
    assert out['ally_stability_ledger']['recipients'][recipient]['current']==before-expected
    assert not s['break_rule_confirmed'] and es==original


@pytest.mark.parametrize('bad',['no_key','wrong_id','shield_missing','shield_zero','wrong_target','wrong_action','cap','stale','duplicate','unisolated','negative','increase','cancelled','no_init','inactive_ref','after_end','counter_after_hit','state_inside','missing_hit','wrong_command'])
def test_stability_reject(bad):
    es=stability_case(); h=es[-2]
    if bad=='no_key': es[2]['key_ids']=[]
    elif bad=='wrong_id': h['shield_instance_id']=21
    elif bad=='shield_missing': del es[4]
    elif bad=='shield_zero': es[4].update(after=0,instance_id=None)
    elif bad=='wrong_target': es[-3]['attack_target_id']=1
    elif bad=='wrong_action': h['enemy_action_id']=2
    elif bad=='cap': h['cap']=21
    elif bad=='stale': h['before']=9
    elif bad=='duplicate': es.insert(-1,dict(h,occurrence=9,before=7,after=4)); es[-1]['occurrence']=10
    elif bad=='unisolated': h['isolated_observed']=False
    elif bad=='negative': h['nominal_damage']=-1
    elif bad=='increase': h['after']=11
    elif bad=='cancelled': es[-1]['outcome']='cancelled'
    elif bad=='no_init': del es[5]
    elif bad=='inactive_ref': h['active_observed']=False
    elif bad=='after_end': es[-2:]=[dict(es[-1],occurrence=8),dict(h,occurrence=9)]
    elif bad=='counter_after_hit': es.insert(-1,counter(9,6)); es[-1]['occurrence']=10
    elif bad=='missing_hit': del es[-2]
    elif bad=='wrong_command': h['command_buff_id']=106509062
    elif bad=='state_inside': es[-2]=ev(8,'ally_stability_state',recipient_id=2,before=10,after=7,cap=20)
    with pytest.raises(ValueError): run(es,0)


def test_stability_external_and_mismatch():
    es=stability_case(after=6)+[ev(10,'ally_stability_state',recipient_id=2,before=6,after=10,cap=20),start(11,action=2)]
    es.extend([dict(es[7],occurrence=12,enemy_action_id=2,before=10,after=7),ev(13,'enemy_action_end',action_id=2,outcome='executed')])
    out=run(es,0)
    assert out['observations'][7]['ally_stability']['key_signed_error']==1
    assert out['ally_stability_ledger']['recipients'][2]['current']==7
    summary=repeated([trial(1,es),trial(2,stability_case(before=1))])
    assert len(summary['ally_stability_samples'])==3
    assert not summary['ally_stability_samples'][-1]['distinguishable']
    assert not summary['stability_samples']
    group,=summary['ally_stability_cohorts']
    assert group['sample_count']==3 and group['run_count']==2
    assert group['distinguishable_count']==2
    assert group['exact_baseline_mae']==group['exact_key_mae']=='1/3'
    assert summary['runs'][0]['ally_stability_count']==2


def test_both_allies_independent():
    es=stability_case()
    es.insert(6,ev(7,'ally_stability_state',recipient_id=1,before=None,after=12,cap=20))
    for e in es[7:]: e['occurrence']+=1
    es.extend([start(11,action=2,target=1),dict(es[-2],occurrence=12,enemy_action_id=2,recipient_id=1,
               before=12,after=9,shield_instance_id=21),ev(13,'enemy_action_end',action_id=2,outcome='executed')])
    states=run(es,0)['ally_stability_ledger']['recipients']
    assert states[1]['current']==9 and states[2]['current']==7


def test_cancelled_without_incoming_hit():
    es=stability_case()
    del es[-2]
    es[-1]['outcome']='cancelled'
    assert run(es,0)['ally_stability_ledger']['recipients'][2]['current']==10
