"""Nominal inter-turn acid lifecycle enters roster objective exactly once."""
from copy import deepcopy
from decimal import Decimal
import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_klukai_acid import enable
from test_combat_roster_klukai_counter import config
from test_combat_roster_klukai_drift import scenario, replay
from test_combat_roster_acid_support import unit


def lifecycle(d, turns=2, duration=2, stacks=2, attack=1000, factor=1000, mode='per_stack_percent'):
    enable(d,stacks=stacks,mode=mode)
    k=next(t for t in d['templates'] if t['doll_id']==1052)
    acid=k['klukai_counter']['strong_acid']
    acid.pop('assume_same_turn_no_enemy_actions')
    acid['lifecycle']=dict(initial_duration=duration,attack_basis=attack,factor_permille=factor,
        assume_target_survives=True,assume_fixed_attack_basis=True,
        assume_tick_then_duration_once_between_turns=True,assume_refresh_to_two=True)
    d.update(turns=turns,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    if turns==1:
        d.pop('turn_boundary')
    return d


def basic(turns=4, **kwargs):
    d=scenario()
    k=unit(1052,10520101,3)
    k['resource']['initial_cooldowns'].append(dict(skill_id=10520402,remaining=0))
    k['klukai_counter']=dict(initial_counter=0,assume_positive_hits=True)
    d['templates']=[k]
    return lifecycle(d,turns=turns,**kwargs)


def test_expiry_and_objective():
    d=basic()
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert d==old
    assert [e['assumed_damage'] for e in r['klukai_nominal_acid_ticks']]==[240,240,0]
    assert [e['duration_after'] for e in r['klukai_nominal_acid_ticks']]==[1,0,0]
    assert [h['base_target_defense'] for h in r['hits']]==[980,980,1000,1000]
    assert r['expected_total']['after']+480==row['expected_damage']==row['unit_damage'][1]['after']
    assert row['unit_damage'][1]['hits']==4
    assert [t['nominal_acid_tick_damage'] for t in row['best_turns']]==[0,240,240,0]
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']


def test_refresh_and_supporting_order():
    d=lifecycle(config())
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert r['klukai_nominal_acid_ticks'][0]['stacks_before']==7
    assert r['klukai_nominal_acid_ticks'][0]['duration_before']==2
    assert r['klukai_nominal_acid_ticks'][0]['duration_after']==1
    assert r['nominal_acid_tick_total']==840
    assert r['expected_total']['after']+840==row['expected_damage']
    assert row['best_turns'][1]['klukai_acid'][2]['duration']==2
    selected=search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]
    assert selected['expected_damage']==row['expected_damage']


@pytest.mark.parametrize('stacks,duration,attack,factor,expected',[(0,0,999,333,0),(2,1,999,333,79),(15,2,999,333,598),(2,2,999,0,0)])
def test_exact_floor(stacks,duration,attack,factor,expected):
    d=basic(2,stacks=stacks,duration=duration,attack=attack,factor=factor)
    r=replay(d,search_roster(**d)['results'][0])
    assert r['nominal_acid_tick_total']==expected
    assert len(r['klukai_nominal_acid_ticks'])==1


def test_one_turn_no_final_tick():
    d=basic(1)
    row=search_roster(**d)['results'][0]
    assert replay(d,row)['nominal_acid_tick_total']==0
    assert not row['best_turns'][0]['klukai_acid_ticks']


def test_tick_changes_roster_rank():
    d=basic(2,mode='none',attack=3000)
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=1400
    d['pool'].append(1041)
    d['templates'].append(l)
    result=search_roster(**d)
    assert result['ranking'][0]==[1052],result['ranking']
    d['templates'][0]['klukai_counter']['strong_acid']['lifecycle']['factor_permille']=0
    result=search_roster(**d)
    assert result['ranking'][0]==[1041],result['ranking']


@pytest.mark.parametrize('fault',['duration','zero','factor','attack','survival','refresh','conflicting','order'])
def test_validation(fault):
    d=basic(2)
    acid=d['templates'][0]['klukai_counter']['strong_acid'];c=acid['lifecycle']
    if fault=='duration':c['initial_duration']=3
    if fault=='zero':c['initial_duration']=0
    if fault=='factor':c['factor_permille']=-1
    if fault=='attack':c['attack_basis']=0
    if fault=='survival':c['assume_target_survives']=False
    if fault=='refresh':c['assume_refresh_to_two']=False
    if fault=='conflicting':acid['assume_same_turn_no_enemy_actions']=True
    if fault=='order':c['assume_tick_then_duration_once_between_turns']=False
    with pytest.raises(ValueError):search_roster(**d)


def test_skipped_turn_rejected():
    d=basic(2)
    row=search_roster(**d)['results'][0]
    events=deepcopy(row['best_replay_events'])
    next(e for e in events if e['event']=='confirmed_turn_start' and e['turn']==2)['turn']=3
    with pytest.raises(ValueError,match='연속 턴'):
        replay_team_sequence(revision=d['revision'],members=row['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=events)
