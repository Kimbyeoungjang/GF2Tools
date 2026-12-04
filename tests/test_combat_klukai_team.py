"""Two-stage precision receipts and independent Klukai team comparisons."""
from copy import deepcopy

import pytest

from test_combat_klukai_acid import event
from test_combat_klukai_chain import target, dist, loss, hit
from test_combat_klukai_unified import fixture, run
from test_combat_klukai_key_cycle import obs
from test_combat_observed_team import report, run as team_run


def precision(rank=6, delta=0):
    return event(1,'precision_attack',source_id=77,skill_id=10520501 if rank<4 else 10520502,
                 target_id=91,cast_distance=8,attack='1000.125',primary=dict(observed_basis=None,**loss(1000,800-delta)),
                 candidates=[dist(91,0),dist(92,3),dist(93,4)],candidate_list_complete=True,
                 hits=[hit(91,800-delta,700-delta),hit(92,1000,900)],cooldown_before=3,cooldown_after=3,observed_gain=0)


def state(rank=6,delta=0):
    return dict(chain=dict(keys=[921052],passive_initial=dict(zeal=3,tusk_counter=0),
                           targets=[target(91,acid=3),target(92,acid=2),target(93)],events=[precision(rank,delta)]),
                initial_counter=0,initial_cooldown=3,events=[])


def scenario(s,rank=6):
    numbers=sorted(e['occurrence'] for e in s['events']+s['chain']['events'])
    return dict(rank=rank,provider_id=1,members=[dict(unit_id=1,doll_id=1052,rank=rank),dict(unit_id=2,doll_id=1047,rank=0)],
                state=s,event_turns=[dict(occurrence=n,turn=1) for n in numbers])


@pytest.mark.parametrize('rank',range(7))
def test_precision_rank(rank):
    s=state(rank)
    old=deepcopy(s)
    r=run(s,rank)['chain']
    d=r['events'][0]['detail']
    assert s==old and r['exact_own_observed_applied_total']=='400'
    assert [h['phase'] for h in d['observed_hits']]==['primary','secondary','secondary']
    assert d['primary']['exact_permille']==('800' if rank<4 else '1000')
    assert d['secondary_hits'][0]['exact_permille']==('600' if rank<4 else '750')
    assert d['secondary_hits'][1]['exact_permille']==('600' if rank<4 else '700')
    assert d['no_kill_acid_grant_candidate'] and d['gain_error']==0


@pytest.mark.parametrize('field,value',[('skill_id',10520501),('cast_distance',9),('cooldown_before',2),('target_id',99),('source_id',False)])
def test_invalid_precision(field,value):
    s=state()
    s['chain']['events'][0][field]=value
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('case',['hp','duplicate','missing_candidate','outside','dead','duplicate_source'])
def test_invalid_phase(case):
    s=state()
    e=s['chain']['events'][0]
    if case=='hp':
        e['hits'][0]['hp_before']=799
    elif case=='duplicate':
        e['hits'].append(deepcopy(e['hits'][0]))
    elif case=='missing_candidate':
        e['candidates'].pop()
    elif case=='outside':
        e['hits'].append(hit(93,1000,900))
    elif case=='dead':
        e['primary']['hp_after']=0
    else:
        s['chain']['events'].append(event(2,'direct_attack',source_id=77,skill_id=10520502,hits=[dict(target_id=93,**loss(1000,900))]))
    with pytest.raises(ValueError):
        run(s)


def test_precision_kill_cooldown():
    s=state()
    e=s['chain']['events'][0]
    e['primary']['hp_after']=0
    e['hits'].pop(0)
    e['cooldown_after']=2
    e['observed_gain']=2
    s['events']=[obs(2,'cooldown_observation',cooldown_before=2,cooldown_after=1)]
    r=run(s)
    assert r['final_cooldown']==1
    d=r['chain']['events'][0]['detail']
    assert d['nominal_gain']==2 and d['gain_error']==0 and d['cooldown_error']==0
    assert not d['no_kill_acid_grant_candidate']
    assert r['chain']['targets'][91]['acid_stacks']==0


def test_precision_source():
    s=state()
    s['chain']['events'] += [event(2,'zeal_gain',source_occurrence=1,zeal_after=4),event(3,'acid_grant',target_id=91,source_occurrence=1,stacks_after=5)]
    r=run(s)['chain']
    assert r['final_zeal']==4 and r['targets'][91]['acid_stacks']==5


def test_team_repeat():
    a=scenario(state())
    b=scenario(state(delta=10))
    c=scenario(state())
    c['state']['chain']['passive_initial']['zeal']=4
    out=report(team_run(a,1,mode='klukai'),team_run(b,2,mode='klukai'),team_run(c,3,mode='klukai'))
    assert len(out['path_cohorts'])==2
    group=out['path_cohorts'][0]
    assert group['run_ids']==[1,2] and group['applied_damage']['exact_mean']=='405'
    assert group['applied_damage_dispersion']['exact_sample_variance']=='50'
    r=out['runs'][0]
    assert r['total']['hits']['recorded_hit_count']==3 and r['by_unit'][2]['hits']['applied_damage']['exact_all_recorded'] is None
    assert r['total']['expectation_comparison']['matched_count']==0 and not r['full_squad_damage_confirmed']


def test_team_external_and_pending():
    s=fixture()
    s['chain']['events'].append(event(12,'external_loss',target_id=93,**loss(900,800)))
    out=report(team_run(scenario(s),mode='klukai'))
    r=out['runs'][0]
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1300'
    assert r['support_observations']['external_losses'][0]['exact_applied_damage']=='100'
    assert out['pending_run_ids']==[1] and out['path_cohorts']==[]


def test_team_incomplete_precision():
    s=state()
    s['chain']['events'][0]['hits'].pop()
    out=report(team_run(scenario(s),mode='klukai'))
    assert out['pending_run_ids']==[1] and not out['path_cohorts']


@pytest.mark.parametrize('case',['turn','order','missing','provider','rank','cross_turn'])
def test_team_invalid(case):
    s=scenario(fixture())
    if case=='turn':
        s['event_turns'][0]['turn']=2
    elif case=='order':
        s['event_turns'][1]['occurrence']=1
    elif case=='missing':
        s['event_turns'].pop()
    elif case=='provider':
        s['provider_id']=2
    elif case=='rank':
        s['rank']=5
    else:
        s['event_turns'][-1]['turn']=2
        s['event_turns'][-2]['turn']=2
        s['state']['events'][-1]['turn']=2
    with pytest.raises(ValueError):
        report(team_run(s,mode='klukai'))


def test_precision_pending_death():
    s=state()
    s['chain']['targets'][0]['toxic_active']=True
    e=s['chain']['events'][0]
    e['primary']['hp_after']=0
    e['hits'].pop(0)
    e['cooldown_after']=2
    e['observed_gain']=2
    out=report(team_run(scenario(s),mode='klukai'))
    assert out['pending_run_ids']==[1]
    assert out['runs'][0]['total']['applied_damage_including_transitions']['exact_all_recorded']=='1100'


def test_precision_cooldown_no_recast_collision():
    s=fixture()
    e=precision()
    e['occurrence']=2
    s['chain']['events']=[e]
    with pytest.raises(ValueError,match='재시전 권한'):
        run(s)


def test_complete_drift_and_missing_receipt():
    s=fixture()
    s['chain']['targets'][2]['toxic_active']=False
    # Forced burst now has a complete actual hit list for both in-range targets.
    b=s['chain']['events'][2]
    b['hits'].append(hit(92,680,670))
    s['chain']['events'][-1]['hits'][1]['hp_before']=670
    s['chain']['events'][-1]['hits'][1]['hp_after']=570
    out=report(team_run(scenario(s),mode='klukai'))
    assert out['pending_run_ids']==[] and len(out['path_cohorts'])==1
    s['chain']['events']=s['chain']['events'][:3]
    out=report(team_run(scenario(s),mode='klukai'))
    assert 'drift_damage_observation_incomplete' in out['runs'][0]['coverage_flags']
    assert out['pending_run_ids']==[1]
