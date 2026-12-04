from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.combat_effect_rules import REVISION, compare_effect_scenarios, required_effect_state_fields
from gfl2tool.services.combat_effect_sequence import compare_effect_sequence
from test_combat_scenarios import group, panel
from test_combat_effect_rules import context, state
from test_combat_effect_extended import resolve, amount
from test_combat_effect_advanced import replay_data


@pytest.mark.parametrize('rank',range(1,7))
def test_debuff_and_tactical_predicates(rank):
    small=4+rank
    n=8+2*rank
    for present in (False,True):
        for extra in (False,True):
            if extra and not present:
                with pytest.raises(ValueError):
                    resolve(5101320+rank,target_debuff_count=0,target_electric_debuff=True)
                continue
            assert amount(resolve(5101320+rank,target_debuff_count=int(present),target_electric_debuff=extra))==small*(present+extra)
            assert amount(resolve(5104420+rank,target_debuff_count=int(present),target_fire_debuff=extra))==small*(present+extra)
        assert amount(resolve(5105920+rank,target_acid_debuff=present))==n*present
        assert amount(resolve(5106720+rank,target_ice_debuff=present))==n*present
        assert amount(resolve(5107820+rank,target_acid_tile=present),'target_damage_taken')==n*present
        assert amount(resolve(5103520+rank,target_buff=present,out_of_turn=True),'target_damage_taken')==10*(not present)
        assert amount(resolve(5103520+rank,target_buff=present,out_of_turn=True))==small
        assert amount(resolve(5108020+rank,ballistic_hit=present))==n*present
        assert amount(resolve(5108220+rank,shielded=present))==n*present
        for kind in ('single','area'):
            assert amount(resolve(5104020+rank,target_large=present,damage_kind=kind))==n*(present and kind=='single')
    for count in range(5):
        r=resolve(5104530+rank,movement_spent=count,target_negative_charge=True,element='electric')
        assert amount(r)==small*min(count,2)
        assert amount(r,'element_add_electric')==13+2*rank
        r=resolve(5105030+rank,hit_weakness_count=min(count,2),target_water_debuff=True)
        assert amount(r)==n*(count>0) and amount(r,'crit_mult')==n
        assert amount(resolve(5105220+rank,active_attack=True,active_attack_targets=count))==n*(count>=2)


@pytest.mark.parametrize('rank',range(1,7))
def test_damage_type_and_resources(rank):
    n=8+2*rank
    k=rank-1
    for flag in (False,True):
        r=resolve(5105830+rank,active_attack=True,element='physical',ally_same_penetration_effect=flag)
        assert amount(r,'defense_ignore')==20+4*k+(15+2*k)*flag
        assert amount(resolve(5106620+rank,active_attack=flag,element='physical'),'defense_ignore')==(20+2*k)*flag
        assert amount(resolve(5105420+rank,active_attack=flag,element='physical'))==n*flag
        assert amount(resolve(5105520+rank,ultimate_hit=flag))==n*flag
        assert amount(resolve(5106020+rank,ultimate_hit=flag,element='acid'))==n*flag
        assert amount(resolve(5105720+rank,out_of_turn=flag,element='ice'))==n*flag
        assert amount(resolve(5107420+rank,normal_attack=flag))==n*flag
        r=resolve(5106030+rank,element='acid',missed_active_crit_ready=flag)
        assert amount(r)==15+3*k and amount(r,'crit_mult')==(15+3*k)*flag
        assert amount(resolve(5106230+rank,element='fire',next_turn_fire_active=flag))==15+3*k+(10+k)*flag
        r=resolve(5106330+rank,target_acid_debuff=flag)
        assert amount(r)==20+5*k+10*flag and amount(r,'max_hp_bonus')==15+5*k
        r=resolve(5106730+rank,normal_attack=flag)
        assert amount(r)==(25+5*k)*flag and amount(r,'self_defense_bonus')==15+5*k
        r=resolve(5108230+rank,shielded=flag)
        assert amount(r)==(20+4*k)*flag and amount(r,'crit_mult')==15*flag
        assert amount(resolve(5108330+rank,damage_kind='area' if flag else 'single'),'aoe_dam')==(20+5*k)*flag
    for stacks in range(6):
        for base,key in ((5105020,'kill_damage_stacks'),(5105120,'acid_debuff_attack_stacks'),(5104520,'electric_debuff_attack_stacks')):
            if stacks<=2:
                assert amount(resolve(base+rank,**{key:stacks}))==(5+k)*stacks
        assert amount(resolve(5104120+rank,remolding_spent_stacks=stacks))==(2,3,4,5,10,10)[k]*min(stacks,(5,4,4,4,2,2)[k])
    threshold=500+100*k
    for hp in (threshold-1,threshold):
        r=resolve(5110550+rank,target_hp_permille=hp,active_heal=True)
        assert amount(r,'target_damage_taken')==n*(hp<threshold)
        assert amount(r,'target_heal_received')==n*(hp<threshold)


def test_rank6_receipt_and_rank1_receipt_are_distinct_from_raw_increment():
    data=replay_data()
    data['equipment']['before']['weapon_skill_id']=5110446
    data['hits']=data['hits'][:2]
    data['hits'][0]['before_events']=['support_ready_confirmed_buff_received']
    data['hits'][1]['before_events']=['support_ready_stack_consumed','support_ready_confirmed_buff_received']
    result=compare_effect_sequence(**data)
    assert [x['before']['pre_hit']['support_ready_stacks'] for x in result['counter_trace']]==[2,3]
    data['equipment']['before']['weapon_skill_id']=5110441
    result=compare_effect_sequence(**data)
    assert [x['before']['pre_hit']['support_ready_stacks'] for x in result['counter_trace']]==[1,1]


def test_remolding_cap_and_replay_no_mutation():
    eq={side:dict(weapon_skill_id=5104126,set_skill_id=0,initial_counters={'remolding_spent_stacks':0}) for side in ('before','after')}
    hit=group(target_defense=0,before_state=state(),after_state=state(),before_events=['remolding_spent_stack_gained']*4,after_events=[])
    data=dict(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),equipment=eq,hits=[hit])
    original=deepcopy(data)
    r=compare_effect_sequence(**data)
    assert r['counter_trace'][0]['before']['pre_hit']['remolding_spent_stacks']==2
    assert r['expected_total']=={'before':Decimal(120),'after':Decimal(100)}
    assert data==original
    eq['before']['initial_counters']['remolding_spent_stacks']=3
    with pytest.raises(ValueError):compare_effect_sequence(**data)


def test_weakness_and_separate_channels():
    hit=group(target_defense=0,weakness_count=1,before_context=context(5105036,hit_weakness_count=1,target_water_debuff=True),after_context=context(5110556,target_hp_permille=999,active_heal=True))
    result=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[hit])
    assert result['effect_trace'][0]['after']['assumed_additive_damage_percent']==20
    assert result['effect_trace'][0]['before']['assumed_crit_damage_bonus_pp']==20
    assert 'hit_weakness_count' in required_effect_state_fields(5105036,0)
    hit['before_context']['state']['hit_weakness_count']=0
    with pytest.raises(ValueError):compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[hit])
