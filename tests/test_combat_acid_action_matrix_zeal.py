"""Klukai zeal action snapshots and leap coefficient regression."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_matrix_zeal import advance_zeal, configure_zeal
from test_combat_acid_action_matrix_toxic import combined, run, tick
from test_combat_acid_action_matrix_leap_resource import B, ULT
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_tick_damage import enable, boundaries
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_modifiers import enable as modifiers


def zeal(p, initial=3, leap=True):
    p['klukai_resource']['zeal'] = dict(initial_stacks=initial,leap_key=leap,
        assume_action_start_snapshot=True,assume_resource_occurrence_granularity=True,
        assume_base_excludes_zeal=True,assume_tick_coefficient_only=True,assume_no_other_zeal_changes=True)
    return p


def test_tick_and_own_snapshot():
    p=zeal(combined(initial=(),acid=((1,2,2),),boundaries=[tick(2,1,1,targets=(1,2))]))
    original=deepcopy(p); m=model(run(p)); path=m['paths'][0]; a,b=path['actions']
    assert p==original and m['complete']
    assert a['zeal']['stacks_after']==4 and b['zeal']['stacks_before']==4
    assert b['zeal']['stacks_after']==5 and path['projected_zeal_stacks']==5
    assert b['hits'][0]['target_modifier_hypothesis']['zeal_acid_bonus_permille']==200
    assert 'target_modifier_hypothesis' not in a['hits'][0]
    assert boundaries(path)[0]['nominal_tick_basis']=='320'
    assert m['zeal_final_expectation']=='5'


def test_without_leap_and_legacy():
    p=combined(initial=(),acid=((1,2,2),),boundaries=[tick(2,1,1,targets=(1,2))]); old=model(run(p))
    m=model(run(zeal(p,leap=False)))
    assert old['strong_acid_nominal_tick_basis_expectation']==m['strong_acid_nominal_tick_basis_expectation']=='240'
    assert 'projected_zeal_stacks' not in old['paths'][0]
    assert m['paths'][0]['actions'][-1]['hits'][0]['predicted_damage']>old['paths'][0]['actions'][-1]['hits'][0]['predicted_damage']


def test_prior_action_gain_updates_tick_and_combines_modifiers():
    p=zeal(modifiers(combined(rank=5,initial=(),acid=((1,2,2),),boundaries=[tick(2,1,1,targets=(1,2))])))
    sid=p['units'][0]['skills'][0]['skill_id']; m=model(run(p,slots=((1,sid,3),(2,B,3))))
    path=m['paths'][0]; a,b=path['actions']; assert m['complete']
    assert a['zeal']['stacks_after']==4 and b['zeal']['stacks_before']==4
    assert boundaries(path)[0]['nominal_tick_basis']=='320'
    assert a['hits'][0]['target_modifier_hypothesis']['zeal_acid_bonus_permille']==150
    assert 'zeal_acid_bonus_permille' not in b['hits'][0]['target_modifier_hypothesis']


def test_conditional_tick_and_tusk_independent():
    p=zeal(tusk(enable(combined(initial=(),acid=((1,2,2),),boundaries=[tick(2,1,1,targets=(1,2))]))),initial=12)
    m=model(run(p)); path=m['paths'][0]; assert m['complete']
    assert path['projected_zeal_stacks']==12 and path['projected_tusk_counter']==1
    assert boundaries(path)[0]['nominal_tick_basis']=='480'
    assert m['strong_acid_conditional_tick_expectations']['assumed_damage']=='960'
    assert path['actions'][-1]['tusk']['coefficient_permille']==1100


@pytest.mark.parametrize('rank,initial,expected',[(0,7,8),(1,8,8),(2,11,12),(6,12,12)])
def test_rank_cap_and_cause_filter(rank,initial,expected):
    cfg=configure_zeal(zeal({'klukai_resource':{}},initial,False)['klukai_resource']['zeal'],rank)
    leaf=dict(complete=True,actions=[dict(doll_id=1052)])
    value,r=advance_zeal(cfg,rank,initial,leaf,[dict(cause='own_active_damage'),dict(cause='ally_support_key')])
    assert value==expected and len(r['events'])==1
    assert advance_zeal(cfg,rank,initial,dict(leaf,complete=False),[])[0]==initial


@pytest.mark.parametrize('field,value',[('initial_stacks',13),('initial_stacks',True),('leap_key',1),('assume_action_start_snapshot',False),('assume_base_excludes_zeal',False),('assume_tick_coefficient_only',False)])
def test_invalid_config(field,value):
    p=zeal(combined()); p['klukai_resource']['zeal'][field]=value
    with pytest.raises(ValueError): run(p)


def test_conflicting_tusk_key_rejected():
    with pytest.raises(ValueError,match='도약키'): run(zeal(tusk(combined()),leap=False))


def test_probability_branch_separates_zeal_and_tick():
    p=zeal(combined(initial=(),acid=((1,2,2),),boundaries=[tick(2,1,1,targets=(1,2))]))
    rr=[condition(1,attack='0.6',critical=None,rate=25),condition(2,attack=100)]
    m=model(run(p,rr=rr)); assert m['complete']
    a,b=m['paths']; assert [v['probability'] for v in (a,b)]==['3/4','1/4']
    assert [v['projected_zeal_stacks'] for v in (a,b)]==[4,5]
    assert [boundaries(v)[0]['nominal_tick_basis'] for v in (a,b)]==['300','320']
    assert m['zeal_final_expectation']=='17/4'
    assert m['strong_acid_nominal_tick_basis_expectation']=='305'
    assert [v['actions'][-1]['hits'][0]['predicted_damage'] for v in (a,b)]==[115,120]


@pytest.mark.parametrize('rank,expected',[(0,4),(1,4),(2,7)])
def test_standalone_zeal_with_peritya(rank,expected):
    from test_combat_acid_action_matrix_leap_resource import klukai, leap_policy, execute, rows
    p=zeal(klukai(leap_policy(),rank=rank,key=True),initial=3,leap=False)
    m=model(execute(p,rows(1,2,3,221))); path=m['paths'][0]
    assert m['complete'] and path['projected_zeal_stacks']==expected
    first=path['actions'][0]
    assert first['hits'][0]['target_modifier_hypothesis']['zeal_acid_bonus_permille']==150
    assert 'target_modifier_hypothesis' not in first['hits'][1]
    assert all(e['cause']!='ally_support_key' for e in first['zeal']['events'])
