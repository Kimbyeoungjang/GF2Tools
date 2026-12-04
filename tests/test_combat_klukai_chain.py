"""Explicit toxic propagation and chained lethal receipts."""
from copy import deepcopy

import pytest

from test_combat_klukai_acid import calc, event


def target(i,hp=1000,toxic=False,acid=0,shield=0):
    return dict(target_id=i,hp=hp,shield=shield,toxic_active=toxic,acid_stacks=acid)


def dist(i,d):
    return dict(target_id=i,distance=d)


def loss(before,after,shield_before=0,shield_after=0,offered=1000):
    return dict(hp_before=before,hp_after=after,shield_before=shield_before,shield_after=shield_after,damage_offered=offered)


def hit(i,before,after,**kwargs):
    return dict(target_id=i,observed_basis=None,**loss(before,after,**kwargs))


def burst(n,center,parent,candidates,hits,grants,**kw):
    return event(n,'burst',target_id=center,source_id=n,trigger='death',skill_id=None,attack=1000,candidates=candidates,
                 hits=hits,grants=grants,parent_occurrence=parent,candidate_list_complete=True,survival_grants=[],**kw)


def chain_state(rank=6):
    return dict(keys=[205206],targets=[target(91,500,True),target(92,600,shield=100),target(93,1200)],events=[
        event(1,'external_loss',target_id=91,**loss(500,0)),
        burst(2,91,1,[dist(91,0),dist(92,3),dist(93,5)],[hit(92,600,0,shield_before=100)], [92]),
        burst(3,92,2,[dist(92,0),dist(93,3)],[hit(93,1200,700)], [93])])


def run(s,rank=6):
    return calc(s,rank,'klukai_chain_observations')


@pytest.mark.parametrize('rank',range(7))
def test_chain(rank):
    s=chain_state(rank)
    original=deepcopy(s)
    r=run(s,rank)
    assert r['exact_observed_burst_applied_total']=='1200' and r['all_observed_deaths_resolved']
    assert r['targets'][93]['toxic_active'] and r['targets'][93]['hp']=='700'
    assert not r['targets'][91]['toxic_active'] and not r['targets'][92]['toxic_active']
    assert r['events'][1]['detail']['observed_hits'][0]['exact_basis']==('800' if rank>=5 else '600')
    assert r['events'][2]['detail']['parent_occurrence']==2 and s==original


@pytest.mark.parametrize('rank',range(7))
def test_action_end(rank):
    s=dict(keys=[],targets=[target(91,toxic=True),target(92),target(93),target(94,toxic=True)],events=[
        event(1,'action_end',target_id=91,action_id=1,acid_after=1,candidates=[dist(91,0),dist(92,3),dist(93,4),dist(94,2)],
              grants=[] if rank==0 else [92] if rank<5 else [92,93],candidate_list_complete=True)])
    r=run(s,rank)
    assert r['targets'][91]['acid_stacks']==1
    assert r['targets'][92]['toxic_active']==(rank>=1)
    assert r['targets'][93]['toxic_active']==(rank>=5)
    assert r['events'][0]['detail']['missing_grant_ids']==[]


@pytest.mark.parametrize('field,value',[('parent_occurrence',1),('parent_occurrence',None),('parent_occurrence',True),('grants',[91]),
    ('grants',[93,93]),('candidates',[dist(92,0)]),('hits',[hit(91,500,0)]),('survival_grants',[92]),('candidate_list_complete',1)])
def test_bad_chain(field,value):
    s=chain_state()
    s['events'][2][field]=value
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('field,value',[('hp_before',601),('hp_after',601),('shield_before',0),('shield_after',101),('damage_offered',699)])
def test_bad_loss(field,value):
    s=chain_state()
    s['events'][1]['hits'][0][field]=value
    with pytest.raises(ValueError):
        run(s)


def test_unobserved_grant_no_chain():
    s=chain_state()
    s['events'][1]['grants']=[]
    with pytest.raises(ValueError):
        run(s)
    s['events'].pop()
    r=run(s)
    assert not r['targets'][92]['toxic_active'] and r['events'][1]['detail']['missing_grant_ids']==[92]


def test_pending_and_cancellation():
    s=chain_state()
    s['events'].pop()
    r=run(s)
    assert r['pending_deaths']=={92:2} and not r['all_observed_deaths_resolved']
    s['events'].append(event(3,'provider_death'))
    r=run(s)
    assert not r['all_observed_deaths_resolved'] and r['cancelled_pending_deaths']==[92]
    assert not any(t['toxic_active'] for t in r['targets'].values())


@pytest.mark.parametrize('rank',range(7))
def test_survival_key(rank):
    s=chain_state(rank)
    s['events'][2]['survival_grants']=[93]
    r=run(s,rank)
    assert r['targets'][93]['acid_stacks']==1
    s['keys']=[]
    with pytest.raises(ValueError):
        run(s,rank)


@pytest.mark.parametrize('rank',range(7))
def test_forced(rank):
    s=chain_state(rank)
    s['events']=[burst(1,91,None,[dist(91,0),dist(92,3),dist(93,5)],[hit(92,600,500,shield_before=100)], [92])]
    s['events'][0].update(trigger='forced',skill_id=10520702 if rank<5 else 10520703)
    if rank==0:
        with pytest.raises(ValueError):
            run(s,rank)
    else:
        r=run(s,rank)
        assert r['targets'][91]['toxic_active'] and r['targets'][91]['hp']=='500' and not r['pending_deaths']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('toxic',[False,True])
def test_active_support(rank,toxic):
    s=dict(keys=[],targets=[target(91,toxic=toxic)],events=[event(1,'active_support',target_id=91,source_id=1,
        skill_id=10520701 if rank==0 else 10520702 if rank<5 else 10520703,base_damage='1000.125',observed_damage='1300.1625',confirmed_no_overlap=True)])
    r=run(s,rank)
    assert r['events'][0]['detail']['nominal_bonus_percent']==(30 if rank>=5 and toxic else 0)
    assert r['exact_observed_burst_applied_total']=='0'


@pytest.mark.parametrize('keys,broken,bonus',[([],True,0),([205203],False,0),([205203],True,15)])
def test_acid_key(keys,broken,bonus):
    s=dict(keys=keys,targets=[target(91,acid=3)],events=[event(1,'acid_key_support',target_id=91,source_id=1,stability_broken=broken,
        base_damage=1000,observed_damage=1150,confirmed_no_overlap=True)])
    assert run(s)['events'][0]['detail']['nominal_bonus_percent']==bonus


def test_forced_kills_center_then_death():
    s=dict(keys=[],targets=[target(91,500,True),target(92,1000)],events=[
        burst(1,91,None,[dist(91,0),dist(92,2)],[hit(91,500,0)],[91,92]),
        burst(2,91,1,[dist(91,0),dist(92,2)],[hit(92,1000,500)],[92])])
    s['events'][0].update(trigger='forced',skill_id=10520703)
    r=run(s)
    assert r['all_observed_deaths_resolved'] and r['exact_observed_burst_applied_total']=='1000'
    assert not r['targets'][91]['toxic_active']


def test_missing_hits_and_grants_preserved():
    s=chain_state()
    s['events'][1]['hits']=[]
    s['events'][1]['grants']=[]
    s['events'].pop()
    r=run(s)
    d=r['events'][1]['detail']
    assert d['missing_hit_ids']==d['missing_grant_ids']==[92]
    assert r['exact_observed_burst_applied_total']=='0'
    assert r['targets'][92]['hp']=='600'


@pytest.mark.parametrize('change',[dict(confirmed_no_overlap=False),dict(skill_id=10520101),dict(skill_id=10520802),dict(source_id=True)])
def test_active_support_invalid(change):
    e=event(1,'active_support',target_id=91,source_id=1,skill_id=10520703,base_damage=1000,observed_damage=1300,confirmed_no_overlap=True)
    e.update(change)
    with pytest.raises(ValueError):
        run(dict(keys=[],targets=[target(91,toxic=True)],events=[e]))


def test_repeat_action_and_spread_only_uninfected():
    s=dict(keys=[],targets=[target(91,toxic=True),target(92)],events=[
        event(1,'action_end',target_id=91,action_id=1,acid_after=1,candidates=[dist(91,0),dist(92,1)],grants=[92],candidate_list_complete=True),
        event(2,'action_end',target_id=91,action_id=1,acid_after=2,candidates=[dist(91,0),dist(92,1)],grants=[],candidate_list_complete=True)])
    with pytest.raises(ValueError):
        run(s)
    s['events'][1].update(action_id=2,grants=[92])
    with pytest.raises(ValueError):
        run(s)
    s['events'][1]['grants']=[]
    assert run(s)['targets'][91]['acid_stacks']==2
