"""Observed followup state transitions, not inferred game mechanics."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
from gfl2tool.services.doll_combat.status_callbacks import status_callback_reference
from test_observed_summon_callbacks import REV, LOTTA, PAPA, replay, turn, callback, area, spawn, attack
from test_status_callbacks import row as status
from test_team_sequence import event, regular
from test_team_resources import init, cast
from test_team_equipment import gear, receipt, BASE
from test_combat_dummy_validation import fixture
from test_combat_dummy_state_validation import compare, obs
from test_combat_typed_callback_sequence import observed as typed, NAGANT
from test_summon_callback_components import CASES, observed
from gfl2tool.services.doll_combat.callback_components import reviewed_single_callback_reference


from dolls._followup_state import gauge, stability, potential, peritya


@pytest.mark.parametrize('did,rank,buff,skill,raw',CASES)
def test_rank_bound_callback_stability(did,rank,buff,skill,raw):
    ref=reviewed_single_callback_reference(revision=REV,doll_id=did,rank=rank)
    if not ref['stability_arguments']:
        pytest.skip('No reviewed stability operand in this source')
    cmd=ref['stability_arguments'][0]
    es=[turn(),gauge(2),regular(3,u=2),observed(4,trigger_hit=3,buff_id=buff,skill_id=skill,
        observed_state_after=dict(stability=stability(index=cmd['command_index'])))]
    out=replay(es,[dict(unit_id=1,doll_id=did,rank=rank),LOTTA])
    assert out['stability_receipts'][0]['nominal_receipt']==cmd
    assert out['stability_states'][9]['broken']


@pytest.mark.parametrize('bad',['initial','stale_stability','stale_points','increase','decrease','overcap','wrong_command','wrong_potential_command','bool','empty','unknown','no_points'])
def test_invalid_state_observation(bad):
    ms,es=peritya()
    s=es[-1]['observed_state_after']
    if bad=='initial': es.pop(2)
    elif bad=='stale_stability': s['stability']['current_before']=3
    elif bad=='stale_points': s['potential']['points_before']=1
    elif bad=='increase': s['stability']['current_after']=3
    elif bad=='decrease': s['potential']['points_after']=1
    elif bad=='overcap': s['potential']['points_after']=7
    elif bad=='wrong_command': s['stability']['command_index']=0
    elif bad=='wrong_potential_command': s['potential']['command_index']=3
    elif bad=='bool': s['stability']['broken_after']=1
    elif bad=='empty': s.clear()
    elif bad=='unknown': s['cooldown']=0
    elif bad=='no_points': es.pop(0)
    with pytest.raises(ValueError): replay(es,ms)


def test_summon_state_and_late_direct_receipt():
    es=[turn(),gauge(2,99,3),spawn(3),attack(4,observed_state_after=dict(stability=stability(1,3)))]
    out=replay(es,[PAPA,LOTTA])
    assert out['stability_states'][99]['broken']
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==3
    # A late direct-hit receipt must not be applied across a summon hit.
    es=[turn(),gauge(2,99,3),regular(3,u=2,target_id=99),spawn(4),attack(5),
        event(6,'stability_hit',trigger_hit=3,command_index=1,current_after=1,broken_after=False)]
    with pytest.raises(ValueError,match='다음 동일 대상'): replay(es)


def test_dummy_checkpoints_are_declared_not_independent_prediction():
    ms,es=peritya()
    args=fixture(es,ms)
    result=compare(args,[obs(5,'points',3),obs(5,'stability',0),obs(5,'stability_broken',True)])
    assert result['matched_count']==3
    assert all(r['provenance']=='declared_linked_observation' for r in result['results'])
    assert result['results'][1]['target_id']==9
    ledger=replay_damage_ledger(revision=REV,members=ms,model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert 'followup_state_observation_not_predicted' in ledger['coverage_flags']


def test_break_changes_next_equipment_condition_not_previous_hit():
    from test_team_equipment import receipt as gear_receipt
    ms=[dict(unit_id=1,doll_id=1021,rank=0),LOTTA]
    def electric(n):
        return regular(n,u=2,sid=10410501,element='electric',attack_type='area')
    def rec(n,h):
        return gear_receipt(n,u=2,h=h,target_buff_351700=False) | dict(derive_observed=True)
    es=[gear(u=2,w=5105631),turn(2),gauge(3),electric(4),rec(5,4),
        callback(6,trigger_hit=4,observed_state_after=dict(stability=stability())),electric(7),rec(8,7)]
    out=replay(es,ms)
    rows=[h['equipment_receipt'] for h in out['hits']]
    assert [r['state']['target_stability_broken'] for r in rows]==[False,True]
    assert [r['applied_effects']['damage_bonus_percent'] for r in rows]==[0,15]
    assert out['hits'][1]['after']['expected_damage']>out['hits'][0]['after']['expected_damage']


def test_insufficient_gauge_before_callback_gain():
    ms,es=peritya()
    with pytest.raises(ValueError): replay(es[:4]+[cast(5,1,10210101,spent=3)],ms)
    assert replay(es+[cast(6,1,10210101,spent=3)],ms)['team_resource_states'][1]['remaining_points']==0


def test_forecast_cannot_change_actual_gauge():
    ms=[dict(unit_id=1,doll_id=1022,rank=0),LOTTA]
    es=[event(1,'team_key_loadout',unit_id=1,key_ids=[202202]),turn(2),gauge(3),regular(4,u=2),
        event(5,'status_callback_if_available',unit_id=1,target_id=9,trigger_hit=4,status='overburn',
            status_applied=True,in_range=True,confirmed_base_limit=True,confirmed_other_conditions=True,
            effective_attack=1000,observed_state_after=dict(stability=stability(1)))]
    with pytest.raises(ValueError,match='예측 공격'): replay(es,ms)


def test_search_replays_state_and_blocks_callback_objective():
    from test_callback_objective import scenario
    from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
    args=scenario(direct_owner=False)
    events=args['scenario']['events']
    events.append(gauge(events[-1]['occurrence']+1,99))
    ref=reviewed_single_callback_reference(revision=REV,doll_id=1008,rank=0)
    cb=args['scenario']['rounds'][0]['actions'][0]['events'][-1]
    cb['observed_state_after']=dict(stability=stability(ref['stability_arguments'][0]['command_index']))
    result=compare_team_loadouts(**args)
    assert result['status']=='complete'
    assert result['callback_comparison']['status']=='incomplete'
    assert not result['callback_comparison']['best_variants']


def test_summon_cannot_mutate_owner_potential():
    es=[init(1,1,points=2),turn(2),spawn(3),attack(4,observed_state_after=dict(potential=potential()))]
    with pytest.raises(ValueError): replay(es,[PAPA,LOTTA])


def typed_cases():
    from gfl2tool.services.doll_combat.registry import BY_DOLL
    return [(did,rank) for did,module in BY_DOLL.items() if getattr(module,'OBSERVED_TYPED_CALLBACKS',()) for rank in range(7)]


@pytest.mark.parametrize('did,rank',typed_cases())
def test_typed_callback_linked_state(did,rank):
    from gfl2tool.services.doll_combat.typed_callbacks import typed_callback_reference
    ref=typed_callback_reference(revision=REV,doll_id=did,rank=rank)
    es=[init(1,1,points=2),turn(2),gauge(3,99)]
    state={}
    if ref['stability_arguments']:
        state['stability']=stability(ref['stability_arguments'][0]['command_index'])
    operands=[r for r in ref['opcode7_operands'] if r['raw_value']>0]
    if operands:
        state['potential']=potential(operands[0]['command_index'])
    cb=typed(4,buff_id=ref['buff_id'],skill_id=ref['skill_id'])
    ms=[dict(unit_id=1,doll_id=did,rank=rank),LOTTA]
    if not state:
        with pytest.raises(ValueError): replay(es+[cb|dict(observed_state_after=dict(stability=stability()))],ms)
    else:
        out=replay(es+[cb|dict(observed_state_after=state)],ms)
        assert out['stability_states'][99]['broken']==('stability' in state)
        assert out['team_resource_states'][1]['remaining_points']==(3 if 'potential' in state else 2)
        assert out['observed_callback_attacks'][0]['followup_state_receipt']['automatic_rule_confirmed'] is False
