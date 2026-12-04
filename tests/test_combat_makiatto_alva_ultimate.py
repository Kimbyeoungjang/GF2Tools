"""Single-target ultimate cross-ledger continuity and repeated comparison."""
from copy import deepcopy
import pytest
from test_combat_pro_alva_ultimate import ultimate
from test_combat_makiatto_variant import run
from test_combat_makiatto_sequence import ev
from test_combat_makiatto_targets import state, values
from test_combat_makiatto_trials import trial, run as repeated
from gfl2tool.services.doll_combat.support_alva import SHIELD_EFFECT_BY_RANK


def scenario(rank, points=4, ally=3, *, critical=False, raw=3, conversion=True):
    p = ultimate(rank, points, raw, critical)
    es = [ev(1,'turn_start',turn=1), state(2,91,values(700,100,10)),
          ev(3,'alva_resource_state',provider_id=1,provider_rank=rank,point_cap=12,before=None,after=points)]
    instances = []
    if rank >= 4 and conversion:
        for rid in (1,2):
            es.append(ev(len(es)+1,'alva_shield_state',provider_id=1,provider_rank=rank,recipient_id=rid,before=None,after=1000,instance_id=rid+10))
            p['conversions'].append(dict(recipient_id=rid,shield_buff_id=SHIELD_EFFECT_BY_RANK[rank][0],initial_attack=1000,
                before=1000,after=1200,isolated_conversion_observed=True))
            instances.append(dict(recipient_id=rid,instance_id=rid+10))
    gain = dict(recipient_id=2,points_before=ally,points_after=min(6,ally+1),isolated_gain_observed=True) if rank>=2 else None
    es.append(ev(len(es)+1,'alva_ultimate',provider_rank=rank,provider_hp=1000,receipt=p,single_target_observed=True,
        shield_instances_after=instances,ally_gain=gain,target_after=values(200,0,max(0,10-points))))
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[1,4,12])
@pytest.mark.parametrize('ally',[0,3,6])
@pytest.mark.parametrize('critical',[False,True,None])
def test_ultimate_bridge(rank,points,ally,critical):
    es=scenario(rank,points,ally,critical=critical,raw=points-1)
    saved=deepcopy(es)
    out=run(es,6,points=ally)
    row=out['observations'][-1]
    assert out['alva_bridge']['resource']['current_points']==0
    assert out['alva_bridge']['resource']['cast_occurrences']==[es[-1]['occurrence']]
    assert out['vitals']['current_points']==min(6,ally+(rank>=2))
    assert row['target_receipt']['after']==values(200,0,max(0,10-points))
    assert row['target_receipt']['nominal_stability_damage']==points
    assert row['ultimate']['models']['displayed_spend']['damage']==row['ultimate']['models']['raw_operand']['damage']
    if rank>=4:
        assert out['alva_bridge']['provider_shield']['amount']==out['alva_bridge']['recipient_shield']['amount']=='1200'
    assert saved==es and not out['damage_scoring']


@pytest.mark.parametrize('bad',['provider','rank','provider_hp','target','points','resource_missing','resource_cap','resource_before','target_missing','target_after_missing','loss','multi','instances_missing','instance_duplicate','instance_wrong','shield_before','foreign_recipient','gain_recipient','gain_before','gain_decrease','gain_unisolated','gain_low_rank','vitals_missing','repeated_cast'])
def test_invalid_bridge(bad):
    rank=1 if bad=='gain_low_rank' else 6
    es=scenario(rank)
    e=es[-1]; p=e['receipt']
    if bad=='provider': p['provider_id']=5
    elif bad=='rank': e['provider_rank']=5
    elif bad=='provider_hp': e['provider_hp']=0
    elif bad=='target': p['target_id']=2
    elif bad=='points': p.update(points_before=3,spent_points=3)
    elif bad=='resource_missing': es.pop(2)
    elif bad=='resource_cap': es[2]['point_cap']=2
    elif bad=='resource_before': es[2]['before']=0
    elif bad=='target_missing': es.pop(1)
    elif bad=='target_after_missing': e.pop('target_after')
    elif bad=='loss': e['target_after']['hp']=201
    elif bad=='multi': e['single_target_observed']=False
    elif bad=='instances_missing': e['shield_instances_after'].pop()
    elif bad=='instance_duplicate': e['shield_instances_after'][1]['recipient_id']=1
    elif bad=='instance_wrong': e['shield_instances_after'][0]['instance_id']=999
    elif bad=='shield_before': p['conversions'][0]['before']=999
    elif bad=='foreign_recipient': p['conversions'][0]['recipient_id']=8
    elif bad=='gain_recipient': e['ally_gain']['recipient_id']=1
    elif bad=='gain_before': e['ally_gain']['points_before']=2
    elif bad=='gain_decrease': e['ally_gain']['points_after']=2
    elif bad=='gain_unisolated': e['ally_gain']['isolated_gain_observed']=False
    elif bad=='gain_low_rank': e['ally_gain']=dict(recipient_id=2,points_before=3,points_after=4,isolated_gain_observed=True)
    elif bad=='repeated_cast': es.append(dict(deepcopy(e),occurrence=e['occurrence']+1))
    with pytest.raises(ValueError):
        run(es,6,points=3,vitals=bad!='vitals_missing')


@pytest.mark.parametrize('rank',range(7))
def test_ultimate_repeated(rank):
    r=trial(1,scenario(rank,raw=4))
    r['state']['vitals']=dict(point_cap=6,initial_points=3,initial_shield=0,shield_effect_observed=False)
    out=repeated([r])
    d=out['damage_samples'][0]
    assert d['event']=='alva_ultimate' and d['predictions']['current']['exact_prediction']!=d['predictions']['raw_operand']['exact_prediction']
    assert out['stability_samples'][0]['nominal_argument']==4
    assert out['stability_samples'][0]['raw_operand_nominal']==5
    assert out['stability_samples'][0]['raw_operand_signed_error']==-1
    assert len(out['shield_cohorts'])==(2 if rank>=4 else 0)


def test_resource_recharge_and_followup():
    es=scenario(6,conversion=False)
    n=es[-1]['occurrence']
    es.extend([ev(n+1,'alva_resource_state',provider_id=1,provider_rank=6,point_cap=12,before=0,after=2),
               state(n+2,92,values(700,100,10))])
    second=deepcopy(es[n-1]); second.update(occurrence=n+3,target_after=values(200,0,8))
    second['receipt'].update(target_id=92,points_before=2,spent_points=2,raw_potential_operand=1)
    second['ally_gain'].update(points_before=4,points_after=5)
    es.append(second)
    out=run(es,6,points=3)
    assert out['alva_bridge']['resource']['cast_occurrences']==[n,n+3]
    assert out['vitals']['current_points']==5


@pytest.mark.parametrize('stale',[False,True])
def test_followup_chain_shield_and_points(stale):
    from test_combat_makiatto_chain import occupancy, hit
    from test_combat_makiatto_vitals import chain_cast
    from test_combat_makiatto_sequence import receipt
    from test_combat_makiatto_ice import buff
    from test_combat_makiatto_alva_chain import snapshot
    es=scenario(6)
    n=es[-1]['occurrence']
    es += [receipt(n+1,'ice','state_observed',target_id=91,buffs=[buff(330101)]),
           chain_cast(n+2,0,4,1),occupancy(n+3),hit(n+4,0)]
    h=es[-1]
    h.update(target_after=values(100,0,6))
    h['alva_support_snapshot']=snapshot(h,6,amount=1000 if stale else 1200,stacks=1)
    h['alva_support_snapshot']['shield_instances'][0]['instance_id']=12
    if stale:
        with pytest.raises(ValueError): run(es,0,variant=False,points=3)
    else:
        out=run(es,0,variant=False,points=3)
        assert out['vitals']['current_points']==1
        assert out['target_ledger']['targets'][91]['hp']==100
        assert out['observations'][-1]['chain_hit']['alva_ally_ice_projection']['damage_bonus_permille']>0


def test_distinct_ultimate_spend_cohorts():
    runs=[]
    for i, points in enumerate((2,4,4),1):
        r=trial(i,scenario(6,points,raw=points-1))
        r['state']['vitals']=dict(point_cap=6,initial_points=3,initial_shield=0,shield_effect_observed=False)
        runs.append(r)
    out=repeated(runs)
    assert [(g['spent_points'],g['run_count']) for g in out['damage_cohorts']]==[(2,1),(4,2)]
