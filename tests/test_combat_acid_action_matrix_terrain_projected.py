"""Projected ordinal terrain schedules under order and extra-action search."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import configure_action_end_schedule
from test_combat_acid_action_matrix_terrain_interleave import schedule
from test_combat_acid_action_matrix_terrain_end import config
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_extra_policy import grant
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state


def prepare(*events):
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3)))
    t=config(p)
    t['action_end_schedule']=dict(schedule(*events),assume_projected_execution_boundary=True)
    p.update(action_order='within_turn',assume_order_independent_operands=True)
    return p,sid,ult,t


def with_extra(p,sid,ult,trigger='cast_complete'):
    p.update(extra_actions=[grant(source=1,sid=sid,trigger=trigger,recipient=1052,cid=230,skill=10520101,tid=3)],
             assume_extra_actions_required_normal_cost=True)
    p['units'][0]['skills'][0]['cost']=0
    p['units'][0]['skills'][0]['cooldown']=0
    from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
    add_klukai_basic(p)


def projected_run(p,sid,ult,st=None,rows=None):
    if st is None: st={i:state(1000,20) for i in (1,2,3)}
    if rows is None: rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203,230)]
    return model(run(p,st,rows,slots=((1,sid,1),(1,ult,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0)))))


@pytest.mark.parametrize('flag',[False,1,None])
def test_invalid_flag(flag):
    raw=dict(schedule((1,2,(1,))),assume_projected_execution_boundary=flag)
    with pytest.raises(ValueError): configure_action_end_schedule(raw,{1:{}})


def test_reorder_uses_execution_boundary():
    p,sid,ult,t=prepare((1,2,(1,)),(1,3,(3,)))
    saved=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==saved
    for path in m['paths']:
        assert path['terrain_projected_schedule']['not_reached']==[]
        assert [a['scheduled_terrain_action_end']['after_action_index'] for a in path['actions']]==[2,3]
        assert all(a['scheduled_terrain_action_end']['boundary_mode']=='projected_execution_ordinal' for a in path['actions'])
        assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())


@pytest.mark.parametrize('boundary',[(1,1),(1,4),(2,1)])
def test_invalid_projected_boundary(boundary):
    p,sid,ult,t=prepare((*boundary,(1,)))
    with pytest.raises(ValueError,match='선언된 아군 행동 번호'): execute(p,sid,ult)


def test_extra_boundary():
    p,sid,ult,t=prepare((1,4,(1,)))
    with_extra(p,sid,ult)
    m=projected_run(p,sid,ult)
    assert m['complete'], m['paths'][0].get('blocking')
    path=m['paths'][0]
    assert [a['action_index'] for a in path['actions']]==[2,3,4]
    assert path['terrain_projected_schedule']['executed']==[dict(turn=1,after_action_index=4)]
    assert path['terrain_projected_schedule']['not_reached']==[]
    assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())


def test_ungranted_extra_boundary_skipped():
    p,sid,ult,t=prepare((1,4,(1,)))
    with_extra(p,sid,ult,'direct_target_killed')
    m=projected_run(p,sid,ult,rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)])
    assert m['complete']
    path=m['paths'][0]
    assert path['completed_actions']==2
    assert path['terrain_projected_schedule']['executed']==[]
    assert path['terrain_projected_schedule']['not_reached']==[dict(turn=1,after_action_index=4)]


def test_critical_grant_and_reorder_path_specific():
    from fractions import Fraction
    from test_combat_acid_action_matrix_order_policy import selected
    p,sid,ult,t=prepare((1,4,(2,)))
    with_extra(p,sid,ult,'direct_target_killed')
    st={1:state(180,20),2:state(1000,20),3:state(1000,20)}
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,210,211,201,202,203,230)]
    before=deepcopy((p,st,rows)); m=projected_run(p,sid,ult,st,rows)
    assert m['complete'] and (p,st,rows)==before
    assert sum(Fraction(path['probability']) for path in m['paths'])==1
    assert [selected(m,i) for i in range(2)]==[[2,1],[2,1,230]]
    for path in m['paths']:
        r=path['terrain_projected_schedule']
        assert r['blocked']==[]
        if path['probability']=='1/4':
            assert r['executed']==[dict(turn=1,after_action_index=4)] and r['not_reached']==[]
            assert path['actions'][-1]['scheduled_terrain_action_end']['targets'][0]['assumed_damage']==51
        else:
            assert path['probability']=='3/4' and r['executed']==[] and len(r['not_reached'])==1
        assert path['effective_hp_loss']==sum(v['hp']-path['projected_targets'][i]['hp'] for i,v in st.items())


def test_early_wipe_skips_later_boundary():
    p,sid,ult,t=prepare((1,3,(1,)))
    # Only one remaining enemy at the checkpoint; the second primary slot targets
    # an already dead enemy and is not a legal competing candidate.
    st={1:state(1,20),2:state(0,20),3:state(0,20)}
    m=execute(p,sid,ult,st=st)
    assert m['complete']
    path=m['paths'][0]
    assert path['completed_actions']==1
    assert path['terrain_projected_schedule']==dict(executed=[],blocked=[],not_reached=[dict(turn=1,after_action_index=3)],complete_path=True)
