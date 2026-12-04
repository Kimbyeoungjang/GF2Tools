"""Explicit cleanse, removal and provider-death boundaries, not enemy AI."""
from copy import deepcopy

import pytest

from test_combat_acid_action_matrix_toxic import combined, run, tick, chain
from test_combat_acid_action_matrix_leap_resource import B, ULT
from test_combat_acid_action_matrix_dynamic import model, condition
from test_combat_acid_action_matrix_tick_damage import enable, boundaries
from test_combat_acid_action_matrix_zeal import zeal
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def removal(p, cleansable=True):
    p['klukai_resource']['strong_acid']['effect_removal'] = dict(assume_toxic_cleansable=cleansable)
    return p


def event(kind, bid=1, tid=1, effect='toxic', turn=2):
    result = dict(event=kind,before_turn=turn,boundary_id=bid)
    if kind!='provider_death':
        result.update(target_id=tid,effect=effect)
    return result


@pytest.mark.parametrize('rank',range(7))
def test_provider_death_removes_both_and_stops_ticks(rank):
    p=removal(enable(combined(rank=rank,acid=((1,2,2),(2,1,1)),initial=((1,2),(3,1)),boundaries=[
        event('provider_death'),tick(2,1,2,targets=(1,2)),tick(3,3,3,targets=(3,))])))
    old=deepcopy(p)
    m=model(run(p,slots=((1,B,3),(2,B,1),(3,B,2))))
    assert m['complete'] and old==p
    path=m['paths'][0]; es=boundaries(path)
    assert es[0]['removed_strong_acid_target_ids']==[1,2]
    assert es[0]['removed_toxic_target_ids']==[1,3]
    assert all(e['nominal_tick_basis'] is None for e in es)
    assert not path['projected_klukai_provider_alive'] and not path['projected_toxic_durations']
    assert not path['projected_strong_acid_stacks'] and not path['projected_strong_acid_durations']
    assert all(not a['klukai_resource']['events'] for a in path['actions'][1:])
    assert m['strong_acid_conditional_tick_expectations']['assumed_damage']=='0'


@pytest.mark.parametrize('cleansable',[True,False])
def test_cleanse_immunity_and_toxic_assumption(cleansable):
    p=removal(combined(acid=((1,2,2),),boundaries=[event('cleanse',effect='strong_acid'),
        event('cleanse',2),tick(2,1,3,targets=(1,))]),cleansable)
    m=model(run(p,slots=((1,B,3),(2,B,3))))
    assert m['complete']; path=m['paths'][0]; es=boundaries(path)
    assert es[0]['status']=='cleanse_blocked'
    assert es[1]['status']==('cleansed' if cleansable else 'cleanse_blocked')
    assert es[2]['nominal_tick_basis']==('240' if cleansable else '360')
    assert (1 in path['projected_toxic_durations']) is not cleansable
    assert path['projected_klukai_provider_alive']


def test_explicit_removal_can_clear_immune_effect_without_toxic():
    p=removal(combined(acid=((1,3,2),),boundaries=[event('effect_remove',effect='strong_acid'),
        tick(2,1,2,targets=(1,))]))
    m=model(run(p,slots=((1,B,3),(2,B,3))))
    es=boundaries(m['paths'][0]); assert m['complete']
    assert es[0]['removed_strong_acid_target_ids']==[1] and not es[0]['removed_toxic_target_ids']
    assert es[1]['tick_stacks']==1 and es[1]['nominal_tick_basis']=='120'
    assert not es[0]['actual_removal_execution_confirmed']


def test_removal_prevents_death_explosion():
    p=removal(combined(boundaries=[event('cleanse')]))
    st=states(); st[1]=state(100,0)
    m=model(run(p,st,slots=((1,B,3),(2,B,1)),ch=chain(active=(1,),damages=())))
    assert m['complete']; path=m['paths'][0]
    assert path['projected_targets'][1]['hp']==0
    assert all(not r['bursts'] for r in path['death_chains'])


def test_ticks_before_death_are_retained_and_tusk_freezes():
    p=removal(zeal(tusk(enable(combined(initial=(),acid=((1,2,2),),boundaries=[
        tick(2,1,1,targets=(1,)),event('provider_death',2),tick(2,1,3,targets=(1,))])),counter=4)))
    m=model(run(p,slots=((1,B,3),(2,B,3))))
    assert m['complete']; path=m['paths'][0]; es=boundaries(path)
    assert es[0]['nominal_tick_basis'] is not None and es[2]['nominal_tick_basis'] is None
    assert path['projected_tusk_counter']==5
    assert path['projected_zeal_stacks']==path['actions'][0]['zeal']['stacks_after']
    assert 'tusk' not in path['actions'][1]
    assert path['actions'][1]['klukai_resource']['events']==[]
    assert path['projected_resources'][1052]==path['actions'][1]['skill_selection']['resources_before'][1052]


def test_dead_provider_cast_blocked():
    p=removal(combined(boundaries=[event('provider_death')]))
    p['units']=p['units'][:1]
    m=model(run(p,slots=((2,ULT,3),)))
    assert not m['complete']; path=m['paths'][0]
    assert not path['projected_klukai_provider_alive']
    assert 'klukai_provider_dead' in path['actions'][0]['skill_selection']['candidates'][0]['blocking_reasons']
    assert not path['actions'][0]['hits']


@pytest.mark.parametrize('bad',['missing_opt_in','duplicate_death','unknown_target','unknown_effect','bad_boolean','bad_order','death_target','duplicate_event'])
def test_invalid_removal_input(bad):
    p=removal(combined(boundaries=[event('cleanse')]))
    cfg=p['klukai_resource']['strong_acid']; es=cfg['boundaries']
    if bad=='missing_opt_in': cfg.pop('effect_removal')
    if bad=='duplicate_death': es[:]=[event('provider_death'),event('provider_death',2)]
    if bad=='unknown_target': es[0]['target_id']=99
    if bad=='unknown_effect': es[0]['effect']='other'
    if bad=='bad_boolean': cfg['effect_removal']['assume_toxic_cleansable']=1
    if bad=='bad_order': es[:]=[event('cleanse',turn=3),event('cleanse',2,turn=2)]
    if bad=='death_target': es[:]=[dict(event('provider_death'),target_id=1)]
    if bad=='duplicate_event': es.append(dict(es[0]))
    with pytest.raises(ValueError): run(p,slots=((1,B,3),(3,B,3)))


def test_provider_death_disables_defense_and_branch_deaths():
    from test_combat_acid_action_matrix_modifiers import enable as modifiers
    p=modifiers(removal(combined(rank=5,acid=((1,15,2),),initial=((1,2),),boundaries=[event('provider_death')])))
    sid=p['units'][0]['skills'][0]['skill_id']
    st=states(); st[1]=state(90,0)
    rr=[condition(1,attack=100,defense=100),condition(2,attack=100,defense=100,critical=None,rate=25)]
    m=model(run(p,st,rr,slots=((1,sid,3),(2,B,1))))
    assert m['complete'] and [x['probability'] for x in m['paths']]==['3/4','1/4']
    for path in m['paths']:
        hit=path['actions'][1]['hits'][0]
        mod=hit['target_modifier_hypothesis']
        assert mod['strong_acid_stacks']==0 and not mod['toxic_active']
        assert not path['projected_klukai_provider_alive'] and not path['projected_strong_acid_stacks']
        assert all(not report['bursts'] for report in path['death_chains'])
    assert m['paths'][1]['projected_targets'][1]['hp']==0


def test_gap_resource_freeze_after_death_only():
    p=removal(combined(initial=(),boundaries=[event('provider_death',turn=3)]))
    unit=p['units'][0]; unit['initial_points']=0; unit['turn_gain']=1
    m=model(run(p,slots=((1,B,3),(5,B,3))))
    assert m['complete']
    assert m['paths'][0]['projected_resources'][1052]['points']==1


def test_removal_idempotent_and_provider_death_does_not_affect_other_targets_hp():
    p=removal(combined(initial=((1,2),),acid=((2,2,2),),boundaries=[
        event('effect_remove'),event('effect_remove',2),event('cleanse',3,tid=3),event('provider_death',4)]))
    m=model(run(p,slots=((1,B,3),(2,B,3))))
    assert m['complete']; path=m['paths'][0]; es=boundaries(path)
    assert [e['status'] for e in es]==['explicitly_removed','inactive','inactive','provider_dead_effects_removed']
    assert path['projected_targets'][1]['hp']==path['projected_targets'][2]['hp']==1000
    assert not path['projected_deaths'] and not path['death_chains']
