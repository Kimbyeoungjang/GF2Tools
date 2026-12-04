from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.combat_key_effects import (
    REVISION, key_confirmation_template, key_effect_rules, resolve_key_effects,
    validate_key_comparison,
)
from gfl2tool.services.combat_skill_coefficient_catalog import SKILL_COEFFICIENTS
from gfl2tool.services.combat_scenarios import compare_combat_scenarios
from gfl2tool.services.combat_effect_rules import compare_effect_scenarios
from gfl2tool.services.combat_plan_review import compare_plan_review
from gfl2tool.services.combat_plan_candidates import compare_plan_candidates, SCHEMA
from test_combat_scenarios import group, panel
from test_combat_effect_rules import context
from test_combat_keys import make_review


def resolve(kid, values, state=None):
    return resolve_key_effects(revision=REVISION, key_ids=[kid], confirmations=values, hit_state=state)


@pytest.mark.parametrize('kid,bid,cap,channels,amount', [
    (202605,102609041,1,{'crit_rate','crit_mult'},10),
    (921001,100109083,3,{'crit_rate','crit_mult'},15),
    (921068,1068090821,5,{'crit_mult','hit_damage'},75),
    (921038,103809082,1,{'hit_damage','cover_ignore_unapplied'},None),
])
def test_single_confirmation_multiple_properties(kid,bid,cap,channels,amount):
    key=f'{kid}:{bid}'
    assert key_confirmation_template([kid])=={key:None}
    rows=resolve(kid,{key:True if cap==1 else cap})['effects']
    assert {r['channel'] for r in rows}==channels
    assert len({r['rule_id'] for r in key_effect_rules()[kid]})==2
    if amount is not None:
        assert all(r['percent']==amount for r in rows)
    assert resolve(kid,{key:False if cap==1 else 0})['effects'][0]['active'] is False
    with pytest.raises(ValueError):
        validate_key_comparison([kid],[])


@pytest.mark.parametrize('element,expected', [('fire',48),('physical',0),('ice',0)])
def test_shared_fire_and_critical_buff_element_filter(element,expected):
    rows=resolve(921062,{'921062:106209086':8},{'element':element})['effects']
    assert {r['channel']:r['percent'] for r in rows}=={'crit_mult':48,'hit_damage':expected}
    with pytest.raises(ValueError):
        resolve(921062,{'921062:106209086':8})


@pytest.mark.parametrize('kid,bid,state', [
    (200904,100909021,{'hp_permille':800}),
    (203705,103709031,{'hp_permille':999}),
    (202605,102609041,{'target_defense_debuff':False}),
    (206304,106709041,{'element':'ice'}),
    (921050,105009085,{'element':'acid'}),
    (208205,1082090511,{'element':'fire','out_of_turn':False}),
])
def test_confirmed_effect_conflict(kid,bid,state):
    with pytest.raises(ValueError):
        resolve(kid,{f'{kid}:{bid}':True},state)


def test_auxiliary_not_added_to_damage():
    ids=[901061,901064]
    c=context() | {'key_ids':ids,'key_confirmations':{k:True for k in key_confirmation_template(ids)}}
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[group(target_defense=0,before_context=c,after_context=c)])
    assert r['expected_total']=={'before':100,'after':100}
    assert all(not row['included_in_hit'] for row in r['effect_trace'][0]['before']['key_effects']['effects'])


def test_shared_buff_collision_across_different_keys(monkeypatch):
    from gfl2tool.services import combat_key_effects as rules
    # Simulate a future catalog containing a shared buff across two common keys.
    shared=rules._RULES[901027]
    monkeypatch.setitem(rules._RULES,901035,shared)
    with pytest.raises(ValueError,match='동일 버프 중복'):
        resolve_key_effects(revision=REVISION,key_ids=[901027,901035],
                            confirmations={'901027:10270907':True,'901035:10270907':True})


IDS={raw:next(i for i,v in SKILL_COEFFICIENTS.items() if v[0]==raw) for raw in (1000,1200,1500)}


def variant(hit,after=1200):
    return {k:v for k,v in hit.items() if k!='skill_multiplier'} | {'before_skill_coefficient_id':IDS[1000],'after_skill_coefficient_id':IDS[after]}


def test_side_specific_coefficients():
    r=compare_combat_scenarios(panel(100,0),panel(100,0),[variant(group(target_defense=0,count=2))])
    assert r['expected_total']=={'before':200,'after':240}
    assert r['groups'][0]['skill_coefficient_references_by_side']['after']['multiplier']==Decimal('1.2')


@pytest.mark.parametrize('bad',['missing','both','unknown','override'])
def test_variant_invalid_inputs(bad):
    hit=variant(group())
    if bad=='missing':del hit['after_skill_coefficient_id']
    elif bad=='both':hit['skill_coefficient_id']=IDS[1200]
    elif bad=='unknown':hit['after_skill_coefficient_id']=999999999
    else:hit['after']['skill_multiplier']=1
    with pytest.raises(ValueError):
        compare_combat_scenarios(panel(),panel(),[hit])


def test_candidate_variant_after_allowed_baseline_locked():
    a=make_review()
    a['scenarios'][0]['members']['1'][0]=variant(a['scenarios'][0]['members']['1'][0])
    b=deepcopy(a)
    b['scenarios'][0]['members']['1'][0]['after_skill_coefficient_id']=IDS[1500]
    r=compare_plan_review(**a)
    assert r['scenarios'][0]['members']['1']['skill_coefficient_references_by_side'][0]['after']['skill_id']==IDS[1200]
    result=compare_plan_candidates(schema=SCHEMA,candidates=[{'name':'a','review':a},{'name':'b','review':b}])
    assert result['unique_research_choice']=='b'
    b['scenarios'][0]['members']['1'][0]['before_skill_coefficient_id']=IDS[1200]
    with pytest.raises(ValueError):
        compare_plan_candidates(schema=SCHEMA,candidates=[{'name':'a','review':a},{'name':'b','review':b}])


def test_multi_property_integrated_damage():
    c=context() | {'key_ids':[202605],'key_confirmations':{'202605:102609041':True}}
    b=c | {'key_confirmations':{'202605:102609041':False}}
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,50),after=panel(100,50),hits=[group(target_defense=0,before_context=b,after_context=c)])
    assert r['expected_total']=={'before':125,'after':136}
    assert r['effect_trace'][0]['after']['assumed_crit_rate_bonus_pp']==10
    assert r['effect_trace'][0]['after']['assumed_crit_damage_bonus_pp']==10


@pytest.mark.parametrize('kid,event,points',[(203606,'confirmed_action_end_gain',1),(205201,'confirmed_single_enemy_turn_start_gain',2),(205501,'confirmed_normal_or_single_skill_gain',1),(921025,'confirmed_active_skill_gain',2)])
def test_repeat_resource_event(kid,event,points):
    from gfl2tool.services.combat_key_events import replay_key_events
    a={'event':event,'key_id':kid,'occurrence':1}
    b=a | {'occurrence':3}
    assert replay_key_events(revision=REVISION,key_ids=[kid],events=[a,b])['nominal_remolding_points']==points*2
    for bad in ([a,a],[b,a],[{k:v for k,v in a.items() if k!='occurrence'}],[a|{'occurrence':True}]):
        with pytest.raises(ValueError):
            replay_key_events(revision=REVISION,key_ids=[kid],events=bad)


@pytest.mark.parametrize('kid,points',[(205601,1),(206502,3),(206901,1)])
def test_additional_start_gain(kid,points):
    from gfl2tool.services.combat_key_events import replay_key_events
    a={'event':'confirmed_battle_start_gain','key_id':kid}
    assert replay_key_events(revision=REVISION,key_ids=[kid],events=[a])['nominal_remolding_points']==points
    with pytest.raises(ValueError):
        replay_key_events(revision=REVISION,key_ids=[kid],events=[a,a])
