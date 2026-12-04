"""Observed-state binding and explicit dynamic effects in actual search paths."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import json

import pytest

from gf2_account_import.account_panel import term
from gfl2tool.services.doll_combat.team_account import search_account_rounds, prepare_account_round_input
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.team_equipment import TeamEquipment
from gfl2tool.services.doll_combat.team_keys import TeamKeys
from gfl2tool.services.doll_combat.team_resources import TeamResources
from gfl2tool.services.doll_combat.registry import HIT_GUARDS
from gfl2tool.services.combat_effect_rules import required_effect_state_fields, supported_effect_rules
from gfl2tool.services.combat_key_effects import key_confirmation_template
from gfl2tool.services.combat_phenomenon_capture import project_phenomenon_stages
from gfl2tool.services.phenomenon_reference import FACTORS
from gf2_account_import.doll_growth_catalog import core_models
from test_calculated_panel import complete
from test_team_survival import e, m, start, ally, run, hit
from test_team_resources import init
from test_team_keys import load as key_load, confirm
from test_team_equipment import gear, BASE, receipt
from test_team_remolding import init as remolding_init
from test_team_phenomena import load as phen_load, receipt as phen_receipt, aura
from test_team_search import config, action
from test_batch_search import round_plan, rounds_config, cast_action
from test_integrated_search import lotta_action, key_obs, account_input, numbered, witness
from test_team_sequence import hit as sequence_hit

REV='1216453'


@pytest.mark.parametrize('sid',sorted(supported_effect_rules()))
def test_equipment_snapshot_reuses_all_reviewed_ids(sid):
    w,s = (sid,0) if supported_effect_rules()[sid]['kind']=='weapon' else (0,sid)
    required=required_effect_state_fields(w,s)
    state=BASE | {k:False if lo is None else lo for k,(_,lo,_) in required.items() if k!='hit_weakness_count'}
    state.update(hp_permille=800,shielded=True)
    roster={1:m(1,1022)}
    legacy,auto=TeamEquipment(REV,roster),TeamEquipment(REV,roster)
    for ledger in (legacy,auto): ledger.apply(gear(w=w,s=s),0,{})
    origin={3:dict(hit=hit(3,1)['hit'],turn=1,index=0,exact_hp_observation={'hp_permille':800},equipment_observations={'shielded':True})}
    full=receipt() | dict(state=state)
    partial=full | dict(derive_observed=True,state={k:v for k,v in state.items() if k not in ('hp_permille','shielded')})
    assert legacy.apply(full,1,origin)==auto.apply(partial,1,origin)


@pytest.mark.parametrize('hp,shield,expected',[(3000,0,880),(3000,500,968),(1800,0,880),(1800,500,968)])
def test_actual_observed_shield_hp(hp,shield,expected):
    events=[gear(w=5106521),start(2),ally(3,1,hp=hp,shield=shield),hit(4,1),
            receipt(5,h=4) | dict(derive_observed=True,state=dict(out_of_turn=False,melee=False))]
    before=deepcopy(events)
    out=run(events,[m(1,1022)])
    assert events==before
    row=out['hits'][0]
    assert row['equipment_receipt']['state']['shielded']==bool(shield)
    assert row['equipment_receipt']['state']['hp_permille']==hp*1000//3000
    assert row['after']['expected_damage']==expected


@pytest.mark.parametrize('bad',['fraction','absent','contradiction','false_flag'])
def test_no_observed_state_guess(bad):
    events=[gear(w=5106521),start(2),ally(3,1,hp=1801 if bad=='fraction' else 1800),hit(4,1),
            receipt(5,h=4) | dict(derive_observed=bad!='false_flag',state=dict(out_of_turn=False,melee=False))]
    if bad=='absent':events.pop(2)
    if bad=='contradiction':events[-1]['state']['shielded']=True
    with pytest.raises(ValueError):run(events,[m(1,1022)])


def test_hit_snapshot_not_later_hp_or_shield():
    es=[gear(w=5106521),start(2),ally(3,1,hp=3000,shield=500),hit(4,1),
        e(5,'ally_damage_observed',unit_id=1,hp_lost=600,shield_consumed=500),
        receipt(6,h=4) | dict(derive_observed=True,state=dict(out_of_turn=False,melee=False)),hit(7,1),
        receipt(8,h=7) | dict(derive_observed=True,state=dict(out_of_turn=False,melee=False))]
    r=run(es,[m(1,1022)])['hits']
    assert [x['equipment_receipt']['state']['hp_permille'] for x in r]==[1000,800]
    assert [x['after']['expected_damage'] for x in r]==[968,880]


@pytest.mark.parametrize('hp,valid',[(1000,True),(801,True),(800,False),(500,False)])
def test_key_hp_guard_from_observation(hp,valid):
    keys=TeamKeys(REV,{1:m(1,1009)})
    resources=TeamResources(REV,keys.roster)
    keys.apply(key_load(1,1,200904),0,{},resources)
    state={3:dict(hit=hit(3,1)['hit'],turn=1,index=0,exact_hp_observation={'hp_permille':hp})}
    event=confirm(4,1,3,{'200904:100909021':True}) | dict(derive_observed=True)
    if valid:
        assert keys.apply(event,1,state,resources)['applied_effects']['attack_buff_percent']==10
    else:
        with pytest.raises(ValueError):keys.apply(event,1,state,resources)


def owners(skill):
    return [d for d,c in core_models().items() if skill in project_phenomenon_stages(revision=REV,core_model_id=c,core_level=60,factor_levels=dict.fromkeys(FACTORS,999))['projected_active_skill_ids']]


@pytest.mark.parametrize('stable',[True,False])
@pytest.mark.parametrize('half',[True,False])
def test_phenomenon_support_snapshot(stable,half):
    own=owners(40000130)[0]; provider=owners(40010140)[0]
    es=[phen_load(1,1,[]),phen_load(2,2,[40000130]),phen_load(3,3,[40010140]),start(4),
        ally(5,1,hp=1500 if half else 1501),e(6,'stability_start',target_id=2,maximum=10,current=2 if stable else 0,broken=not stable),
        hit(7,1),phen_receipt(8,7,own={'1':{}},receipts=[aura(40010140,['3'])]) | dict(derive_observed=True)]
    out=run(es,[m(1,1022),m(2,own),m(3,provider)])['hits'][0]['phenomenon_receipt']['support']['members']
    assert out['2']['own'][0]['active']==stable
    assert out['1']['received'][0]['active']==half


def test_dynamic_remolding_search_both_linked_triggers_and_action_end():
    obs=[dict(event='team_equipment_hit',state=dict(out_of_turn=False,melee=False),confirmed_no_overlap=True,derive_observed=True),
         dict(event='remolding_attack',confirmed_eligible=True,attack=1000),dict(event='remolding_first_damage',confirmed_eligible=True)]
    a=lotta_action(observations=obs)
    a['events'] += [dict(event='remolding_action_end',confirmed_eligible=True,max_hp=3000),dict(event='remolding_ally_cleanse',confirmed_eligible=True)]
    args=rounds_config([a],[round_plan([a]),round_plan([a],before=[dict(event='remolding_tick',unit_id=1)])])
    args.update(members=[m(1,1022)],events=numbered([gear(ids=[2200902,2201103,2300902,2301003,2301103]),remolding_init(),init(3,1,[(10220101,0)]),start(4),ally(5,1)]))
    out=search_team_rounds(**args)
    r=witness(args,out);s=r['team_dynamic_remolding_states'][1]
    assert out['ranked_orders']==1
    assert s['nominal_totals']==dict(reflected_fixed_damage=0,extra_stability_damage=4,self_heal=210,self_stability_recovery=4)
    assert s['cleanse_buff_remaining']==2
    assert r['expected_total']['after']==1760
    for rem in s['receipts']:
        if rem['source_occurrence'] is not None:assert rem['source_occurrence'] in [x['sequence_occurrence'] for x in r['hits']]


def test_phenomenon_critical_search():
    sid=10350101
    a=cast_action(sid,[dict(event='confirmed_hit',hit=sequence_hit(1,sid,0,'physical'),hit_observations=[
        dict(event='team_phenomenon_hit',state={},own_states={},receipts=[],confirmed_no_overlap=True,derive_observed=True),
        dict(event='phenomenon_critical_stability',skill_id=40000070,target_id=9,critical_confirmed=True)])],cost=0,cooldown=0)
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,1035)],events=[phen_load(1,1,[40000070]),init(2,1,[(sid,0)]),start(3)])
    out=search_team_rounds(**args)
    r=witness(args,out)
    assert r['team_phenomenon_event_receipts'][0]['nominal_amount']==3


def account_panel_input():
    b,args=account_input()
    session=complete(base=203,rate='12.2',emblem=1)
    metrics=session['panel']['private_results'][1]['metrics']
    metrics['crit_pp']['terms']['keys']=term('4.5','known')
    metrics['crit_damage_pp']=deepcopy(metrics['crit_pp'])
    metrics['crit_damage_pp']['terms']['doll']=term(150,'known')
    session['panel']['private_results']={1051:session['panel']['private_results'][1]}
    b.archive_sha256=session['bundle_sha256']
    args['rounds'][0]['actions'][0]['events'][0]['hit']['panel']=None
    args.update(account_panel_doll_ids=[1051],confirmed_account_panel_no_overlap=True,panel_session=session)
    return b,args


def test_account_panel_exact_and_replay():
    b,args=account_panel_input();original=deepcopy(args)
    out=search_account_rounds(b,**args)
    assert args==original and out['result']['ranked_orders']==1
    panel=out['panel_coverage'][0]
    assert panel['panel']==dict(attack='228.766',crit_rate='34.5',crit_damage='154.5')
    assert panel['status']=='calculated_not_game_verified' and panel['hit_templates']==1
    event=next(e for e in out['result']['best_replay_events'] if e['event']=='confirmed_hit')
    assert event['hit']['panel']==panel['panel']


@pytest.mark.parametrize('bad',['archive','missing','incomplete','no_overlap','conflict','unknown','unselected','nonfinite'])
def test_account_panel_fails_closed(bad):
    b,args=account_panel_input()
    if bad=='archive':b.archive_sha256='b'*64
    elif bad=='missing':del args['panel_session']['panel']['private_results'][1051]['metrics']['crit_damage_pp']
    elif bad=='incomplete':args['panel_session']['panel']['private_results'][1051]['metrics']['crit_pp']['terms']['keys']=term(basis='missing')
    elif bad=='no_overlap':args['confirmed_account_panel_no_overlap']=False
    elif bad=='conflict':args['rounds'][0]['actions'][0]['events'][0]['hit']['panel']=dict(attack=1000,crit_rate=20,crit_damage=150)
    elif bad=='unknown':args['account_panel_doll_ids']=[1022]
    elif bad=='unselected':args['account_panel_doll_ids']=[]
    else:args['panel_session']['panel']['private_results'][1051]['metrics']['crit_pp']['terms']['keys']=term('1/3','known')
    with pytest.raises(ValueError):prepare_account_round_input(b,**args)


def test_multiple_optional_buff_ticks_reuse_replayed_state(monkeypatch):
    from gfl2tool.services.doll_combat import team_round_search as mod
    args=json.loads((Path(__file__).resolve().parents[1]/'examples/team_search_SYNTHETIC.json').read_text())
    buff,attack=sorted(args.pop('actions'),key=lambda a:a['id'],reverse=True);args.pop('action_count')
    first=buff['events'][0];first['remaining_confirmed_ticks']=1
    second=deepcopy(first);second['recipient_id']=buff['unit_id'];buff['events'].append(second)
    args['rounds']=[round_plan([buff]),round_plan([attack],before=[dict(event='buff_tick_if_active',recipient_id=x['recipient_id'],buff_id=x['buff_id']) for x in (first,second)])]
    calls=[];original=mod.replay_team_sequence
    def counted(**kwargs):
        result=original(**kwargs)
        calls.append(result['team_active_buffs'])
        return result
    monkeypatch.setattr(mod,'replay_team_sequence',counted)
    # The boundary must reuse its existing state, not call the standalone ledger.
    def redundant(**kwargs):
        pytest.fail('redundant boundary buff replay')
    monkeypatch.setattr(mod,'replay_team_buffs',redundant,raising=False)
    out=search_team_rounds(**args)
    assert out['ranked_orders']==1 and len(calls)==out['replay_calls']==4
    assert len(calls[1])==2 and calls[2]==calls[3]==[]
    assert out['branches'][-1]['modeled_delta']['after']==990


def test_support_remolding_observations_skip_with_origin():
    from test_team_followup_integration import setup_maki
    args=setup_maki(second_action=False)
    args['events']=numbered([gear(u=3,ids=[2200902,2201103]),remolding_init(u=3)]+args['events'])
    for event in args['actions'][0]['events']:
        if event['event']=='qiongjiu_support_if_available':
            event['hit_observations']=[dict(event='team_equipment_hit',state=BASE,confirmed_no_overlap=True),
                dict(event='remolding_attack',confirmed_eligible=True,attack=1000),dict(event='remolding_first_damage',confirmed_eligible=True)]
    # Existing support cap is three; a two-support prefix leaves one eligible.
    args['members'].append(m(4,1041));n=args['events'][-1]['occurrence']
    for _ in range(2):
        n+=1;args['events'].append(e(n,'confirmed_hit',hit=sequence_hit(4,10410101,0,'physical')))
        origin=n;n+=1;args['events'].append(e(n,'qiongjiu_support',unit_id=3,trigger_hit=origin,in_range=True,hit=sequence_hit(3,102701011,0,'physical')))
        n+=1;args['events'].append(e(n,'team_equipment_hit',unit_id=3,hit_occurrence=n-1,state=BASE,confirmed_no_overlap=True))
    actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    out=search_team_rounds(**args);r=witness(args,out)
    assert len(r['team_dynamic_remolding_states'][3]['receipts'])==2
    assert sum(t.get('skipped')=='origin_hit_skipped' for t in r['trace'])==3
    per=out['best_unit_damage_delta']
    assert per[1]['after']==2440 and per[3]['after']==990 and per[4]['after']==0
    assert sum(p['after'] for p in per.values())==3430
    assert per[3]['hits']==1 and per[4]['hits']==0


@pytest.mark.parametrize('bad',['wrong_target','false_critical','unregistered'])
def test_dynamic_event_invalid(bad):
    from gfl2tool.services.doll_combat.team_action_effects import compile_hit_observations
    if bad=='false_critical':
        with pytest.raises(ValueError):compile_hit_observations([dict(event='phenomenon_critical_stability',skill_id=40000070,target_id=9,critical_confirmed=False)],2,1,2,optional=True)
        return
    sid=10350101
    a=cast_action(sid,[dict(event='confirmed_hit',hit=sequence_hit(1,sid,0,'physical'),hit_observations=[
        dict(event='team_phenomenon_hit',state={},own_states={},receipts=[],confirmed_no_overlap=True,derive_observed=True),
        dict(event='phenomenon_critical_stability',skill_id=40000070,target_id=99 if bad=='wrong_target' else 9,critical_confirmed=True)])],cost=0,cooldown=0)
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,1035)],events=[phen_load(1,1,[] if bad=='unregistered' else [40000070]),init(2,1,[(sid,0)]),start(3)])
    out=search_team_rounds(**args)
    assert out['ranked_orders']==0 and out['best_unit_damage_delta'] is None
