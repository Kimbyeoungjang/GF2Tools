"""Alva key stack continuity and explicit leap projections."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_makiatto_alva_cycle import initial, cast
from test_combat_makiatto_alva_echo import direct, echo
from test_combat_makiatto_sequence import ev, run, receipt
from test_combat_makiatto_targets import state, values
from test_combat_makiatto_alva_chain import snapshot, FIELD
from test_combat_makiatto_chain import hit, occupancy
from test_combat_makiatto_ice import buff
from test_combat_makiatto_alva_thorn_conversion import complete
from test_combat_makiatto_trials import trial, run as repeated
from test_combat_pro_alva_ultimate import ultimate

KEY = 'alva_attack_key_projection'


def grant(n, rank, ref=4, before=0, after=3):
    return ev(n,'alva_attack_key_gain',provider_id=1,provider_rank=rank,cast_occurrence=ref,
              buff_id=106509041,before=before,after=after,isolated_observed=True)


def proof(stacks):
    return dict(buff_id=106509041,stacks=stacks,confirmed_pre_effect_inputs=True,already_applied_buff_ids=[])


def direct_case(rank, stacks=3, normal=False):
    return initial(rank,4,3,keys=(206504,))+[cast(4,rank,4,3,0),grant(5,rank,after=stacks),
        state(6,91,values(700,100,10)),ev(7,'alva_direct_attack',provider_rank=rank,provider_hp=1000,
        receipt=direct(rank,normal=normal),target_after=values(200,0,8),**{KEY:proof(stacks)})]


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',[0,1,3])
@pytest.mark.parametrize('normal',[False,True])
def test_attack_projection(rank,stacks,normal):
    es=direct_case(rank,stacks,normal); saved=deepcopy(es)
    out=run(es,0); result=out['observations'][-1]['attack']
    attack=1000*(1+Fraction(3*stacks,100)); coeff=Fraction(4,5) if normal else 1
    assert result['models']['displayed_spend']['damage']['normal_hit']==ceil(attack*attack/(attack+1000)*coeff)
    assert result[KEY]['baseline_models']['displayed_spend']['damage']['normal_hit']==(400 if normal else 500)
    assert out['alva_bridge']['cycle']['attack_stacks']==stacks and es==saved
    assert out['observations'][4]['alva_cycle']['observed_minus_nominal']==stacks-3


@pytest.mark.parametrize('rank',range(7))
def test_accumulation(rank):
    es=initial(rank,4,6,keys=(206504,))+[cast(4,rank,4,6,3),grant(5,rank),
        ev(6,'alva_thorn_remove',summon_instance_id=101,reason='removed')]
    es.append(ev(7,'alva_resource_state',provider_id=1,provider_rank=rank,point_cap=12,before=6 if rank else 0,after=4))
    second=cast(8,rank,4,3,0); second['receipt']['summon']['instance_id']=102
    es.extend([second,grant(9,rank,ref=8,before=3,after=6)])
    out=run(es,0); assert out['alva_bridge']['cycle']['attack_stacks']==6


@pytest.mark.parametrize('bad',['no_key','no_consumption','stale','duplicate','before','cap','buff','wrong_rank','wrong_provider','unisolated','wrong_stack','included','not_pre','unknown_kind','bool'])
def test_reject(bad):
    es=direct_case(6)
    if bad=='no_key': es[2]['key_ids']=[]
    elif bad=='no_consumption': es[2]['stacks']=2; es[3]=cast(4,6,4,2,2)
    elif bad=='stale': es[4]['cast_occurrence']=3
    elif bad=='duplicate': es=es[:5]+[dict(es[4],occurrence=6)]
    elif bad=='before': es[4]['before']=1
    elif bad=='cap': es[4]['after']=7
    elif bad=='buff': es[4]['buff_id']=10650904
    elif bad=='wrong_rank': es[4]['provider_rank']=5
    elif bad=='wrong_provider': es[4]['provider_id']=3
    elif bad=='unisolated': es[4]['isolated_observed']=False
    elif bad=='wrong_stack': es[-1][KEY]['stacks']=2
    elif bad=='included': es[-1][KEY]['already_applied_buff_ids']=[106509041]
    elif bad=='not_pre': es[-1][KEY]['confirmed_pre_effect_inputs']=False
    elif bad=='unknown_kind': es[-1]['event']='turn_start'
    elif bad=='bool': es[-1][KEY]['stacks']=True
    with pytest.raises(ValueError): run(es,0)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('kind',['echo','ultimate'])
def test_cast_projection(rank,kind):
    es=initial(rank,4,3,keys=(206504,))+[cast(4,rank,4,3,0),grant(5,rank),ev(6,'alva_thorn_remove',summon_instance_id=101,reason='removed'),
        ev(7,'alva_resource_state',provider_id=1,provider_rank=rank,point_cap=12,before=6 if rank else 0,after=4),state(8,91,values(700,100,10))]
    if kind=='echo':
        p=echo(rank,4,0,count=1); p['summon']['instance_id']=102
        es.append(ev(9,'alva_echo',provider_rank=rank,provider_hp=1000,receipt=p,target_afters=[dict(target_id=91,after=values(200,0,6))],**{KEY:proof(3)}))
    else:
        p=ultimate(rank,4,3,False)
        es.append(ev(9,'alva_ultimate',provider_rank=rank,provider_hp=1000,receipt=p,single_target_observed=True,shield_instances_after=[],ally_gain=None,target_after=values(200,0,6),**{KEY:proof(3)}))
    row=run(es,0)['observations'][-1]; h=row['echo']['hits'][0]['attack'] if kind=='echo' else row['ultimate']
    for label,m in h['models'].items():
        assert m['damage']['normal_hit']>h[KEY]['baseline_models'][label]['damage']['normal_hit']


def leap_case(rank):
    es=initial(rank,4,0,keys=(921065,))+[receipt(4,'ice','state_observed',target_id=91,buffs=[buff(330101)]),occupancy(5),hit(6,0)]
    h=es[-1]; h[FIELD]=snapshot(h,rank,amount=1500,stacks=3,target=False,vulnerability=None)
    h[FIELD]['effect']['shield_stacks']['key_count']=1
    h[FIELD]['leap_defense']=dict(command_buff_id=1065080827,active_observed=True)
    return es


@pytest.mark.parametrize('rank',range(7))
def test_leap_defense(rank):
    es=leap_case(rank); out=run(es,0)['observations'][-1]['chain_hit']['alva_ally_ice_projection']
    legacy=deepcopy(es); del legacy[-1][FIELD]['leap_defense']
    before=run(legacy,0)['observations'][-1]['chain_hit']['alva_ally_ice_projection']
    assert out['after']['normal_hit']>before['after']['normal_hit'] and out['before']==before['before']
    assert out['leap_defense']['defense_ignore_permille']==150


@pytest.mark.parametrize('bad',['key','command','inactive','overlap','count','shield'])
def test_leap_reject(bad):
    es=leap_case(6); s=es[-1][FIELD]
    if bad=='key': es[2]['key_ids']=[]
    elif bad=='command': s['leap_defense']['command_buff_id']=106509083
    elif bad=='inactive': s['leap_defense']['active_observed']=False
    elif bad=='overlap': s['already_applied_buff_ids']=[1065080827]
    elif bad=='count': s['effect']['shield_stacks']['key_count']=0
    elif bad=='shield': s['shield_instances']=[]
    with pytest.raises(ValueError): run(es,0)


@pytest.mark.parametrize('rank',range(7))
def test_thorn_leap(rank):
    es=complete(rank)
    es.insert(2,initial(rank,4,3,keys=(921065,))[2])
    for e in es[3:]:
        e['occurrence']+=1
        if 'hit_occurrence' in e: e['hit_occurrence']+=1
    es[-1]['leap_key_active_observed']=True
    row=run(es,0)['observations'][-1]['thorn']; expected=600 if rank>=5 else 400
    assert row['leap_key_candidate']['exact_displayed_base']==str(expected)
    assert row['exact_raw_base']==str(expected)
    out=repeated([trial(1,es)]); assert out['thorn_base_samples'][0]['candidates']['leap_displayed_base']['exact_prediction']==str(expected)
    assert out['thorn_base_cohorts'][0]['leap_key_observed']


def test_repeat_groups():
    es=direct_case(6,3); es2=direct_case(6,1)
    out=repeated([trial(1,es),trial(2,es2)])
    assert {g['alva_attack_key_stacks'] for g in out['damage_cohorts']}=={1,3}
    assert all('without_attack_key_displayed_spend' in s['predictions'] for s in out['damage_samples'])


def test_repeat_key_gain_only():
    es=direct_case(6)[:5]
    out=repeated([trial(1,es)])
    assert out['alva_attack_key_samples'][0]['after']==3
    assert out['runs'][0]['damage_count']==0


@pytest.mark.parametrize('rank',range(1,7))
def test_callback_over_three(rank):
    es=initial(rank,4,5)+[cast(4,rank,4,5,2),ev(5,'alva_echo_callback',summon_instance_id=101,cast_occurrence=4,
        buff_id=10650501,nominal_duration=3,observed_active=True)]
    assert run(es,0)['observations'][-1]['thorn']['observed_buff_id']==10650501


@pytest.mark.parametrize('key',[False,True])
def test_shield_key_binding(key):
    es=initial(6,4,0,keys=(921065,) if key else ())+[state(4,91,values(700,100,10)),
        ev(5,'alva_shield_state',provider_id=1,provider_rank=6,recipient_id=2,before=None,after=1000,instance_id=1)]
    p=ultimate(6,4,3,False)
    p['conversions']=[dict(recipient_id=2,shield_buff_id=10650803,initial_attack=1000,before=1000,after=1360,
        isolated_conversion_observed=True,enhancement_observation=dict(command_buff_ids=[106509083],activation_observed=True))]
    es.append(ev(6,'alva_ultimate',provider_rank=6,provider_hp=1000,receipt=p,single_target_observed=True,
                  shield_instances_after=[dict(recipient_id=2,instance_id=1)],ally_gain=None,target_after=values(200,0,6)))
    if not key:
        with pytest.raises(ValueError): run(es,0)
    else:
        out=run(es,0)['observations'][-1]['ultimate']['conversions'][0]['comparison']['enhancement_comparison']
        assert out['rates_permille']==[800]
