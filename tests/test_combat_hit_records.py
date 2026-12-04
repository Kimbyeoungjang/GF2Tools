"""Explicit post-modifier, pre-HP-cap hit observations; no damage inference."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.team_enemy import TeamEnemy
from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL, replay_team_sequence
from gfl2tool.services.doll_combat.record_formulas import calculate_record_queries
from gfl2tool.services.doll_combat.team_action_effects import bind_hit_observation
from test_team_sequence import REV, regular, turn
from test_combat_enemy_state import start, loss
from test_team_survival import m


@pytest.mark.parametrize('offered,hp,shield,over', [(0,0,0,0),(100,100,0,0),(150,100,50,0),
    (1100,1000,100,0),(1200,1000,100,100),('1200.125',1000,100,'100.125'),(200,0,200,0),
    (1100,1000,0,100)])
def test_observed_components(offered,hp,shield,over):
    args = dict(revision=REV,members=[m(1,1041)],model=SEQUENCE_MODEL,tololo_initial=[],
                events=[turn(),start(),regular(3),dict(loss(hp=hp,shield=shield),damage_offered=offered)])
    original = deepcopy(args)
    out = replay_team_sequence(**args)
    row = out['enemy_hit_receipts'][0]
    assert Fraction(row['derived_damage_overflow']) == Fraction(over)
    assert row['observed_damage_applied'] == hp+shield
    assert Fraction(row['observed_damage_offered']) == Fraction(offered)
    assert args == original
    del args['events'][-1]['damage_offered']
    old = replay_team_sequence(**args)
    assert 'derived_damage_overflow' not in old['enemy_hit_receipts'][0]
    assert old['expected_total'] == out['expected_total']
    assert old['enemy_survival_states'] == out['enemy_survival_states']


@pytest.mark.parametrize('offered,hp,shield', [(True,0,0),(-1,0,0),('NaN',0,0),(50,100,0),
    (200,100,0),(99,0,100),(300,100,100),(1001,1000,100)])
def test_invalid_hit_is_atomic(offered,hp,shield):
    enemy = TeamEnemy({1:m(1,1041)})
    enemy.apply(start(),1,{})
    enemy.register_hit(3,1,9,1,'confirmed_hit')
    before = deepcopy(enemy.result())
    with pytest.raises(ValueError):
        enemy.apply(dict(loss(hp=hp,shield=shield),damage_offered=offered),1,{})
    assert enemy.result() == before
    enemy.apply(dict(loss(hp=100,shield=50),damage_offered=150),1,{})


CASES = [(1056,10561001,'3:Dynamicmakeoverflowdamage','overflow',9,50),
         (1056,10561002,'3:Dynamicmakeoverflowdamage','overflow',9,80),
         (1058,105809091,'1:Dynamicmakepostdamage','offered',1,Fraction(1,10)),
         (1058,105809092,'1:Dynamicmakepostdamage','applied',1,Fraction(3,20)),
         (1065,106504122,'1:Dynamicmakepostdamage','offered',1,200),
         (1065,106505015,'1:Dynamicmakepostdamage','applied',1,200),
         (1065,106505025,'1:Dynamicmakepostdamage','offered',1,300)]


def linked(did,fid,token,basis,uid,rank=0,summon=False):
    members=[m(1,did,rank)]
    enemy=TeamEnemy({1:members[0]})
    enemy.apply(start(),1,{})
    enemy.register_hit(3,1,9,1,'summon_attack_observed' if summon else 'confirmed_hit',
                       summon_instance_id=10 if summon else None)
    result=enemy.apply(dict(loss(hp=1000,shield=100),damage_offered='1200.125'),1,{})
    trace=[dict(result,event='enemy_hit_observed')]
    links=[dict(after_occurrence=4,record_unit_id=uid,record_scope_id=8,token=token,basis=basis,confirmed_mapping=True)]
    queries=[dict(after_occurrence=4,formula_unit_id=1,formula_id=fid,record_unit_id=uid,record_scope_id=8,other_operands={})]
    return dict(revision=REV,members=members,timeline=[1,2,3,4],observations=[],queries=queries,confirmed=True,
                hit_record_links=links,replay_trace=trace)


@pytest.mark.parametrize('did,fid,token,basis,uid,factor', CASES)
@pytest.mark.parametrize('rank',range(7))
def test_reviewed_record_links(did,fid,token,basis,uid,factor,rank):
    args=linked(did,fid,token,basis,uid,rank)
    before=deepcopy(args)
    row=calculate_record_queries(**args)['queries'][0]
    amount={'overflow':'100.125','offered':'1200.125','applied':'1100'}[basis]
    assert Fraction(row['exact_raw_fraction']) == Fraction(amount)*factor
    assert row['record_trace'][token]['kind']=='linked_hit_damage'
    assert row['record_trace'][token]['trigger_hit']==3
    assert not row['runtime_binding_confirmed'] and not row['damage_scoring']
    assert args==before


def test_summon_identity():
    args=linked(1058,105809091,'1:Dynamicmakepostdamage','offered',10,summon=True)
    row=calculate_record_queries(**args)['queries'][0]
    assert row['record_trace']['1:Dynamicmakepostdamage']['summon_instance_id']==10
    args['hit_record_links'][0]['record_unit_id']=1
    args['queries'][0]['record_unit_id']=1
    with pytest.raises(ValueError):
        calculate_record_queries(**args)


@pytest.mark.parametrize('case',['missing','time','target','scope','basis','token','confirm','owner','duplicate','unused','manual','stale','transition'])
def test_invalid_links(case):
    args=linked(*CASES[0][:5])
    link=args['hit_record_links'][0]
    if case=='missing': args['replay_trace'][0].pop('derived_damage_overflow')
    elif case=='time': link['after_occurrence']=3
    elif case=='target': link['record_unit_id']=1
    elif case=='scope': args['queries'][0]['record_scope_id']=10
    elif case=='basis': link['basis']='applied'
    elif case=='token': link['token']='1:Currenthurtrecord'
    elif case=='confirm': link['confirmed_mapping']=False
    elif case=='owner':
        args['members'].append(m(2,1056))
        args['queries'][0]['formula_unit_id']=2
    elif case=='duplicate': args['hit_record_links'].append(dict(link,record_scope_id=9))
    elif case=='unused': args['queries']=[]
    elif case=='manual': args['observations']=[dict(after_occurrence=4,record_unit_id=9,record_scope_id=8,token=link['token'],value=100)]
    elif case=='stale':
        args['timeline'].append(5)
        args['queries'][0]['after_occurrence']=5
    elif case=='transition':
        args['transitions']=[dict(after_occurrence=0,record_unit_id=9,record_scope_id=8,token=link['token'],operation='start',before=None,amount=0,after=0)]
    with pytest.raises(ValueError):
        calculate_record_queries(**args)


def test_search_adapter():
    observation=dict(event='enemy_hit_observed',target_id=9,hp_lost=1000,shield_consumed=100,damage_offered=1200)
    event=bind_hit_observation(observation,3,1,4)
    assert event==dict(observation,occurrence=4,trigger_hit=3)
    with pytest.raises(ValueError):
        bind_hit_observation(dict(observation,damage_offered=True),3,1,4)


def test_leva_record_actual_replay():
    args=dict(revision=REV,members=[m(1,1056)],model=SEQUENCE_MODEL,tololo_initial=[],
              events=[turn(),start(),regular(3,sid=10560101,element='electric'),
                      dict(loss(hp=1000,shield=100),damage_offered=1200)])
    rec=linked(*CASES[0][:5])
    rec={k:rec[k] for k in ('observations','queries','confirmed','hit_record_links')}
    out=replay_team_sequence(**args,record_observations=rec)
    assert out.pop('record_formula_ledger')['queries'][0]['raw_result']==5000
    assert out==replay_team_sequence(**args)


def test_round_search_preserves_overflow():
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_batch_search import round_plan, rounds_config
    from test_integrated_search import lotta_action, witness
    from test_team_resources import init
    a=lotta_action(observations=[dict(event='enemy_hit_observed',target_id=99,hp_lost=1000,shield_consumed=100,damage_offered=1200)])
    args=rounds_config([a],[round_plan([a])])
    args.update(members=[m(1,1022)],events=[init(1,1,[(10220101,0)]),turn(2),start(3,target=99)])
    out=search_team_rounds(**args)
    assert witness(args,out)['enemy_hit_receipts'][0]['derived_damage_overflow']==100


def welrod_case(instance_mode, basis):
    from test_team_survival import ally, e
    from test_combat_observed_lifecycle import instance, change
    events=[turn(),ally(2,1,shield=200)]
    if instance_mode:
        events.extend([e(3,'ally_shield_instances_start',unit_id=1,instances=[instance(11,200)]),
                       e(4,'ally_shield_instances_damage',unit_id=1,hp_lost=30,changes=[change(11,200,100)])])
    else:
        events.append(e(4,'ally_damage_observed',unit_id=1,hp_lost=30,shield_consumed=100))
    gain=30 if basis=='hp_lost' else 130
    common=dict(record_unit_id=1,record_scope_id=8,token='1:Currenthurtrecord')
    transitions=[dict(common,after_occurrence=0,operation='start',before=None,amount=200,after=200),
                 dict(common,after_occurrence=4,operation='gain',before=200,amount=gain,after=200+gain,
                      hurt_source=dict(basis=basis,confirmed_mapping=True))]
    queries=[dict(after_occurrence=4,formula_unit_id=1,formula_id=106308014,record_unit_id=1,
                  record_scope_id=8,other_operands={})]
    return dict(revision=REV,members=[m(1,1063)],model=SEQUENCE_MODEL,tololo_initial=[],events=events),dict(
        confirmed=True,observations=[],queries=queries,transitions=transitions),gain


@pytest.mark.parametrize('instance_mode',[False,True])
@pytest.mark.parametrize('basis',['hp_lost','hp_and_shield'])
def test_welrod_confirmed_gain(instance_mode,basis):
    args,rec,gain=welrod_case(instance_mode,basis)
    original=deepcopy(rec)
    result=replay_team_sequence(**args,record_observations=rec)
    ledger=result.pop('record_formula_ledger')
    assert ledger['queries'][0]['raw_result']==(200+gain)*300
    assert ledger['transitions'][1]['hurt_source']['basis']==basis
    assert result==replay_team_sequence(**args) and rec==original


@pytest.mark.parametrize('case',['bad_basis','unconfirmed','amount','wrong_time','not_gain','wrong_token','wrong_owner','duplicate'])
def test_welrod_invalid_gain(case):
    args,rec,gain=welrod_case(False,'hp_and_shield')
    row=rec['transitions'][1]
    if case=='bad_basis': row['hurt_source']['basis']='offered'
    elif case=='unconfirmed': row['hurt_source']['confirmed_mapping']=False
    elif case=='amount': row.update(amount=gain+1,after=201+gain)
    elif case=='wrong_time': row['after_occurrence']=2
    elif case=='not_gain': row.update(operation='observe',amount=0,after=200)
    elif case=='wrong_token': row['token']='1:Maxhurtrecord'
    elif case=='wrong_owner': args['members'][0]['doll_id']=1022
    elif case=='duplicate':
        rec['transitions'].insert(1,dict(rec['transitions'][0],record_scope_id=9))
        rec['transitions'].append(dict(row,record_scope_id=9))
    with pytest.raises(ValueError):
        replay_team_sequence(**args,record_observations=rec)
