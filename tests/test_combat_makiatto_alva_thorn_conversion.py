"""RC294 observed thorn conversion, absorption and follow-up."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_makiatto_alva_echo import events, direct
from test_combat_makiatto_variant import run
from test_combat_makiatto_targets import state, values


def scenario(rank=6, hp=700, attack=100, shield=100):
    es=events(rank,count=0)
    es.append(state(4,91,values(hp,shield,10)))
    amount=min(hp-1,attack*5)
    es.append(dict(event='alva_thorn_convert',occurrence=5,summon_instance_id=101,target_id=91,distance=4,
        provider_attack=attack,shield_instance_id=201,converted_hp=amount,special_shield_absent_observed=True,before_attack_observed=True))
    return es


def complete(rank=6):
    es=scenario(rank)
    p=direct(rank)
    p['damage']=dict(damage_offered=500,hp_lost=0,shield_consumed=500,critical_observed=False)
    es.append(dict(event='alva_direct_attack',occurrence=6,provider_rank=rank,provider_hp=1000,receipt=p,target_after=values(200,100,8)))
    es.append(dict(event='alva_thorn_absorb',occurrence=7,summon_instance_id=101,shield_instance_id=201,hit_occurrence=6,target_id=91,absorbed=500))
    es.append(dict(event='alva_thorn_break_attack',occurrence=8,summon_instance_id=101,shield_instance_id=201,target_id=91,
        summon_distance=4,provider_distance=8,provider_hp=1000,raw_count_operand=1,
        damage=dict(damage_offered=300,hp_lost=100,shield_consumed=100,critical_observed=None),target_after=values(100,0,8)))
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('hp',[1,2,499,500,501,700,10000])
@pytest.mark.parametrize('attack',[1,100,300])
def test_conversion(rank,hp,attack):
    es=scenario(rank,hp,attack)
    saved=deepcopy(es)
    out=run(es,6,points=3)
    amount=min(hp-1,attack*5)
    assert out['target_ledger']['targets'][91]==values(hp-amount,100+amount,10)
    assert out['observations'][-1]['thorn']['exact_nominal_conversion']==str(amount)
    assert not out['observations'][-1]['thorn']['counts_as_damage'] and es==saved


@pytest.mark.parametrize('rank',range(7))
def test_break(rank):
    out=run(complete(rank),6,points=3)
    row=out['observations'][-1]['thorn']
    assert row['exact_displayed_base']==str(300 if rank>=5 else 200)
    assert row['exact_raw_base']==str(Fraction(row['exact_displayed_base'])*2)
    assert row['skill_id']==(106507331 if rank>=5 else 106507311)
    assert out['target_ledger']['targets'][91]==values(100,0,8)
    assert out['alva_bridge']['thorn_ledger']['shields'][201]['followup_used']


@pytest.mark.parametrize('bad',['distance','absent','before','amount','duplicate','missing_absorb','wrong_ref','wrong_target','over_absorb','under_absorb','out_of_range','dead_provider','wrong_instance','second_attack','removed','external'])
def test_invalid(bad):
    es=complete()
    if bad=='distance': es[4]['distance']=5
    elif bad=='absent': es[4]['special_shield_absent_observed']=False
    elif bad=='before': es[4]['before_attack_observed']=False
    elif bad=='amount': es[4]['converted_hp']=700
    elif bad=='duplicate': es.insert(5,dict(es[4],occurrence=6)); es=es[:6]
    elif bad=='missing_absorb': es.pop(6)
    elif bad=='wrong_ref': es[6]['hit_occurrence']=5
    elif bad=='wrong_target': es[6]['target_id']=92
    elif bad=='over_absorb': es[6]['absorbed']=501
    elif bad=='under_absorb': es[6]['absorbed']=399
    elif bad=='out_of_range': es[7]['provider_distance']=9
    elif bad=='dead_provider': es[7]['provider_hp']=0
    elif bad=='wrong_instance': es[7]['summon_instance_id']=102
    elif bad=='second_attack': es.append(dict(es[-1],occurrence=9))
    elif bad=='removed': es.insert(7,dict(event='alva_thorn_remove',occurrence=8,summon_instance_id=101,reason='removed')); es[-1]['occurrence']=9
    elif bad=='external': es=es[:5]+[dict(event='target_state',occurrence=6,target_id=91,before=values(200,600,10),after=values(200,0,10))]
    with pytest.raises(ValueError): run(es,6,points=3)


@pytest.mark.parametrize('rank',range(1,7))
@pytest.mark.parametrize('raw',[True,False])
def test_callback(rank,raw):
    es=events(rank,count=0)
    es.append(dict(event='alva_echo_callback',occurrence=4,summon_instance_id=101,cast_occurrence=3,
                   buff_id=10650501 if raw or rank<4 else 10650502,nominal_duration=3,observed_active=True))
    out=run(es,6,points=3)['observations'][-1]['thorn']
    assert out['raw_callback_buff_id']==10650501 and not out['runtime_binding_confirmed']


def test_replacement():
    es=events(6,count=0)
    new=deepcopy(es[-1]); new['receipt'].update(points_before=6,spent_points=6)
    new['receipt']['summon']['instance_id']=102
    new['occurrence']=5
    with pytest.raises(ValueError): run(es+[new],6,points=3)
    es.append(dict(event='alva_thorn_remove',occurrence=4,summon_instance_id=101,reason='replaced'))
    out=run(es+[new],6,points=3)['alva_bridge']['thorn_ledger']
    assert out['active_instance_id']==102 and out['summons'][101]['reason']=='replaced'
