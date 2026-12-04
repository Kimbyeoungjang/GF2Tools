"""Repeated conversion and stability observations, with exact arithmetic."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_alva_targets import dual_case
from test_combat_makiatto_targets import mixed


def trial(rid, events):
    return dict(run_id=rid,state=dict(owner_id=2,key_ids=[921034,92103401],events=events))


def run(runs, rank=6):
    return resolve_doll_mechanics(revision='1216453',doll_id=1034,rank=rank,
        mechanic='makiatto_repeated_observations',state=dict(runs=runs))['result']


def enhanced(rank, *, capped=False, mismatch=False, reverse=False):
    es=dual_case(rank,reverse=reverse)
    row=next(e for e in es if e['event']=='alva_shield_conversion' and e['recipient_id']==2)
    source=es[2]
    cap=3000 if rank==6 else 2000
    old=cap-1 if capped else 100
    source['after']=old
    row['before']=old
    rate=Fraction(3 if rank>=4 else 2,10)
    row['after']=old+int(min(cap-old,1000*rate*Fraction(27,10)))+int(mismatch)
    row['enhancement_observation']=dict(command_buff_ids=[106508024,106509083],activation_observed=True)
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.parametrize('mismatch',[False,True])
def test_repeated_conversion(rank,reverse,mismatch):
    trials=[trial(1,enhanced(rank,reverse=reverse,mismatch=mismatch)),trial(2,enhanced(rank,capped=True,reverse=not reverse))]
    before=deepcopy(trials)
    out=run(trials,rank)
    group=next(g for g in out['shield_cohorts'] if g['recipient_role']=='ally')
    assert group['sample_count']==group['run_count']==2
    assert group['informative_count']==group['nondiscriminating_count']==1
    assert group['command_buff_ids']==[106508024,106509083]
    name='enhanced_offered_multiplicative'
    assert group['all_samples_exact_candidates']==([] if mismatch else [name])
    assert group['status']==('no_consistent_candidate' if mismatch else 'single_consistent_candidate')
    assert Fraction(group['metrics'][name]['exact_mean_absolute_error'])==Fraction(int(mismatch),2)
    assert Fraction(group['metrics'][name]['exact_informative_mean_absolute_error'])==int(mismatch)
    assert len(out['shield_cohorts'])==2 and trials==before
    assert not out['calibrated'] and not out['damage_scoring']


@pytest.mark.parametrize('rank',range(7))
def test_no_discrimination(rank):
    result=run([trial(1,enhanced(rank,capped=True))],rank)
    group=next(g for g in result['shield_cohorts'] if g['recipient_role']=='ally')
    assert group['status']=='ambiguous' and len(group['all_samples_exact_candidates'])==6
    assert group['informative_count']==0
    assert all(v['exact_informative_mean_absolute_error'] is None for v in group['metrics'].values())


def test_cohorts_are_separate():
    es=enhanced(6); es2=enhanced(6); es2[7]['enhancement_observation']['command_buff_ids'].reverse()
    out=run([trial(1,es),trial(2,es2),trial(3,dual_case(6)),trial(4,dual_case(4))])
    assert len(out['shield_cohorts'])==5
    enhanced_group=next(g for g in out['shield_cohorts'] if g['command_buff_ids'])
    assert enhanced_group['sample_count']==2
    assert {g['provider_rank'] for g in out['shield_cohorts']}=={4,6}


@pytest.mark.parametrize('before,after,status,error',[(10,6,'exact_match',0),(10,7,'mismatch',-1),
    (2,0,'exact_match',0),(0,0,'zero_gauge',0),(4,5,'net_recovery',-5)])
def test_stability(before,after,status,error):
    es=mixed()
    es[1]['after']['stability']=before
    by={e['occurrence']:e for e in es}
    by[8]['target_after']['stability']=after
    out=run([trial(1,es)])
    sample=out['stability_samples'][0]
    assert sample['nominal_argument']==4 and sample['status']==status and sample['signed_error']==error
    assert out['stability_samples'][1]['nominal_argument']==2
    assert out['stability_comparable_count']==sum(s['status'] in ('exact_match','mismatch') for s in out['stability_samples'])
    assert not out['stability_formula_confirmed']


@pytest.mark.parametrize('bad',['duplicate','empty','too_many','bool_id','extra','open_action','no_samples','invalid_state'])
def test_invalid(bad):
    r=trial(1,dual_case(6)); runs=[r]
    if bad=='duplicate': runs.append(deepcopy(r))
    elif bad=='empty': runs=[]
    elif bad=='too_many': runs=[trial(i+1,dual_case(6)) for i in range(33)]
    elif bad=='bool_id': r['run_id']=True
    elif bad=='extra': r['extra']=1
    elif bad=='open_action': r['state']['events'].pop()
    elif bad=='no_samples': r['state']['events']=r['state']['events'][:1]
    elif bad=='invalid_state': r['state']['events'][6]['before']=1
    with pytest.raises(ValueError): run(runs)


def test_missed_attack_excluded():
    from test_combat_makiatto_sequence import scenario, ev
    from test_combat_makiatto_targets import state, values
    es=scenario(4)[:6]
    for e in es[1:]:
        e['occurrence']+=1
    es.insert(1,state(2,91,values(1500,200,10)))
    es[-1].update(ambush_occurrence=6,hit_observed=False,target_after=values(1500,200,10))
    es.append(ev(8,'enemy_action_end',action_id=1,outcome='executed'))
    out=run([trial(1,es)],4)
    assert out['stability_samples'][0]['status']=='missed'
    assert out['stability_comparable_count']==0
    assert out['exact_stability_mean_absolute_error'] is None


def test_stability_by_event_and_repeated_errors():
    a=mixed(); b=mixed()
    b[1]['after']['stability']=11
    out=run([trial(1,a),trial(2,b)])
    assert out['stability_by_event']['alva_counter_damage']['exact_mean_absolute_error']=='1/2'
    assert out['stability_by_event']['ambush_hit_confirmed']['exact_mean_absolute_error']=='4'
    assert out['exact_stability_mean_absolute_error']=='9/4'
