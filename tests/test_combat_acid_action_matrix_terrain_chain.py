"""Scheduled terrain deaths with opt-in atomic toxic propagation."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import configure_action_end_schedule, apply_scheduled_action_end
from test_combat_acid_action_matrix_terrain_schedule import schedule
from test_combat_acid_action_matrix_terrain_end import config, tile
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_toxic import chain
from test_combat_acid_vitals import state


def run(st, ids, active, damage, *, spread='spread_before_damage', enabled=True, rank=2, distance=1, contacts=None):
    raw=schedule(ids=ids)
    if enabled: raw['assume_terrain_deaths_before_bursts']=True
    cfg=configure_action_end_schedule(raw,st)
    ch=chain(active=active,damages=damage,distance=distance)
    ch={k:v for k,v in ch.items() if not k.startswith('assume_')}
    ch['spread_order']=spread
    for row in ch['distances']: row['distance']=distance
    if contacts is None: contacts=dict(targets=[dict(target_id=i,tiles=[tile()]) for i in ids])
    return apply_scheduled_action_end(cfg,1,contacts,st,set(active),chain=ch,rank=rank,boundary=(1,2))


@pytest.mark.parametrize('spread,expected',[('spread_before_damage',[1,2]),('spread_after_damage',[1])])
def test_cascade(spread,expected):
    st={1:state(40,6),2:state(60,6),3:state(100,6)}; old=deepcopy(st)
    new,r=run(st,(1,),(1,),((1,2,60),(1,3,10),(2,3,20)),spread=spread)
    assert st==old and r['complete']
    assert [b['origin'] for b in r['death_chain']['bursts']]==expected
    assert new[1]['hp']==new[2]['hp']==0 and new[3]['hp']==(70 if len(expected)==2 else 90)
    assert r['total_effective_hp_loss']==sum(st[i]['hp']-new[i]['hp'] for i in st)
    assert r['death_chain']['projected_active_toxic_ids']==[3]


@pytest.mark.parametrize('enabled,reason',[(False,'terrain_toxic_death_chain_unmodeled'),(True,'missing_terrain_death_burst_damage')])
def test_atomic_missing(enabled,reason):
    st={1:state(40,6),2:state(60,6),3:state(100,6)}; old=deepcopy(st)
    new,r=run(st,(1,),(1,),((1,2,60),(1,3,10)),enabled=enabled)
    assert new==st==old and not r['complete'] and r['blocking_reason']==reason
    assert r['total_effective_hp_loss'] is None


@pytest.mark.parametrize('rank,expected',[(4,100),(5,80)])
def test_radius(rank,expected):
    st={1:state(40,6),2:state(100,6),3:state(100,6)}
    new,r=run(st,(1,),(1,),((1,2,20),(1,3,20)),rank=rank,distance=4)
    assert r['complete'] and new[2]['hp']==new[3]['hp']==expected


def test_batch_deaths_and_instability_cleanup():
    st={1:state(40,6),2:state(40,6),3:state(100,6)}
    new,r=run(st,(2,1,3),(1,2),((1,3,50),))
    assert r['complete'] and [b['origin'] for b in r['death_chain']['bursts']]==[1,2,3]
    assert all(x['hp']==0 and 'terrain_instability_until' not in x for x in new.values())
    assert r['total_effective_hp_loss']==180


@pytest.mark.parametrize('value',[False,1,None,'true'])
def test_explicit_assumption(value):
    raw=schedule(); raw['assume_terrain_deaths_before_bursts']=value
    with pytest.raises(ValueError): configure_action_end_schedule(raw,{1:{}})


def test_integrated_chain():
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule(ids=(1,),rounding='ceil'),assume_terrain_deaths_before_bursts=True)
    old=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==old
    for path in m['paths']:
        r=path['actions'][-1]['scheduled_terrain_action_end']
        assert r['complete'] and r['death_chain']['projected_death_seeds']==[1]
        assert path['projected_targets'][1]['hp']==0
        assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())
        assert [d['source'] for d in path['projected_deaths'] if d['target_id']==1]==['scheduled_terrain_action_end']
        assert 1 not in path['projected_active_toxic_ids']
        assert 1 not in path['projected_strong_acid_stacks']


@pytest.mark.parametrize('lethal',[False,True])
def test_integrated_nonzero_chain_and_durations(lethal):
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run as full_run
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule(ids=(1,),rounding='ceil'),assume_terrain_deaths_before_bursts=True)
    st={i:state(1000,20) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    damage=2000 if lethal else 25
    ch=chain(active=(),damages=((1,2,damage),(1,3,0),(2,3,10)))
    m=model(full_run(p,st,rows,slots=((1,sid,1),(1,ult,3)),ch=ch))
    assert m['complete']
    for path in m['paths']:
        report=path['actions'][-1]['scheduled_terrain_action_end']; burst=report['death_chain']
        assert burst['bursts'][0]['hits'][0]['assumed_damage']==damage
        assert (2 in path['projected_toxic_durations']) is not lethal
        if lethal:
            assert any(d.get('source')=='scheduled_terrain_death_burst' and d['target_id']==2 for d in path['projected_deaths'])
            assert 2 not in path['projected_strong_acid_stacks']
        else:
            assert path['projected_toxic_durations'][2]==2
        assert path['effective_hp_loss']==sum(st[i]['hp']-path['projected_targets'][i]['hp'] for i in st)
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


def test_next_turn_receives_chain_hp():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run as full_run
    from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
    p,sid,ult,g=setup(); t=config(p); add_klukai_basic(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule(ids=(1,),rounding='ceil'),assume_terrain_deaths_before_bursts=True)
    st={i:state(1000,30) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    ch=chain(active=(),damages=((1,2,25),(1,3,0)))
    m=model(full_run(p,st,rows,slots=((1,sid,1),(1,ult,3),(2,10520101,2)),ch=ch))
    assert m['complete']
    for path in m['paths']:
        r=path['actions'][1]['scheduled_terrain_action_end']
        assert path['actions'][2]['hits'][0]['before']['hp']==r['death_chain']['projected_hp'][2]
        assert r['total_chain_effective_hp_loss']==25
        assert r['total_effective_hp_loss']==r['total_chain_effective_hp_loss']+r['total_terrain_effective_hp_loss']


def test_unresolved_contact_precedes_chain():
    st={1:state(40,6),2:state(100,6),3:state(100,6)}
    c=dict(targets=[dict(target_id=1,tiles=[tile()]),dict(target_id=2,tiles=[tile(None)])])
    new,r=run(st,(1,2),(1,),((1,2,20),(1,3,20)),contacts=c)
    assert new==st and not r['complete'] and 'death_chain' not in r
    assert r['blocking_reason']=='unresolved_terrain_contact'
