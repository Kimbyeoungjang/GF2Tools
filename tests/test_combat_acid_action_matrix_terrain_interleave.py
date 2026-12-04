"""Fixed allied-slot boundaries for observed enemy action ends."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import configure_action_end_schedule, apply_scheduled_action_end, advance_terrain_instability
from test_combat_acid_action_matrix_terrain_end import config, tile
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_action_matrix_terrain_cleanse import cleanse
from test_combat_acid_vitals import state


def schedule(*events):
    return dict(events=[dict(turn=t,after_action_index=i,target_ids=list(ids)) for t,i,ids in events],rounding='floor',
        assume_after_explicit_allied_action=True,assume_one_trigger_per_target=True,
        assume_instability_current_and_next_round=True,assume_base_excludes_instability=True)


@pytest.mark.parametrize('bad',['duplicate','missing','bool','zero','legacy','flag','unknown','empty'])
def test_validation(bad):
    raw=schedule((1,2,(1,)))
    if bad=='duplicate': raw['events']*=2
    elif bad=='missing': del raw['events'][0]['after_action_index']
    elif bad=='bool': raw['events'][0]['after_action_index']=True
    elif bad=='zero': raw['events'][0]['after_action_index']=0
    elif bad=='legacy': raw['assume_after_all_allied_actions']=True
    elif bad=='flag': raw['assume_instability_current_and_next_round']=False
    elif bad=='unknown': raw['events'][0]['target_ids']=[2]
    else: raw['events']=[]
    with pytest.raises(ValueError): configure_action_end_schedule(raw,{1:{}})


def test_two_boundaries_atomic_and_refresh():
    st={1:state(200,6)}; old=deepcopy(st)
    cfg=configure_action_end_schedule(schedule((1,2,(1,)),(1,3,(1,))),st)
    c=dict(targets=[dict(target_id=1,tiles=[tile()])])
    new,r=apply_scheduled_action_end(cfg,1,c,st,set(),boundary=(1,2))
    assert new[1]['hp']==149 and new[1]['terrain_instability_until']==3
    assert r['after_action_index']==2 and st==old
    newer,r=apply_scheduled_action_end(cfg,1,c,new,set(),boundary=(1,3))
    assert newer[1]['hp']==98 and newer[1]['terrain_instability_until']==3
    assert new[1]['hp']==149 and r['after_action_index']==3
    bad,r=apply_scheduled_action_end(cfg,1,dict(targets=[dict(target_id=1,tiles=[tile(None)])]),new,set(),boundary=(1,3))
    assert bad==new and not r['complete']


@pytest.mark.parametrize('removed,turn,active',[(1,1,True),(1,2,True),(2,2,False),(1,3,False)])
def test_cleanse_order(removed,turn,active):
    st={1:dict(state(100,6),terrain_instability_until=3)}
    out=advance_terrain_instability(st,turn,((1,removed),),interleaved=True)
    assert ('terrain_instability_until' in out[1])==active


def test_same_round_followup():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p)
    t['action_end_schedule']=schedule((1,2,(3,)))
    t['instability_cleanse']=cleanse((3,1))
    old=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==old
    a,b=m['paths'][0]['actions']; r=a['scheduled_terrain_action_end']
    assert r['complete'] and r['after_action_index']==2 and r['targets'][0]['instability_grant']
    assert 'scheduled_terrain_action_end' not in b
    assert b['hits'][0]['before']['hp']==r['targets'][0]['hp_after']
    assert b['hits'][0]['instability_research']['bonus']==1
    assert m['paths'][0]['effective_hp_loss']==sum(1000-v['hp'] for v in m['paths'][0]['projected_targets'].values())


@pytest.mark.parametrize('turn,active',[(2,True),(3,False)])
def test_next_round_and_expiry(turn,active):
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p); add_klukai_basic(p)
    t['action_end_schedule']=schedule((1,2,(3,)))
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(turn,10520101,3)])
    assert m['complete']
    a,b,c=m['paths'][0]['actions']
    assert a['scheduled_terrain_action_end']['targets'][0]['instability_grant']
    assert ('instability_research' in c['hits'][0])==active


def test_invalid_boundary():
    p,sid,ult,g=setup(); t=config(p); t['action_end_schedule']=schedule((1,99,(1,)))
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_multiple_integrated_boundaries():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p)
    t['action_end_schedule']=schedule((1,2,(3,)),(1,3,(3,)))
    m=execute(p,sid,ult); assert m['complete']
    path=m['paths'][0]; a,b=path['actions']
    r1=a['scheduled_terrain_action_end']; r2=b['scheduled_terrain_action_end']
    assert r1['targets'][0]['assumed_damage']==r2['targets'][0]['assumed_damage']==51
    assert b['hits'][0]['before']['hp']==r1['targets'][0]['hp_after']
    assert path['projected_targets'][3]['hp']==r2['targets'][0]['hp_after']
    assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())


def test_critical_branches():
    from test_combat_acid_action_matrix_dynamic import condition
    p,sid,ult,g=setup(); t=config(p)
    t['action_end_schedule']=schedule((1,2,(1,)))
    rows=[condition(1,attack=100,critical=None,rate=50)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    m=execute(p,sid,ult,rows=rows); assert m['complete'] and len(m['paths'])==2
    values=[]
    for path in m['paths']:
        r=path['actions'][0]['scheduled_terrain_action_end']['targets'][0]
        assert r['hp_before']-r['hp_after']==51
        values.append(r['hp_after'])
        assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())
    assert len(set(values))==2


def test_chain_before_next_allied_slot():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run, chain
    from test_combat_acid_action_matrix_support import P
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule((1,3,(1,))),assume_terrain_deaths_before_bursts=True)
    st={i:state(1000,30) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    m=model(run(p,st,rows,slots=((1,sid,1),(1,ult,3),(1,P,2)),ch=chain(active=(),damages=((1,2,25),(1,3,0)))))
    assert m['complete']
    path=m['paths'][0]; a,b,c=path['actions']
    r=b['scheduled_terrain_action_end']
    assert r['death_chain']['projected_death_seeds']==[1] and r['total_chain_effective_hp_loss']==25
    assert c['hits'][0]['before']['hp']==r['death_chain']['projected_hp'][2]
    assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())


def test_reordering_rejected():
    p,sid,ult,g=setup(); t=config(p); t['action_end_schedule']=schedule((1,2,(1,)))
    p.update(action_order='within_turn',assume_order_independent_operands=True)
    with pytest.raises(ValueError,match='고정 아군 행동 순서'):
        execute(p,sid,ult)
