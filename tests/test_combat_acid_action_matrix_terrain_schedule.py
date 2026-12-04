"""Explicit enemy end-of-round terrain events and conditional HP propagation."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import configure_action_end_schedule, apply_scheduled_action_end
from test_combat_acid_action_matrix_terrain_end import config, tile
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_vitals import state


def schedule(turn=1, ids=(1,), rounding='floor'):
    return dict(events=[dict(turn=turn,target_ids=list(ids))],rounding=rounding,
        assume_after_all_allied_actions=True,assume_one_trigger_per_target=True,
        assume_instability_next_two_rounds=True,assume_base_excludes_instability=True)


@pytest.mark.parametrize('field,value',[('rounding','nearest'),('events',[]),('events',[dict(turn=True,target_ids=[1])]),('events',[dict(turn=1,target_ids=[1,1])]),('events',[dict(turn=1,target_ids=[3])]),('events',[dict(turn=1,target_ids=[True])]),('events',[dict(turn=1,target_ids=[1])]*2),('assume_after_all_allied_actions',False),('assume_one_trigger_per_target',1),('assume_instability_next_two_rounds',False),('assume_base_excludes_instability',False)])
def test_invalid(field,value):
    raw=schedule(); raw[field]=value
    with pytest.raises(ValueError): configure_action_end_schedule(raw,{1:{},2:{}})


@pytest.mark.parametrize('rounding,damage',[('floor',51),('ceil',52)])
@pytest.mark.parametrize('hp',[0,40,100])
def test_transaction(rounding,damage,hp):
    st={1:state(hp,6)}; c=dict(targets=[dict(target_id=1,tiles=[tile(),tile()])])
    cfg=configure_action_end_schedule(schedule(rounding=rounding),st)
    old=deepcopy(st); new,r=apply_scheduled_action_end(cfg,1,c,st,set())
    assert st==old and r['complete'] and r['damage_scoring']
    assert new[1]['hp']==max(0,hp-damage) and new[1]['stability']==6
    assert new[1].get('terrain_instability_until')==(4 if hp>damage else None)
    assert r['total_effective_hp_loss']==min(hp,damage)


@pytest.mark.parametrize('ambiguous',[True,False])
def test_atomic_failure(ambiguous):
    st={1:state(100,6),2:state(40,6)}
    c=dict(targets=[dict(target_id=1,tiles=[tile()]),dict(target_id=2,tiles=[tile(None) if ambiguous else tile()])])
    cfg=configure_action_end_schedule(schedule(ids=(1,2)),st)
    old=deepcopy(st); new,r=apply_scheduled_action_end(cfg,1,c,st,{2})
    assert new==st==old and not r['complete'] and r['total_effective_hp_loss'] is None
    assert r['blocking_reason']==('unresolved_terrain_contact' if ambiguous else 'terrain_toxic_death_chain_unmodeled')


def test_final_round_totals():
    p,sid,ult,g=setup(); t=config(p); base=execute(p,sid,ult)
    t['action_end_schedule']=schedule(ids=(1,2,3)); old=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==old
    for path,b in zip(m['paths'],base['paths'],strict=True):
        assert 'scheduled_terrain_action_end' not in path['actions'][0]
        r=path['actions'][-1]['scheduled_terrain_action_end']; assert r['complete']
        assert path['effective_hp_loss']==b['effective_hp_loss']+r['total_effective_hp_loss']
        assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())
        assert all(path['projected_targets'][x['target_id']]['hp']==x['hp_after'] for x in r['targets'])


@pytest.mark.parametrize('turn,active',[(2,True),(3,True),(4,False)])
def test_next_round_instability(turn,active):
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p); add_klukai_basic(p)
    t['action_end_schedule']=schedule(ids=(3,))
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(turn,10520101,3)])
    assert m['complete']
    a,b,c=m['paths'][0]['actions']; r=b['scheduled_terrain_action_end']
    assert r['targets'][0]['instability_grant']
    assert ('instability_research' in c['hits'][0])==active
    assert c['hits'][0]['before']['hp']==r['targets'][0]['hp_after']


def test_invalid_schedule_turn():
    p,sid,ult,g=setup(); t=config(p); t['action_end_schedule']=schedule(2)
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_lethal_end_counts_once():
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=20001
    t['action_end_schedule']=schedule(ids=(1,),rounding='ceil')
    m=multi_turn(p,sid,ult,[(1,sid,1),(2,ult,3)]); assert m['complete']
    path=m['paths'][0]; row=path['actions'][0]['scheduled_terrain_action_end']['targets'][0]
    assert row['assumed_damage']==10001 and row['hp_after']==0 and row['overkill']>0
    assert path['projected_targets'][1]['hp']==0 and row['instability_grant'] is None
    assert [d['source'] for d in path['projected_deaths'] if d['target_id']==1]==['scheduled_terrain_action_end']
    assert 1 not in path['projected_strong_acid_stacks']
    assert path['effective_hp_loss']==sum(10000-v['hp'] for v in path['projected_targets'].values())


def test_refresh_and_no_contact():
    st={1:dict(state(500,6),terrain_instability_until=4)}
    cfg=configure_action_end_schedule(schedule(turn=2),st)
    new,r=apply_scheduled_action_end(cfg,2,dict(targets=[]),st,set())
    assert new==st and r['targets'][0]['status']=='no_eligible_contact'
    new,r=apply_scheduled_action_end(cfg,2,dict(targets=[dict(target_id=1,tiles=[tile()])]),st,set())
    assert new[1]['terrain_instability_until']==5 and new[1]['hp']==449


def test_branch_independence():
    from test_combat_acid_action_matrix_dynamic import condition
    p,sid,ult,g=setup(); t=config(p); t['action_end_schedule']=schedule(ids=(1,))
    rows=[condition(1,attack=100,critical=None,rate=50)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    m=execute(p,sid,ult,rows=rows); assert m['complete'] and len(m['paths'])==2
    values=[]
    for path in m['paths']:
        row=path['actions'][-1]['scheduled_terrain_action_end']['targets'][0]
        assert row['hp_before']-row['hp_after']==51
        assert path['projected_targets'][1]['hp']==row['hp_after']
        values.append(row['hp_after'])
    assert len(set(values))==2


def test_toxic_lethal_blocks_scored_comparison():
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=schedule(ids=(1,),rounding='ceil')
    m=execute(p,sid,ult)
    assert not m['complete'] and m['conditional_expectations'] is None
