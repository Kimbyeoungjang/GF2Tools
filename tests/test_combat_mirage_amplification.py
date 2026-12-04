"""Fitting amplification, isolated damage comparison, causal mirror consumption."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.mirage_lifecycle import replay_mirage_lifecycle
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_mirage_lifecycle import scenario, spawn, turn, resonance, gain, remove
from test_combat_mirage_death_effects import effect, consume
from test_combat_team_mirages import args, colphne, wrap
from test_combat_enemy_state import start, loss
from test_team_survival import m, e, ally, start as team_turn


def amplify(cast=1, uid=10, before=0, after=1):
    return dict(event='fitting_amplify', instance_id=uid, cast_id=cast, buff_id=107708331,
                command_buff_id=10770823, previous_stacks=before, observed_stacks=after, cast_complete_observed=True)


def hit(cast=1, uid=10, target=20, **kw):
    return dict(resonance(uid=uid, target=target, trigger='other'), cast_id=cast, **kw)


def context(tier=1, allies=0, stacks=0):
    return dict(title_tier=tier, other_ally_count=allies, amplification_stacks=stacks,
                crit_rate=20, crit_damage=150, other_damage_bonus_percent=0, target_defense=0,
                weakness_count=0, cover_multiplier=1, confirmed_exclusive_inputs=True)


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('before', range(7))
def test_amplify_rank_cap(rank, before, did=1077):
    events = [turn(), spawn(1077, rank), hit(), amplify(before=before, after=min(6,before+1))]
    if rank != 6:
        with pytest.raises(ValueError): replay_mirage_lifecycle(**scenario(1077,rank,events))
    else:
        r = replay_mirage_lifecycle(**scenario(1077,rank,events))
        assert r['observed_fitting_stacks'][10] == min(6,before+1)
        assert r['trace'][-1]['raw_damage_bonus_permille'] == 150*min(6,before+1)


@pytest.mark.parametrize('case', ['unknown_cast','wrong_uid','repeat','later_hit','different_turn','wrong_buff','wrong_command',
                                 'wrong_delta','wrong_before','not_complete','duplicate_target','mixed_instance','removed','stale_cast','stale_cast_hit'])
def test_amplify_reject(case,did=1077):
    events = [turn(), spawn(1077,6), hit()]
    a = amplify()
    if case == 'unknown_cast': a['cast_id']=2
    elif case == 'wrong_uid': events.insert(2,spawn(1077,6,11,21)); a['instance_id']=11
    elif case == 'repeat': events.append(amplify()); a.update(previous_stacks=1,observed_stacks=2)
    elif case == 'later_hit': events.append(amplify()); a=hit(target=21)
    elif case == 'different_turn': events.append(turn(2))
    elif case == 'wrong_buff': a['buff_id']=10770843
    elif case == 'wrong_command': a['command_buff_id']=10770813
    elif case == 'wrong_delta': a['observed_stacks']=2
    elif case == 'wrong_before': events.extend([amplify(),hit(2)]); a['cast_id']=2
    elif case == 'not_complete': a['cast_complete_observed']=False
    elif case == 'duplicate_target': a=hit()
    elif case == 'mixed_instance': events.insert(2,spawn(1077,6,11,21)); a=hit(uid=11,target=21)
    elif case == 'removed': events.append(remove())
    elif case == 'stale_cast': events.append(hit(2))
    elif case == 'stale_cast_hit': events.append(hit(2)); a=hit(target=21)
    data=scenario(1077,6,events+[a]); saved=deepcopy(data)
    with pytest.raises(ValueError): replay_mirage_lifecycle(**data)
    assert data == saved


def test_amplify_multi_target_and_new_instance(did=1077):
    events=[turn(),spawn(1077,6),hit(),hit(target=21),amplify(),remove(),spawn(1077,6,11,21),
            hit(2,uid=11),amplify(2,uid=11,before=3,after=4)]
    r=replay_mirage_lifecycle(**scenario(1077,6,events))
    assert r['trace'][4]['cause_hit_occurrences']==[3,4]
    assert r['observed_fitting_stacks']=={10:1,11:4}


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('tier', [1,2,3])
@pytest.mark.parametrize('allies', [0,4,8,12])
def test_damage_comparison(rank,tier,allies,did=1077):
    threshold=6 if rank==0 else 4
    events=[turn(),spawn(1077,rank)]
    for i in range((tier-1)*threshold//2):
        if i and i%3==0: events.append(turn(i//3+1))
        events.append(gain(i+1,2))
    ctx=context(tier,allies,6 if rank==6 else 0)
    attack=hit(damage_context=ctx)
    attack.update(attack=1000,reference_count=int(rank>0))
    r=replay_mirage_lifecycle(**scenario(1077,rank,events+[attack]))['trace'][-1]['damage_comparison']
    water=min(400,allies*50) if tier==3 else 0
    bonus=water+(900 if rank==6 else 0)
    from fractions import Fraction
    from math import ceil
    normal=ceil(Fraction(400 if rank==0 else 600)*(1000+bonus)/1000)
    critical=ceil(Fraction(400 if rank==0 else 600)*(1000+bonus)/1000*Fraction(170 if tier>=2 else 150,100))
    assert r['with_title_and_amplification']==dict(normal_hit=normal,critical_hit=critical,
                                                    expected_damage=Decimal(normal)*Decimal('.6')+Decimal(critical)*Decimal('.4'))
    assert not r['damage_scoring']


@pytest.mark.parametrize('field,value',[('title_tier',2),('amplification_stacks',7),('confirmed_exclusive_inputs',False),
                                       ('other_ally_count',-1),('crit_rate',-1),('target_defense',-1),('cover_multiplier',2)])
def test_damage_context_invalid(field,value,did=1077):
    ctx=context(); ctx[field]=value
    with pytest.raises(ValueError): replay_mirage_lifecycle(**scenario(1077,6,[turn(),spawn(1077,6),hit(damage_context=ctx)]))


@pytest.mark.parametrize('complete',[True,False])
def test_team_cast_and_comparison(complete,did=1077):
    es=[team_turn(),start(target=20),start(3,target=21),wrap(4,spawn(1077,6)),
        wrap(5,hit(damage_context=context())),dict(loss(6,5,20,hp=600,shield=0),damage_offered=600),
        wrap(7,hit(target=21)),dict(loss(8,7,21,hp=600,shield=0),damage_offered=600),wrap(9,amplify())]
    if not complete:
        del es[-2]
        with pytest.raises(ValueError,match='모든 실제 타격'): replay_team_sequence(**args(1077,6,es))
    else:
        r=replay_team_sequence(**args(1077,6,es))
        assert r['team_mirage_states'][1]['observed_fitting_stacks']=={10:1}
        assert r['mirage_damage_comparisons'][0]['exact_observed_minus_normal']=='-1'
        assert r['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled'] is None
        from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
        ledger = replay_damage_ledger(**args(1077,6,es))
        assert ledger['hits'][0]['mirage_damage_comparison'] == r['mirage_damage_comparisons'][0]
        assert ledger['total']['all_recorded_expected'] is None


@pytest.mark.parametrize('bid',[1084084111,1084084131])
@pytest.mark.parametrize('case',['ok','lethal','wrong_cause','missing_attacker','duplicate','stale','later_grant','unknown_attacker'])
def test_causal_consume(bid,case,did=1084):
    a=colphne(6); a['members'].append(m(2,1077)); es=a['events']
    recipient=2 if bid==1084084111 else 21
    es.extend([start(6,target=21),ally(7,2,hp=100),wrap(8,effect(bid=bid,recipient=recipient)),
               e(9,'ally_damage_observed',unit_id=2,hp_lost=100 if case=='lethal' else 10,shield_consumed=0,
                 observed_enemy_attacker_id=21),wrap(10,consume(bid=bid,recipient=recipient),cause_occurrence=9)])
    if case=='wrong_cause': es[-1]['cause_occurrence']=8
    elif case=='missing_attacker': del es[-2]['observed_enemy_attacker_id']
    elif case=='duplicate': es.append(wrap(11,consume(bid=bid,recipient=recipient),cause_occurrence=9))
    elif case=='stale': es.insert(-1,team_turn(10,2)); es[-1]['occurrence']=11
    elif case=='later_grant': es[-3],es[-2]=dict(es[-2],occurrence=8),dict(es[-3],occurrence=9); es[-1]['cause_occurrence']=8
    elif case=='unknown_attacker': es[-2]['observed_enemy_attacker_id']=22
    valid=case in ('ok','lethal') or (case=='missing_attacker' and bid==1084084111)
    if valid:
        r=replay_team_sequence(**a)
        assert r['trace'][-1]['cause_damage_occurrence']==9
        assert r['team_mirage_states'][1]['observed_spawn_effects'][0]['observed_stacks']==0
    else:
        with pytest.raises(ValueError): replay_team_sequence(**a)
