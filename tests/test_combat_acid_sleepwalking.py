"""Explicit sleepwalking round drain, excitement, grenade counts and healing."""
from copy import deepcopy
import pytest

from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state
from gfl2tool.services.doll_combat.acid_schedule_mechty import compile_mechty_schedule
from test_combat_acid_schedule_nominal import cast, rules, unit
from test_combat_acid_resolved_schedule import expanded_fact, fill
from test_combat_acid_schedule_mechty import integrated, vital
from test_combat_acid_joint_schedule import plan
from test_combat_acid_special_schedule_receipts import grenade_events


def setup(rank=0, points=4, *, cost=0, key=True):
    roster={1051:dict(rank=rank,loadout=dict(other_key_ids=[921051] if key else [])),1052:dict(rank=0)}
    casts=[cast(1051,10510101,1),cast(1052,10520401,2),cast(1051,10510101,1,turn=2)]
    u=unit(1051,[10510101],points=points)
    u['turn_gain']=2
    u['skills'][0].update(cost=cost,gain=0)
    m=dict(variant_id='current',units=[u,unit(1052,[10520401])],effects=[],mechty_sleepwalking=True,
        nominal=rules(mechty_dream_remaining=0,facts=[expanded_fact(1),expanded_fact(2),expanded_fact(1,turn=2)]))
    r=replay_schedule_state([m],['current'],roster,casts,2,targets={(a['turn'],a['action_index']):[1] for a in casts},resolve_hits=True)['variants'][0]
    return r,roster


@pytest.mark.parametrize('rank',range(7))
def test_round_drain_and_allied_effects(rank):
    replay,roster=setup(rank)
    assert [b['mechty_sleepwalking']['points_consumed'] for b in replay['round_boundaries']]==[4,2]
    assert [a['before']['points'] for a in replay['actions'] if a['doll_id']==1051]==[0,0]
    cfg=dict(variant_id='current',initial_vitals=[vital(),vital(1052)],night_casts=[],activations=[],
        leap_actions=[dict(turn=t,action_index=1,effective_attack=1001,remaining_stacks=0) for t in (1,2)])
    mapping=[dict(case_id=i,variant_id='current',turn=a['turn'],action_index=a['action_index'],doll_id=a['doll_id'],skill_id=a['resolved_skill_id'],target_id=1) for i,a in enumerate(replay['actions'],1)]
    p=compile_mechty_schedule(dict(variants=[cfg]),{'current':replay},{'current':roster},mapping)
    cap=2 if rank<3 else 3
    assert [t['raw_permille'] for t in p['cases'][0]['terms']]==[cap*100]
    assert [t['raw_permille'] for t in p['cases'][1]['terms']]==[200]
    assert [t['raw_permille'] for t in p['cases'][2]['terms']]==[cap*100]
    v=p['variants'][0]
    assert v['final_sweet_sleep_stacks']==0 and v['final_excitement_stacks']==2
    assert [x['expected'] for x in v['missing_sleepwalking_grenades']]==[cap,cap]
    assert [x['exact_nominal_hp'] for x in v['heals']]==['1001/10']*4
    assert all(x['hp']=='1501/5' and x['stability']==2 for x in v['final_vitals'].values())


def test_drain_blocks_cost():
    replay,_=setup(cost=1)
    assert replay['status']=='blocked' and replay['blocked_action']['reasons']==['insufficient_points']


def test_key_required():
    with pytest.raises(ValueError,match='도약키'): setup(key=False)


def walking_plan():
    b,s=integrated()
    for r in b.rows['doll_key_values.csv']:
        if r['kind']=='expansion_keys': r['value']='921051'
    for m,c in zip(s['state_models'],s['mechty_buff_plan']['variants'],strict=True):
        m['mechty_sleepwalking']=True
        m['units'][0]['initial_points']=4
        c['leap_actions']=[dict(turn=t,action_index=i,effective_attack=1001,remaining_stacks=2) for t,i in [(1,1),(1,2),(2,1)]]
    events=[]
    for t,i in [(1,1),(1,2),(2,1)]:
        for e in grenade_events():
            e.update(turn=t,after_action=i)
            e['receipt']['occurrence']=len(events)+1
            events.append(e)
    s['special_plan']=dict(declared_complete=True,variants=[dict(variant_id=m['variant_id'],events=deepcopy(events)) for m in s['state_models']])
    return b,s


def test_full_plan_and_token():
    b,s=walking_plan()
    report=plan(b,s)['joint_schedule']
    assert report['special_damage']['all_bases_available']
    assert [t['raw_permille'] for t in report['attack_buffs']['cases'][0]['terms']]==[300,200,200]
    assert len(report['mechty_buffs']['variants'][0]['heals'])==4
    cases=fill(s,report)
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='blocked_special_damage_formula'
    assert r['joint_schedule']['special_damage']['combined_nominal_round_totals']
    s['mechty_buff_plan']['variants'][0]['leap_actions'][0]['effective_attack']=1002
    with pytest.raises(ValueError,match='토큰'): plan(b,s,cases)


def test_entirely_missing_grenades_reported():
    b,s=walking_plan()
    for v in s['special_plan']['variants']: v['events']=[]
    report=plan(b,s)['joint_schedule']
    assert not report['special_damage']['all_bases_available']
    assert all(not v['complete'] and len(v['missing_sleepwalking_grenades'])==3 for v in report['special_damage']['variants'])


@pytest.mark.parametrize('change',[lambda s:s.pop('special_plan'),lambda s:s.pop('mechty_buff_plan'),
    lambda s:s['mechty_buff_plan']['variants'][0]['leap_actions'].pop(),
    lambda s:s['mechty_buff_plan']['variants'][0]['leap_actions'][0].update(remaining_stacks=3),
    lambda s:s['mechty_buff_plan']['variants'][0]['leap_actions'][0].update(remaining_stacks=0),
    lambda s:s['mechty_buff_plan']['variants'][0]['leap_actions'][0].update(effective_attack=True)])
def test_invalid_sleepwalking_plan(change):
    b,s=walking_plan(); change(s)
    with pytest.raises(ValueError): plan(b,s)


def test_manual_excitement_duplicate():
    b,s=walking_plan(); cases=fill(s,plan(b,s)['joint_schedule'])
    cases[0]['other_damage_terms']=[dict(buff_id=1051091815,scalar='element_add_poison',raw_permille=200)]
    with pytest.raises(ValueError,match='중복'): plan(b,s,cases)


def test_support_excitement_is_element_specific():
    replay,roster=setup()
    roster[1021]=dict(rank=0)
    cfg=dict(variant_id='current',initial_vitals=[vital(),vital(1052),vital(1021)],night_casts=[],activations=[],
        leap_actions=[dict(turn=t,action_index=1,effective_attack=1000,remaining_stacks=2) for t in (1,2)])
    mapping=[dict(case_id=i,variant_id='current',turn=a['turn'],action_index=a['action_index'],doll_id=a['doll_id'],skill_id=a['resolved_skill_id'],target_id=1) for i,a in enumerate(replay['actions'],1)]
    mapping.extend([dict(case_id=i,variant_id='current',turn=1,action_index=2,doll_id=1021,skill_id=sid,target_id=1,support_index=i-3) for i,sid in [(4,102108011),(5,102109081)]])
    p=compile_mechty_schedule(dict(variants=[cfg]),{'current':replay},{'current':roster},mapping)
    assert p['cases'][3]['terms']==[]
    assert p['cases'][4]['terms']==[dict(buff_id=1051091815,scalar='element_add_poison',raw_permille=200)]


def test_zero_points_zero_excitement_and_no_manual_overlap():
    replay,roster=setup(points=0)
    cfg=dict(variant_id='current',initial_vitals=[vital(),vital(1052)],night_casts=[],activations=[],
        leap_actions=[dict(turn=t,action_index=1,effective_attack=1000,remaining_stacks=2) for t in (1,2)])
    mapping=[dict(case_id=1,variant_id='current',turn=1,action_index=2,doll_id=1052,skill_id=10520401,target_id=1)]
    p=compile_mechty_schedule(dict(variants=[cfg]),{'current':replay},{'current':roster},mapping)
    assert p['cases'][0]['terms']==[] and 1051091815 in p['cases'][0]['managed_ids']
