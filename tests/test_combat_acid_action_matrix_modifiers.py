"""Exact opt-in target modifiers, action snapshot and conditional state changes."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_acid_action_matrix_toxic import combined, run, tick, event, chain
from test_combat_acid_action_matrix_leap_resource import B
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def enable(p, mode='per_stack_percent'):
    p['klukai_resource']['strong_acid']['target_modifiers']=dict(defense_mode=mode,
        assume_base_defense_excludes_strong_acid=True,assume_base_and_terms_exclude_toxic_bonus=True,
        assume_action_start_snapshot=True)
    return p


def hits(report):
    return [h for a in model(report)['paths'][0]['actions'] for h in a['hits']]


@pytest.mark.parametrize('rank,mode,reduction,bonus',[(2,'per_stack_percent',150,0),(4,'single_percent',10,0),
    (5,'per_stack_percent',150,300),(6,'single_percent',10,300)])
def test_exact_defense_and_active_bonus(rank,mode,reduction,bonus):
    p=enable(combined(rank=rank,acid=((1,15,2),),initial=((1,2),)),mode)
    sid=p['units'][0]['skills'][0]['skill_id']
    rr=[condition(1,attack=100,defense=100),condition(2,attack=100,defense=100)]
    before=deepcopy((p,rr)); report=run(p,rr=rr,slots=((1,B,1),(2,sid,1)))
    assert model(report)['complete'] and (p,rr)==before
    a,b=hits(report); assert a['target_modifier_hypothesis']['toxic_active_attack_bonus_permille']==0
    mod=b['target_modifier_hypothesis']; assert mod['defense_reduction_permille']==reduction
    assert mod['effective_defense']==str(100*(1-Fraction(reduction,1000)))
    assert mod['toxic_active_attack_bonus_permille']==bonus
    assert a['predicted_damage']==int(Fraction(13000,200-reduction//10))
    assert b['predicted_damage']==int(Fraction(10000,200-reduction//10)*(1+Fraction(bonus,1000)))
    assert report['skill_policy']['klukai_resource']['stack_dependent_damage_recomputed'] and not report['damage_scoring']


def test_expiry_changes_next_hit_and_legacy_remains():
    p=combined(rank=5,acid=((1,10,1),),initial=((1,1),),boundaries=[event(2,1,1)])
    sid=p['units'][0]['skills'][0]['skill_id']; rr=[condition(1,attack=100,defense=100),condition(2,attack=100,defense=100)]
    slots=((1,sid,1),(2,B,1))
    # The first hit refreshes acid; two steps remove it, while toxic expires on the first.
    p['klukai_resource']['strong_acid']['boundaries'].append(event(2,1,2))
    old=run(p,rr=rr,slots=slots); new=run(enable(p),rr=rr,slots=slots)
    assert model(old)['complete'] and model(new)['complete']
    assert 'target_modifier_hypothesis' not in hits(old)[0]
    a,b=hits(new); assert a['target_modifier_hypothesis']['toxic_active_attack_bonus_permille']==300
    assert b['target_modifier_hypothesis']['strong_acid_stacks']==0
    assert b['target_modifier_hypothesis']['toxic_active'] is False
    assert hits(old)[1]['predicted_damage']==b['predicted_damage']==65


def test_spread_enables_next_action_not_previous():
    p=enable(combined(rank=5,boundaries=[tick(2,1,1,targets=(1,2))]))
    sid=p['units'][0]['skills'][0]['skill_id']; rr=[condition(1,attack=100),condition(2,attack=100)]
    report=run(p,rr=rr,slots=((1,B,2),(2,sid,2)))
    a,b=hits(report); assert not a['target_modifier_hypothesis']['toxic_active']
    assert b['target_modifier_hypothesis']['toxic_active_attack_bonus_permille']==300
    assert b['predicted_damage']==130 and model(report)['strong_acid_nominal_tick_basis_expectation']=='120'


def test_critical_death_spread_changes_future_bonus_and_expectation():
    p=enable(combined(rank=5)); sid=p['units'][0]['skills'][0]['skill_id']; st=states(); st[1]=state(150,0)
    rr=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=100)]
    m=model(run(p,st,rr,slots=((1,B,1),(2,sid,2)),ch=chain(active=(1,),damages=((1,2,0),))))
    assert m['complete']
    assert [path['probability'] for path in m['paths']]==['3/4','1/4']
    assert [path['actions'][1]['hits'][0]['predicted_damage'] for path in m['paths']]==[100,130]
    assert m['conditional_expectations']['effective_hp_loss']=='485/2'


@pytest.mark.parametrize('field,value',[('defense_mode','auto'),('assume_base_defense_excludes_strong_acid',False),
    ('assume_base_and_terms_exclude_toxic_bonus',False),('assume_action_start_snapshot',1)])
def test_invalid_modifier_assumptions(field,value):
    p=enable(combined()); p['klukai_resource']['strong_acid']['target_modifiers'][field]=value
    with pytest.raises(ValueError): run(p)


def test_support_uses_own_target_defense_not_toxic_bonus_or_new_grant():
    from test_combat_acid_action_matrix_leap_resource import policy
    p=enable(combined(rank=5,acid=((1,10,2),),initial=((1,2),)))
    p['units']=[u for u in p['units'] if u['doll_id']==1052]
    sp=policy(reorder=False)
    p['peritya_support']=sp['peritya_support']
    p['units'].append(sp['units'][-1])
    sid=p['units'][0]['skills'][0]['skill_id']
    rr=[condition(1,attack=100,defense=100),condition(201,attack=100,defense=100)]
    report=run(p,rr=rr,slots=((1,sid,1),))
    assert model(report)['complete']
    a,b=hits(report)
    assert a['predicted_damage']==68 and b['predicted_damage']==26
    assert b['target_modifier_hypothesis']['strong_acid_stacks']==10
    assert b['target_modifier_hypothesis']['toxic_active_attack_bonus_permille']==0


def test_target_policy_can_change_when_toxic_bonus_enabled():
    from test_combat_acid_action_matrix_skill_policy import choice
    p=combined(rank=5,initial=((2,2),))
    p['units']=[u for u in p['units'] if u['doll_id']==1052]
    sid=p['units'][0]['skills'][0]['skill_id']
    p['choices']=[choice(1,101,sid,2)]
    rr=[condition(1,attack=110),condition(101,attack=100)]
    old=run(p,rr=rr,slots=((1,sid,1),)); new=run(enable(p),rr=rr,slots=((1,sid,1),))
    assert hits(old)[0]['case_id']==1 and hits(new)[0]['case_id']==101
    assert hits(new)[0]['predicted_damage']==130


def test_all_rounding_models_zero_modifier_match_original():
    p=combined(rank=5,initial=())
    p['units']=[u for u in p['units'] if u['doll_id']==1052]
    sid=p['units'][0]['skills'][0]['skill_id']; r=condition(1,attack='100.25',defense='80.75',critical=None,rate=37)
    r['operands']['terms']=[dict(scalar='hit_damage',raw_permille=125),dict(scalar='element_add_poison',raw_permille=50)]
    old=run(p,rr=[r],slots=((1,sid,1),)); new=run(enable(p),rr=[r],slots=((1,sid,1),))
    for a,b in zip(old['pairs'][0]['models'],new['pairs'][0]['models']):
        assert a['conditional_expectations']==b['conditional_expectations']
        assert [v['probability'] for v in a['paths']]==[v['probability'] for v in b['paths']]
