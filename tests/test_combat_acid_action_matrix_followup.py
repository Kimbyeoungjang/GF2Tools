"""Observed checkpoints, declared continuations and conditional death chains."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.acid_matrix_followup import _chain
from test_combat_acid_action_matrix_buffs import klukai_fixture, kplan
from test_combat_acid_action_matrix_vitals import attach, fixture
from test_combat_acid_vitals import hit, state


def _setup():
    b,r = klukai_fixture()
    # Same first action, alternatives for the second target. The original
    # first target dies; only the other target is a viable continuation.
    r['search']['permute_turns'] = []
    from test_combat_acid_resolved_schedule import expanded_fact
    fact = expanded_fact(2,(1,))
    fact.pop('turn'); fact.pop('action_index')
    r['search']['domains'] = [dict(turn=1,action_index=2,alternatives=[dict(
        skill_position=2,target_ids=[1],fact=fact)])]
    p=kplan(b,r)['action_matrix']; attach(r,p,extra=[3])
    p=kplan(b,r)['action_matrix']
    ref=p['target_vitals']['pairs'][0]['timeline'][0]
    r['target_vitals']['pairs'][0]['receipts']=[hit(ref,state(100),state(0),110)]
    r['followup_plan']=dict(pairs=[dict(pair_id=1,turn=1,after_action=1,death_chain=None)])
    return b,r


def _cfg(*,order='spread_before_damage',active=(1,),damages=((1,2,120),(2,3,120)),distance=3):
    return dict(provider_alive=True,active_toxic_ids=list(active),spread_order=order,
                distances=[dict(a=1,b=2,distance=distance),dict(a=1,b=3,distance=6),dict(a=2,b=3,distance=3)],
                damage=[dict(origin=a,target_id=b,damage=d) for a,b,d in damages])


def _obs():
    return dict(final_targets={1:state(0),2:state(100),3:state(100)},
                observed_deaths=[dict(target_id=1,cause=dict(turn=1,action_index=1),linked_death_burst_occurrence=None)])


def test_matrix_reselects_same_loadout_and_prefix():
    b,r=_setup(); before=deepcopy(r)
    matrix=kplan(b,r)['action_matrix']
    assert r==before
    row=matrix['target_followup']['pairs'][0]
    assert [x['pair_id'] for x in row['alternatives']]==[1,2]
    assert [x['status'] for x in row['alternatives']]==['targets_alive_under_checkpoint','blocked_dead_target']
    assert not row['observations_reused'] and not row['actual_action_legality_confirmed']
    assert matrix['evaluation']['status']=='blocked_target_vitals_research'
    assert matrix['target_vitals']['pairs'][1]['final_targets'][1]['hp']==100


def test_integrated_chain_filters_next_target_without_mutation():
    b,r=_setup(); r['followup_plan']['pairs'][0]['death_chain']=_cfg()
    before=deepcopy(r); matrix=kplan(b,r)['action_matrix']
    row=matrix['target_followup']['pairs'][0]; chain=row['death_chain']
    assert r==before and chain['complete']
    assert chain['projected_hp']=={1:0,2:0,3:0}
    assert row['observed_targets'][2]['hp']==100
    assert [x['after_conditional_chain']['status'] for x in row['alternatives']]==['blocked_dead_target']*2
    assert not chain['actual_damage_predicted']


def test_chain_order_hypotheses():
    first=_chain(_cfg(),_obs(),(1,1),0)
    assert [x['origin'] for x in first['bursts']]==[1,2,3]
    assert [x['parent_origin'] for x in first['bursts']]==[None,1,2]
    assert first['complete'] and first['bursts'][0]['hits'][0]['overkill']==20
    after=_chain(_cfg(order='spread_after_damage',damages=((1,2,120),)),_obs(),(1,1),0)
    assert after['complete'] and [x['origin'] for x in after['bursts']]==[1]
    assert after['projected_hp']=={1:0,2:0,3:100}
    preinfected=_chain(_cfg(order='spread_after_damage',active=(1,2)),_obs(),(1,1),0)
    assert [x['origin'] for x in preinfected['bursts']]==[1,2]


@pytest.mark.parametrize('rank',range(7))
def test_rank_radius(rank):
    cfg=_cfg(distance=4,damages=((1,2,120),(2,3,120)) if rank>=5 else ())
    c=_chain(cfg,_obs(),(1,1),rank)
    assert c['complete'] and c['radius']==(4 if rank>=5 else 3)
    assert c['nominal_coefficient_permille']==(800 if rank>=5 else 600)
    assert c['projected_hp'][2]==(0 if rank>=5 else 100)


def test_missing_damage_is_atomic():
    cfg=_cfg(damages=()); cfg['distances'][1]['distance']=3
    cfg['damage']=[dict(origin=1,target_id=2,damage=120)]
    c=_chain(cfg,_obs(),(1,1),0)
    assert not c['complete'] and not c['bursts']
    assert c['pending_origins']==[1] and c['missing_damage']==[dict(origin=1,target_id=3)]
    assert c['projected_hp']=={1:0,2:100,3:100}


def test_no_inference_for_old_or_linked_deaths():
    o=_obs(); o['observed_deaths'][0]['linked_death_burst_occurrence']=4
    with pytest.raises(ValueError): _chain(_cfg(),o,(1,1),0)
    o=_obs(); o['observed_deaths'][0]['cause']['action_index']=0
    with pytest.raises(ValueError): _chain(_cfg(),o,(1,1),0)


@pytest.mark.parametrize('change',[lambda c:c.update(provider_alive=False),lambda c:c['distances'].pop(),
    lambda c:c['distances'][1].update(a=2,b=1),lambda c:c['damage'][0].update(damage=True),
    lambda c:c['damage'].append(deepcopy(c['damage'][0])),lambda c:c.update(active_toxic_ids=[True]),
    lambda c:c.update(spread_order='guess')])
def test_chain_validation(change):
    c=_cfg(); change(c)
    with pytest.raises(ValueError): _chain(c,_obs(),(1,1),0)


def test_checkpoint_requires_exact_prefix():
    b,r=_setup(); r['followup_plan']['pairs'][0]['after_action']=0
    with pytest.raises(ValueError,match='접두사'): kplan(b,r)
    r['followup_plan']['pairs'][0]['after_action']=2
    with pytest.raises(ValueError,match='접두사'): kplan(b,r)


def test_followup_token_changes_and_requires_vitals():
    b,r=_setup(); p=kplan(b,r)['action_matrix']; r['input_matrix_token']=p['matrix_token']
    r['followup_plan']['pairs'][0]['death_chain']=_cfg()
    with pytest.raises(ValueError,match='토큰'): kplan(b,r)
    r.pop('input_matrix_token'); r.pop('target_vitals')
    with pytest.raises(ValueError,match='적 상태 관측'): kplan(b,r)


def test_buff_context_does_not_cross_pair():
    from test_combat_acid_action_matrix import plan
    b,r=fixture()
    r['followup_plan']=dict(pairs=[dict(pair_id=1,turn=1,after_action=0,death_chain=None)])
    row=plan(b,r,support=True)['action_matrix']['target_followup']['pairs'][0]
    assert row['alternative_scope']=='same_pair_only'
    assert [a['pair_id'] for a in row['alternatives']]==[1]


def test_different_executed_prefix_excluded():
    b,r=klukai_fixture(); p=kplan(b,r)['action_matrix']; attach(r,p)
    p=kplan(b,r)['action_matrix']
    ref=p['target_vitals']['pairs'][0]['timeline'][0]
    r['target_vitals']['pairs'][0]['receipts']=[hit(ref,state(100),state(90),10)]
    r['followup_plan']=dict(pairs=[dict(pair_id=1,turn=1,after_action=1,death_chain=None)])
    row=kplan(b,r)['action_matrix']['target_followup']['pairs'][0]
    assert [x['pair_id'] for x in row['alternatives']]==[1]


def test_partial_multi_hit_action_not_checkpoint():
    from test_combat_acid_action_matrix import plan
    b,r=fixture(); p=plan(b,r,support=True)['action_matrix']
    ref=p['target_vitals']['pairs'][0]['timeline'][0]
    r['target_vitals']['pairs'][0]['receipts']=[hit(ref,state(100),state(90),10)]
    r['followup_plan']=dict(pairs=[dict(pair_id=1,turn=1,after_action=1,death_chain=None)])
    with pytest.raises(ValueError,match='접두사'): plan(b,r,support=True)


def test_pending_chain_never_filters_by_partial_projection():
    b,r=_setup(); r['followup_plan']['pairs'][0]['death_chain']=_cfg(damages=((1,2,120),))
    row=kplan(b,r)['action_matrix']['target_followup']['pairs'][0]
    assert not row['death_chain']['complete']
    assert row['death_chain']['pending_origins']==[2]
    assert all('after_conditional_chain' not in x for x in row['alternatives'])


def test_multiple_seeds_no_duplicate_bursts():
    o=_obs(); o['final_targets'][2]['hp']=0
    o['observed_deaths'].append(dict(target_id=2,cause=dict(turn=1,action_index=1),linked_death_burst_occurrence=None))
    c=_chain(_cfg(active=(1,2),damages=((2,3,120),)),o,(1,1),0)
    assert c['complete'] and [x['origin'] for x in c['bursts']]==[1,2,3]
    assert c['bursts'][0]['targets']==[]
    assert c['bursts'][2]['parent_origin']==2


def test_uninfected_death_or_dead_provider_no_burst():
    cfg=_cfg(active=(),damages=()); cfg['provider_alive']=False
    c=_chain(cfg,_obs(),(1,1),0)
    assert c['complete'] and c['bursts']==[] and c['observed_death_seeds']==[1]


def test_unused_damage_blocks_complete_chain():
    c=_chain(_cfg(damages=((1,2,120),(2,3,120),(3,1,120))),_obs(),(1,1),0)
    assert not c['complete'] and c['unused_damage']==[dict(origin=3,target_id=1)]
