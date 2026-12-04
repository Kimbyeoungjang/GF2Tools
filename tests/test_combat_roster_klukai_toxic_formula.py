"""Opt-in center burst panel formula, no additional trigger ledger entries."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_klukai_toxic_cast import scenario, ranked
from test_team_sequence import ZERO


def formula(rank=5,turns=1):
    d=scenario(rank,turns)
    c=d['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']
    c.pop('forced_damage');c.pop('assume_center_hit_final_damage')
    c['panel_formula']=dict(weakness_count=0,cover_multiplier=1,other_effects=ZERO.copy(),
        assume_center_hit=True,assume_acid_area=True,assume_shared_cast_panel=True,
        assume_action_start_defense_and_cast_buffs=True,assume_community_formula=True,
        assume_omit_dynamic_key_equipment_and_secondary_effects=True)
    d['target']['target_base_defense']=0
    return d


@pytest.mark.parametrize('rank,coefficient',[(3,600),(4,600),(5,800)])
def test_coefficient(rank,coefficient):
    d=formula(rank);row,r=ranked(d)
    rec=r['klukai_nominal_toxic_bursts'][0]
    assert rec['coefficient_permille']==coefficient
    assert rec['assumed_damage']==Decimal(coefficient)*Decimal('1.1')
    assert rec['formula']['after']['normal_hit']==coefficient
    assert rec['formula']['resolved_effects']['damage_bonus_percent']==0
    assert row['expected_damage']==r['expected_total']['after']+rec['assumed_damage']
    assert row['unit_damage'][1]['hits']==1
    assert len(r['klukai_nominal_counter_events'])==1


def test_panel_and_independent_operands():
    d=formula();_,r=ranked(d);assert r['nominal_toxic_burst_total']==880
    a=d['templates'][0]['actions'][0]['events'][0]['hit'];a['panel']['attack']=2000
    _,r=ranked(d);assert r['nominal_toxic_burst_total']==1760
    c=d['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']['panel_formula']
    c['cover_multiplier']='0.5';a['other_effects']['damage_bonus_percent']=50
    _,r=ranked(d);assert r['nominal_toxic_burst_total']==880


def test_two_turn_defense():
    d=formula(turns=2);d['target']['target_base_defense']=1000
    d['templates'][0]['klukai_counter']['strong_acid']['defense_research']['defense_mode']='per_stack_percent'
    row,r=ranked(d);bursts=r['klukai_nominal_toxic_bursts']
    assert len(bursts)==2
    assert all(b['formula']['base_target_defense']==h['base_target_defense'] for b,h in zip(bursts,r['hits']))
    assert bursts[1]['assumed_damage']>bursts[0]['assumed_damage']
    assert row['expected_damage']==r['expected_total']['after']+r['nominal_acid_tick_total']+r['nominal_toxic_burst_total']
    assert row['expected_damage']==sum(t['expected_damage'] for t in row['best_turns'])


def test_buff_before_after():
    from test_combat_roster_search import data
    d=formula();c=data()['templates'][0];c['actions']=c['actions'][:1]
    c['actions'][0]['events'][0]['recipient_doll_id']=1052
    d.update(pool=[1024,1052],team_size=2,templates=[c,d['templates'][0]])
    row,r=ranked(d);b=r['klukai_nominal_toxic_bursts'][0]
    assert b['assumed_damage']>b['before_damage']
    assert [a['action_id'] for a in row['best_orders'][0]]==['1024:buff','1052:basic']
    assert row['unit_damage'][2]['before']==r['expected_total']['before']+b['before_damage']
    assert row['unit_damage'][2]['after']==r['expected_total']['after']+b['assumed_damage']


@pytest.mark.parametrize('fault',['mixed','flag','cover','weakness','fixed','parentflag','missing','attack'])
def test_invalid(fault):
    d=formula();c=d['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research'];f=c['panel_formula']
    if fault=='mixed':c['forced_damage']=800
    if fault=='flag':f['assume_center_hit']=False
    if fault=='cover':f['cover_multiplier']=2
    if fault=='weakness':f['weakness_count']=3
    if fault=='fixed':f['other_effects']['fixed_damage']=1
    if fault=='parentflag':c['assume_additive_bonus_excluded']=False
    if fault=='missing':f.pop('assume_acid_area')
    if fault=='attack':f['other_effects']['attack_buff_percent']=-100
    with pytest.raises(ValueError):search_roster(**d)


def test_mechty_bonuses():
    from test_combat_roster_mechty_sleepwalking import enable as sleep
    from test_combat_roster_mechty_rank6 import enable as passive
    from test_combat_roster_acid_support import scenario as pair
    d=formula();m=sleep(pair(),6,6)['templates'][1]
    d.update(pool=[1051,1052],team_size=2,templates=[m,d['templates'][0]])
    row,r=ranked(passive(d));b=r['klukai_nominal_toxic_bursts'][0]
    assert b['formula']['resolved_effects']['damage_bonus_percent']==75
    assert b['assumed_damage']==1540
    assert b['nominal_mechty_rank6_passive']['area_bonus_percent']==20
    assert sum(x['after'] for x in row['unit_damage'].values())==row['expected_damage']


def test_account_panel():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_klukai_drift import replay
    d=formula(3);d.pop('pool');k=d['templates'][0];k['resource'].pop('key_ids')
    e=k['actions'][0]['events'][0];e['hit']['panel']=None;e['hit_observations']=[key_obs()]
    _,session,_=account_data();session['panel']['private_results']={1052:session['panel']['private_results'][1051]}
    b=synthetic(1052,3,None);b.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row);rec=r['klukai_nominal_toxic_bursts'][0]
    assert rec['assumed_damage']>0
    assert row['expected_damage']==r['expected_total']['after']+rec['assumed_damage']
    assert row['panel_coverage'][0]['hit_templates']==1
