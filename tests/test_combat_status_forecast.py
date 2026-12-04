"""Conditional status forecast must never masquerade as actual support observations."""
from copy import deepcopy
from fractions import Fraction as F

import pytest

from dolls._status_forecast import forecast
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from test_status_callbacks import setup, row
from test_observed_summon_callbacks import replay, turn, REV
from test_team_sequence import regular, event, SEQUENCE_MODEL
from test_observed_damage_callbacks import independent, CTX
from test_summon_callback_components import search_config
from test_batch_search import round_plan
from test_callback_objective import scenario


@pytest.mark.parametrize('did',[1022,1056])
@pytest.mark.parametrize('change,reason',[(dict(status_applied=False),'status_not_applied'),(dict(in_range=False),'out_of_range')])
def test_known_ineligible_does_not_consume_cap(did,change,reason):
    ms,es=setup(did,0)
    es.extend([regular(3,u=2),forecast(did,**change),regular(5,u=2),forecast(did,6,5)])
    out=replay(es,ms)
    assert out['status_callback_forecasts'][0]['skipped']==reason
    assert out['status_callback_forecasts'][0]['used_after']==0
    assert out['predicted_status_callback_attacks'][0]['used_this_turn']==1


def test_key_absence_and_dead_owner_skip():
    ms,es=setup(1022,0,[])
    out=replay(es+[regular(3,u=2),forecast(1022)],ms)
    assert out['status_callback_forecasts'][0]['skipped']=='required_key_absent'
    assert out['predicted_status_damage_summary'] is None
    ms,es=setup(1022,0)
    es.extend([event(3,'ally_state_start',unit_id=1,max_hp=100,hp=100,shield=0),
               event(4,'ally_damage_observed',unit_id=1,hp_lost=100,shield_consumed=0),
               regular(5,u=2),forecast(1022,6,5)])
    assert replay(es,ms)['status_callback_forecasts'][0]['skipped']=='owner_dead'


@pytest.mark.parametrize('change',[dict(status_applied=None),dict(in_range=None),dict(confirmed_base_limit=False),dict(confirmed_other_conditions=False),dict(confirmed_other_conditions=1),dict(status='wrong'),dict(target_id=8),dict(trigger_hit=1),dict(effective_attack='NaN'),dict(damage_context=None),dict(activation_observed=True)])
def test_invalid_forecast_not_silently_skipped(change):
    ms,es=setup(1056,0)
    with pytest.raises(ValueError): replay(es+[regular(3,u=2),forecast(1056,**change)],ms)


@pytest.mark.parametrize('did,keys',[(1022,[202202,921022]),(1056,[921056])])
def test_expansion_and_missing_key_observation_rejected(did,keys):
    ms,es=setup(did,0,keys)
    with pytest.raises(ValueError): replay(es+[regular(3,u=2),forecast(did)],ms)
    with pytest.raises(ValueError): replay([turn(2),regular(3,u=2),forecast(did)],ms)


def test_observed_prefix_consumes_cap_and_prediction_cannot_become_observation():
    ms,es=setup(1056,0)
    es.extend([regular(3,u=2),row(1056,0),regular(5,u=2),forecast(1056,6,5),regular(7,u=2),forecast(1056,8,7)])
    out=replay(es,ms)
    assert len(out['observed_callback_attacks'])==len(out['predicted_status_callback_attacks'])==1
    assert out['status_callback_forecasts'][-1]['skipped']=='base_cap_reached'
    assert F(out['observed_attack_damage_summary']['modeled_expected_subtotal'])==independent('1000.125',600,CTX)[2]
    assert F(out['predicted_status_damage_summary']['modeled_expected_subtotal'])==independent('1000.125',600,CTX)[2]
    with pytest.raises(ValueError): replay(es[:6]+[regular(7,u=2),row(1056,0,8,7)],ms)
    with pytest.raises(ValueError): replay(es[:6]+[forecast(1056,7,5)],ms)
    # Next turn is independent and can use actual observed receipts again.
    assert replay(es+[turn(9,2),regular(10,u=2),row(1056,0,11,10)],ms)['observed_callback_attacks'][-1]['used_this_turn']==1


def test_skipped_duplicate_and_cross_turn_rejected():
    ms,es=setup(1022,0)
    es.extend([regular(3,u=2),forecast(1022,in_range=False)])
    with pytest.raises(ValueError): replay(es+[forecast(1022,5,3)],ms)
    with pytest.raises(ValueError): replay(es+[turn(5,2),forecast(1022,6,3)],ms)


def test_forecast_nominal_only_and_dummy_ledger_exclusion():
    ms,es=setup(1056,0)
    f=forecast(1056);f.pop('damage_context')
    es.extend([regular(3,u=2),f])
    out=replay(es,ms)
    assert out['predicted_status_damage_summary']['complete_expected_subtotal'] is None
    assert out['predicted_status_damage_summary']['missing_damage_context_occurrences']==[4]
    ledger=replay_damage_ledger(revision=REV,members=ms,model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert ledger['total']['categories']['callback']['count']==0
    assert 'predicted_status_activation_not_observed' in ledger['coverage_flags']
    assert ledger['total']['all_recorded_expected']==880


@pytest.mark.parametrize('multi',[False,True])
def test_template_compilation_and_direct_score_isolation(multi):
    args=search_config(False)
    args['members'][1]['doll_id']=1056
    args['actions']=args['actions'][:1]
    args['action_count']=1
    args['events']=[e for e in args['events'] if not (e['event']=='team_resource_start' and e.get('unit_id')==2)]
    args['events'].insert(0,event(1,'team_key_loadout',unit_id=2,key_ids=[]))
    for i,e in enumerate(args['events'],1): e['occurrence']=i
    old=deepcopy(args)
    f=forecast(1056,unit_id=2,target_id=99)
    args['actions'][0]['events'].append({k:v for k,v in f.items() if k not in ('occurrence','trigger_hit')}|dict(trigger_hit_index=0))
    if multi:
        for x in (args,old):
            actions=x.pop('actions');x.pop('action_count');x['rounds']=[round_plan(actions,1)]
        result=search_team_rounds(**args,collect_callback_objective=True)
        baseline=search_team_rounds(**old)
        assert result['callback_objective']['status']=='incomplete'
    else:
        result=search_team_orders(**args);baseline=search_team_orders(**old)
    assert result['ranked_orders']==baseline['ranked_orders']==1
    assert result['branches'][-1]['modeled_delta']==baseline['branches'][-1]['modeled_delta']
    assert result['branches'][-1]['snapshot']['predicted_status_damage_summary']['predicted_count']==1


@pytest.mark.parametrize('did',[1022,1056])
def test_dedicated_qiongjiu_and_tololo_paths(did):
    from test_integrated_search import rounds_config,round_plan,m,start,sequence_hit,witness
    from test_batch_search import tololo_config
    f=forecast(did,unit_id=2,target_id=9)
    f={k:v for k,v in f.items() if k not in ('occurrence','trigger_hit')}
    keys=[202202] if did==1022 else []
    h=sequence_hit(1,10270101,0,'physical')
    a=dict(id='basic',unit_id=1,dedicated=dict(event='qiongjiu_attack',skill_id=10270101,other_requirements_confirmed=True,hit=h,followups=[f]))
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,1027),m(2,did)],events=[event(1,'team_key_loadout',unit_id=2,key_ids=keys),start(2)])
    state=witness(args,search_team_rounds(**args))
    assert state['predicted_status_callback_attacks'][0]['trigger_hit']==state['hits'][0]['sequence_occurrence']
    args=tololo_config(2,6)
    args['members'].append(m(2,did))
    args['events']=[event(1,'team_key_loadout',unit_id=2,key_ids=keys),start(2)]
    for attack in args['rounds'][0]['actions'][0]['tololo_attacks']:
        attack['followups']=[dict(f,target_id=attack['hit']['target_id'])]
    state=witness(args,search_team_rounds(**args))
    assert len(state['predicted_status_callback_attacks'])==2
    assert [r['trigger_hit'] for r in state['predicted_status_callback_attacks']]==[r['sequence_occurrence'] for r in state['hits']]
