"""Rank-bound leap one and opt-in full-turn refraction observations."""
from copy import deepcopy

import pytest

from test_combat_tololo_starlight import calc, event, fixture


def refraction_fixture():
    s = fixture()
    s['track_refraction'] = True
    es = s['events']
    es.extend([event(6,'full_turn_end',remaining=[dict(target_id=91,stacks_after=0)]),
               event(7,'turn_start',turn=2),event(8,'energy_refresh',energy_before=2,energy_after=3),
               event(9,'action_end',action_id=2,energy_before=3,energy_after=2,instance_id=12,duration=2,advantage_observed=True),
               dict(es[-1],occurrence=10,orbit_before=1,orbit_after=2),
               dict(es[-1],occurrence=11,instance_id=12,orbit_before=2,orbit_after=3),
               event(12,'full_turn_end',remaining=[dict(target_id=91,stacks_after=1)]),
               event(13,'turn_start',turn=3),event(14,'remove',instance_id=11),
               dict(es[3],occurrence=15,hit_id=4,target_id=92,orbit_before=3,orbit_after=0,refraction_granted=3),
               event(16,'refraction_action_start',target_id=92,action_id=99,stacks_observed=3,
                     same_side_candidates=[dict(target_id=91,distance=3),dict(target_id=93,distance=4),dict(target_id=94,distance=1)],stunned_ids=[91]),
               event(17,'full_turn_end',remaining=[dict(target_id=91,stacks_after=0),dict(target_id=92,stacks_after=2)])])
    return s


@pytest.mark.parametrize('rank',range(7))
def test_refraction_lifecycle(rank):
    s = refraction_fixture()
    if rank==0:
        for e in s['events']:
            if e['event']=='active_hit':
                e['skill_id']=10250501
    original = deepcopy(s)
    r = calc(s,rank)
    assert s==original
    assert r['refraction_by_target']=={92:2}
    assert r['full_turn_end_observed']
    d = r['events'][-2]['detail']
    assert d['nominal_stun_buff_id']==401041
    assert d['eligible_observed_ids']==[91,94]
    assert d['eligible_without_observed_stun']==[94]
    assert d['recipient_relation']=='same_side_as_bearer'
    assert not d['automatic_control']


@pytest.mark.parametrize('bad',['disabled','gap','no_end','wrong_decay','missing_decay','duplicate_decay','outside_radius','self','duplicate_candidate','duplicate_stun','wrong_stack','duplicate_action','after_end','false_observation','wrong_target'])
def test_refraction_reject(bad):
    s=refraction_fixture()
    es=s['events']
    a=es[-2]
    if bad=='disabled':
        s['track_refraction']=False
    elif bad=='gap':
        es[6]['turn']=3
    elif bad=='no_end':
        es.pop(5)
    elif bad=='wrong_decay':
        es[-1]['remaining'][1]['stacks_after']=3
    elif bad=='missing_decay':
        es[-1]['remaining'].pop(0)
    elif bad=='duplicate_decay':
        es[-1]['remaining'].append(dict(es[-1]['remaining'][0]))
    elif bad=='outside_radius':
        a['stunned_ids']=[93]
    elif bad=='self':
        a['same_side_candidates'].append(dict(target_id=92,distance=1))
    elif bad=='duplicate_candidate':
        a['same_side_candidates'].append(dict(a['same_side_candidates'][0]))
    elif bad=='duplicate_stun':
        a['stunned_ids']=[91,91]
    elif bad=='wrong_stack':
        a['stacks_observed']=2
    elif bad=='duplicate_action':
        es.insert(-1,dict(a,occurrence=17))
        es[-1]['occurrence']=18
    elif bad=='after_end':
        es.append(dict(a,occurrence=18,action_id=100))
    elif bad=='false_observation':
        a['isolated_observed']=False
    else:
        a['target_id']=93
    with pytest.raises(ValueError):
        calc(s)


@pytest.mark.parametrize('stacks',[0,1,2])
def test_below_threshold(stacks):
    s=fixture()
    s['track_refraction']=True
    if stacks==0:
        s['events'].pop()
    elif stacks==2:
        s['events'].extend([event(6,'action_end',action_id=2,energy_before=2,energy_after=1,instance_id=12,duration=2,advantage_observed=True),dict(s['events'][-1],occurrence=7,instance_id=12,orbit_before=1,orbit_after=2)])
    s['events'].append(event(8,'refraction_action_start',target_id=91,action_id=99,stacks_observed=stacks,same_side_candidates=[dict(target_id=92,distance=1)],stunned_ids=[]))
    assert calc(s)['events'][-1]['detail']['eligible_observed_ids']==[]
    s['events'][-1]['stunned_ids']=[92]
    with pytest.raises(ValueError):
        calc(s)


def leap_fixture(rank,points,cd):
    sid=10250501 if rank==0 else 10250502
    return dict(keys=[921025],owner_id=2,events=[event(1,'active_skill_gain',cast_id=1,skill_id=sid,points_before=points,points_after_gain=min(6,points+2)),
        event(2,'ally_water_cooldown',hit_id=1,source_unit_id=1,same_side_observed=True,element='water',positive_damage_observed=True,skill_id=sid,cooldown_before=cd,cooldown_after=max(0,cd-1))])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',range(7))
@pytest.mark.parametrize('cd',[0,1,3])
def test_leap_one(rank,points,cd):
    s=leap_fixture(rank,points,cd)
    r=calc(s,rank,'tololo_leap_one_observations')
    assert all(e['detail']['candidate_error']==0 for e in r['events'])
    assert not r['automatic_recast'] and not r['continuous_resource_state']


@pytest.mark.parametrize('bad',['key','normal','wrong_rank','same_owner','wrong_side','physical','no_damage','duplicate_hit','duplicate_cast','false_observation','out_of_cap','cd_increase'])
def test_leap_reject(bad):
    s=leap_fixture(6,3,3)
    a,b=s['events']
    if bad=='key':
        s['keys']=[]
    elif bad=='normal':
        a['skill_id']=10250101
    elif bad=='wrong_rank':
        a['skill_id']=10250401
    elif bad=='same_owner':
        b['source_unit_id']=2
    elif bad=='wrong_side':
        b['same_side_observed']=False
    elif bad=='physical':
        b['element']='physical'
    elif bad=='no_damage':
        b['positive_damage_observed']=False
    elif bad=='duplicate_hit':
        s['events'].append(dict(b,occurrence=3))
    elif bad=='duplicate_cast':
        s['events'].append(dict(a,occurrence=3))
    elif bad=='false_observation':
        b['isolated_observed']=False
    elif bad=='out_of_cap':
        a['points_after_gain']=7
    else:
        b['cooldown_after']=4
    with pytest.raises(ValueError):
        calc(s,6,'tololo_leap_one_observations')


def test_observed_mismatch_preserved():
    s=leap_fixture(6,3,3)
    s['events'][0]['points_after_gain']=4
    s['events'][1]['cooldown_after']=3
    r=calc(s,6,'tololo_leap_one_observations')
    assert [e['detail']['candidate_error'] for e in r['events']]==[-1,1]


def team_fixture():
    from test_combat_springfield_tololo_support import scenario
    s = scenario()
    t = s['tololo']
    t['events'][2]['other_confirmed_gain']=2
    leap = leap_fixture(6,0,3)
    leap['events'][0].update(occurrence=9,cast_id=8)
    leap['events'][1].update(occurrence=12,hit_id=10)
    t['leap_one_observations']=leap
    return s


def test_team_leap_link():
    from test_combat_springfield_tololo_support import replay
    s=team_fixture()
    r=replay(s)
    links=r['support_observations']['tololo_leap_one_links']
    assert [x['trigger_occurrence'] for x in links]==[8,10]
    assert links[0]['gain_already_accounted'] and links[1]['trigger_identity_verified']
    assert r['resource_by_unit'][2]['tololo']['points']==2
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1000'


@pytest.mark.parametrize('bad',['unaccounted','wrong_cast','wrong_hit','missing_damage','collision','wrong_owner','wrong_source','late_cast'])
def test_team_leap_invalid(bad):
    from test_combat_springfield_tololo_support import replay
    s=team_fixture()
    t=s['tololo']
    a,b=t['leap_one_observations']['events']
    if bad=='unaccounted':
        t['events'][2]['other_confirmed_gain']=0
    elif bad=='wrong_cast':
        a['cast_id']=7
    elif bad=='wrong_hit':
        b['hit_id']=8
    elif bad=='missing_damage':
        s['springfield']['damage_receipts']=[]
    elif bad=='collision':
        b['occurrence']=11
    elif bad=='wrong_owner':
        t['leap_one_observations']['owner_id']=3
    elif bad=='wrong_source':
        b['source_unit_id']=3
    else:
        a['occurrence']=6
    with pytest.raises(ValueError):
        replay(s)
