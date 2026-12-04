"""Rank-six field activation, isolated from enemy action-end events."""
from copy import deepcopy

import pytest

from test_combat_acid_action_matrix_toxic_cast import setup
from test_combat_acid_action_matrix_toxic import run, chain, tick
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_zeal import zeal
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def global_setup(rank=6, initial=(), acid=(), attack=1000, factors=None, damage=None, count=False):
    p,_=setup(rank,initial=initial,acid=acid,damage=damage if damage is not None else
        tuple((a,b,10) for a in range(1,4) for b in range(1,4)),count=count)
    ult=p['units'][0]['skills'][0]; ult['cost']=0
    cfg=p['klukai_resource']['toxic_cast']; cfg['assume_no_rank6_global_activation']=False
    cfg['global_ultimate']=dict(attack=attack,tick_areas=[dict(target_id=i,tick_target_ids=[i],
        tick_damage_factors=[dict(target_id=i,factor_permille=(factors or {}).get(i,1000))]) for i in range(1,4)],
        assume_after_action_grants=True,assume_snapshot_origins=True,assume_ticks_then_forced_id_order=True,
        assume_explicit_factors_floor=True,assume_no_enemy_action_or_duration_step=True,assume_no_other_global_effects=True)
    return p,ult['skill_id']


def test_post_grant_all_field_and_no_enemy_boundary():
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),(2,3,2)))
    st=states(); before=deepcopy((p,st)); r=run(p,st,slots=((1,ult,3),)); m=model(r); path=m['paths'][0]
    assert (p,st)==before and m['complete'] and not r['damage_scoring']
    g=path['actions'][0]['global_ultimate']
    assert g['acid_origin_ids']==[1,2,3] and g['toxic_origin_ids']==[1,3]
    assert [x['nominal_tick_basis'] for x in g['ticks']]==['240','360','120']
    assert path['projected_strong_acid_durations']=={1:1,2:2,3:2}
    assert path['projected_strong_acid_stacks']=={1:2,2:3,3:1}
    assert not g['enemy_action_end'] and not g['duration_step']
    assert [b['origin'] for b in g['forced_chain']['bursts']]==[1,3]
    assert m['global_ultimate_expectations']['assumed_damage']=='720'
    assert m['global_ultimate_expectations']['forced_burst_damage']=='40'
    assert m['strong_acid_nominal_tick_basis_expectation']=='0'
    assert r['skill_policy']['klukai_resource']['forced_rank6_global_activation_included']


@pytest.mark.parametrize('count',[False,True])
def test_leap_and_tusk_counter_order(count):
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),),count=count)
    tusk(zeal(p,initial=12),counter=7)
    m=model(run(p,slots=((1,ult,3),))); path=m['paths'][0]; a=path['actions'][0]
    assert m['complete'] and a['tusk']['counter']==7
    assert [r['nominal_tick_basis'] for r in a['global_ultimate']['ticks']]==['480','240']
    assert path['projected_tusk_counter']==9+2*int(count)
    assert [e['cause'] for e in a['tusk_counter']['events']]==['strong_acid_tick']*2+['toxic_forced_burst']*(2*int(count))


def test_dead_origin_skipped_and_no_new_forced_origin():
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),(2,3,1)))
    cfg=p['klukai_resource']['toxic_cast']['global_ultimate']; cfg['tick_areas'][0].update(tick_target_ids=[1,2],tick_damage_factors=[dict(target_id=i,factor_permille=1000) for i in (1,2)])
    st=states(); st[1]=state(100,0); st[2]=state(100,0)
    m=model(run(p,st,slots=((1,ult,3),),ch=chain(active=(1,),damages=())))
    path=m['paths'][0]; g=path['actions'][0]['global_ultimate']
    assert m['complete'] and [x['status'] for x in g['ticks']]==['conditional_tick','target_dead','conditional_tick']
    assert [d['target_id'] for d in path['projected_deaths']]==[1,2]
    assert path['projected_strong_acid_stacks']=={3:1}
    assert [b['origin'] for b in g['forced_chain']['bursts']]==[3]


def test_death_chain_and_global_counter_no_double_count():
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),(2,3,1)),count=True)
    tusk(p,counter=7); st=states(); st[1]=state(100,0)
    m=model(run(p,st,slots=((1,ult,3),),ch=chain(active=(1,),damages=((1,2,20),))))
    path=m['paths'][0]; a=path['actions'][0]; assert m['complete']
    assert [e['cause'] for e in a['tusk_counter']['events']]==['strong_acid_tick','toxic_death_burst','strong_acid_tick','strong_acid_tick','toxic_forced_burst']
    assert path['projected_tusk_counter']==12
    assert a['global_ultimate']['toxic_origin_ids']==[1,3]
    assert [b['origin'] for b in a['global_ultimate']['forced_chain']['bursts']]==[3]
    assert path['projected_toxic_durations']=={2:2,3:2}


def test_missing_forced_damage_blocks_expectation():
    p,ult=global_setup(damage=())
    m=model(run(p,slots=((1,ult,3),)))
    assert not m['complete'] and all(x is None for x in m['global_ultimate_expectations'].values())


def test_missing_tick_chain_blocks_expectation():
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),)); st=states(); st[1]=state(50,0)
    m=model(run(p,st,slots=((1,ult,3),),ch=chain(active=(1,),damages=())))
    assert not m['complete'] and m['global_ultimate_expectations']['ticks'] is None


def test_branch_expectation_exact():
    p,ult=global_setup(acid=((3,1,1),),initial=((3,1),)); st=states(); st[3]=state(125,0)
    m=model(run(p,st,[condition(1,attack=100,critical=None,rate=25)],slots=((1,ult,3),),ch=chain(active=(3,),damages=((3,2,10),))))
    assert m['complete']
    assert m['global_ultimate_expectations']['ticks']=='3/4'
    assert m['global_ultimate_expectations']['nominal_tick_basis']=='270'


def test_nonultimate_does_not_activate_and_followup():
    p,ult=global_setup(); b=p['units'][0]['skills'][1]['skill_id']
    m=model(run(p,slots=((1,b,3),(2,ult,3)))); path=m['paths'][0]
    assert m['complete'] and 'global_ultimate' not in path['actions'][0]
    assert m['global_ultimate_expectations']['casts']=='1'


@pytest.mark.parametrize('change',[
    lambda c:c.update(attack=0),lambda c:c.update(assume_after_action_grants=False),
    lambda c:c['tick_areas'].pop(),lambda c:c['tick_areas'][1].update(target_id=1),
    lambda c:c['tick_areas'][0].update(tick_target_ids=[1,1]),
    lambda c:c['tick_areas'][0].update(tick_target_ids=[9]),
    lambda c:c['tick_areas'][0]['tick_damage_factors'][0].update(factor_permille=-1),
])
def test_invalid_configuration(change):
    p,ult=global_setup(); change(p['klukai_resource']['toxic_cast']['global_ultimate'])
    with pytest.raises(ValueError): run(p,slots=((1,ult,3),))


def test_lower_rank_rejected():
    p,ult=global_setup(rank=5)
    with pytest.raises(ValueError): run(p,slots=((1,ult,3),))


def test_narrow_ultimate_variant():
    p,_=global_setup(); p['units'][0]['skills'][0]['skill_id']=10520413
    m=model(run(p,slots=((1,10520413,3),))); assert m['complete']
    assert m['global_ultimate_expectations']['casts']=='1'
    assert m['paths'][0]['actions'][0]['global_ultimate']['acid_origin_ids']==[3]


def test_global_wipe_skips_next_action():
    p,ult=global_setup(acid=((1,2,1),(2,3,1)),attack=10000)
    st={i:state(200,0) for i in range(1,4)}
    m=model(run(p,st,slots=((1,ult,3),(2,p['units'][0]['skills'][1]['skill_id'],3))))
    path=m['paths'][0]
    assert m['complete'] and path['terminal_reason']=='all_declared_targets_dead'
    assert path['completed_actions']==1 and len(path['projected_deaths'])==3
    assert path['effective_hp_loss']==600 and path['projected_strong_acid_stacks']=={}
    assert path['projected_toxic_durations']=={}


def test_followup_enemy_boundary_is_separate():
    p,ult=global_setup(acid=((1,2,1),),attack=100)
    p['klukai_resource']['strong_acid']['boundaries']=[tick(2,1,1,targets=(1,))]
    m=model(run(p,slots=((1,ult,3),(2,p['units'][0]['skills'][1]['skill_id'],3))))
    path=m['paths'][0]; assert m['complete']
    assert m['global_ultimate_expectations']['nominal_tick_basis']=='36'
    assert m['strong_acid_nominal_tick_basis_expectation']=='240'
    assert path['actions'][1]['strong_acid']['preceding_boundaries'][0]['toxic_action_grant'] is False
    assert path['projected_strong_acid_durations'][1]==1
