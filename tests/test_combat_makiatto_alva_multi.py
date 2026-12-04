"""RC292: one cast, distinct targets, isolated conversion scopes."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_makiatto_alva_ultimate import scenario
from test_combat_makiatto_variant import run
from test_combat_makiatto_trials import trial, run as repeated
from test_combat_makiatto_targets import state, values


def multi(rank, mode='per_target', count=2, points=4, ally=3, *, capped=False):
    es = scenario(rank, points, ally, raw=points-1)
    e = es.pop()
    receipt = e['receipt']
    header = {k: receipt[k] for k in ('skill_id','provider_id','points_before','points_after','spent_points',
                                      'isolated_spend_observed','raw_potential_operand','panel')}
    cap = 3000 if rank == 6 else 2000
    old = cap-1 if capped else 1000
    if rank >= 4:
        for row in es:
            if row['event'] == 'alva_shield_state':
                row['after'] = old
    hits = []
    for i in range(count):
        hit = {k: deepcopy(v) for k,v in receipt.items() if k not in header}
        hit['target_id'] = 91+i
        hit['target_after'] = values(200,0,max(0,10-points))
        hit['shield_instances_after'] = []
        hit['conversions'] = []
        if rank >= 4 and mode == 'per_target':
            for c in receipt['conversions']:
                hit['conversions'].append(dict(c,before=min(cap,old+200*i),after=min(cap,old+200*(i+1))))
            hit['shield_instances_after'] = deepcopy(e['shield_instances_after'])
        if i:
            es.append(state(len(es)+1,91+i,values(700,100,10)))
        hits.append(hit)
    aggregate = [dict(c,before=old,after=min(cap,old+200*count)) for c in receipt['conversions']] if mode=='cast_total' else []
    es.append(dict(event='alva_ultimate_multi',occurrence=len(es)+1,provider_rank=rank,provider_hp=1000,
        cast=header,hits=hits,conversion_mode=mode,aggregate_conversions=aggregate,
        aggregate_shield_instances_after=deepcopy(e['shield_instances_after']) if aggregate else [],ally_gain=e['ally_gain']))
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('mode',['per_target','cast_total'])
@pytest.mark.parametrize('count',[2,3,5])
@pytest.mark.parametrize('points',[1,4,12])
@pytest.mark.parametrize('capped',[False,True])
def test_multi_cast(rank,mode,count,points,capped):
    es = multi(rank,mode,count,points,capped=capped)
    saved = deepcopy(es)
    out = run(es,6,points=3)
    row = out['observations'][-1]['ultimate_multi']
    resource = out['alva_bridge']['resource']
    assert resource['current_points'] == 0 and resource['cast_occurrences'] == resource['multi_cast_occurrences'] == [es[-1]['occurrence']]
    assert out['vitals']['current_points'] == 3+(rank>=2)
    assert row['hit_count'] == count and row['spent_points'] == points
    assert row['nominal_other_ice_ally_gain'] == (rank>=2)
    assert all('nominal_other_ice_ally_gain' not in h['ultimate'] for h in row['hits'])
    assert Fraction(row['total_observed_offered']) == 1000*count and row['total_applied'] == 600*count
    assert all(out['target_ledger']['targets'][91+i] == values(200,0,max(0,10-points)) for i in range(count))
    assert [h['hit_index'] for h in row['hits']] == list(range(1,count+1))
    if rank>=4:
        cap=3000 if rank==6 else 2000
        expected = min(cap,(cap-1 if capped else 1000)+200*count)
        assert Fraction(out['alva_bridge']['provider_shield']['amount']) == expected
        assert Fraction(out['alva_bridge']['recipient_shield']['amount']) == expected
    assert es == saved and not out['damage_scoring'] and not row['conversion_order_confirmed']


@pytest.mark.parametrize('mode',['per_target','cast_total'])
@pytest.mark.parametrize('bad',['duplicate','ally','missing_state','dead','loss','distance','spend','extra_spend','mode','mixed','missing_instance','stale_shield','attack_mismatch','gain_recipient','second_cast','outer_after','zero_hits','one_hit','too_many_hits','bad_critical','raw_bool'])
def test_multi_rejects_invalid(mode,bad):
    es=multi(6,mode)
    e=es[-1]
    hits=e['hits']
    if bad=='duplicate': hits[1]['target_id']=91
    elif bad=='ally': hits[1]['target_id']=2
    elif bad=='missing_state': es.pop(-2)
    elif bad=='dead': es[-2]['after']['hp']=0
    elif bad=='loss': hits[1]['target_after']['hp']=201
    elif bad=='distance': hits[1]['distance']=9
    elif bad=='spend': e['cast']['spent_points']=3
    elif bad=='extra_spend': hits[1]['spent_points']=4
    elif bad=='mode': e['conversion_mode']='unknown'
    elif bad=='mixed':
        if mode=='per_target': e['aggregate_conversions']=deepcopy(hits[0]['conversions'])
        else: hits[0]['conversions']=deepcopy(e['aggregate_conversions'])
    elif bad=='missing_instance':
        (hits[1]['shield_instances_after'] if mode=='per_target' else e['aggregate_shield_instances_after']).pop()
    elif bad=='stale_shield':
        (hits[1]['conversions'] if mode=='per_target' else e['aggregate_conversions'])[0]['before']=999
    elif bad=='attack_mismatch':
        if mode=='per_target':
            for c in hits[1]['conversions']: c['initial_attack']=1100
        else: e['aggregate_conversions'][1]['initial_attack']=1100
    elif bad=='gain_recipient': e['ally_gain']['recipient_id']=1
    elif bad=='second_cast': es.append(dict(deepcopy(e),occurrence=e['occurrence']+1))
    elif bad=='outer_after': e['target_after']=values(200,0,6)
    elif bad=='zero_hits': e['hits']=[]
    elif bad=='one_hit': e['hits']=hits[:1]
    elif bad=='too_many_hits': e['hits']=hits*33
    elif bad=='bad_critical': hits[1]['damage']['critical_observed']=1
    elif bad=='raw_bool': e['cast']['raw_potential_operand']=True
    with pytest.raises(ValueError): run(es,6,points=3)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('mode',['per_target','cast_total'])
def test_multi_trials(rank,mode):
    r=trial(1,multi(rank,mode,3))
    r['state']['vitals']=dict(point_cap=6,initial_points=3,initial_shield=0,shield_effect_observed=False)
    result=repeated([r])
    assert result['runs'][0]['damage_count']==result['runs'][0]['stability_count']==3
    assert [s['hit_index'] for s in result['damage_samples']]==[1,2,3]
    assert [s['target_id'] for s in result['stability_samples']]==[91,92,93]
    group=result['damage_cohorts'][0]
    assert group['sample_count']==3 and group['run_count']==1
    assert [s['hit_index'] for s in group['samples']]==[1,2,3]
    assert len(result['shield_cohorts'])==(2 if rank>=4 else 0)
    for group in result['shield_cohorts']:
        assert group['conversion_scope']==mode
        assert group['sample_count']==(3 if mode=='per_target' else 1)
        assert group['all_samples_exact_candidates']==['base_offered']


def test_mixed_conversion_cohorts_are_not_combined():
    runs=[]
    for i, mode in enumerate(('per_target','cast_total'),1):
        r=trial(i,multi(6,mode))
        r['state']['vitals']=dict(point_cap=6,initial_points=3,initial_shield=0,shield_effect_observed=False)
        runs.append(r)
    result=repeated(runs)
    assert len(result['shield_cohorts'])==4
    assert {g['conversion_scope'] for g in result['shield_cohorts']}=={'per_target','cast_total'}
    assert result['damage_cohorts'][0]['run_count']==2


def test_multi_distinct_critical_and_stability():
    es=multi(6,'cast_total')
    es[-1]['hits'][1]['damage']['critical_observed']=None
    es[-2]['after']['stability']=0
    es[-1]['hits'][1]['target_after']['stability']=0
    r=trial(1,es)
    r['state']['vitals']=dict(point_cap=6,initial_points=3,initial_shield=0,shield_effect_observed=False)
    result=repeated([r])
    assert [s['status'] for s in result['damage_samples']]==['comparable','unknown_critical']
    assert [s['gauge_state'] for s in result['damage_samples']]==['positive','zero']
    assert result['stability_samples'][1]['status']=='zero_gauge'


@pytest.mark.parametrize('mode',['per_target','cast_total'])
def test_multi_distinct_damage_totals(mode):
    es=multi(6,mode)
    e=es[-1]
    h=e['hits'][1]
    h['damage'].update(damage_offered='1250.5',hp_lost=250,shield_consumed=50,critical_observed=True)
    h['target_after']=values(450,50,8)
    if mode=='cast_total':
        for c in e['aggregate_conversions']:
            c['after']='1450.1'
    else:
        for c in h['conversions']:
            c['after']='1450.1'
    out=run(es,6,points=3)
    m=out['observations'][-1]['ultimate_multi']
    assert Fraction(m['total_observed_offered'])==Fraction('2250.5') and m['total_applied']==900
    assert out['target_ledger']['targets'][92]==values(450,50,8)
    comparison=(m['conversions'] if mode=='cast_total' else m['hits'][1]['ultimate']['conversions'])[0]['comparison']
    assert comparison['candidates']['offered']['exact_match'] and not comparison['candidates']['applied']['exact_match']


@pytest.mark.parametrize('mode',['per_target','cast_total'])
def test_multi_followup_chain(mode):
    from test_combat_makiatto_chain import occupancy, hit
    from test_combat_makiatto_vitals import chain_cast
    from test_combat_makiatto_sequence import receipt
    from test_combat_makiatto_ice import buff
    from test_combat_makiatto_alva_chain import snapshot
    es=multi(6,mode)
    n=es[-1]['occurrence']
    es += [receipt(n+1,'ice','state_observed',target_id=91,buffs=[buff(330101)]),
           chain_cast(n+2,0,4,1),occupancy(n+3),hit(n+4,0)]
    h=es[-1]
    h.update(target_after=values(100,0,6))
    h['alva_support_snapshot']=snapshot(h,6,amount=1400,stacks=1)
    h['alva_support_snapshot']['shield_instances'][0]['instance_id']=12
    out=run(es,0,variant=False,points=3)
    assert out['vitals']['current_points']==1 and out['target_ledger']['targets'][91]['hp']==100
    h['alva_support_snapshot']['shield_instances'][0]['amount']=1200
    with pytest.raises(ValueError): run(es,0,variant=False,points=3)
