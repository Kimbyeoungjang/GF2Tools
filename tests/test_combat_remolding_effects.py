from decimal import Decimal

import pytest

from gfl2tool.services.combat_remolding_effects import (
    compare_remolding_hit_scenarios, resolve_remolding_hit_effects, supported_remolding_hit_rules,
)


def resolve(ids,state,**kw):
    return resolve_remolding_hit_effects(revision=kw.get('revision','1216453'),
        stacking_model=kw.get('stacking_model','assume_additive'),option_ids=ids,state=state)


def test_catalog():
    rules=supported_remolding_hit_rules()
    assert len(rules)==124
    assert len({i//100 for i in rules})==25
    assert 1200101 not in rules and 1400101 not in rules


@pytest.mark.parametrize('oid,key,active,inactive,channel,value',[
    (1200206,'target_boss',True,False,'crit_damage_bonus_pp','5'),
    (1200303,'damage_kind','single','area','crit_damage_bonus_pp','3'),
    (1200404,'damage_kind','area','single','crit_damage_bonus_pp','3.5'),
    (1400206,'target_boss',True,False,'damage_bonus_percent','5.5'),
    (1400306,'damage_kind','single','area','damage_bonus_percent','5.5'),
    (1400406,'damage_kind','area','single','damage_bonus_percent','5.5'),
    (2200305,'element','acid','ice','crit_damage_bonus_pp','1'),
    (2400305,'element','acid','ice','damage_bonus_percent','1.4'),
    (2200705,'active_attack',True,False,'crit_damage_bonus_pp','1.4'),
    (2200805,'out_of_turn',True,False,'crit_damage_bonus_pp','1.4'),
    (2400705,'active_attack',True,False,'damage_bonus_percent','1.8'),
    (2400805,'out_of_turn',True,False,'damage_bonus_percent','1.8'),
    (2201003,'target_within_3',True,False,'damage_bonus_percent','1.2'),
    (2400902,'target_stability_broken',True,False,'damage_bonus_percent','1'),
    (2401003,'target_outside_6',True,False,'damage_bonus_percent','1.2'),
])
def test_conditions(oid,key,active,inactive,channel,value):
    assert resolve([oid],{key:active})['assumed_additive_totals'][channel]==Decimal(value)
    assert resolve([oid],{key:inactive})['assumed_additive_totals'][channel]==0


@pytest.mark.parametrize('ids,state',[
    ([1200201],{}), ([1200201],{'target_boss':1}), ([1200101],{}),
    ([True],{}), ([2200305],{'element':'unknown'}), ([],{'unknown':False}),
    ([2201001,2401001],{'target_within_3':True,'target_outside_6':True}),
    ([1200201]*33,{'target_boss':True}),
])
def test_invalid(ids,state):
    with pytest.raises(ValueError):
        resolve(ids,state)


def test_revision_and_assumption():
    with pytest.raises(ValueError):
        resolve([],{},revision='unknown')
    with pytest.raises(ValueError):
        resolve([],{},stacking_model='confirmed')


def test_additive_occurrences_and_channels():
    result=resolve([1200206,1400206,1400206],{'target_boss':True})
    assert result['assumed_additive_totals']=={'damage_bonus_percent':Decimal('11'),'crit_damage_bonus_pp':Decimal('5')}
    assert len(result['effects'])==3


def test_scenario_no_double_count_and_no_mutation():
    panel={'attack':100,'crit_rate':100,'crit_damage':150}
    effects={'attack_buff_percent':0,'crit_rate_bonus_pp':0,'crit_damage_bonus_pp':0,'damage_bonus_percent':0,'fixed_damage':0}
    hit={'count':1,'target_defense':0,'skill_multiplier':1,'weakness_count':0,'cover_multiplier':1,
         'before':effects,'after':effects,'before_state':{},'after_state':{'target_boss':True}}
    result=compare_remolding_hit_scenarios(revision='1216453',stacking_model='assume_additive',before=panel,after=panel,
        before_option_ids=[],after_option_ids=[1200206,1400206],hits=[hit])
    assert result['expected_total']=={'before':Decimal(150),'after':Decimal(164)}
    assert effects['damage_bonus_percent']==0
    assert result['remolding_effects'][0]['after']['assumed_additive_totals']['crit_damage_bonus_pp']==5
