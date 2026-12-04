"""Explicit Springfield gauge and conditional action research."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat import roster_search as rs, roster_springfield as sf
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_friendship import case
from test_combat_roster_springfield import scenario, replay
from test_combat_roster_guided import compile_case


def enable(d, points=3, cap=4):
    s=d['templates'][1]
    s[sf.CYCLE_FIELD]=dict.fromkeys(sf.CYCLE_FLAGS,True)
    s['resource'].update(initial_points=points,point_cap=cap)
    return d


def ends(d,r):
    result=replay(d,r)
    assert result['expected_total']['after']==r['expected_damage']
    return [e for e in result['trace'] if e['event']==sf.CYCLE_END]


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,3])
def test_info_gain_and_conditional_extra(rank,points):
    d=enable(scenario(rank,points=0),points); original=deepcopy(d)
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked',r
    rows=ends(d,r)
    assert d==original and len(rows)==(2 if points==3 else 1)
    assert rows[0]['nominal_gain']==1 and rows[0]['extra_action_granted']==(points==3)
    assert rows[0]['consumed']==(4 if points==3 else 0)
    if points==3:
        assert rows[1]['extra_action_grant_occurrence']==rows[0]['occurrence']
    assert rows[-1]['points_after']==1 and not rows[-1]['extra_action_granted']
    assert r['best_turns'][0]['springfield_action_receipts'][0]['actions']==rows


@pytest.mark.parametrize('rank',[0,1,2,5,6])
def test_summon_nominal_gain(rank):
    d=enable(case(rank),points=3)
    s=d['templates'][1];s.pop(sf.FIELD);s.pop(sf.OVERFLOW_FIELD)
    s['actions']=[a for a in s['actions'] if a['candidate']['skill_id']==sf.talis_skill(rank)]
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked',r
    rows=ends(d,r)
    assert len(rows)==2 and rows[0]['nominal_gain']==rows[1]['nominal_gain']==(2 if rank<2 else 3)
    assert rows[0]['applied_gain']==1 and rows[1]['points_after']==rows[1]['nominal_gain']


def test_cooldown_and_cost_on_extra():
    d=enable(scenario(6,points=0)); s=d['templates'][1]
    s['actions'][0]['candidate']['cooldown_on_use']=2
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='no_complete_path' and r['status_counts'].get('blocked')
    s['actions'][0]['candidate'].update(cooldown_on_use=0,spent_points=2)
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked' and len(ends(d,r))==1


def test_all_followup_choices_and_replay():
    d=enable(case()); original=deepcopy(d)
    sc=compile_case(d); a=[a for a in sc['rounds'][0]['actions'] if 'springfield_cycle' in a]
    assert len(a)==9 and len({(x['candidate']['skill_id'],x['springfield_followup']['candidate']['skill_id']) for x in a})==9
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked' and r['path_coverage_complete'] and r['declared_orders']==36
    rows=ends(d,r); assert len(rows)==2 and rows[0]['extra_action_granted']
    assert {x['conditional_followup_skill_id'] for x in r['action_catalog'] if x['doll_id']==1047}=={sf.info_skill(6),sf.talis_skill(6),sf.overflow_skill(6)}
    assert d==original


def test_multiturn_branch_and_external_gain():
    d=enable(scenario(6,turns=2,points=0),points=2)
    d['turn_boundary']['external_gains']=[dict(doll_id=1047,points=1)]
    sc=compile_case(d)
    a=rs._evaluate_paths(sc,4,'guided',_reuse_branches=False)
    b=rs._evaluate_paths(sc,4,'guided',_reuse_branches=True)
    assert a['best_replay_events']==b['best_replay_events'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']
    r=rs.search_roster(**d,path_budget=4,path_strategy='guided')['results'][0]
    assert r['status']=='ranked' and len(ends(d,r))==3


@pytest.mark.parametrize('fault',['flag','key','cap','bool'])
def test_invalid(fault):
    d=enable(scenario(6));s=d['templates'][1]
    if fault=='flag':s[sf.CYCLE_FIELD][sf.CYCLE_FLAGS[0]]=False
    elif fault=='key':s['resource']['key_ids']=[204703]
    elif fault=='cap':s['resource']['point_cap']=3
    else:s['resource']['point_cap']=True
    with pytest.raises(ValueError):rs.search_roster(**d)


def test_duplicate_and_wrong_cast_rejected():
    d=enable(scenario(6,points=0));r=rs.search_roster(**d)['results'][0]
    events=deepcopy(r['best_replay_events']); e=next(e for e in events if e['event']==sf.CYCLE_END)
    prefix=[x for x in events if x['occurrence']<=e['occurrence']]
    for extra in (dict(e,occurrence=e['occurrence']+1),dict(e,occurrence=e['occurrence']+1,cast_occurrence=1)):
        with pytest.raises(ValueError):replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=r['members'],tololo_initial=r['tololo_initial'],events=prefix+[extra])


@pytest.mark.parametrize('rank',[0,1,6])
def test_heal_gain(rank):
    d=enable(case(rank),points=3); s=d['templates'][1]
    s.pop(sf.FIELD); s.pop(sf.TALIS_FIELD); s[sf.OVERFLOW_FIELD].pop(sf.FRIENDSHIP_FIELD)
    s['actions']=[a for a in s['actions'] if a['candidate']['skill_id']==sf.overflow_skill(rank)]
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked',r
    rows=ends(d,r)
    assert len(rows)==2 and all(e['nominal_gain']==1 for e in rows)


def test_forged_extra_link():
    d=enable(scenario(6,points=0));r=rs.search_roster(**d)['results'][0]
    events=deepcopy(r['best_replay_events']); e=[e for e in events if e['event']==sf.CYCLE_END][-1]
    e['extra_action_grant_occurrence']+=1
    with pytest.raises(ValueError):replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=r['members'],tololo_initial=r['tololo_initial'],events=events)

@pytest.mark.parametrize('rank', range(7))
def test_basic_zero_gain(rank):
    from test_combat_roster_mechanics import action, local_hit
    d=enable(scenario(rank,points=0),points=4)
    s=d['templates'][1]; s.pop(sf.FIELD)
    s[sf.CYCLE_FIELD][sf.BASIC_FLAG]=True
    s['actions']=[action(sf.BASIC,[dict(event='confirmed_hit',hit=local_hit(sf.BASIC,rank))],name='basic')]
    s['resource']['initial_cooldowns']=[dict(skill_id=sf.BASIC,remaining=0)]
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked',r
    rows=ends(d,r)
    assert len(rows)==2 and rows[0]['consumed']==4
    assert all(e['nominal_gain']==0 and e['applied_gain']==0 for e in rows)
    assert rows[-1]['points_after']==0

@pytest.mark.parametrize('rank',[3,6])
def test_self_heal(rank):
    d=enable(case(rank,initial=1),points=3)
    s=d['templates'][1]; s[sf.CYCLE_FIELD][sf.SELF_HEAL_FLAG]=True
    r=rs.search_roster(**d)['results'][0]
    assert r['status']=='ranked',r
    result=replay(d,r)
    rows=[e['nominal_talis_self_heal'] for e in result['trace'] if 'nominal_talis_self_heal' in e]
    assert rows and all(e['exact_offered']=='4000' for e in rows)
    assert all(int(e['exact_hp_after'])<=20000 for e in rows)
    assert result['expected_total']['after']==r['expected_damage']


def test_self_heal_requires_hp_model():
    d=enable(scenario(6));d['templates'][1][sf.CYCLE_FIELD][sf.SELF_HEAL_FLAG]=True
    with pytest.raises(ValueError):rs.search_roster(**d)

@pytest.mark.parametrize('rank', range(7))
def test_self_heal_cap_and_expiry(rank):
    from test_combat_roster_friendship import state
    s=state(rank,provider=1)
    t=dict(source=2,expiry=0)
    assert sf.cycle_self_heal(s,t,2,1,10) is None
    sf.friendship_grant(s,1,11)
    t['expiry']=1+(3 if rank>=5 else 2)
    row=sf.cycle_self_heal(s,t,2,1,12)
    assert row['exact_offered']=='4000' and row['exact_overflow']=='0'
    assert s['friendship']['provider_hp']==(15001 if rank<2 else 15201)
    for i in range(3):sf.cycle_self_heal(s,t,2,1,13+i)
    assert s['friendship']['provider_hp']==20000
    assert sf.cycle_self_heal(s,t,2,t['expiry'],20) is None
    assert s['record']==0


def test_four_skill_catalog_and_replay():
    from test_combat_roster_mechanics import action, local_hit
    d=enable(case(),points=3)
    s=d['templates'][1]; s[sf.CYCLE_FIELD].update({sf.BASIC_FLAG:True,sf.SELF_HEAL_FLAG:True})
    s['actions'].append(action(sf.BASIC,[dict(event='confirmed_hit',hit=local_hit(sf.BASIC,6))],name='basic_physical'))
    s['resource']['initial_cooldowns'].append(dict(skill_id=sf.BASIC,remaining=0))
    sc=compile_case(d)
    a=[a for a in sc['rounds'][0]['actions'] if 'springfield_cycle' in a]
    assert len(a)==16
    r=rs.search_roster(**d,path_budget=8,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    assert replay(d,r)['expected_total']['after']==r['expected_damage']
    s[sf.CYCLE_FIELD].pop(sf.BASIC_FLAG)
    with pytest.raises(ValueError):rs.search_roster(**d)
