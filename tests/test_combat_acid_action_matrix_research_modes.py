"""Explicit timing modes are lossless aliases, never implicit feature opt-ins."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades
from gfl2tool.services.doll_combat.acid_matrix_death_chain import (
    normalize_death_snapshot_mode, death_chain_snapshot, grenade_death_snapshot, _chain)
from test_combat_acid_action_matrix_mechty_grenade_threshold import setup, execute, GEO
from test_combat_acid_action_matrix_death_dynamic import dynamic
from test_combat_acid_action_matrix_followup import _cfg, _obs
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_action_matrix_death_direct_snapshot import combined, B
from test_combat_acid_vitals import state

TIMINGS = {
    'grenade_hits_only': 'assume_direct_and_threshold_grants_deferred',
    'direct_prefix': 'assume_direct_grants_before_grenades_threshold_deferred',
    'prefix_threshold': 'assume_direct_and_prefix_threshold_grants_before_grenades',
    'each_occurrence': 'assume_threshold_grants_before_next_occurrence',
}
DIRECT = 'assume_direct_occurrence_snapshot'
GRENADE = 'assume_grenade_occurrence_snapshot'
SNAPSHOTS = {'boundary': (), 'direct': (DIRECT,), 'grenade': (GRENADE,), 'both': (DIRECT,GRENADE)}


@pytest.mark.parametrize('mode', TIMINGS)
def test_grenade_mode_equivalence(mode):
    p,sid,ult,raw = setup(5)
    opts = raw['intra_grenade_acid']
    for flag in TIMINGS.values():
        opts.pop(flag,None)
    if mode == 'grenade_hits_only':
        opts.pop('assume_recompute_existing_support_after_direct_grants',None)
    opts[TIMINGS[mode]] = True
    old = configure_grenades(raw,GEO,4)
    old_result = execute(p,sid,ult)
    del opts[TIMINGS[mode]]
    opts['timing_mode'] = mode
    saved = deepcopy(p)
    assert configure_grenades(raw,GEO,4) == old
    new_result = execute(p,sid,ult)
    assert new_result == old_result and new_result['complete'] and p == saved


@pytest.mark.parametrize('mode', [None,True,0,[],{},'unknown','conflict','missing','false_legacy','missing_ack'])
def test_grenade_mode_rejects_ambiguity(mode):
    *_,raw = setup()
    opts = raw['intra_grenade_acid']
    if mode == 'conflict':
        opts['timing_mode'] = 'direct_prefix'
    elif mode == 'false_legacy':
        opts[TIMINGS['direct_prefix']] = False
    else:
        for flag in TIMINGS.values():
            opts.pop(flag,None)
        if mode != 'missing':
            opts['timing_mode'] = 'each_occurrence' if mode == 'missing_ack' else mode
        if mode == 'missing_ack':
            del opts['assume_action_end_commit_once']
    with pytest.raises(ValueError):
        configure_grenades(raw,GEO,4)


@pytest.mark.parametrize('mode', SNAPSHOTS)
def test_death_mode_equivalence(mode):
    old = dict(_cfg(damages=()),formula=dynamic(**{k:True for k in SNAPSHOTS[mode]}))
    new = dict(_cfg(damages=()),formula=dynamic(snapshot_mode=mode))
    saved = deepcopy(new)
    assert normalize_death_snapshot_mode(new) == old
    for cfg in (old,new):
        normalized = death_chain_snapshot(cfg,{2:(5,2)},'allied_action_start')
        assert _chain(normalized,_obs(),(1,1),2) == _chain(death_chain_snapshot(old,{2:(5,2)},'allied_action_start'),_obs(),(1,1),2)
    assert grenade_death_snapshot(new,{2:7},_obs()['final_targets'],intra_acid=True) == grenade_death_snapshot(old,{2:7},_obs()['final_targets'],intra_acid=True)
    assert new == saved


@pytest.mark.parametrize('mode',[None,False,1,[],{},'unknown','direct_conflict','grenade_conflict'])
def test_death_mode_rejects_ambiguity(mode):
    opts = {'snapshot_mode':mode}
    if mode == 'direct_conflict':
        opts = dict(snapshot_mode='direct',**{DIRECT:True})
    if mode == 'grenade_conflict':
        opts = dict(snapshot_mode='both',**{GRENADE:False})
    with pytest.raises(ValueError):
        normalize_death_snapshot_mode(dict(_cfg(damages=()),formula=dynamic(**opts)))


def test_direct_mode_integrated():
    p = combined(acid=((1,2,2),(2,5,2)),initial=((1,2),),rank=2)
    p['klukai_resource']['initial_counter'] = 2
    st = {1:state(10,30),2:state(1000,30),3:state(1000,30)}
    results = []
    for opts in ({DIRECT:True},{'snapshot_mode':'direct'}):
        ch = dict(chain(active=(1,),damages=()),formula=dynamic(**opts))
        results.append(model(run(p,st,[condition(1,attack=100)],slots=((1,B,1),),ch=ch)))
    assert results[0] == results[1] and results[0]['complete']
    assert results[1]['paths'][0]['death_chains'][0]['direct_prefix_research']['stacks_after'] == {2:6}


def test_both_modes_probability_integration():
    from test_combat_acid_action_matrix_death_critical import probability
    p,sid,ult,raw=setup(5)
    acid=p['klukai_resource']['strong_acid']
    acid['initial_stacks'].append(dict(target_id=2,stacks=5,duration=2))
    acid['toxic_lifecycle']['initial_durations']=[dict(target_id=1,duration=2)]
    p['klukai_resource']['initial_counter']=2
    st={1:state(190,30),2:state(10000,30),3:state(10000,30)}
    rows=[condition(i,attack=100,defense=100) for i in (1,2,210,211,201,202,203)]
    opts=raw['intra_grenade_acid']
    for flag in TIMINGS.values():
        opts.pop(flag,None)
    opts[TIMINGS['each_occurrence']]=True
    old=model(run(p,st,rows,slots=[(2,sid,1),(2,ult,3)],ch=dict(chain(active=(1,),damages=()),formula=probability(25,base=dynamic(**{DIRECT:True,GRENADE:True})))))
    del opts[TIMINGS['each_occurrence']]
    opts['timing_mode']='each_occurrence'
    ch=dict(chain(active=(1,),damages=()),formula=probability(25,base=dynamic(snapshot_mode='both')))
    saved=deepcopy((p,st,rows,ch))
    new=model(run(p,st,rows,slots=[(2,sid,1),(2,ult,3)],ch=ch))
    assert new==old and new['complete'] and new['total_probability']=='1'
    assert (p,st,rows,ch)==saved
    assert any('grenade_index' in r for path in new['paths'] for r in path['death_chains'])
