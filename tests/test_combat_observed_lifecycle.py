"""Synthetic lifecycle tests: no assumed shield order or record generation."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.dummy_state_validation import resource_checkpoints
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.team_survival import TeamSurvival
from test_combat_record_formulas import H, M, sample
from test_team_survival import REV, ally, e, m, run, start


def instance(i, amount, buff=67132011, source=1):
    return dict(instance_id=i, buff_id=buff, source_id=source, amount=amount)


def change(i, before, after):
    return dict(instance_id=i, amount_before=before, amount_after=after)


def shield_events():
    return [start(), ally(2, 1, shield=300),
            e(3,'ally_shield_instances_start',unit_id=1,instances=[instance(11,200),instance(12,100,source=2)]),
            e(4,'ally_shield_instance_grant',unit_id=1,instance=instance(13,1200),amount_before=0,nominal_operands={'amount_basis':1000}),
            e(5,'ally_shield_instances_damage',unit_id=1,hp_lost=50,changes=[change(12,100,0),change(13,1200,1000)]),
            e(6,'ally_shield_instance_grant',unit_id=1,instance=instance(13,1100),amount_before=1000),
            e(7,'ally_shield_instances_remove',unit_id=1,changes=[change(11,200,0)]),
            start(8,2),e(9,'ally_shield_instances_remove',unit_id=1,changes=[change(13,1100,0)])]


def test_shield_lifecycle():
    events=shield_events()
    original=deepcopy(events)
    result=run(events,[m(1,1063),m(2,1022)])
    ledger=result['shield_instance_ledger']
    transitions=ledger['transitions']
    assert [r['after']['shield'] for r in transitions]==[300,1500,1200,1300,1100,0]
    assert result['ally_survival_states'][1]==dict(hp=1750,max_hp=3000,shield=0)
    assert ledger['active_by_unit'][1]==[] and not ledger['automatic_absorption']
    assert transitions[1]['nominal_comparison']['nominal']['exact_nominal_amount']=='1200'
    assert transitions[2]['observed_shield_consumed']==300
    assert [i['instance_id'] for i in transitions[2]['instances_after']]==[11,13]
    checkpoints={r['occurrence']:r for r in resource_checkpoints(result['trace'])}
    assert {v['metric']:v['value'] for v in checkpoints[5]['values']}=={'hp':1750,'shield':1200}
    assert events==original


@pytest.mark.parametrize('case',['initial_total','duplicate_initial','duplicate_start','unknown_source','bad_before','unknown_instance',
                                'duplicate_change','increasing_damage','legacy_damage','legacy_remove','reuse','wrong_source',
                                'wrong_buff','dead_grant','negative','empty_damage','missing_initial','invalid_nominal'])
def test_bad_shield_observation(case):
    es=shield_events()
    if case=='initial_total': es[2]['instances'][0]['amount']=201
    elif case=='duplicate_initial': es[2]['instances'][1]['instance_id']=11
    elif case=='duplicate_start': es[3]=dict(es[2],occurrence=4)
    elif case=='unknown_source': es[2]['instances'][0]['source_id']=99
    elif case=='bad_before': es[4]['changes'][0]['amount_before']=99
    elif case=='unknown_instance': es[4]['changes'][0]['instance_id']=99
    elif case=='duplicate_change': es[4]['changes'].append(dict(es[4]['changes'][0]))
    elif case=='increasing_damage': es[4]['changes'][0]['amount_after']=101
    elif case=='legacy_damage': es[4]=e(5,'ally_damage_observed',unit_id=1,hp_lost=0,shield_consumed=10)
    elif case=='legacy_remove': es[4]=e(5,'ally_shield_observed',unit_id=1,shield_after=0)
    elif case=='reuse': es[5]['instance']=instance(12,100); es[5]['amount_before']=0
    elif case=='wrong_source': es[5]['instance']['source_id']=2
    elif case=='wrong_buff': es[5]['instance']['buff_id']=65072
    elif case=='dead_grant': es[1]['hp']=0
    elif case=='negative': es[4]['changes'][0]['amount_after']=-1
    elif case=='empty_damage': es[4].update(hp_lost=0,changes=[])
    elif case=='missing_initial': es.pop(2)
    elif case=='invalid_nominal': es[3]['nominal_operands']={'cap_basis':100}
    with pytest.raises(ValueError):
        run(es,[m(1,1063),m(2,1022)])


def test_atomic_failed_batch_and_no_reuse():
    s=TeamSurvival(REV,{1:m(1,1063),2:m(2,1022)})
    for event in shield_events()[1:4]:
        s.apply(event,1)
    before=deepcopy(s.result())
    with pytest.raises(ValueError):
        s.apply(e(5,'ally_shield_instances_damage',unit_id=1,hp_lost=50,changes=[change(11,200,0),change(13,1199,0)]),1)
    assert s.result()==before
    s.apply(e(6,'ally_shield_instances_damage',unit_id=1,hp_lost=50,changes=[]),1)
    assert s.allies[1]['hp']==1750 and s.allies[1]['shield']==1500


def test_cap_comparison_not_clamped():
    es=[start(),ally(2,1),e(3,'ally_shield_instances_start',unit_id=1,instances=[]),
        e(4,'ally_shield_instance_grant',unit_id=1,instance=instance(1,7000,10650801),amount_before=0,nominal_operands={'cap_basis':3000})]
    result=run(es,[m(1,1065)])
    comp=result['shield_instance_ledger']['transitions'][-1]['nominal_comparison']
    assert comp['nominal']['exact_nominal_amount'] is None and comp['observed_above_nominal_cap']
    assert result['ally_survival_states'][1]['shield']==7000


def test_aggregate_unchanged_when_not_opted_in():
    out=run([start(),ally(2,1,shield=300),e(3,'ally_damage_observed',unit_id=1,hp_lost=20,shield_consumed=100)],[m(1,1063)])
    assert 'shield_instance_ledger' not in out and out['ally_survival_states'][1]['shield']==200


def record_sample():
    args,record=sample()
    args['events'].append(start(4,3))
    rows=[]
    for n,op,b,a,end in [(0,'start',None,0,0),(1,'gain',0,'1200.125','1200.125'),(2,'consume','1200.125','100.125',1100),(3,'observe',1100,0,1100),(4,'reset',1100,1100,0)]:
        rows.append(dict(after_occurrence=n,record_unit_id=1,record_scope_id=8,token=H,operation=op,before=b,amount=a,after=end))
    record['observations']=[]
    record['transitions']=rows
    record['queries']=[dict(record['queries'][0],after_occurrence=n) for n in range(5)]
    return args,record


def test_record_lifecycle():
    a,r=record_sample()
    old=deepcopy(r)
    out=replay_team_sequence(**a,record_observations=r)
    ledger=out.pop('record_formula_ledger')
    assert [q['raw_result'] for q in ledger['queries']]==[0,Decimal('360037.5'),330000,330000,0]
    assert all(q['record_trace'][H]['kind']=='observed_record_transition' for q in ledger['queries'])
    assert len(ledger['transitions'])==5 and r==old and out==replay_team_sequence(**a)


@pytest.mark.parametrize('case',['bad_start','duplicate','missing_start','reverse','unknown_time','bad_before','wrong_amount','overconsume',
                                'bad_reset','bad_observe','negative','unknown_token','wrong_scope','mixed','stale','wrong_type','bad_operation'])
def test_invalid_record_lifecycle(case):
    a,r=record_sample()
    t=r['transitions']
    if case=='bad_start': t[0]['before']=0
    elif case=='duplicate': t.insert(1,deepcopy(t[0]))
    elif case=='missing_start': t.pop(0)
    elif case=='reverse': t.reverse()
    elif case=='unknown_time': t[-1]['after_occurrence']=5
    elif case=='bad_before': t[2]['before']=1200
    elif case=='wrong_amount': t[2]['amount']=100
    elif case=='overconsume': t[2].update(amount=2000,after=0)
    elif case=='bad_reset': t[4]['amount']=100
    elif case=='bad_observe': t[3]['amount']=1
    elif case=='negative': t[1]['after']=-1
    elif case=='unknown_token': t[1]['token']='invalid'
    elif case=='wrong_scope': t[1]['record_scope_id']=9
    elif case=='mixed': r['observations']=[dict(after_occurrence=2,record_unit_id=1,record_scope_id=8,token=H,value=1100)]
    elif case=='stale': t.pop(3)
    elif case=='wrong_type': t[1]['amount']=True
    elif case=='bad_operation': t[1]['operation']='automatic'
    with pytest.raises(ValueError):
        replay_team_sequence(**a,record_observations=r)


def test_independent_record_tokens_and_audit_without_query():
    a,r=record_sample()
    r['queries']=[]
    r['transitions'].insert(1,dict(r['transitions'][0],token=M,amount=3000,after=3000))
    out=replay_team_sequence(**a,record_observations=r)['record_formula_ledger']
    assert len(out['transitions'])==6 and out['queries']==[]
