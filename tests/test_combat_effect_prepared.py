from copy import deepcopy
from decimal import Decimal
from itertools import product
import csv
from pathlib import Path

import pytest
from gfl2tool.services.combat_effect_rules import REVISION, compare_effect_scenarios, supported_effect_rules, required_effect_state_fields
from gfl2tool.services.combat_effect_sequence import compare_effect_sequence
from test_combat_scenarios import group, panel
from test_combat_effect_rules import context, state
from test_combat_effect_extended import resolve, amount


def test_catalog_scope_and_placeholder():
    root = Path(__file__).resolve().parents[1]/'src/gf2_account_import/static_tables'
    with (root/'weapon_break_skill_reference.csv').open(encoding='utf-8-sig') as f:
        ids = {int(row['skill_id']) for row in csv.DictReader(f) if row['skill_id'] and int(row['skill_id'])>0}
    with (root/'attachment_set_effect_reference.csv').open(encoding='utf-8-sig') as f:
        sets = {int(row['battle_skill_id']) for row in csv.DictReader(f)}
    rules = supported_effect_rules()
    assert len(ids)==793 and len(sets)==16
    assert ids|sets <= rules.keys()
    assert len(rules.keys()-ids-sets)==12
    assert not resolve(10000) and not required_effect_state_fields(10000,0)


@pytest.mark.parametrize('rank',range(1,7))
def test_prepared_tiers_are_exclusive(rank):
    k=rank-1
    for tier in range(3):
        for active in (False,True):
            first=(5,5,5,5,5,10)[k]
            total=(10,11,12,13,14,20)[k]
            assert amount(resolve(5110460+rank,heal_ready_tier=tier,active_skill=active))==active*(0,first,total)[tier]
            first=(5,5,5,10,10,10)[k]
            total=(10,11,12,18,19,20)[k]
            assert amount(resolve(5110490+rank,debuff_ready_tier=tier,active_skill=active))==active*(0,first,total)[tier]
            r=resolve(5103620+rank,ally_grant_tier=tier,active_skill=active,active_heal=active)
            assert amount(r)==amount(r,'release_heal')==active*(0,5+2*k,10+2*k)[tier]
    with pytest.raises(ValueError):
        resolve(5110460+rank,heal_ready_tier=3,active_skill=True)
    with pytest.raises(ValueError):
        resolve(5110490+rank,active_skill=True)


@pytest.mark.parametrize('rank',range(1,7))
def test_prepared_flags_and_target_conditions(rank):
    k=rank-1
    n=10+2*k
    for flag in (False,True):
        assert amount(resolve(5104220+rank,target_buff_351700=flag))==n*flag
        assert amount(resolve(5102320+rank,target_ice_tile=flag),'target_damage_taken')==n*flag
        assert amount(resolve(5105620+rank,target_electric_tile=flag),'target_damage_taken')==n*flag
        assert amount(resolve(5104820+rank,target_fire_debuff=flag))==n*flag
        assert amount(resolve(5100520+rank,self_buff=True,self_electric_buff=flag))==(5+k)*(1+flag)
        assert amount(resolve(5104720+rank,target_water_effect=flag,active_attack=True,active_heal=True),'target_heal_received')==n*flag
        assert amount(resolve(5104720+rank,target_water_effect=flag,active_attack=True,active_heal=True),'target_damage_taken')==n*flag
        assert amount(resolve(5108130+rank,target_ice_tile=True,remolding_spent_this_skill=flag,element='ice'),'defense_ignore')==5*(not flag)
        assert amount(resolve(5108130+rank,target_ice_tile=False,remolding_spent_this_skill=flag,element='ice'))==20+5*k
        for base,field,v in ((5110260,'multi_target_ready',n),(5110230,'specified_grant_ready',(10,12,15,18,20,20)[k]),(5110400,'ally_grant_ready',n)):
            assert amount(resolve(base+rank,active_skill=True,**{field:flag}))==v*flag
            assert amount(resolve(base+rank,active_skill=False,**{field:flag}))==0
        assert amount(resolve(5110370+rank,active_skill=True,single_active_ready=flag))==n*flag
        assert amount(resolve(5110520+rank,extra_move_ready=flag))==n*flag
        r=resolve(5107630+rank,damage_kind='area',element='fire',created_tile_bonus_active=flag)
        assert amount(r,'aoe_dam')==20+4*k and amount(r)==n*flag
        r=resolve(5107530+rank,element='acid',acid_special_crit_active=flag)
        assert amount(r)==20+4*k and amount(r,'crit_mult')==10*flag
    with pytest.raises(ValueError):
        resolve(5100520+rank,self_buff=False,self_electric_buff=True)
    for remaining, debuffs in product((3,4),(0,1)):
        r=resolve(5103820+rank,active_attack=True,remaining_move_tiles=remaining,target_debuff_count=debuffs)
        assert amount(r,'target_damage_taken')==(5+2*k+5*debuffs)*(remaining>3)


@pytest.mark.parametrize('rank',range(1,7))
def test_turn_formula_and_multiple_stacks(rank):
    k=rank-1
    for odd,elem in product((False,True),('physical','ice')):
        r=resolve(5108030+rank,physical_odd_turn=odd,element=elem)
        assert amount(r)==(15+2*k)*(1+odd)*(elem=='physical')
        assert amount(r,'defense_ignore')==(5+2*k)*(1+odd)*(elem=='physical')
    for count in range(6):
        r=resolve(5105330+rank,normal_attack=True,normal_crit_stacks=count)
        assert amount(r,'crit_mult')==15+(2+k)*count
        assert sum(v['active'] for v in r)==1
    for stacks,turn in product(range(3),(False,True)):
        r=resolve(5105730+rank,element='ice',out_of_turn=turn,out_of_turn_stacks=stacks)
        assert amount(r)==15+3*k and amount(r,'outround_dam')==(7+k)*stacks*turn
    for base,step,cap in ((5100530,(2,3,4,6,6,10)[k],(6,4,4,3,3,2)[k]),(5103530,(2,2,4,6,6,10)[k],(6,6,4,3,3,2)[k])):
        for count,elem in product(range(7),('physical','electric','acid')):
            r=resolve(base+rank,element=elem,phase_weapon_stacks=count,phase_full_bonus_active=count>=cap)
            assert amount(r)==((10,15,15,15,20,20)[k]+step*min(cap,count))*(elem!='physical')+5*(elem=='electric' and count>=cap)
    r=resolve(5107830+rank,element='acid',missed_active_acid_active=True,extra_active_acid_stacks=3,same_turn_damage_stacks=4)
    assert amount(r)==20+4*k+3*(5+3*k)+16


@pytest.mark.parametrize('rank',range(1,7))
def test_separate_summon_and_observed_random_effects(rank):
    k=rank-1
    n=10+2*k
    r=resolve(5106120+rank)
    assert amount(r)==0 and amount(r,'own_summon_damage')==amount(r,'own_summon_heal')==n
    r=resolve(5106420+rank,element='water')
    assert amount(r)==0 and amount(r,'own_summon_damage')==amount(r,'own_summon_water_damage')==5+k
    r=resolve(5104230+rank,element='electric',electric_aura_active=True,electric_special_active=True)
    assert amount(r)==10+20+4*k and amount(r,'own_summon_electric_damage')==20+4*k
    r=resolve(5108430+rank,element='water',mirror_water_bonus_active=True,mirror_crit_bonus_active=True)
    assert amount(r)==n and amount(r,'crit_mult')==amount(r,'own_summon_crit_mult')==5+k
    for tier in range(3):
        r=resolve(5102330+rank,element='ice',ice_self_group4_active=True,ice_ally_bonus_tier=tier)
        assert amount(r)==n+(5+k)*tier
    r=resolve(5110210+rank,damage_kind='area',random_single_bonus_active=False,random_area_bonus_active=True,random_potential_bonus_applies=True,random_cd_bonus_applies=False)
    assert amount(r)==amount(r,'aoe_dam')==5+k


def test_emergency_recovery_points_not_damage_and_fixed_grant_proc():
    hit=group(target_defense=0,skill_multiplier=0,before_context=context(5101336,fixed_grant_proc=True),after_context=context(s=1005,active_heal=True,emergency_recovery_triggered=True))
    result=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,100),after=panel(100,100),hits=[hit])
    assert result['expected_total']=={'before':Decimal(25),'after':Decimal(0)}
    assert result['effect_trace'][0]['after']['effects']==[dict(kind='set',skill_id=1005,channel='stability_recovery_points',active=True,points=2,predicates=dict(active_heal=True,emergency_recovery_triggered=True))]
    with pytest.raises(ValueError):
        resolve(s=1005,active_heal=False,emergency_recovery_triggered=True)


def test_sequence_phase_cap_and_counter_exclusivity():
    eq={side:dict(weapon_skill_id=5103536,set_skill_id=0,initial_counters={'phase_weapon_stacks':0}) for side in ('before','after')}
    hit=group(target_defense=0,before_state=state(element='acid',phase_full_bonus_active=True),after_state=state(element='acid',phase_full_bonus_active=False),before_events=['phase_weapon_stack_gained']*5,after_events=[])
    data=dict(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),equipment=eq,hits=[hit])
    original=deepcopy(data)
    r=compare_effect_sequence(**data)
    assert r['counter_trace'][0]['before']['pre_hit']['phase_weapon_stacks']==2
    assert r['expected_total']=={'before':Decimal(140),'after':Decimal(120)}
    assert data==original
    data['hits'][0]['before_state']['phase_weapon_stacks']=0
    with pytest.raises(ValueError):
        compare_effect_sequence(**data)
