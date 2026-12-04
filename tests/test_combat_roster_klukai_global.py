"""Rank-six opt-in single surviving target field projection."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_klukai_drift import scenario as drift_scenario
from test_combat_roster_klukai_lifecycle import lifecycle
from test_combat_roster_klukai_toxic import enable
from test_combat_roster_klukai_toxic_cast import ranked
from test_combat_roster_klukai_toxic_formula import formula
from test_combat_roster_acid_support import unit


def scenario(turns=1,boss=True,stacks=2,damage=800):
    d=drift_scenario(5,boss)
    k=d['templates'][0]; k['rank']=6
    a=k['actions'][0];a['candidate']['skill_id']=10520403
    for e in (a['events'][0],a['klukai_drift']['recast_hit']):
        e['hit']['selection']=dict(rank=6,skill_id=105204031)
    k['resource']['initial_cooldowns'][0]['skill_id']=10520403
    k['klukai_counter']=dict(initial_counter=0,assume_positive_hits=True)
    d=enable(lifecycle(d,turns=turns,stacks=stacks,duration=2 if stacks else 0,mode='none'))
    k['klukai_counter']['strong_acid']['toxic_lifecycle']['global_research']=dict(forced_damage=damage,assume_center_hit_final_damage=True,
        assume_after_action_grants_once_per_parent_cast=True,assume_tick_then_burst_no_duration_step=True,
        assume_no_secondary_callbacks_or_deaths=True,assume_single_target_projection_not_full_field=True)
    return d


def global_cfg(d):
    return d['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['global_research']


@pytest.mark.parametrize('boss',[False,True])
def test_once_per_parent(boss):
    d=scenario(boss=boss);row,r=ranked(d)
    assert len(r['hits'])==(2 if boss else 1)
    assert len(r['klukai_nominal_counter_events'])==1
    tick,=r['klukai_nominal_acid_ticks'];burst,=r['klukai_nominal_toxic_bursts']
    assert tick['cause']=='rank6_global_tick' and tick['assumed_damage']==480
    assert tick['duration_before']==tick['duration_after']==2
    assert burst['cause']=='rank6_global_forced' and burst['assumed_damage']==800
    assert burst['cast_occurrence']==tick['cast_occurrence']
    assert r['klukai_nominal_acid_states'][1]['toxic_duration']==2
    assert row['expected_damage']==r['expected_total']['after']+1280
    assert row['expected_damage']==row['unit_damage'][1]['after']
    assert row['best_turns'][0]['nominal_acid_tick_damage']==480
    assert row['best_turns'][0]['nominal_toxic_burst_damage']==800
    assert row['mechanic_coverage']['klukai_nominal_rank6_global']


def test_boundary_separate():
    d=scenario(2,boss=False,stacks=0);d['templates'][0]['resource']['initial_points']=2
    row,r=ranked(d); ticks=r['klukai_nominal_acid_ticks']
    assert [x['assumed_damage'] for x in ticks]==[120,120,480]
    assert [x.get('cause') for x in ticks]==['rank6_global_tick',None,'rank6_global_tick']
    assert r['nominal_toxic_burst_total']==1600
    assert r['klukai_nominal_acid_states'][1]['toxic_duration']==2
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']
    assert row['expected_damage']==r['expected_total']['after']+r['nominal_acid_tick_total']+1600


def test_panel_formula():
    d=scenario();g=global_cfg(d);g.pop('forced_damage');g.pop('assume_center_hit_final_damage')
    g['panel_formula']=deepcopy(formula()['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']['panel_formula'])
    d['target']['target_base_defense']=0
    row,r=ranked(d);b,=r['klukai_nominal_toxic_bursts']
    assert b['coefficient_permille']==800 and b['burst_skill_id']==340703
    assert b['assumed_damage']==880
    assert b['formula']['resolved_effects']['damage_bonus_percent']==0
    assert row['expected_damage']==r['expected_total']['after']+480+880
    d['templates'][0]['actions'][0]['events'][0]['hit']['panel']['attack']=2000
    assert ranked(d)[1]['nominal_toxic_burst_total']==1760


def test_rank6_toxic_cast_compatibility():
    d=scenario();k=d['templates'][0]
    a=unit(1052,10520703,6,element='acid',attack_type='area')['actions'][0];a['id']='toxic'
    k['actions'].append(a);k['resource']['initial_cooldowns'].append(dict(skill_id=10520703,remaining=0))
    k['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']=dict(forced_damage=10000,
        assume_center_hit_final_damage=True,assume_rank5_pregrant_from_tracked_acid=True,
        assume_additive_bonus_excluded=True,assume_posthit_force_retains_toxic_no_callbacks=True)
    row,r=ranked(d);assert row['best_orders'][0][0]['action_id']=='1052:toxic'
    assert r['nominal_toxic_burst_total']==10000 and not r['klukai_nominal_acid_ticks']
    assert r['hits'][0]['mechanic_receipt']['nominal_damage_bonus_percent']==30


@pytest.mark.parametrize('fault',['flag','negative','mixed','rank','missing','no_drift','narrow'])
def test_invalid(fault):
    d=scenario();k=d['templates'][0];g=global_cfg(d)
    if fault=='flag':g['assume_single_target_projection_not_full_field']=False
    if fault=='negative':g['forced_damage']=-1
    if fault=='mixed':g['panel_formula']={}
    if fault=='rank':k['rank']=5
    if fault=='missing':k['klukai_counter']['strong_acid']['toxic_lifecycle'].pop('global_research')
    if fault=='no_drift':k['actions']=[unit(1052,10520101,6)['actions'][0]]
    if fault=='narrow':k['resource']['key_ids']=[205205]
    with pytest.raises(ValueError):search_roster(**d)


def test_roster_ranking_and_no_other_team_effect():
    d=scenario(boss=False);l=unit(1041,10410101);l['actions'][0]['events'][0]['hit']['panel']['attack']=2000
    d['pool'].append(1041);d['templates'].append(l)
    result=search_roster(**d)
    assert result['ranking'][0]==[1052]
    other=next(r for r in result['results'] if r['doll_ids']==[1041])
    global_cfg(d)['forced_damage']=0
    result=search_roster(**d)
    assert result['ranking'][0]==[1041]
    assert next(r for r in result['results'] if r['doll_ids']==[1041])['expected_damage']==other['expected_damage']
    assert not other['mechanic_coverage']['klukai_nominal_rank6_global']


def test_account_global_panel():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_klukai_drift import replay
    d=scenario();g=global_cfg(d);g.pop('forced_damage');g.pop('assume_center_hit_final_damage')
    g['panel_formula']=deepcopy(formula()['templates'][0]['klukai_counter']['strong_acid']['toxic_lifecycle']['cast_research']['panel_formula'])
    d.pop('pool');k=d['templates'][0];k['resource'].pop('key_ids')
    for e in (k['actions'][0]['events'][0],k['actions'][0]['klukai_drift']['recast_hit']):
        e['hit']['panel']=None;e['hit_observations']=[key_obs()]
    _,session,_=account_data();session['panel']['private_results']={1052:session['panel']['private_results'][1051]}
    b=synthetic(1052,6,None);b.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert r['nominal_toxic_burst_total']>0
    assert row['expected_damage']==r['expected_total']['after']+r['nominal_acid_tick_total']+r['nominal_toxic_burst_total']
