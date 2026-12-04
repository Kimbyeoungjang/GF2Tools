"""Awakening boundaries, retained independent buffs and exact candidate coverage."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state, enumerate_mechty_awakening_boundaries
from gfl2tool.services.doll_combat.acid_schedule_mechty import compile_mechty_schedule
from test_combat_acid_schedule_nominal import cast, rules, unit
from test_combat_acid_resolved_schedule import expanded_fact, fill
from test_combat_acid_schedule_mechty import vital
from test_combat_acid_joint_schedule import plan
from test_combat_acid_sleepwalking import walking_plan


def inputs(cost=0):
    roster={1051:dict(rank=0,loadout=dict(other_key_ids=[921051])),1052:dict(rank=0)}
    casts=[cast(1051,10510101,1),cast(1052,10520401,2),cast(1051,10510101,1,turn=2),cast(1052,10520401,2,turn=2)]
    u=unit(1051,[10510101],points=4)
    u['turn_gain']=2
    u['skills'][0].update(cost=cost,gain=0)
    m=dict(variant_id='current',units=[u,unit(1052,[10520401])],effects=[],mechty_sleepwalking=True,
        nominal=rules(mechty_dream_remaining=0,facts=[expanded_fact(a['action_index'],turn=a['turn']) for a in casts]))
    targets={(a['turn'],a['action_index']):[1] for a in casts}
    return m,roster,casts,targets


def replay(anchor=(1,1),cost=0):
    m,r,c,t=inputs(cost)
    m['mechty_awaken']=dict(turn=anchor[0],after_action=anchor[1],skill_id=105109089)
    return replay_schedule_state([m],['current'],r,c,2,targets=t,resolve_hits=True)['variants'][0],r


def compile_plan(r,roster,*,dispel=True):
    leaps=[dict(turn=a['turn'],action_index=a['action_index'],effective_attack=1000,remaining_stacks=2) for a in r['actions'] if a['doll_id']==1051 and a['mechty_sleepwalking_active']]
    cfg=dict(variant_id='current',initial_vitals=[vital(),vital(1052)],night_casts=[],activations=[],leap_actions=leaps)
    if dispel:
        cfg['dispel_observations']=[dict(turn=b['turn'],debuffs_before=5,debuffs_after=5-min(5,b['mechty_sleepwalking']['points_consumed'])) for b in r['round_boundaries'] if 'mechty_sleepwalking' in b]
    mapping=[dict(case_id=i,variant_id='current',turn=a['turn'],action_index=a['action_index'],doll_id=a['doll_id'],skill_id=a['resolved_skill_id'],target_id=1) for i,a in enumerate(r['actions'],1)]
    return dict(variants=[cfg]),{'current':r},{'current':roster},mapping


def test_awaken_after_cast_retains_current_buffs():
    r,roster=replay()
    assert [a['mechty_sleepwalking_active'] for a in r['actions']]==[True,False,False,False]
    assert r['mechty_awaken']['nominal_extra_movement']==5
    assert not r['mechty_sleepwalking_final'] and r['final_state']['1051']['points']==2
    p=compile_mechty_schedule(*compile_plan(r,roster))
    assert [[t['raw_permille'] for t in c['terms']] for c in p['cases']]==[[200],[200],[200],[]]
    v=p['variants'][0]
    assert len(v['heals'])==2 and v['final_excitement_stacks']==0 and not v['final_sleepwalking']
    assert v['dispel_observations'][0]['dispel_error']==0


def test_before_opening_drain_retains_points():
    r,roster=replay((1,0),cost=1)
    assert r['status']=='legal_under_supplied_rules' and r['actions'][0]['before']['points']==4
    p=compile_mechty_schedule(*compile_plan(r,roster))
    assert all(not c['terms'] for c in p['cases']) and not p['variants'][0]['heals']
    assert all(1051091815 in c['managed_ids'] for c in p['cases'])


@pytest.mark.parametrize('anchor',[(1,0),(1,1),(1,2),(2,0),(2,1),(2,2)])
def test_boundary_coverage(anchor):
    r,_=replay(anchor)
    assert r['mechty_awaken']['turn']==anchor[0] and r['mechty_awaken']['after_action']==anchor[1]
    assert not r['mechty_sleepwalking_final']


def test_candidate_search_preserves_blocked_paths():
    m,r,c,t=inputs(cost=1); original=deepcopy(m)
    p=enumerate_mechty_awakening_boundaries(m,r,c,2,targets=t)
    assert p['candidate_count']==7 and p['legal_count']==1 and not p['damage_ranked']
    assert [x['candidate'] for x in p['candidates'] if x['status']=='legal_under_supplied_rules']==[dict(turn=1,after_action=0,skill_id=105109089)]
    assert m==original


@pytest.mark.parametrize('change',[lambda m:m['mechty_awaken'].update(skill_id=1),lambda m:m['mechty_awaken'].update(after_action=3),lambda m:m['mechty_awaken'].update(turn=3),lambda m:m.update(mechty_sleepwalking=False)])
def test_invalid_awaken(change):
    m,r,c,t=inputs();m['mechty_awaken']=dict(turn=1,after_action=1,skill_id=105109089);change(m)
    with pytest.raises(ValueError): replay_schedule_state([m],['current'],r,c,2,targets=t,resolve_hits=True)


@pytest.mark.parametrize('change',[lambda c:c['dispel_observations'].clear(),lambda c:c['dispel_observations'][0].update(turn=2),lambda c:c['dispel_observations'][0].update(debuffs_after=6),lambda c:c['leap_actions'].append(dict(turn=2,action_index=1,effective_attack=1000,remaining_stacks=0))])
def test_invalid_observation(change):
    r,roster=replay();args=compile_plan(r,roster);change(args[0]['variants'][0])
    with pytest.raises(ValueError): compile_mechty_schedule(*args)


def test_discrepancy_not_silently_corrected():
    r,roster=replay();args=compile_plan(r,roster);args[0]['variants'][0]['dispel_observations'][0]['debuffs_after']=2
    p=compile_mechty_schedule(*args)
    assert p['variants'][0]['dispel_observations'][0]['dispel_error']==-1
    assert not p['variants'][0]['actual_dispel_rules_confirmed']


def test_integrated_awakening_and_token():
    b,s=walking_plan()
    for m,c,v in zip(s['state_models'],s['mechty_buff_plan']['variants'],s['special_plan']['variants'],strict=True):
        m['mechty_awaken']=dict(turn=1,after_action=2,skill_id=105109089)
        c['leap_actions']=[a for a in c['leap_actions'] if a['turn']==1]
        v['events']=[e for e in v['events'] if e['turn']==1]
    report=plan(b,s)['joint_schedule']
    assert report['special_damage']['all_bases_available']
    assert all(not v['final_sleepwalking'] for v in report['mechty_buffs']['variants'])
    cases=fill(s,report)
    assert plan(b,s,cases)['joint_evaluation']['status']=='blocked_special_damage_formula'
    for m in s['state_models']: m['mechty_awaken'].update(turn=2,after_action=0)
    with pytest.raises(ValueError,match='토큰'): plan(b,s,cases)


def test_candidate_order_rejected():
    m,r,c,t=inputs()
    c[0],c[1]=c[1],c[0]
    with pytest.raises(ValueError,match='순서'): enumerate_mechty_awakening_boundaries(m,r,c,2,targets=t)


def test_no_awakening_candidate_and_full_coverage():
    m,r,c,t=inputs()
    p=enumerate_mechty_awakening_boundaries(m,r,c,2,targets=t)
    assert p['candidate_count']==p['legal_count']==7
    assert p['candidates'][0]['candidate'] is None and p['candidates'][0]['nominal_points_consumed']==6
    assert p['candidates'][1]['nominal_points_consumed']==0


def test_unreachable_awakening_is_not_reported_as_executed():
    r,_=replay((1,1),cost=1)
    assert r['status']=='blocked' and r['mechty_awaken'] is None and r['mechty_sleepwalking_final']


def test_candidate_search_exposed_in_joint_schedule():
    b,s=walking_plan()
    token=plan(b,s)['joint_schedule']['schedule_token']
    s['awakening_search_variant']='current'
    r=plan(b,s)['joint_schedule']
    assert r['schedule_token']==token
    p=r['awakening_search']
    assert p['variant_id']=='current' and p['candidate_count']==6 and not p['damage_ranked']
    s['awakening_search_variant']='missing'
    with pytest.raises(ValueError,match='탐색 조합'): plan(b,s)
