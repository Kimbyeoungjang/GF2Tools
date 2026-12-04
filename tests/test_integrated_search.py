"""Integration at the actual search boundary, not only isolated effect math."""
from copy import deepcopy
from decimal import Decimal
from itertools import product

import pytest

from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.team_account import prepare_account_round_input, search_account_rounds
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.registry import BY_DOLL
from test_team_survival import m, start, ally, e, cases
from test_team_stability import cases as recovery_cases
from test_team_resources import init, h
from test_team_equipment import gear, BASE
from test_team_remolding import init as remolding_init, trig
from test_team_equipment_state import initialize
from test_team_phenomena import load as phen_load
from test_team_keys import load as key_load
from test_team_account import synthetic, equipped
from test_team_search import action, config, hit
from test_team_followup_integration import maki, q_support, setup_maki
from test_batch_search import round_plan, rounds_config, cast_action, tololo_config, tick, single, no_numbers
from test_team_followup_mechanics import recast_parent, recast
from test_team_sequence import hit as sequence_hit

REV='1216453'


def witness(args,out):
    assert out['ranked_orders']
    return replay_team_sequence(**{k:v for k,v in args.items() if k not in ('events','rounds')},events=out['best_replay_events'])


def numbered(events):
    return [dict(row,occurrence=i) for i,row in enumerate(events,1)]


@pytest.mark.parametrize('d,r,sid,rule',cases('shield'))
def test_shields_in_actual_search(d,r,sid,rule):
    target=1 if rule[-1]=='self' else 2
    a=cast_action(sid,[dict(event='team_shield_grant',source_basis_value=3000,
        confirmed_other_allies=1 if rule[4] else 0,recipients=[dict(target_id=target,shield_after=500)])],cost=0)
    args=rounds_config([a],[round_plan([a])]); args.update(members=[m(1,d,r),m(2,1022)],
        events=[init(1,1,[(sid,0)]),start(2),ally(3,target)])
    out=search_team_rounds(**args)
    assert out['branches'][-1]['snapshot']['survival'][target]['shield']==500
    assert witness(args,out)['team_shield_receipts'][0]['observed_changes'][0]['shield_after']==500


@pytest.mark.parametrize('d,r,sid,j,basis,value',cases('heal'))
def test_heal_in_actual_search(d,r,sid,j,basis,value):
    a=cast_action(sid,[dict(event='team_heal',command_index=j,basis_value=1000,recipients=[dict(target_id=2,hp_recovered=100)])],cost=0)
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,d,r),m(2,1022)],
        events=[init(1,1,[(sid,0)]),start(2),ally(3,2)])
    out=search_team_rounds(**args)
    assert out['branches'][-1]['snapshot']['survival'][2]['hp']==1900
    assert witness(args,out)['team_heal_receipts'][0]['nominal_receipt']['components'][0]['targets'][0]['nominal_value']==value


@pytest.mark.parametrize('d,r,sid,j,value',list(recovery_cases()))
def test_recovery_in_actual_search(d,r,sid,j,value):
    a=cast_action(sid,[dict(event='stability_recovery',command_index=j,recipients=[dict(target_id=2,current_after=4,broken_after=False)])],cost=0)
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,d,r),m(2,1022)],
        events=[init(1,1,[(sid,0)]),start(2),e(3,'stability_start',target_id=2,maximum=10,current=2,broken=False)])
    out=search_team_rounds(**args)
    assert out['branches'][-1]['snapshot']['stability'][2]['current']==4
    assert witness(args,out)['stability_receipts'][0]['nominal_receipt']['targets'][0]['nominal_value']==value


def lotta_action(name='shot',unit=1,observations=()):
    tail=hit(unit,10220101)
    tail['hit_observations']=list(observations)
    return cast_action(10220101,[tail],unit,cost=0,cooldown=0,name=name)


def key_obs(confirmations=None):
    return dict(event='team_key_hit',confirmations=confirmations or {},guard_state={})


def eq_obs(**fields):
    return dict(event='team_equipment_hit',state=BASE|fields,confirmed_no_overlap=True)


def phen_obs(own=None,**fields):
    return dict(event='team_phenomenon_hit',state=fields,own_states=own or {'1':{}},receipts=[],confirmed_no_overlap=True)


def test_integrated_key_equipment_phenomenon_with_stability_snapshot():
    observations=[key_obs({'901051:105109072':True}),eq_obs(),phen_obs(hit_target_count=1),
                  dict(event='stability_hit',command_index=1,current_after=0,broken_after=True)]
    a=lotta_action(observations=observations)
    # Stability after the first hit must not alter the first hit's snapshot.
    a2=lotta_action(observations=observations[:3])
    args=rounds_config([a],[round_plan([a]),round_plan([a2])])
    args.update(members=[m(1,1022)],events=numbered([key_load(1,1,901051),gear(w=5100011,s=1010,ids=[1200306]),
        phen_load(3,1,[40000010,40000020]),init(4,1,[(10220101,0)],keys=[901051]),start(5),
        e(6,'stability_start',target_id=99,maximum=10,current=2,broken=False)]))
    old=deepcopy(args);out=search_team_rounds(**args);r=witness(args,out)
    assert args==old
    assert len(r['hits'])==2
    assert [x['phenomenon_receipt']['state']['target_stability_broken'] for x in r['hits']]==[False,True]
    assert r['hits'][1]['after']['expected_damage']>r['hits'][0]['after']['expected_damage']
    for row in r['hits']:
        assert row['key_receipt']['applied_effects']['damage_bonus_percent']==20
        assert row['equipment_receipt']['applied_effects']['damage_bonus_percent']==Decimal('35')
    assert r['stability_states'][99]['broken'] is True


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('full',[False,True])
def test_qiongjiu_ultimate_search(rank,full):
    sid=next(x['skill_id'] for x in _rank_catalog()[0][1027,rank] if x['skill_id'] in BY_DOLL[1027].SUPPORT_REPLAY['ultimate_ids'])
    a=dict(id='ultimate',unit_id=1,dedicated=dict(event='qiongjiu_ultimate',skill_id=sid,full_potential=full,other_requirements_confirmed=True))
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,1027,rank)],events=[start()])
    out=search_team_rounds(**args)
    assert witness(args,out)['qiongjiu_states'][1]['limit']==3+full


@pytest.mark.parametrize('rank',range(7))
def test_qiongjiu_primary_attack(rank):
    a=dict(id='basic',unit_id=1,dedicated=dict(event='qiongjiu_attack',skill_id=10270101,other_requirements_confirmed=True,
        hit=sequence_hit(1,10270101,rank,'physical'),hit_observations=[key_obs()]))
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,1027,rank)],events=[key_load(1,1),start(2)])
    out=search_team_rounds(**args)
    assert witness(args,out)['expected_total']['after']==880


@pytest.mark.parametrize('rank',range(7))
def test_lainie_upkeep_and_resummon(rank):
    sid=next(x['skill_id'] for x in _rank_catalog()[0][1058,rank] if x['skill_id'] in BY_DOLL[1058].SUMMON_REPLAY)
    gain,upkeep=BY_DOLL[1058].SUMMON_REPLAY[sid]
    a=dict(id='summon',unit_id=1,dedicated=dict(event='lainie_summon',skill_id=sid,other_requirements_confirmed=True))
    b=action('ally',2,cost=0,cooldown=0)
    args=rounds_config([a],[round_plan([a]),round_plan([b],before=[dict(event='lainie_upkeep',unit_id=1,round=1,observed_remaining_if_shortfall=None if gain>=upkeep else 0)]),
        round_plan([a,b],before=[dict(event='lainie_upkeep',unit_id=1,round=2,observed_remaining_if_shortfall=0 if gain>=upkeep else None)])],2)
    args.update(members=[m(1,1058,rank),m(2,1021)],events=[init(1,2,[(10210701,0)]),start(2),e(3,'lainie_state_start',unit_id=1,initial_points=0,point_cap=6,initial_summon_present=False)])
    out=search_team_rounds(**args)
    assert out['ranked_orders']==2
    # Both an ally action and a fresh summon are valid after shortfall.
    assert any(path[-1]['action_id']=='summon' for path in out['best_orders'])
    assert all('boundary_error' not in row for row in out['branches'])


def test_nested_optional_support_effects_active_and_skipped():
    args=setup_maki(second_action=False)
    args['events'].insert(0,key_load(0,3))
    # Renumber initial events because there are no prior hit references.
    args['events']=numbered(args['events'])
    for row in args['actions'][0]['events']:
        if row['event']=='qiongjiu_support_if_available':row['hit_observations']=[key_obs()]
    out=search_team_orders(**args); assert out['ranked_orders']==1
    assert out['branches'][0]['snapshot']['support_states'][3]['used']==2
    # A fixed four-event prefix consumes two supports, then the second
    # template support is skipped. Its nested effect must be skipped too.
    args['members'].append(m(4,1041)); n=args['events'][-1]['occurrence']
    for i in (1,2):
        n+=1; args['events'].append(e(n,'confirmed_hit',hit=sequence_hit(4,10410101,0,'physical')))
        origin=n;n+=1;args['events'].append(e(n,'qiongjiu_support',unit_id=3,trigger_hit=origin,in_range=True,hit=sequence_hit(3,102701011,0,'physical')))
        n+=1;args['events'].append(e(n,'team_key_hit',unit_id=3,hit_occurrence=n-1,confirmations={},guard_state={}))
    out=search_team_orders(**args)
    assert out['ranked_orders']==1 and len(out['branches'][0]['snapshot']['support_skips'])==1


@pytest.mark.parametrize('eligible',[False,True])
def test_conditional_klukai_effects(eligible):
    p=recast_parent(1,3,hit_count=2 if eligible else 1,kill_count=0)
    tail=[no_numbers(p,'unit_id','skill_id'),dict(event='klukai_recast_hit_if_available',hit=recast(2,3)['hit'],hit_observations=[key_obs()]),dict(event='klukai_recast_end_if_available')]
    args=single(1052,3,p['skill_id'],tail);args['events']=numbered([key_load(1,1)]+args['events'])
    out=search_team_orders(**args);assert out['ranked_orders']==1
    assert out['branches'][0]['snapshot']['hit_count']==int(eligible)


def test_tololo_nested_hit_and_support_receipts():
    args=tololo_config(2,6)
    args['members'].append(m(2,1027))
    args['events']=numbered([key_load(1,1),key_load(2,2),start()])
    for a in args['rounds'][0]['actions'][0]['tololo_attacks']:
        a['hit_observations']=[key_obs()]
        a['followups']=[dict(event='qiongjiu_support_if_available',unit_id=2,in_range=True,hit=sequence_hit(2,102701011,0,'physical'),hit_observations=[key_obs()])]
    out=search_team_rounds(**args);r=witness(args,out)
    assert len(r['hits'])==4 and all('key_receipt' in h for h in r['hits'])


def test_equipment_and_remolding_timers_across_rounds():
    a=lotta_action(observations=[eq_obs(fire_special_buff_active=False)])
    args=rounds_config([a],[round_plan([a]),round_plan([a],before=[dict(event='equipment_tick',unit_id=1,transition='morale_buff_tick'),dict(event='remolding_tick',unit_id=1)])])
    args.update(members=[m(1,1022)],events=numbered([gear(w=5106931,ids=[2301103]),initialize(2,1,{}, {'morale_buff_active':1}),
        remolding_init(),init(4,1,[(10220101,0)]),start(5),trig(6,'eligible_ally_cleanse')]))
    out=search_team_rounds(**args);r=witness(args,out)
    assert [row['equipment_receipt']['state']['morale_buff_active'] for row in r['hits']]==[True,False]
    assert out['branches'][-1]['snapshot']['remolding_cleanse_ticks'][1]==1


def test_boundary_failure_preserves_completed_node():
    a=action('a',cost=0,cooldown=0)
    args=rounds_config([a],[round_plan([a]),round_plan([a],before=[dict(event='equipment_tick',unit_id=1,transition='morale_buff_tick')])])
    out=search_team_rounds(**args)
    assert out['ranked_orders']==0 and out['boundary_failure_count']==1
    assert out['branches'][0]['status']=='replayed' and out['branches'][0]['boundary_error']['next_turn']==2


def test_preview_does_not_replay_every_readiness_query():
    actions=[action(str(i),i,cost=0,cooldown=0) for i in range(1,5)]
    out=search_team_orders(**config(actions,4,4))
    assert out['ranked_orders']==24 and out['readiness_queries']==64 and out['replay_calls']==65
    args=rounds_config(actions,[round_plan(actions,2),round_plan(actions,2)],4)
    out=search_team_rounds(**args)
    assert out['ranked_orders']==144 and out['readiness_queries']==208 and out['replay_calls']==221


def account_input():
    a=cast_action(10510101,[dict(event='confirmed_hit',hit=sequence_hit(1,10510101,0,'physical'),hit_observations=[key_obs()])],cost=0,cooldown=0)
    # The observed leap key does not have to be treated as an active effect.
    b=synthetic(1051,0,None)
    args=dict(revision=REV,doll_ids=[1051],model=SEQUENCE_MODEL,tololo_initial=[],
        events=[{k:v for k,v in init(100,1,[(10510101,0)]).items() if k!='key_ids'},start(101)],
        rounds=[round_plan([a])],confirm_equipment=[],confirm_phenomena=[])
    return b,args


def test_account_search_uses_observed_rank_and_keys():
    b,args=account_input(); old=deepcopy(args)
    out=search_account_rounds(b,**args)
    assert args==old and out['result']['ranked_orders']==1
    assert out['loadout_coverage'][0]['key_ids']==[] and not out['loadout_coverage'][0]['equipment_registered']
    es=out['result']['best_replay_events']
    assert es[0]['event']=='team_key_loadout' and es[1]['key_ids']==[]


def test_account_equipment_and_phenomenon_confirmation():
    b,_=equipped();_,args=account_input();args['confirm_equipment']=[1051];args['confirm_phenomena']=[1051]
    out=prepare_account_round_input(b,**args)
    assert out['registration_count']==3
    assert out['loadout_coverage'][0]['equipment_registered'] and out['loadout_coverage'][0]['phenomenon_registered']
    assert [e['event'] for e in out['scenario']['events'][:3]]==['team_key_loadout','team_equipment_loadout','team_phenomenon_loadout']
    assert out['scenario']['events'][3]['key_ids']==[921051]


@pytest.mark.parametrize('bad',['keys','rank','equipment','phenomenon','occurrence','override','resource_keys'])
def test_account_search_fails_closed(bad):
    b,args=account_input()
    if bad=='keys': b.rows['doll_key_values.csv'].pop()
    elif bad=='rank': b.rows['dolls.csv'][0]['rank']=''
    elif bad=='equipment': args['confirm_equipment']=[1051]
    elif bad=='phenomenon': args['confirm_phenomena']=[1051]
    elif bad=='occurrence': args['events'][0]['occurrence']=1
    elif bad=='override': args['events'].append(key_load(102,1))
    else: args['events'][0]['key_ids']=[921051]
    with pytest.raises(ValueError):prepare_account_round_input(b,**args)


@pytest.mark.parametrize('bad',['duplicate','unbound','extra_fields'])
def test_invalid_local_effects(bad):
    a=lotta_action(observations=[key_obs()]);args=config([a],1,1)
    args.update(members=[m(1,1022)],events=[key_load(1,1),init(2,1,[(10220101,0)]),start(3)])
    if bad=='duplicate':a['events'][0]['hit_observations'].append(key_obs())
    elif bad=='unbound':a['events'].insert(0,dict(key_obs(),hit_index=0))
    else:a['events'][0]['hit_observations'][0]['hit_occurrence']=1
    with pytest.raises(ValueError): search_team_orders(**args)
