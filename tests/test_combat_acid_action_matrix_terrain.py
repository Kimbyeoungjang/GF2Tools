"""Audited terrain semantics and explicit action-end probes without score changes."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import nominal_acid_terrain, compile_terrain_observations
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import dream
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles


def row(**kw):
    return dict(observation_id=1,target_relation='enemy',target_scope='enemy',overlap_cells=1,
                alive_before_effect=True,action_ended=True,creator_attack=103)|kw


@pytest.mark.parametrize('relation,scope,weakness',[('enemy','enemy',True),('ally','enemy',False),('ally','ally',True),('enemy','ally',False),('ally','all',True),('enemy','all',True)])
@pytest.mark.parametrize('ended',[True,False])
def test_scope(relation,scope,weakness,ended):
    r=compile_terrain_observations([row(target_relation=relation,target_scope=scope,action_ended=ended)])['observations'][0]
    assert r['nominal_weakness_condition_met']==weakness
    assert r['nominal_action_end_condition_met']==(weakness and ended)
    assert r['nominal_debuff_id']==(262102 if weakness and ended else None)
    assert r['total_damage'] is None


@pytest.mark.parametrize('attack,cells,alive',[(0,1,True),(103,1,True),(104,1,True),(103,3,True),(103,0,True),(103,1,False)])
def test_exact_damage_candidate(attack,cells,alive):
    raw=[row(creator_attack=attack,overlap_cells=cells,alive_before_effect=alive)]
    saved=deepcopy(raw)
    r=compile_terrain_observations(raw)['observations'][0]
    eligible=bool(cells and alive)
    assert r['nominal_fixed_damage_per_trigger_numerator']==(attack if eligible else 0)
    assert r['nominal_fixed_damage_per_trigger_denominator']==2
    assert r['nominal_floor_candidate']==(attack//2 if eligible else 0)
    assert r['nominal_ceil_candidate']==((attack+1)//2 if eligible else 0)
    assert r['nominal_debuff_turns']==(2 if eligible else 0)
    assert r['nominal_stability_damage_received_add']==int(eligible)
    assert r['total_damage'] is None and raw==saved


@pytest.mark.parametrize('raw',[[],None,[row(creator_attack=-1)],[row(creator_attack=True)],[row(overlap_cells=-1)],[row(action_ended=1)],[row(target_scope='unknown')],[row(target_relation='neutral')],[row(),row()],[row(extra=1)]])
def test_invalid(raw):
    with pytest.raises(ValueError): compile_terrain_observations(raw)


def test_nominal_metadata_independent():
    a=nominal_acid_terrain(); a['available_display_scopes'].clear()
    b=nominal_acid_terrain()
    assert b['available_display_scopes']==['ally','enemy','all']
    assert b['cell_display_debuff_id']==262101 and b['action_end_debuff_id']==262102
    assert not b['damage_scoring'] and not b['runtime_scope_confirmed']


def test_integrated_observations_and_contact_no_score_change():
    p,sid,ult,g=setup(); t=enable_tiles(dream(p)); baseline=execute(p,sid,ult)
    t['contact_report']=True; t['observations']=[row(overlap_cells=3)]
    saved=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==saved
    assert m['conditional_expectations']==baseline['conditional_expectations']
    assert m['paths'][0]['actions'][0]['mechty_acid_contact']['after']['nominal_effects']==nominal_acid_terrain()
    from test_combat_acid_action_matrix_toxic import run, chain
    from test_combat_acid_action_matrix_dynamic import condition
    from test_combat_acid_vitals import state
    full=run(p,{i:state(1000,20) for i in (1,2,3)},
        [condition(i,attack=100) for i in (1,2,210,211,201,202,203)],
        slots=((1,sid,1),(1,ult,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0))))
    report=full['skill_policy']['mechty_area']['acid_tile_observations']
    assert report==compile_terrain_observations(t['observations'])
    assert not report['damage_scoring']
