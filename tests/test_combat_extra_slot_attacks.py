"""Extra positions must not silently become ordinary casts or modeled final damage."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.extra_slot_attacks import EXTRA_ATTACK_EVENT, extra_attack_reference
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile, reviewed_cast_skills
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import m, e, start, run, ally, REV, SEQUENCE_MODEL
from test_team_resources import cast
from test_batch_search import single, round_plan
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp

CASES=[(d,r,x['position'],x['skill_id']) for (d,r),rows in _rank_catalog()[0].items()
       for x in rows if x['position']>4 and x['skill_id'] in getattr(BY_DOLL[d],'EXTRA_SLOT_ATTACKS',{})]


def attack(did,rank,position,sid,n=2):
    j,raw,_,stab=BY_DOLL[did].EXTRA_SLOT_ATTACKS[sid]
    row=dict(event=EXTRA_ATTACK_EVENT,unit_id=1,target_id=99,position=position,skill_id=sid,
             attack_command_index=j,effective_attack='1000.125',activation_observed=True)
    if any(isinstance(x,tuple) for x in (raw,stab)):
        row['formula_observation']=dict(confirmed_inputs=True,inputs={str(fid):{ref:n for _,refs in terms for ref in refs}
                                  for fid,_,terms in (x for x in (raw,stab) if isinstance(x,tuple))})
    return row


def expected(sid,n):
    if sid in (10560011,10560012): return n,n
    if sid==10740113:return 2000+500*n,2
    if sid in (107804011,107804012,107804013):
        base,coef={107804011:(600,300),107804012:(1200,500),107804013:(2400,2400)}[sid]
        return base+(450+coef)*n+50*n*n,1
    if sid in (10820111,10820121):return (700 if sid==10820111 else 1000)+300*n,3
    return {10740111:(1500,2),10740112:(2000,2),10760511:(800,3),10760512:(1300,3),10810701:(1000,2),10810702:(1200,2)}[sid]


@pytest.mark.parametrize('did,rank,position,sid',CASES)
@pytest.mark.parametrize('n',[0,2,7])
def test_extra_slot_nominal_and_ledger(did,rank,position,sid,n):
    row=attack(did,rank,position,sid,n)
    es=[start(),enemy_start(2,target=99),dict(row,occurrence=3),e(4,'enemy_hit_observed',trigger_hit=3,target_id=99,hp_lost=100,shield_consumed=0)]
    before=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    raw,stab=expected(sid,n)
    rec=out['observed_callback_attacks'][0]
    assert rec['raw_pow']==raw and rec['stability_arguments'][0]['raw_value']==stab
    assert Fraction(rec['nominal_attack_component'])==Fraction('1000.125')*raw/1000
    assert out['enemy_survival_states'][99]['hp']==900
    assert not out['hits'] and not rec['ranking_included'] and 'modeled_damage' not in rec
    ledger=replay_damage_ledger(revision=REV,members=[m(1,did,rank)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    hit=ledger['hits'][0]
    assert hit['extra_slot_reference']==rec['extra_slot_reference'] and hit['expected_damage'] is None
    assert es==before
    assert sid not in reviewed_cast_skills(BY_DOLL[did])
    p=doll_combat_profile(revision=REV,doll_id=did,rank=rank)
    assert next(x for x in p['skills'] if x['position']==position)['extra_slot_attack_reference']==rec['extra_slot_reference']


@pytest.mark.parametrize('change',[{'position':6},{'position':1},{'skill_id':10740112},{'activation_observed':False},
    {'attack_command_index':1},{'target_id':1},{'unit_id':2},{'effective_attack':-1},{'damage_context':{}},
    {'formula_observation':{}},{'position':True},{'attack_command_index':False}])
def test_invalid_extra_slot(change):
    did=1074
    row=attack(did,0,5,10740111)|change
    with pytest.raises(ValueError):run([start(),dict(row,occurrence=2)],[m(1,did)])


@pytest.mark.parametrize('change',[{'confirmed_inputs':False},{'inputs':{}},{'inputs':{'107804011':{}}},
    {'inputs':{'107804011':{'2:1:1078080121':-1}}}])
def test_formula_guard(change):
    row=attack(1078,0,5,107804011)
    row['formula_observation'].update(change)
    with pytest.raises(ValueError):run([start(),dict(row,occurrence=2)],[m(1,1078)])


def test_formula_product_distinct_inputs():
    row=attack(1078,0,7,107804013)
    vals=row['formula_observation']['inputs']['107804013']
    for k,n in zip(vals,[1,2,3,4,5],strict=True):vals[k]=n
    assert run([start(),dict(row,occurrence=2)],[m(1,1078)])['observed_callback_attacks'][0]['raw_pow']==2400+50+200+900+9600+250


@pytest.mark.parametrize('rank',[1,2,6])
def test_unresolved_cecilia(rank):
    assert extra_attack_reference(1082,rank,5,10820131) is None
    with pytest.raises(ValueError):run([start(),e(2,EXTRA_ATTACK_EVENT,unit_id=1,target_id=99,position=5,skill_id=10820131,attack_command_index=0,effective_attack=1000,activation_observed=True)],[m(1,1082,rank)])


def test_no_turn_dead_actor_or_target():
    row=attack(1074,0,5,10740111)
    for es in ([dict(row,occurrence=1)],[start(),ally(2,1,hp=0),dict(row,occurrence=3)],
               [start(),enemy_start(2,target=99,hp=0),dict(row,occurrence=3)]):
        with pytest.raises(ValueError):run(es,[m(1,1074)])


@pytest.mark.parametrize('multi',[False,True])
def test_general_search(multi):
    row=attack(1074,0,5,10740111)|dict(hit_observations=[hp(lost=100,shield=0)])
    args=single(1074,0,10740101,[row],extra=[enemy_start(3,target=99)])
    original=deepcopy(args)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args)
        es=out['best_replay_events']
    else:
        out=search_team_orders(**args)
        n=args['events'][-1]['occurrence']+1
        es=args['events']+[cast(n,1,10740101,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    assert out['ranked_orders']==1
    state=run(es,[m(1,1074)])
    assert state['enemy_survival_states'][99]['hp']==900
    assert state['observed_callback_attacks'][0]['trigger_hit'] is None
    if not multi:assert args==original


@pytest.mark.parametrize('did,rank,position,sid',CASES)
def test_linked_stability(did,rank,position,sid):
    from dolls._followup_state import gauge, stability
    row=attack(did,rank,position,sid,n=7)
    index=BY_DOLL[did].EXTRA_SLOT_ATTACKS[sid][2]
    row['observed_state_after']=dict(stability=stability(index=index))
    es=[start(),gauge(2,target=99),dict(row,occurrence=3)]
    out=run(es,[m(1,did,rank)])
    assert out['stability_states'][99]['current']==0
    assert out['observed_callback_attacks'][0]['followup_state_receipt']['stability']
    row['observed_state_after']['stability']['command_index']=index+1
    with pytest.raises(ValueError):run([start(),gauge(2,target=99),dict(row,occurrence=3)],[m(1,did,rank)])


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('doll_id,rank,position,sid',CASES)
def test_dedicated_extra_slot(did,doll_id,rank,position,sid):
    from test_combat_dedicated_followup_observations import scenario,replay
    args,entries=scenario(did,0)
    args['members'][1]=m(2,doll_id,rank)
    entries[0]['followups']=[attack(doll_id,rank,position,sid)|dict(unit_id=2,target_id=9,
                              hit_observations=[hp(target=9,lost=123,shield=20)])]
    out=search_team_rounds(**args,collect_callback_objective=True)
    state=replay(args,out)
    rec=state['observed_callback_attacks'][0]
    assert rec['trigger_hit'] is None and rec['skill_id']==sid
    assert state['enemy_survival_states'][9]['hp']==777
    assert out['callback_objective']['status']=='incomplete'
    assert 'trigger_hit' not in next(r for r in out['best_replay_events'] if r['event']==EXTRA_ATTACK_EVENT)
