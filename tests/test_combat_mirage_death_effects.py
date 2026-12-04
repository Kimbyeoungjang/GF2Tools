"""Rank-specific alternative summons, spawn effects, and title reference boundaries."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mirage_lifecycle import replay_mirage_lifecycle
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_mirage_lifecycle import scenario, spawn, turn, gain, remove
from test_combat_team_mirages import colphne, wrap
from test_combat_enemy_state import start, loss
from test_team_survival import m


def alternate(rank):
    obs = spawn(1084, rank)
    return dict(obs, trigger='marked_death_summon', skill_id=obs['skill_id']+1)


def effect(uid=10, recipient=1, bid=1084084111, stacks=1, distance=6):
    return dict(event='spawn_effect', instance_id=uid, recipient_id=recipient, buff_id=bid,
                skill_id=108408411 if bid==1084084111 else 108408413,
                distance=distance, observed_stacks=stacks, activation_observed=True)


def consume(bid=1084084111, recipient=1, stacks=0):
    return dict(event='effect_consume', buff_id=bid, recipient_id=recipient,
                observed_stacks=stacks, activation_observed=True)


@pytest.mark.parametrize('rank',range(7))
def test_death_alternative(rank,did=1084):
    a=colphne(rank)
    a['events'][4]['observation']=alternate(rank)
    a['events'].extend([start(6,target=21),wrap(7,dict(event='summon_basic',instance_id=10,target_id=21,
                        skill_id=10840121,attack=1000,activation_observed=True)),
                        dict(loss(8,7,21,hp=100,shield=20),damage_offered=120)])
    state=replay_team_sequence(**a)['team_mirage_states'][1]
    assert state['instances'][10]['model_table']=='BattleSummonedData'
    assert state['trace'][-1]['exact_nominal_attack']=='800'


@pytest.mark.parametrize('rank',range(7))
def test_death_alternative_dedup(rank,did=1084):
    a=scenario(1084,rank,[turn(),alternate(rank),dict(spawn(1084,rank),instance_id=11)])
    with pytest.raises(ValueError,match='중복 소환'): replay_mirage_lifecycle(**a)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('bid',[1084084111,1084084131])
@pytest.mark.parametrize('trigger',['marked_death','marked_death_summon'])
def test_effect_rank(rank,bid,trigger,did=1084):
    obs=alternate(rank) if trigger=='marked_death_summon' else spawn(1084,rank)
    a=scenario(1084,rank,[turn(),obs,effect(bid=bid),consume(bid=bid)])
    if rank < (2 if bid==1084084111 else 5):
        with pytest.raises(ValueError,match='돌파'): replay_mirage_lifecycle(**a)
    else:
        r=replay_mirage_lifecycle(**a)
        assert r['observed_spawn_effects'][0]['observed_stacks']==0
        assert r['trace'][-2]['raw_scalar_per_stack_permille']==-150


@pytest.mark.parametrize('bid',[1084084111,1084084131])
def test_effect_cap_and_remove(bid,did=1084):
    events=[turn()]
    for i in range(4):
        events.extend([spawn(1084,6,uid=10+i,target=20+i),effect(10+i,bid=bid,stacks=min(3,i+1)),remove(10+i)])
    events.extend([turn(2),consume(bid=bid,stacks=2)])
    r=replay_mirage_lifecycle(**scenario(1084,6,events))
    assert r['observed_spawn_effects'][0]['observed_stacks']==2
    assert not any(i['active'] for i in r['instances'].values())


@pytest.mark.parametrize('case',['distance','wrong_skill','wrong_instance','duplicate','stale','removed','wrong_stacks','consume_empty','consume_two','not_confirmed'])
def test_effect_reject(case,did=1084):
    events=[turn(),spawn(1084,6)]
    row=effect()
    if case=='distance': row['distance']=7
    elif case=='wrong_skill': row['skill_id']=108408413
    elif case=='wrong_instance': row['instance_id']=11
    elif case=='duplicate': events.append(effect()); row['observed_stacks']=2
    elif case=='stale': events.append(turn(2))
    elif case=='removed': events.append(remove())
    elif case=='wrong_stacks': row['observed_stacks']=2
    elif case=='consume_empty': row=consume()
    elif case=='consume_two': events.extend([effect(),spawn(1084,6,11,21),effect(11,stacks=2)]); row=consume()
    elif case=='not_confirmed': row['activation_observed']=False
    a=scenario(1084,6,events+[row]); saved=deepcopy(a)
    with pytest.raises(ValueError): replay_mirage_lifecycle(**a)
    assert a==saved


@pytest.mark.parametrize('bid',[1084084111,1084084131])
@pytest.mark.parametrize('valid',[True,False])
def test_team_recipient(bid,valid,did=1084):
    a=colphne(6)
    a['members'].append(m(2,1077))
    a['events'].append(start(6,target=21))
    recipient=(2 if valid else 21) if bid==1084084111 else (21 if valid else 2)
    a['events'].append(wrap(7,effect(recipient=recipient,bid=bid)))
    if not valid:
        with pytest.raises(ValueError): replay_team_sequence(**a)
    else:
        r=replay_team_sequence(**a)
        assert r['team_mirage_states'][1]['observed_spawn_effects'][0]['recipient_id']==recipient
        assert r['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled'] is None


@pytest.mark.parametrize('rank',range(7))
def test_title_boundaries(rank,did=1077):
    events=[turn()]
    for t in range(1,5):
        if t>1: events.append(turn(t))
        events.extend(gain((t-1)*3+i+1,2) for i in range(3))
    r=replay_mirage_lifecycle(**scenario(1077,rank,events))
    rows=[x for x in r['trace'] if x['event']=='water_gain']
    assert sum(x['title_level_increases'] for x in rows)==2
    assert sum(x['nominal_resonance_triggers'] for x in rows)==(0 if rank==0 else 6 if rank==6 else 2)
    assert r['nominal_title_components']['water_damage_cap_permille']==400
    assert not r['nominal_title_components']['automatic_activation_confirmed']
