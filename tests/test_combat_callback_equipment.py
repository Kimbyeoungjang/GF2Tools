"""Callback-time gear/key integration: exact arithmetic and shared resolver contracts."""
from copy import deepcopy
from fractions import Fraction as F

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from test_observed_damage_callbacks import CTX, independent
from test_observed_summon_callbacks import REV, LOTTA, replay, turn, callback, area
from test_status_callbacks import row as status
from test_summon_callback_components import search_config, CASES, observed
from test_combat_typed_callback_sequence import observed as typed, NAGANT
from test_buff_damage import event as buff
from test_team_sequence import event, regular
from test_team_equipment import gear, BASE
from test_team_equipment_state import initialize, transition
from test_team_keys import load
from test_team_survival import ally
from test_callback_objective import scenario
from test_batch_search import round_plan

PROJECTION = dict(element='physical',attack_type='single',confirmed_no_overlap=True)
GEAR_STATE = BASE | dict(out_of_turn=True)


def gear_context(state=None, **extra):
    return dict(confirmed_no_overlap=True,equipment=dict(state=deepcopy(GEAR_STATE if state is None else state),confirmed_no_overlap=True),**extra)


def key_context(**extra):
    return dict(confirmations={'901027:10270907':True},guard_state=dict(out_of_turn=True),**extra)


def context(**kw):
    return dict(active_buff_context=PROJECTION.copy(),callback_effect_context=gear_context(),damage_context=deepcopy(CTX))|kw


@pytest.mark.parametrize('did,rank,buff_id,skill,raw', CASES)
def test_all_single_callbacks_reuse_gear_key_and_buff(did,rank,buff_id,skill,raw):
    ms=[dict(unit_id=1,doll_id=did,rank=rank),LOTTA]
    es=[gear(w=5103421,s=1017),load(2,1,901027),turn(3),regular(4,u=2),
        buff(5,2,10410701,1,201103,1),observed(6,trigger_hit=4,buff_id=buff_id,skill_id=skill,
            **context(callback_effect_context=gear_context(keys=key_context())))]
    original=deepcopy(es)
    out=replay(es,ms)
    r=out['observed_callback_attacks'][0]
    # Weapon +10%, set +25%, key +7%; base +20%; attack buff +10%.
    expected=independent('1100.1375',raw,CTX|dict(damage_bonus_percent=62))
    assert tuple(F(r['modeled_damage'][k]) for k in ('normal_hit','critical_hit','expected_damage'))==expected
    assert r['callback_effect_receipt']['applied_effects']['damage_bonus_percent']==42
    assert not r['callback_effect_receipt']['ranking_included']
    assert len(out['hits'])==1 and 'equipment_receipt' not in out['hits'][0]
    assert es==original


@pytest.mark.parametrize('rank',range(7))
def test_peritya_remolding_and_exact_hp_snapshot(rank):
    ms=[dict(unit_id=1,doll_id=1021,rank=rank),LOTTA]
    # Out-of-turn weapon requires >80% HP, physical set only on physical hits.
    c=gear_context(state=dict(out_of_turn=True,melee=False))
    c['equipment']['derive_observed']=True
    ref=dict(buff_id=102108036,skill_id=102108031) if rank==6 else {}
    es=[gear(w=5103421,s=1010,ids=[1400304]),turn(2),ally(3,1,hp=3000),area(4),
        callback(5,trigger_hit=4,**context(callback_effect_context=c),**ref),
        event(6,'ally_damage_observed',unit_id=1,hp_lost=900,shield_consumed=0),area(7),
        callback(8,trigger_hit=7,**context(callback_effect_context=c),**ref)]
    out=replay(es,ms)
    before,after=out['observed_callback_attacks']
    a,b=[r['callback_effect_receipt']['equipment_receipt'] for r in (before,after)]
    assert [a['state']['hp_permille'],b['state']['hp_permille']]==[1000,700]
    assert a['applied_effects']['damage_bonus_percent']-b['applied_effects']['damage_bonus_percent']==10
    for r in (before,after):
        g=r['callback_effect_receipt']['applied_effects']
        expected=independent('1000.125',500,CTX|dict(damage_bonus_percent=20+g['damage_bonus_percent'],crit_damage_percent=160+g.get('crit_damage_bonus_pp',0)))
        assert F(r['modeled_damage']['expected_damage'])==expected[2]


@pytest.mark.parametrize('did',[1022,1056])
@pytest.mark.parametrize('rank',range(7))
def test_status_callback_with_out_of_turn_set(did,rank):
    keys=[901027]+([202202] if did==1022 else [])
    ms=[dict(unit_id=1,doll_id=did,rank=rank),LOTTA]
    es=[gear(s=1017),load(2,1,*keys),turn(3),regular(4,u=2),status(did,rank,5,4,
        **context(callback_effect_context=gear_context(keys=key_context())))]
    r=replay(es,ms)['observed_callback_attacks'][0]
    assert F(r['modeled_damage']['expected_damage'])==independent('1000.125',800 if did==1022 else 600,CTX|dict(damage_bonus_percent=52))[2]
    assert r['used_this_turn']==1


def test_typed_callback_dynamic_equipment_snapshot_no_counter_mutation():
    es=[gear(w=5110446),initialize(2,1,{'support_ready_stacks':0},{}),turn(3),
        transition(4,1,'support_ready_confirmed_buff_received'),
        typed(5,**context(callback_effect_context=gear_context(GEAR_STATE|dict(support_attack=True)))),
        transition(6,1,'support_ready_stack_consumed'),
        typed(7,**context(callback_effect_context=gear_context(GEAR_STATE|dict(support_attack=True))))]
    out=replay(es,[NAGANT,LOTTA])
    records=[r['callback_effect_receipt']['equipment_receipt'] for r in out['observed_callback_attacks']]
    assert [r['state']['support_ready_stacks'] for r in records]==[2,1]
    assert out['team_equipment_states'][1]['counters']['support_ready_stacks']==1
    assert out['expected_total']['after']==0


@pytest.mark.parametrize('bad',['missing_buff','bad_overlap','gear_overlap','bad_keys','state_conflict','hp_conflict','unknown_gear','missing_gear','missing_keys','bad_context','forged','forecast'])
def test_invalid_callback_effect_context(bad):
    es=[gear(w=5103421),load(2,1,901027),turn(3),regular(4,u=2),
        observed(5,trigger_hit=4,buff_id=100809031,skill_id=100809031,**context(callback_effect_context=gear_context(keys=key_context())))]
    did,rank,bid,sid,_=CASES[0]
    es[-1].update(buff_id=bid,skill_id=sid)
    c=es[-1]['callback_effect_context']
    if bad=='missing_buff': es[-1].pop('active_buff_context')
    elif bad=='bad_overlap': c['confirmed_no_overlap']=1
    elif bad=='gear_overlap': c['equipment']['confirmed_no_overlap']=False
    elif bad=='bad_keys': c['keys']['confirmations']={}
    elif bad=='state_conflict': c['equipment']['state']['out_of_turn']=False
    elif bad=='hp_conflict': es.insert(3,ally(4,1,hp=1800)); es[4]['occurrence']=5;es[5].update(occurrence=6,trigger_hit=5); c['equipment']['derive_observed']=True
    elif bad=='unknown_gear': es.pop(0)
    elif bad=='missing_gear': c.pop('equipment')
    elif bad=='missing_keys': c.pop('keys')
    elif bad=='bad_context': es[-1]['damage_context'].pop('weakness_count')
    elif bad=='forged': c['equipment']['event']='team_equipment_hit'
    elif bad=='forecast': es[-1]['event']='status_callback_if_available'
    with pytest.raises(ValueError): replay(es,[dict(unit_id=1,doll_id=did,rank=rank),LOTTA])


@pytest.mark.parametrize('multi',[False,True])
def test_search_callback_effects_are_replayed_not_ranked(multi):
    args=search_config(True)
    args['events']=[gear(u=2,s=1017)]+[dict(e,occurrence=e['occurrence']+1) for e in args['events']]
    a=args['actions'][0]['events'][-1]
    a.update(active_buff_context=PROJECTION,callback_effect_context=gear_context())
    # Registered gear requires a receipt for direct hits too.
    args['actions'][1]['events'][0]['hit_observations']=[dict(event='team_equipment_hit',state=BASE,confirmed_no_overlap=True)]
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(actions,2)]
        out=search_team_rounds(**args,collect_callback_objective=True)
        assert out['callback_objective']['status']=='incomplete'
    else:
        out=search_team_orders(**args)
    assert out['ranked_orders']==2


def test_callback_effects_block_secondary_ranking_and_dummy_full_comparison():
    args=scenario(direct_owner=False)
    args['scenario']['rounds'][0]['actions'][0]['events'][-1].update(active_buff_context=PROJECTION,callback_effect_context=gear_context())
    out=compare_team_loadouts(**args)
    assert out['status']=='complete' and out['callback_comparison']['status']=='incomplete'
    es=[gear(s=1017),turn(2),typed(3,**context())]
    ledger=replay_damage_ledger(revision=REV,members=[NAGANT,LOTTA],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert 'callback_effects_partial_component' in ledger['coverage_flags']
    assert ledger['hits'][0]['callback_effect_receipt']['equipment_receipt']['applied_effects']['damage_bonus_percent']==25


def test_callback_defense_ignore_applies_to_buff_adjusted_target():
    es=[gear(w=5100021),turn(2),typed(3,**context(callback_effect_context=gear_context(GEAR_STATE|dict(moved_tiles=2))))]
    out=replay(es,[NAGANT,LOTTA])['observed_callback_attacks'][0]
    assert out['callback_effect_receipt']['defense_ignore_percent']==10
    assert out['buff_projection']['projected_context']['target_defense']==450
    assert F(out['modeled_damage']['expected_damage'])==independent('1000.125',800,CTX|dict(target_defense=450))[2]
