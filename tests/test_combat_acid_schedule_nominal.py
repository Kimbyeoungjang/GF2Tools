"""Nominal cross-doll rule replay; no invented damage or implicit range."""

import pytest

from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state
from test_combat_acid_joint_schedule import plan, prepared
from test_combat_acid_schedule_state import schedule
from test_owned_weapons import inventory


def cast(did, sid, n, turn=1, kind='primary', utility=False):
    return dict(doll_id=did,skill_id=sid,turn=turn,action_index=n,kind=kind,utility=utility)


def unit(did, sids, points=0, cooldown=0):
    return dict(doll_id=did,point_cap=6,initial_points=points,turn_gain=0,turn_cooldown_tick=0,
        skills=[dict(skill_id=s,initial_cooldown=cooldown,cost=0,gain=0,cooldown=0,extra_grants=0) for s in sids])


def fact(n, targets=(1,), support=(), positive=(), turn=1, moved=False):
    return dict(turn=turn,action_index=n,positive_targets=list(targets),support_targets=list(support),
        support_positive_targets=list(positive),peritya_moved=moved)


def rules(**kwargs):
    return dict(dict(klukai_counter=None,mechty_dream_remaining=None,peritya_leap=None,facts=[]),**kwargs)


def replay(units, casts, nominal, ranks=None, keys=(), rounds=1, targets=None):
    ranks=ranks or {}
    roster={u['doll_id']:dict(rank=ranks.get(u['doll_id'],0),loadout=dict(other_key_ids=list(keys))) for u in units}
    m=dict(variant_id='current',units=units,effects=[],nominal=nominal)
    if targets is None:
        targets={(a['turn'],a['action_index']):[1,2,3,4,5,6,7,8,9,10,11] for a in casts if not a['utility']}
    return replay_schedule_state([m],['current'],roster,casts,rounds,targets=targets)['variants'][0]


@pytest.mark.parametrize('rank',range(7))
def test_threshold_reduces_before_next_cast(rank):
    sid=10520401 if rank<3 else 10520402 if rank<6 else 10520403
    u=unit(1052,[sid],cooldown=2 if rank>=2 else 1)
    a=[cast(1051,10510501,1),cast(1052,sid,2)]
    r=replay([u,unit(1051,[10510501])],a,rules(klukai_counter=2,facts=[fact(1,(1,2)),fact(2)]),{1052:rank})
    assert r['status']=='legal_under_supplied_rules'
    e=r['nominal']['resource_events']
    assert e[0]['gain']==1 and e[0]['counter_after']==0 and e[0]['cooldown_after']==0
    assert e[0]['extra_acid_grant_candidate']==(rank>=2)
    assert e[1]['counter_after']==1


@pytest.mark.parametrize('rank',range(7))
def test_support_limit_variant_and_gain(rank):
    a=[cast(1051,10510501,1)]
    t=list(range(1,12))
    r=replay([unit(1051,[10510501]),unit(1021,[])],a,rules(peritya_leap=True,facts=[fact(1,t,t,t)]),{1021:rank})
    sup=r['nominal']['support_candidates']
    assert len(sup)==(10 if rank==6 else 6)
    assert sup[2]['skill_id']==102109081 and sup[0]['skill_id']==(102108031 if rank==6 else 102108011)
    assert sup[0]['nominal_gain']==(3 if rank>=5 else 1)
    assert len(r['nominal']['suppressed_support_candidates'])==11-len(sup)
    assert r['nominal']['unpriced_support']


def test_support_key_and_acid_are_separate_sources():
    a=[cast(1051,10510501,1),cast(1052,10520402,2)]
    r=replay([unit(1051,[10510501]),unit(1052,[10520402],cooldown=3),unit(1021,[])],a,
             rules(klukai_counter=1,peritya_leap=True,facts=[fact(1,(1,2,3),(1,2,3),(1,2,3)),fact(2)]),{1052:2},[205204])
    e=r['nominal']['resource_events']
    assert [x['cause'] for x in e]==['ally_acid_damage','ally_support_key','ally_support_key','ally_acid_support_damage','ally_support_key','own_active_damage']
    assert r['status']=='legal_under_supplied_rules'


def test_no_positive_no_threshold():
    a=[cast(1051,10510501,1),cast(1052,10520401,2)]
    r=replay([unit(1051,[10510501]),unit(1052,[10520401],cooldown=1)],a,rules(klukai_counter=2,facts=[fact(1,()),fact(2)]))
    assert r['blocked_action']['reasons']==['cooldown_active']
    assert not r['nominal']['resource_events']


def test_mechty_dream_night_extra_and_expiry():
    a=[cast(1051,10510401,1,utility=True),cast(1051,10510701,1,turn=2,utility=True),cast(1051,10510501,2,turn=2,kind='extra'),cast(1051,10510501,1,turn=4)]
    r=replay([unit(1051,[10510401,10510701,10510501])],a,rules(mechty_dream_remaining=0,facts=[fact(2,turn=2),fact(1,turn=4)]),rounds=4)
    assert r['status']=='legal_under_supplied_rules'
    assert r['actions'][1]['after_cast']['extra_actions']==1
    assert r['actions'][2]['after_cast']['extra_actions']==0
    assert r['nominal']['final']['mechty_dream_remaining']==0


@pytest.mark.parametrize('rank',range(7))
def test_dream_basic_gain_and_mismatch(rank):
    r=replay([unit(1051,[10510102])],[cast(1051,10510102,1)],rules(mechty_dream_remaining=1,facts=[fact(1)]),{1051:rank})
    assert r['final_state']['1051']['points']==(2 if rank>=5 else 1)
    r=replay([unit(1051,[10510101])],[cast(1051,10510101,1)],rules(mechty_dream_remaining=1,facts=[fact(1)]),{1051:rank})
    assert r['blocked_action']['reasons']==['mechty_basic_variant_unresolved']


@pytest.mark.parametrize('bad',[fact(1,(1,),(2,)),fact(1,(1,1)),fact(1,(1,),(1,),(2,)),fact(1,(True,))])
def test_invalid_conditions(bad):
    with pytest.raises(ValueError):
        replay([unit(1051,[10510501]),unit(1021,[])],[cast(1051,10510501,1)],rules(peritya_leap=False,facts=[bad]))


def test_state_model_nominal_token_and_legacy():
    b,_=inventory()
    s=schedule()
    for m in s['state_models']:
        m['nominal']=rules(mechty_dream_remaining=0,facts=[fact(1,(1,2)),fact(1,turn=2)])
    cases=prepared(b,s)
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    assert all('nominal' in v for v in r['joint_schedule']['state_replay']['variants'])
    s['state_models'][0]['nominal']['mechty_dream_remaining']=1
    with pytest.raises(ValueError,match='토큰'):
        plan(b,s,cases)


def test_night_does_not_double_grant():
    u=unit(1051,[10510701])
    u['skills'][0]['extra_grants']=1
    with pytest.raises(ValueError,match='중복'):
        replay([u],[cast(1051,10510701,1,utility=True)],rules(mechty_dream_remaining=1))


def test_unpriced_support_blocks_joint_comparison():
    from gf2_account_import.doll_growth_catalog import core_models
    from gfl2tool.services.doll_combat.acid_account_joint_experiments import plan_account_acid_joint_experiments
    from test_combat_acid_account_auto_experiments import options
    from test_team_account import synthetic
    from test_owned_weapons import REV
    b,_=inventory(extras=2)
    other=synthetic(1021,0,None)
    other.rows['dolls.csv'][0]['weapon_uid']='987654322'
    b.rows['weapons.csv'][1].update(item_id='10006',equipped_doll_id='1021',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1021]),core_level='60')
    other.rows['doll_core_slots.csv']=[dict(doll_id='1021',slot=str(i),uid='0') for i in range(1,7)]
    for name,rows in other.rows.items():
        b.rows[name].extend(rows)
    s=schedule()
    for m in s['state_models']:
        m['units'].append(unit(1021,[]))
        m['nominal']=rules(peritya_leap=False,facts=[fact(1,(1,2),(1,),(1,)),fact(1,turn=2)])
    r=plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1021],compare_intermediate=True,
        auto_search=options(['weapon'],cap=4),cases=[],schedule=s)
    assert r['joint_evaluation']['status']=='blocked_unpriced_support'
    assert not r['joint_evaluation']['variants'] and not r['joint_schedule']['round_totals']
    assert r['joint_schedule']['state_replay']['unpriced_nominal_support']
