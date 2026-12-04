"""Central selectors are explicit aliases, not a new simulation or feature preset."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_matrix_dynamic import _expand_research_modes
from gfl2tool.services.doll_combat.acid_terrain import configure_action_end_schedule
from test_combat_acid_action_matrix_terrain_projected import prepare, with_extra, projected_run
from test_combat_acid_action_matrix_mechty_grenade_threshold import setup, execute
from test_combat_acid_action_matrix_research_modes import TIMINGS
from test_combat_acid_action_matrix_death_dynamic import dynamic
from test_combat_acid_action_matrix_toxic import chain
from test_combat_acid_action_matrix_death_direct_snapshot import combined, B
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_vitals import state
import test_combat_acid_action_matrix_toxic as fixtures

BOUNDARIES = {
    'round_end': ('assume_after_all_allied_actions','assume_instability_next_two_rounds'),
    'fixed_action': ('assume_after_explicit_allied_action','assume_instability_current_and_next_round'),
    'execution_ordinal': ('assume_after_explicit_allied_action','assume_instability_current_and_next_round','assume_projected_execution_boundary'),
}

@pytest.mark.parametrize('mode', BOUNDARIES)
def test_boundary_alias(mode):
    event = dict(turn=2,target_ids=[1,2])
    if mode != 'round_end':
        event['after_action_index'] = 3
    raw = dict(events=[event],rounding='ceil',assume_one_trigger_per_target=True,assume_base_excludes_instability=True)
    new = dict(raw,boundary_mode=mode)
    saved = deepcopy(new)
    assert configure_action_end_schedule(new,{1:{},2:{}}) == configure_action_end_schedule(dict(raw,**{k:True for k in BOUNDARIES[mode]}),{1:{},2:{}})
    assert new == saved

@pytest.mark.parametrize('value',[None,True,1,[],{},'bogus'])
def test_boundary_invalid(value):
    with pytest.raises(ValueError,match='경계 모드'):
        configure_action_end_schedule(dict(boundary_mode=value),{})

@pytest.mark.parametrize('flag',sorted({k for flags in BOUNDARIES.values() for k in flags}))
def test_boundary_conflict(flag):
    with pytest.raises(ValueError,match='경계 모드'):
        configure_action_end_schedule(dict(boundary_mode='round_end',**{flag:False}),{})

@pytest.mark.parametrize('profile',[None,[],{},True,{'unknown':'boundary'},{'death_snapshot':None},{'acid_timing':True},{'terrain_boundary':'wrong'},{'death_snapshot':'both'}])
def test_profile_invalid_or_missing(profile):
    with pytest.raises(ValueError,match='통합 연구 모드'):
        _expand_research_modes(dict(research_modes=profile))


def test_profile_conflict():
    raw=dict(research_modes={'death_snapshot':'both'},death_chain={'formula':{'dynamic_target':{'snapshot_mode':'both'}}})
    saved=deepcopy(raw)
    with pytest.raises(ValueError,match='중복'):
        _expand_research_modes(raw)
    assert raw==saved


def test_profile_three_selectors_and_input_isolation():
    p,*_,raw=setup()
    opts=raw['intra_grenade_acid']
    for flag in TIMINGS.values():
        opts.pop(flag,None)
    p['mechty_area']['dream_state']['acid_tiles']={'action_end_schedule':{'events':[]}}
    cfg=dict(skill_policy=p,death_chain={'formula':dynamic()},research_modes={'acid_timing':'each_occurrence','death_snapshot':'both','terrain_boundary':'execution_ordinal'})
    saved=deepcopy(cfg)
    out=_expand_research_modes(cfg)
    assert out['skill_policy']['mechty_area']['dream_state']['night']['sleepwalking']['action_end_recovery']['grenades']['intra_grenade_acid']['timing_mode']=='each_occurrence'
    assert out['death_chain']['formula']['dynamic_target']['snapshot_mode']=='both'
    assert out['skill_policy']['mechty_area']['dream_state']['acid_tiles']['action_end_schedule']['boundary_mode']=='execution_ordinal'
    assert cfg==saved and 'research_modes' not in out
    assert _expand_research_modes(out) is out


def _inject(monkeypatch, modes):
    original=fixtures.config
    def config(*args,**kwargs):
        return dict(original(*args,**kwargs),research_modes=modes)
    monkeypatch.setattr(fixtures,'config',config)


def test_projected_profile_probability_equivalence(monkeypatch):
    p,sid,ult,t=prepare((1,4,(2,)))
    with_extra(p,sid,ult,'direct_target_killed')
    st={1:state(180,20),2:state(1000,20),3:state(1000,20)}
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,210,211,201,202,203,230)]
    expected=projected_run(p,sid,ult,st,rows)
    for flag in BOUNDARIES['execution_ordinal']:
        del t['action_end_schedule'][flag]
    _inject(monkeypatch,{'terrain_boundary':'execution_ordinal'})
    saved=deepcopy((p,st,rows))
    actual=projected_run(p,sid,ult,st,rows)
    assert actual==expected and actual['complete'] and (p,st,rows)==saved


def test_direct_profile_equivalence(monkeypatch):
    p=combined(acid=((1,2,2),(2,5,2)),initial=((1,2),),rank=2)
    p['klukai_resource']['initial_counter']=2
    st={1:state(10,30),2:state(1000,30),3:state(1000,30)}
    rows=[condition(1,attack=100)]
    old=dict(chain(active=(1,),damages=()),formula=dynamic(snapshot_mode='direct'))
    expected=model(fixtures.run(p,st,rows,slots=((1,B,1),),ch=old))
    new=dict(chain(active=(1,),damages=()),formula=dynamic())
    _inject(monkeypatch,{'death_snapshot':'direct'})
    assert model(fixtures.run(p,st,rows,slots=((1,B,1),),ch=new))==expected


def test_grenade_profile_equivalence(monkeypatch):
    p,sid,ult,raw=setup(5)
    opts=raw['intra_grenade_acid']
    for flag in TIMINGS.values():
        opts.pop(flag,None)
    opts['timing_mode']='each_occurrence'
    expected=execute(p,sid,ult)
    del opts['timing_mode']
    _inject(monkeypatch,{'acid_timing':'each_occurrence'})
    assert execute(p,sid,ult)==expected and expected['complete']


def test_all_modes_combined_probability(monkeypatch):
    from test_combat_acid_action_matrix_terrain_end import config as terrain_config
    from test_combat_acid_action_matrix_terrain_schedule import schedule
    from test_combat_acid_action_matrix_death_critical import probability
    p,sid,ult,raw=setup(5)
    acid=p['klukai_resource']['strong_acid']
    acid['initial_stacks'].append(dict(target_id=2,stacks=5,duration=2))
    acid['toxic_lifecycle']['initial_durations']=[dict(target_id=1,duration=2)]
    p['klukai_resource']['initial_counter']=2
    previous_dream=p["mechty_area"]["dream_state"]
    terrain=terrain_config(p)
    p["mechty_area"]["dream_state"]=dict(previous_dream,acid_tiles=terrain)
    terrain['action_end_schedule']=schedule(turn=2,ids=(2,3))
    st={1:state(190,30),2:state(10000,30),3:state(10000,30)}
    rows=[condition(i,attack=100,defense=100) for i in (1,2,210,211,201,202,203)]
    opts=raw['intra_grenade_acid']
    for flag in TIMINGS.values():
        opts.pop(flag,None)
    opts['timing_mode']='each_occurrence'
    ch=dict(chain(active=(1,),damages=()),formula=probability(25,base=dynamic(snapshot_mode='both')))
    slots=[(2,sid,1),(2,ult,3)]
    expected=fixtures.run(p,st,rows,slots=slots,ch=ch)
    assert model(expected)['complete']
    del opts['timing_mode']
    del ch['formula']['dynamic_target']['snapshot_mode']
    for flag in BOUNDARIES['round_end']:
        del terrain['action_end_schedule'][flag]
    _inject(monkeypatch,{'acid_timing':'each_occurrence','death_snapshot':'both','terrain_boundary':'round_end'})
    saved=deepcopy((p,st,rows,ch))
    actual=fixtures.run(p,st,rows,slots=slots,ch=ch)
    assert actual==expected and (p,st,rows,ch)==saved
    assert model(actual)['total_probability']=='1'
    assert any('scheduled_terrain_action_end' in a for path in model(actual)['paths'] for a in path['actions'])
