"""Source-bound opt-in Sweet Sleep and Dream Guardian damage hypotheses."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_night import prepare, add_klukai_basic
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_night import night_damage_terms, night_tick, night_receipt


def enable(n):
    n['damage_buffs']=dict(assume_operands_exclude_night_bonuses=True,assume_hit_damage_additive=True,
        assume_guardian_two_rounds_refresh=True,assume_guardian_each_range_support=True)


def first(rank=4,enabled=True):
    p,sid,ult,g,n=prepare(rank=rank)
    if enabled:
        enable(n)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    return m['paths'][0]


@pytest.mark.parametrize('rank,damage,stacks',[(0,143,1),(2,143,1),(3,156,2),(4,156,2),(6,156,2)])
def test_rank_damage_all_direct_targets(rank,damage,stacks):
    path=first(rank)
    a,b=path['actions']
    assert [h['predicted_damage'] for h in a['hits'][:2]]==[damage,damage]
    assert a['hits'][-1]['predicted_damage']==80
    assert a['hits'][-1]['target_modifier_hypothesis']['mechty_guardian_bonus_permille']==300
    assert b['hits'][0]['predicted_damage']==130
    assert path['projected_mechty_night']['sweet_sleep_stacks']==stacks
    assert path['projected_mechty_night']['guardian_remaining']=={1021:2,1051:2,1052:2}
    assert a['mechty_guardian_activation']['activation_count']==1
    assert a['mechty_guardian_activation']['parent_consumed'] is False
    assert a['mechty_guardian_activation']['child_consumed_after_support'] is True
    if rank>=4:
        assert [h['assumed_damage'] for h in a['mechty_area']['fixed_hits']]==[50,50]


def test_legacy_opt_out():
    path=first(enabled=False)
    a=path['actions'][0]
    assert [h['predicted_damage'] for h in a['hits']]==[130,130,65]
    assert 'guardian_remaining' not in path['projected_mechty_night']
    assert 'mechty_guardian_activation' not in a


@pytest.mark.parametrize('field', ['assume_operands_exclude_night_bonuses','assume_hit_damage_additive','assume_guardian_two_rounds_refresh','assume_guardian_each_range_support'])
def test_required_assumption(field):
    p,sid,ult,g,n=prepare(); enable(n); n['damage_buffs'][field]=False
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


@pytest.mark.parametrize('sid', [102108011,102108031,102109081])
def test_reviewed_range_support_terms(sid):
    s=((),(),0,3,1,((1021,1),(1051,1)))
    assert night_damage_terms(s,dict(skill_id=sid,doll_id=1021,hit_source='hypothetical_peritya_support'))==(0,300)
    assert night_damage_terms(s,dict(skill_id=sid,doll_id=1021,hit_source='direct'))==(0,0)
    assert night_damage_terms(s[:5]+((),),dict(skill_id=sid,doll_id=1021,hit_source='hypothetical_peritya_support'))==(0,0)


def test_tick_and_no_cross_owner_leak():
    s=((),(),3,2,2,((1021,1),(1051,2)))
    assert night_tick(s,1,1)==((),(),2,2,1,((1051,1),))
    e=night_tick(s,2,1)
    assert night_receipt(e)['guardian_remaining']=={}
    assert night_receipt(e)['sweet_sleep_bonus_permille']==0
    for sid,did in ((10520402,1052),(10210501,1021)):
        assert night_damage_terms(s,dict(skill_id=sid,doll_id=did,hit_source='direct'))==(0,0)


def test_basic_bonus_additive_and_expiration():
    p,sid,ult,g,n=prepare(rank=4); enable(n); add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3),(4,10520101,3)])
    assert m['complete']
    a=m['paths'][0]['actions']
    assert a[2]['hits'][0]['predicted_damage']==176
    assert a[3]['hits'][0]['predicted_damage']==80
    assert m['paths'][0]['projected_mechty_night']['guardian_remaining']=={}


def test_repeat_cast_stack_cap_and_refresh():
    p,sid,ult,g,n=prepare(rank=3); enable(n); n['cooldown']=1
    n['casts'].append(dict(turn=3,skill_id=10510702,point_cost=0))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    a=m['paths'][0]['actions'][-1]
    assert a['hits'][0]['predicted_damage']==104
    assert a['preceding_mechty_night_cast']['after']['guardian_remaining']=={1021:2,1051:2,1052:2}
    assert m['paths'][0]['projected_mechty_night']['sweet_sleep_stacks']==3


def test_outside_dream_grants_guardian_not_sleep():
    p,sid,ult,g,n=prepare(remaining=1); enable(n); add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10520101,3)])
    assert m['complete']
    v=m['paths'][0]['projected_mechty_night']
    assert v['sweet_sleep_bonus_permille']==0 and v['guardian_remaining'][1021]==2


def test_second_support_same_turn_not_consumed():
    p,sid,ult,g,n=prepare(rank=4); enable(n)
    p['peritya_support']['rules'].append(dict(source_case_id=2,case_id=224,spatial_hits=[dict(target_id=1,case_id=225),dict(target_id=2,case_id=226)]))
    p['klukai_resource']['ultimate_area']['casts'][0]['secondary_targets'][0]['base_damage']=100
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203,224,225,226)]
    saved=deepcopy(p)
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=[(2,sid,1),(2,ult,3)],ch=chain(active=(),damages=())))
    assert m['complete'] and p==saved
    a,b=m['paths'][0]['actions']
    assert a['mechty_guardian_activation']['activation_count']==b['mechty_guardian_activation']['activation_count']==1
    assert a['hits'][-1]['predicted_damage']==b['hits'][-1]['predicted_damage']==80


def test_range_recipient_not_same_as_support_range():
    p,sid,ult,g,n=prepare(); enable(n)
    g['allies']['units'][0].update(tile=[11,4],budget=0)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['peritya_support']['fired'] and a['hits'][-1]['predicted_damage']==50
    assert 'mechty_guardian_activation' not in a
    assert a['preceding_mechty_night_cast']['nominal_buff_recipient_ids']==[1051,1052]


def test_critical_branch_uses_sleep_bonus_without_changing_rate():
    p,sid,ult,g,n=prepare(rank=3); enable(n)
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=[(2,sid,1),(2,ult,3)],ch=chain(active=(),damages=())))
    assert m['complete']
    assert {path['probability'] for path in m['paths']}=={'1/4','3/4'}
    assert {path['actions'][0]['hits'][0]['predicted_damage'] for path in m['paths']}=={156,234}
