"""Observed instability cleanse at the round boundary, without guessed skill effects."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import (
    configure_instability_cleanse, instability_targets, advance_terrain_instability)
from test_combat_acid_action_matrix_terrain_instability import config as grants
from test_combat_acid_action_matrix_terrain_schedule import schedule
from test_combat_acid_action_matrix_terrain_end import config
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_vitals import state


def cleanse(*events):
    return dict(events=[dict(target_id=i,turn=t) for i,t in events],
                assume_observed_removal=True,assume_before_allied_actions=True)


@pytest.mark.parametrize('bad',['empty','duplicate','unknown','bool','zero','flag','extra'])
def test_validation(bad):
    raw=cleanse((1,2))
    if bad=='empty': raw['events']=[]
    elif bad=='duplicate': raw['events']*=2
    elif bad=='unknown': raw['events'][0]['target_id']=2
    elif bad=='bool': raw['events'][0]['turn']=True
    elif bad=='zero': raw['events'][0]['turn']=0
    elif bad=='flag': raw['assume_observed_removal']=1
    else: raw['events'][0]['extra']=1
    with pytest.raises(ValueError): configure_instability_cleanse(raw,{1:{}})


@pytest.mark.parametrize('turn,expected',[(1,{1,2}),(2,{2}),(3,{1}),(4,{1}),(5,set())])
def test_explicit_regrant(turn,expected):
    raw=cleanse((1,2)); before=deepcopy(raw)
    c=configure_instability_cleanse(raw,{1:{},2:{}})
    assert instability_targets(((1,1),(1,2),(1,3),(2,1)),turn,c)==expected
    assert raw==before


@pytest.mark.parametrize('until,turn,removed,active',[(4,2,1,True),(4,2,2,False),(4,3,2,False),(4,4,1,False),(5,3,2,True),(5,3,3,False)])
def test_automatic_prune(until,turn,removed,active):
    st={1:dict(state(100,6),terrain_instability_until=until),2:dict(state(99,5),terrain_instability_until=until)}
    before=deepcopy(st)
    after=advance_terrain_instability(st,turn,((1,removed),))
    assert ('terrain_instability_until' in after[1])==active
    assert ('terrain_instability_until' in after[2])==(until>turn)
    assert after[1]['hp']==100 and st==before


def test_no_grant_source():
    p,sid,ult,g=setup(); t=config(p)
    t['instability_cleanse']=cleanse((1,1))
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_explicit_integration():
    p,sid,ult,g=setup(); t=config(p)
    t['instability']=grants([(1,1),(3,1)])
    t['instability_cleanse']=cleanse((1,1))
    old=deepcopy(p); r=execute(p,sid,ult)
    assert r['complete'] and p==old
    a,b=r['paths'][0]['actions']
    assert 'instability_research' not in a['hits'][0]
    assert b['hits'][0]['instability_research']['bonus']==1


@pytest.mark.parametrize('removed,active',[(1,True),(2,False),(3,True)])
def test_automatic_integration(removed,active):
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p); add_klukai_basic(p)
    t['action_end_schedule']=schedule(ids=(3,))
    t['instability_cleanse']=cleanse((3,removed))
    old=deepcopy(p)
    r=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10520101,3)])
    assert r['complete'] and p==old
    a,b,c=r['paths'][0]['actions']; row=b['scheduled_terrain_action_end']['targets'][0]
    assert row['instability_grant']
    assert ('instability_research' in c['hits'][0])==active
    assert c['hits'][0]['before']['hp']==row['hp_after']
    assert ('terrain_instability_until' in r['paths'][0]['projected_targets'][3])==active


def test_both_sources_removed():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p); add_klukai_basic(p)
    t['action_end_schedule']=schedule(ids=(3,))
    t['instability']=grants([(3,2)])
    t['instability_cleanse']=cleanse((3,2))
    r=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10520101,3)])
    assert r['complete']
    assert 'instability_research' not in r['paths'][0]['actions'][-1]['hits'][0]


def test_auto_regrant_after_cleanse():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p); add_klukai_basic(p)
    t['action_end_schedule']=schedule(ids=(3,))
    t['action_end_schedule']['events'].append(dict(turn=2,target_ids=[3]))
    t['instability_cleanse']=cleanse((3,2))
    r=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10520101,3),(3,10520101,3)])
    assert r['complete']
    a,b,c,d=r['paths'][0]['actions']
    assert b['scheduled_terrain_action_end']['targets'][0]['instability_grant']
    assert 'instability_research' not in c['hits'][0]
    assert c['scheduled_terrain_action_end']['targets'][0]['instability_grant']
    assert d['hits'][0]['instability_research']['bonus']==1


def test_skipped_turn_cleanse():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3))); t=config(p); add_klukai_basic(p)
    t['action_end_schedule']=schedule(ids=(3,))
    t['instability_cleanse']=cleanse((3,2))
    r=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(3,10520101,3)])
    assert r['complete']
    assert 'instability_research' not in r['paths'][0]['actions'][-1]['hits'][0]


def test_report():
    from test_combat_acid_action_matrix_toxic import run, chain
    from test_combat_acid_action_matrix_dynamic import condition
    p,sid,ult,g=setup(); t=config(p)
    t['instability']=grants([(1,1)])
    t['instability_cleanse']=cleanse((1,1))
    full=run(p,{i:state(1000,20) for i in (1,2,3)},
        [condition(i,attack=100) for i in (1,2,210,211,201,202,203)],
        slots=((1,sid,1),(1,ult,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0))))
    r=full['skill_policy']['mechty_area']['acid_tile_instability_cleanse_research']
    assert r['events']==[dict(target_id=1,turn=1)] and r['buff_id']==262102
    assert not r['actual_cleanse_skill_confirmed']
