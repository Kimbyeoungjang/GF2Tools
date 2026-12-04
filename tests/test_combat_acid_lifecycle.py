"""Explicit target boundaries and spread without inferring game timing."""
import pytest
from gfl2tool.services.doll_combat import sentinel_klukai
from gfl2tool.services.doll_combat.klukai_acid import acid_observations
from test_combat_acid_special_schedule_validation import setup, event, klukai_plan, fill


def receipt(n, kind, **fields):
    return event(n,kind,**fields)['receipt']


def grant(n, rank, target=1):
    return receipt(n,'toxic_grant',target_id=target,source_id=n,buff_id=340701 if rank==0 else 340702 if rank<5 else 340703)


def end(n, order='grant_first', attack=1000, candidates=None):
    return receipt(n,'target_action_end',target_id=1,action_id=n,attack=attack,tick_order=order,candidates=candidates or [])


def step(n, target=1, boundary=None):
    return receipt(n,'duration_step',target_id=target,boundary_id=n if boundary is None else boundary)


def replay(rank, events):
    return acid_observations(sentinel_klukai,set(),dict(keys=[],events=events,lifecycle=True),rank)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('order',['tick_first','grant_first'])
def test_rank_spread_and_tick_order(rank,order):
    candidates=[dict(target_id=i,distance=d) for i,d in [(1,0),(2,3),(3,4),(4,5)]] if rank else []
    r=replay(rank,[grant(1,rank),end(2,order,1000 if order=='grant_first' else None,candidates)])
    d=r['events'][-1]['detail']
    assert d['stacks_after']==1
    assert d['tick_stacks']==int(order=='grant_first')
    assert d['spread_targets']==([] if rank==0 else [2] if rank<5 else [2,3])
    assert r['lifecycle']['acid_remaining']=={1:2}
    assert not r['lifecycle']['actual_timing_confirmed']


def test_expiration_and_refresh_are_target_local():
    r=replay(0,[grant(1,0),grant(2,0,2),step(3),end(4),step(5),step(6),step(7,2)])
    assert r['toxic_targets']==[2]
    assert r['acid_stacks']=={}
    assert r['lifecycle']['toxic_remaining']=={2:1}
    assert r['events'][4]['detail']['expired']==['toxic']
    assert r['events'][5]['detail']['expired']==['acid']


def test_spread_does_not_refresh_active_neighbor():
    c=[dict(target_id=1,distance=0),dict(target_id=2,distance=1)]
    r=replay(1,[grant(1,1),grant(2,1,2),step(3,2),end(4,candidates=c)])
    assert r['events'][-1]['detail']['spread_targets']==[]
    assert r['lifecycle']['toxic_remaining']=={1:2,2:1}


@pytest.mark.parametrize('rank',range(7))
def test_death_spread_refreshes_survivors(rank):
    burst=receipt(4,'toxic_burst',target_id=1,source_id=4,trigger='death',skill_id=None,attack=1000,
                  candidates=[dict(target_id=1,distance=0),dict(target_id=2,distance=3),dict(target_id=3,distance=4)],
                  hits=[dict(target_id=2,observed_basis=None)])
    r=replay(rank,[grant(1,rank),grant(2,rank,2),step(3,2),burst])
    assert r['lifecycle']['toxic_remaining']==({2:2} if rank<5 else {2:2,3:2})
    assert 1 not in r['toxic_targets']


@pytest.mark.parametrize('bad',[
    [step(2,boundary=2),step(3,boundary=2)],
    [end(2,candidates=[dict(target_id=1,distance=0)])],
    [end(2,order='tick_first',attack=1000)],
    [receipt(2,'remove',target_id=1,effect='toxic',reason='expired')],
    [receipt(2,'acid_grant',target_id=1,source_id=2,trigger='toxic_action_end',stacks_before=0,stacks_after=1)],
])
def test_reject_ambiguous_or_duplicate_events(bad):
    with pytest.raises(ValueError):
        replay(0,[grant(1,0),*bad])


def test_provider_death_clears_timers():
    r=replay(0,[grant(1,0),end(2),receipt(3,'provider_death')])
    assert not r['lifecycle']['acid_remaining'] and not r['lifecycle']['toxic_remaining']


def test_schedule_integrates_tick_and_blocks_ranking():
    b,s=setup()
    s['special_plan']['lifecycle']=True
    for v in s['special_plan']['variants']:
        v['events']=[v['events'][0],dict(turn=1,after_action=1,receipt=grant(2,0)),
                     dict(turn=1,after_action=1,receipt=end(3)),dict(turn=1,after_action=1,receipt=step(4))]
    p=klukai_plan(b,s)['joint_schedule']
    assert p['special_damage']['all_bases_available']
    assert all(v['exact_known_basis_totals']=={'1':'240'} for v in p['special_damage']['variants'])
    r=klukai_plan(b,s,fill(s,p))
    assert r['joint_evaluation']['status']=='blocked_special_damage_formula'


@pytest.mark.parametrize('automatic',[True,False])
def test_lifecycle_tick_feeds_tusk_counter(automatic):
    from gfl2tool.services.doll_combat.acid_schedule_special import compile_special_schedule
    from test_combat_acid_special_schedule_receipts import tusk_events
    es=tusk_events()
    es[0]['receipt']['auto_counter']=automatic
    es[2]['receipt']=end(3,order='tick_first')
    if automatic:
        es.pop(3)
    replay_data=dict(actions=[dict(turn=1,action_index=1,doll_id=1052,resolved_skill_id=10520401,
                                  nominal_state=dict(mechty_dream_remaining=0))],
                     round_boundaries=[dict(turn=1)],status='legal_under_supplied_rules')
    roster=dict(current={1052:dict(rank=0,loadout=dict(other_key_ids=[921052]))})
    mapping=[dict(variant_id='current',turn=1,action_index=1,doll_id=1052,skill_id=10520401,target_id=1,
                  hit_source='declared_cast',cast_executed_under_rules=True)]
    config=dict(declared_complete=True,lifecycle=True,variants=[dict(variant_id='current',events=es)])
    r=compile_special_schedule(config,dict(current=replay_data),roster,mapping,1)['variants'][0]
    assert r['complete'] and r['final_tusk_counter']==1
    assert r['tusk_counter_transitions']==[dict(source_occurrence=3,counter_before=0,counter_after=1,automatic=automatic)]


def test_acid_stack_refresh_at_cap():
    events=[receipt(i,'acid_grant',target_id=1,source_id=i,trigger='own_active_damage',
                    stacks_before=min(15,2*(i-1)),stacks_after=min(15,2*i)) for i in range(1,9)]
    events.extend([step(9),receipt(10,'acid_grant',target_id=1,source_id=10,trigger='own_active_damage',stacks_before=15,stacks_after=15),step(11)])
    r=replay(6,events)
    assert r['acid_stacks']=={1:15} and r['lifecycle']['acid_remaining']=={1:1}
