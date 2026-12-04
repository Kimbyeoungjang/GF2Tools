from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_plan, compare_dummy_runs
from test_combat_dummy_state_validation import compare, obs
from test_combat_dummy_validation import fixture, run as dummy_run
from test_observed_summon_callbacks import replay, PAPA, LOTTA, spawn, attack
from test_team_sequence import event, turn, regular, support, run, action, attack as tololo_attack
from test_combat_typed_callback_sequence import NAGANT, observed


def start(n=2, target=9, hp=1000, shield=200, **kw):
    return event(n,'enemy_state_start',target_id=target,max_hp=1000,hp=hp,shield=shield)|kw


def loss(n=4, hit=3, target=9, hp=100, shield=50):
    return event(n,'enemy_hit_observed',target_id=target,trigger_hit=hit,hp_lost=hp,shield_consumed=shield)


def update(n=5,target=9,hp=900,shield=0):
    return event(n,'enemy_state_observed',target_id=target,hp_after=hp,shield_after=shield)


def test_linked_damage_observed_not_added_to_expected():
    events=[turn(),start(),regular(3,u=2),loss(hp='123.25',shield='12.5'),update(hp=950,shield=300),regular(6,u=2)]
    saved=deepcopy(events)
    state=replay(events,[PAPA,LOTTA])
    assert events==saved
    assert state['enemy_survival_states'][9]==dict(hp=950,shield=300,max_hp=1000)
    row=state['enemy_hit_receipts'][0]
    assert row['after']['hp']==Decimal('876.75') and row['after']['shield']==Decimal('187.5')
    assert row['unit_id']==2 and not row['automatic_rule_confirmed']
    assert state['expected_total']==replay([turn(),regular(3,u=2),regular(6,u=2)],[PAPA,LOTTA])['expected_total']
    assert row['before']['hp']==1000


@pytest.mark.parametrize('events',[
    [start(1)], [turn(),start(target=1)], [turn(),start(hp=0)], [turn(),start(hp=1001)],
    [turn(),start(hp=True)], [turn(),start(shield='NaN')], [turn(),start(),start(3)],
    [turn(),regular(2,u=2),start(3)], [turn(),loss(2,1)], [turn(),start(),regular(3,u=2),loss(hp=1001)],
    [turn(),start(),regular(3,u=2),loss(shield=201)], [turn(),start(),regular(3,u=2),loss(target=8)],
    [turn(),start(),regular(3,u=2),loss(),loss(5)], [turn(),start(),regular(3,u=2),regular(4,u=2),loss(5)],
    [turn(),start(),regular(3,u=2),turn(4,2),loss(5)], [turn(),start(),regular(3,u=2),update(4),loss(5)],
    [turn(),start(),regular(3,u=2),loss(hp=1000),regular(5,u=2)],
    [turn(),start(),regular(3,u=2),loss(hp=1000),update()], [turn(),start(),update(3,hp=1000,shield=200)],
    [turn(),start(target=10),spawn(3)], [turn(),spawn(),start(3,target=10)],
])
def test_reject_invalid_enemy_events(events):
    with pytest.raises(ValueError): replay(events,[PAPA,LOTTA])


def test_zero_loss_and_other_target_interleaving():
    events=[turn(),start(),start(3,target=8),regular(4,u=2),regular(5,u=2,target_id=8),loss(6,4,hp=0,shield=0),loss(7,5,8)]
    state=replay(events,[PAPA,LOTTA]); assert state['enemy_survival_states'][9]['hp']==1000
    assert state['enemy_survival_states'][8]['hp']==900


def test_summon_and_typed_callback_damage_death():
    state=replay([turn(),start(target=99),spawn(3),attack(4),loss(5,4,99,hp=1000)], [PAPA,LOTTA])
    assert state['enemy_hit_receipts'][0]['hit_kind']=='summon_attack_observed'
    with pytest.raises(ValueError): replay([turn(),start(target=99),spawn(3),attack(4),loss(5,4,99,hp=1000),attack(6)],[PAPA,LOTTA])
    events=[turn(),start(target=99),observed(3),loss(4,3,99,hp=1000)]
    state=replay(events,[NAGANT,LOTTA]); assert state['enemy_hit_receipts'][0]['hit_kind']=='typed_callback_observed'
    with pytest.raises(ValueError): replay(events+[observed(5)],[NAGANT,LOTTA])






def test_status_forecast_dead_target_not_predicted():
    from test_status_callbacks import setup, row
    from dolls._status_forecast import forecast
    ms,es=setup(1056,0)
    es.extend([start(3),regular(4,u=2),loss(5,4,hp=1000)])
    result=replay(es+[forecast(1056,6,4)],ms)
    assert result['status_callback_forecasts'][0]['skipped']=='target_dead'
    assert not result['predicted_status_callback_attacks']
    with pytest.raises(ValueError): replay(es+[row(1056,0,6,4)],ms)
    with pytest.raises(ValueError): replay(es+[forecast(1056,6,4),loss(7,6)],ms)


def test_dummy_checkpoints_and_target_breakdown():
    args=fixture([turn(),start(),start(3,target=8),regular(4),loss(5,4),regular(6,target_id=8)])
    plan=prepare_dummy_plan(**args)
    ledger=plan['ledger']; assert ledger['total']['all_recorded_expected']==1760
    assert ledger['by_target'][8]['all_recorded_expected']==ledger['by_target'][9]['all_recorded_expected']==880
    assert ledger['hits'][0]['enemy_hit_observation']['observed_hp_lost']==100
    assert ledger["by_target"][9]["linked_state_observations"]["hp_lost"]==100
    assert ledger["by_target"][8]["linked_state_observations"]["hp_lost"] is None
    assert 'enemy_state_observation_not_predicted' in ledger['coverage_flags']
    checked=compare(args,[obs(2,'hp',1000),obs(5,'hp',900),obs(5,'shield',150)])
    assert checked['matched_count']==3 and checked['reviewed_transition_match_count']==0
    assert checked['results'][1]['target_id']==9
    r1=dummy_run(1,1800,target_damage=[dict(id=8,damage=800),dict(id=9,damage=1000)])
    r2=dummy_run(2,1600,target_damage=[dict(id=8,damage=800),dict(id=9,damage=800)])
    result=compare_dummy_runs(**args,plan_token=plan['plan_token'],runs=[r1,r2])
    assert result['by_target']['rows'][8]['mean']==800 and result['by_target']['rows'][9]['mean']==900
    assert result['status']=='descriptive_only'
    for detail in ([dict(id=8,damage=1800)], [dict(id=8,damage=900),dict(id=8,damage=900)], [dict(id=8,damage=900),dict(id=9,damage=800)]):
        with pytest.raises(ValueError): compare_dummy_runs(**args,plan_token=plan['plan_token'],runs=[r1|dict(target_damage=detail)])
    assert compare_dummy_runs(**args,plan_token=plan['plan_token'],runs=[r1,dummy_run(2,1600)])['by_target']['status']=='incomplete'


def test_target_breakdown_missing_callback_is_not_zero():
    args=fixture([turn(),spawn(),attack(),regular(4,u=2)],[PAPA,LOTTA])
    ledger=prepare_dummy_plan(**args)['ledger']
    assert ledger['by_target'][99]['all_recorded_expected'] is None
    assert ledger['by_target'][9]['all_recorded_expected']==880
    assert ledger['by_target'][99]['categories']['engine_hit']['expected_subtotal']==0


def test_forecast_cannot_supply_observed_loss_even_if_target_alive():
    from test_status_callbacks import setup
    from dolls._status_forecast import forecast
    ms,es=setup(1056,0)
    es.extend([start(3),regular(4,u=2),forecast(1056,5,4)])
    assert replay(es,ms)['predicted_status_callback_attacks']
    with pytest.raises(ValueError): replay(es+[loss(6,5)],ms)
