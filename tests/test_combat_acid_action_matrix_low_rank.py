"""Rank-bound acid lifecycle and integrated low-rank regressions."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_toxic import combined, run, tick, chain
from test_combat_acid_action_matrix_lifecycle import event
from test_combat_acid_action_matrix_area_acid import acid, states
from test_combat_acid_action_matrix_leap_resource import policy, execute, rows
from test_combat_acid_action_matrix_dynamic import model
from test_combat_acid_action_matrix_tick_damage import enable, boundaries
from test_combat_acid_action_matrix_modifiers import enable as modifiers
from test_combat_acid_action_matrix_zeal import zeal
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_vitals import state


@pytest.mark.parametrize('rank,cap,gain,threshold',[(0,10,1,False),(1,10,1,False),(2,15,2,True)])
def test_rank_specific_hits_and_threshold(rank,cap,gain,threshold):
    p=acid(policy(reorder=False),initial=((1,2),(2,cap-1)),rank=rank,counter=2)
    report=execute(p,rows(1,2,3,201),states()); m=model(report)
    a=m['paths'][0]['actions'][0]; grant=a['strong_acid']
    assert m['complete'] and grant['stacks_after']=={1:2+gain+int(threshold),2:cap-1+int(threshold)}
    assert a['klukai_resource']['events'][0]['thresholds']==1
    assert not report['damage_scoring']
    cfg=report['skill_policy']['klukai_resource']
    assert cfg['strong_acid']['cap']==cap and cfg['resource_threshold_grants_enabled']==threshold


@pytest.mark.parametrize('rank,spread',[(0,[]),(1,[2]),(2,[2])])
@pytest.mark.parametrize('order,basis',[('tick_first','1080'),('grant_first','1200')])
def test_rank_action_end_spread_cap_and_duration(rank,spread,order,basis):
    p=combined(rank=rank,acid=((1,9,1),),initial=((1,2),),boundaries=[tick(2,1,1,order,targets=(1,2)),event(2,1,1)])
    before=deepcopy(p); report=run(p); m=model(report); path=m['paths'][0]; es=boundaries(path)
    assert m['complete'] and p==before
    assert es[0]['toxic_action_grant'] and es[0]['toxic_spread_target_ids']==spread
    assert es[0]['nominal_tick_basis']==basis and es[0]['stacks_after']==10
    assert path['projected_strong_acid_durations'][1]==1
    assert path['projected_toxic_durations']==({1:1,2:2} if spread else {1:1})
    assert report['skill_policy']['klukai_resource']['toxic_action_end_and_spread']==bool(rank)


@pytest.mark.parametrize('rank',[0,1])
@pytest.mark.parametrize('n',[11,15])
def test_low_rank_cap_rejects_high_rank_inputs(rank,n):
    with pytest.raises(ValueError): run(combined(rank=rank,acid=((1,n,2),)))
    p=acid(policy(reorder=False),initial=((1,n),),rank=rank)
    with pytest.raises(ValueError): execute(p,rows(1,2,3,201),states())


@pytest.mark.parametrize('rank',[0,1])
def test_death_spread_even_at_rank_zero(rank):
    p=enable(combined(rank=rank,acid=((1,2,2),),initial=((1,2),),boundaries=[tick(2,1,1,'tick_first',targets=(1,))]))
    st=states(); st[1]=state(100,0); st[2]=state(50,0)
    m=model(run(p,st,ch=chain(active=(1,),damages=((1,2,60),(2,3,70)))))
    path=m['paths'][0]; e=boundaries(path)[0]
    assert m['complete'] and not e['toxic_action_grant']
    assert [b['origin'] for b in path['death_chains'][0]['bursts']]==[1,2]
    assert path['projected_toxic_durations']=={3:2}
    assert 1 not in path['projected_strong_acid_stacks']


@pytest.mark.parametrize('rank',[0,1])
def test_low_rank_leap_tusk_and_no_defense_debuff(rank):
    p=zeal(tusk(enable(modifiers(combined(rank=rank,initial=(),acid=((1,10,2),),boundaries=[tick(2,1,1,targets=(1,2))])))),initial=8)
    m=model(run(p)); path=m['paths'][0]
    assert m['complete'] and path['projected_zeal_stacks']==8
    assert boundaries(path)[0]['nominal_tick_basis']=='2000'
    assert path['projected_tusk_counter']==1
    assert m['strong_acid_conditional_tick_expectations']['assumed_damage']=='4000'
    assert path['actions'][0]['hits'][0]['target_modifier_hypothesis']['defense_reduction_permille']==0
