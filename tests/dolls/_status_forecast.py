"""Shared independent status forecast assertions, called by doll-owned tests."""
from fractions import Fraction as F
from copy import deepcopy

from test_observed_summon_callbacks import replay, turn
from test_status_callbacks import setup
from test_observed_damage_callbacks import CTX, independent
from test_team_sequence import event, regular
from test_buff_damage import event as buff


def forecast(did, n=4, cause=3, **kw):
    return event(n,'status_callback_if_available',unit_id=1,target_id=9,trigger_hit=cause,
        status='overburn' if did==1022 else 'negative_charge',status_applied=True,in_range=True,
        confirmed_base_limit=True,confirmed_other_conditions=True,effective_attack='1000.125',damage_context=CTX)|kw


def assert_forecast_cap(did, rank, raw, cap, expected_skill):
    ms,es=setup(did,rank)
    for i in range(cap+1):
        es.extend([regular(3+2*i,u=2),forecast(did,4+2*i,3+2*i)])
    original=deepcopy(es)
    out=replay(es,ms)
    assert es==original
    assert not out['observed_callback_attacks'] and not out['observed_attack_damage_summary']['observed_count']
    receipts=out['predicted_status_callback_attacks']
    assert len(receipts)==cap
    assert all(not r['activation_observed'] and r['activation_predicted'] and r['skill_id']==expected_skill for r in receipts)
    assert [r['used_this_turn'] for r in receipts]==list(range(1,cap+1))
    assert out['status_callback_forecasts'][-1]['skipped']=='base_cap_reached'
    assert out['status_callback_forecasts'][-1]['used_after']==cap
    assert F(out['predicted_status_damage_summary']['complete_expected_subtotal'])==independent('1000.125',raw,CTX)[2]*cap
    assert out['expected_total']==replay([e for e in es if e['event']!='status_callback_if_available'],ms)['expected_total']
    n=es[-1]['occurrence']
    next_turn=replay(es+[turn(n+1,2),regular(n+2,u=2),forecast(did,n+3,n+2)],ms)
    assert next_turn['predicted_status_callback_attacks'][-1]['used_this_turn']==1


def assert_forecast_buff(did, rank, raw):
    ms,es=setup(did,rank)
    es.extend([regular(3,u=2),buff(4,2,10410701,1,201103,1),forecast(did,5,3,
        active_buff_context=dict(element='physical',attack_type='single',confirmed_no_overlap=True))])
    r=replay(es,ms)['predicted_status_callback_attacks'][0]
    assert F(r['buff_projection']['effective_attack'])==F('1100.1375')
    assert F(r['modeled_damage']['expected_damage'])==independent('1100.1375',raw,CTX)[2]
