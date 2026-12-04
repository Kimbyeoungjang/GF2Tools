"""Lainie named counters and Alva shield-instance bridge: observed inputs only."""
from copy import deepcopy
from fractions import Fraction
import json

import pytest

from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL, replay_team_sequence
from gfl2tool.services.doll_combat.record_formulas import calculate_record_queries
from gfl2tool.services.doll_combat.named_damage_records import compare_named_record_transitions
from test_team_sequence import turn, REV
from test_team_survival import m, ally, e
from test_combat_enemy_state import start, loss
from test_combat_observed_lifecycle import instance, change
from test_combat_formula_ledger import scenario, query


def named_row(n, op, before, after, name='DmgCountLene', **kw):
    return dict(after_occurrence=n, formula_unit_id=1, target_id=9, record_name=name,
                operation=op, before=before, after=after, **kw)


def lainie_args(rank=0, sid=None):
    if sid is None:
        sid = 10580501 if rank < 2 else 10580502 if rank < 6 else 10580503
    return dict(revision=REV, members=[m(1,1058,rank)], model=SEQUENCE_MODEL, tololo_initial=[],
                events=[turn(),start(),e(3,'lainie_hit_observed',unit_id=1,target_id=9,skill_id=sid,confirmed=True),
                        dict(loss(hp=1000,shield=100),damage_offered='1200.125'),turn(5,2)])


def named_observations(name='DmgCountLene', commands=(105809095,105809096), basis='offered', after='300.03125'):
    rows=[named_row(0,'start',None,0,name),
          named_row(4,'gain',0,after,name,command_buff_ids=list(commands),basis=basis,confirmed_mapping=True)]
    return dict(confirmed=True,observations=[],queries=[],named_transitions=rows)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('basis,value',[('offered','1200.125'),('applied',1100)])
@pytest.mark.parametrize('name,commands,rate',[('DmgCount',(105809093,),Fraction(1,10)),
    ('DmgCount',(105809094,),Fraction(3,20)),('DmgCountLene',(105809095,),Fraction(1,10)),
    ('DmgCountLene',(105809096,),Fraction(3,20)),('DmgCountLene',(105809095,105809096),Fraction(1,4))])
def test_named_gain(rank,basis,value,name,commands,rate,did=1058):
    args=lainie_args(rank)
    from decimal import Decimal
    expected=Fraction(value)*rate
    obs=named_observations(name,commands,basis,str(Decimal(expected.numerator)/Decimal(expected.denominator)))
    old=deepcopy((args,obs))
    out=replay_team_sequence(**args,record_observations=obs)
    row=out.pop('record_formula_ledger')['named_record_ledger']['transitions'][-1]
    assert Fraction(row['exact_expected_increment'])==expected
    assert row['exact_match'] and row['observed_minus_expected']=='0'
    assert out['unmodeled_lainie_hit_occurrences']==[3] and out['expected_total']['after']==0
    assert out==replay_team_sequence(**args) and (args,obs)==old


def test_named_reset_and_separate_names(did=1058):
    args=lainie_args()
    obs=named_observations(after=300)
    rows=obs['named_transitions']
    rows.insert(1,named_row(0,'start',None,50,'DmgCount'))
    rows.extend([named_row(4,'gain',50,160,'DmgCount',command_buff_ids=[105809093],basis='applied',confirmed_mapping=True),
                 named_row(5,'reset',300,0,command_skill_id=105809091,confirmed_mapping=True),
                 named_row(5,'observe',160,160,'DmgCount')])
    out=replay_team_sequence(**args,record_observations=obs)['record_formula_ledger']['named_record_ledger']
    assert out['transitions'][2]['observed_minus_expected']=='-1/32'
    assert out['transitions'][-2]['exact_raw_before_reset']=='300000'
    assert out['transitions'][-2]['triggered_skill_replayed'] is False
    assert out['transitions'][-1]['exact_after']=='160' and not out['damage_scoring']


@pytest.mark.parametrize('case',['wrong_name','duplicate_command','wrong_target','wrong_owner','unconfirmed','wrong_basis','stale','missing_start','decrease','negative','bad_before','duplicate_transition','wrong_reset','reset_other_counter','reset_nonzero','reverse','bad_shape'])
def test_named_reject(case,did=1058):
    args=lainie_args()
    obs=named_observations()
    rows=obs['named_transitions']
    row=rows[-1]
    if case=='wrong_name': row['command_buff_ids']=[105809093]
    elif case=='duplicate_command': row['command_buff_ids']=[105809095]*2
    elif case=='wrong_target': row['target_id']=8
    elif case=='wrong_owner': row['formula_unit_id']=2
    elif case=='unconfirmed': row['confirmed_mapping']=False
    elif case=='wrong_basis': row['basis']='overflow'
    elif case=='stale': row['after_occurrence']=5
    elif case=='missing_start': rows.pop(0)
    elif case=='decrease': rows[0]['after']=row['before']=500
    elif case=='negative': row['after']=-1
    elif case=='bad_before': row['before']=1
    elif case=='duplicate_transition': rows.append(dict(row))
    elif case=='wrong_reset': rows.append(named_row(5,'reset',row['after'],0,command_skill_id=105809092,confirmed_mapping=True))
    elif case=='reset_other_counter':
        rows[0]['record_name']=row['record_name']='DmgCount'
        row['command_buff_ids']=[105809093]
        rows.append(named_row(5,'reset',row['after'],0,'DmgCount',command_skill_id=105809091,confirmed_mapping=True))
    elif case=='reset_nonzero': rows.append(named_row(5,'reset',row['after'],1,command_skill_id=105809091,confirmed_mapping=True))
    elif case=='reverse': rows.reverse()
    elif case=='bad_shape': row['extra']=1
    saved=deepcopy((args,obs))
    with pytest.raises(ValueError): replay_team_sequence(**args,record_observations=obs)
    assert (args,obs)==saved


@pytest.mark.parametrize('case',['wrong_rank','no_receipt','no_offered','no_target','unconfirmed','dead_attacker','wrong_skill','pending_hit'])
def test_observed_direct_reject(case,did=1058):
    args=lainie_args()
    ev=args['events']
    if case=='wrong_rank': ev[2]['skill_id']=10580503
    elif case=='no_receipt': ev.pop(3)
    elif case=='no_offered': del ev[3]['damage_offered']
    elif case=='no_target': ev.pop(1)
    elif case=='unconfirmed': ev[2]['confirmed']=False
    elif case=='dead_attacker': ev.insert(1,ally(2,1,hp=0)); ev[2]['occurrence']=3; ev[3]['occurrence']=4; ev[4].update(occurrence=5,trigger_hit=4); ev[-1]['occurrence']=6
    elif case=='wrong_skill': ev[2]['skill_id']=10580401
    elif case=='pending_hit': ev.insert(3,dict(ev[2],occurrence=4)); ev[4]['occurrence']=5; ev[-1]['occurrence']=6
    with pytest.raises(ValueError): replay_team_sequence(**args)


def test_persona_receipt_identity(did=1058):
    # Synthetic validated enemy receipt; the Persona model lifecycle is not
    # asserted to be supported by the full sequence here.
    from test_combat_hit_records import linked
    args=linked(1058,105809091,'1:Dynamicmakepostdamage','offered',10,summon=True)
    trace=[dict(event='enemy_state_start',occurrence=2,target_id=9),*args['replay_trace']]
    result=compare_named_record_transitions(revision=REV,members=args['members'],timeline=args['timeline'],
                  replay_trace=trace,transitions=named_observations()['named_transitions'])
    assert result['transitions'][-1]['summon_instance_id']==10
    assert result['transitions'][-1]['exact_match']


def alva_args(rank=0,fid=10650821):
    a=scenario(1065,rank)
    es=[turn(),ally(2,2,shield=500),e(3,'ally_shield_instances_start',unit_id=2,instances=[instance(1,500)]),
        e(4,'ally_shield_instance_grant',unit_id=2,instance=instance(2,'1750.5',buff=10650801),amount_before=0),
        e(5,'ally_shield_instances_damage',unit_id=2,changes=[change(2,'1750.5','1250.5')],hp_lost=0),
        turn(6,2),e(7,'ally_shield_instances_remove',unit_id=2,changes=[change(2,'1250.5',0)])]
    for n in (3,4,5,6,7):
        q=query(fid,n,{'source':1,'recipient':2},{'2:shield_hp_type3,1':'recipient','2:1:10650908':'recipient'},absent=[(2,10650908)])
        q['special_shield_from_instances']={'confirmed_mapping':True}
        a['queries'].append(q)
    args=dict(revision=REV,members=a['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    return args,{k:a[k] for k in ('initial_units','queries','confirmed')}


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('fid',[10650821,10650822])
def test_alva_instance_bridge(rank,fid,did=1065):
    args,obs=alva_args(rank,fid)
    saved=deepcopy((args,obs))
    out=replay_team_sequence(**args,formula_observations=obs)
    rows=out.pop('formula_ledger')['queries']
    assert [Fraction(r['exact_raw_fraction']) for r in rows]==[0,Fraction('1.7505'),Fraction('1.2505'),Fraction('1.2505'),0]
    assert [r['operand_provenance']['2:shield_hp_type3,1']['last_change_occurrence'] for r in rows]==[3,4,5,5,7]
    assert out['ally_survival_states'][2]['shield']==500 and out==replay_team_sequence(**args)
    assert (args,obs)==saved


@pytest.mark.parametrize('case',['no_init','before_init','wrong_owner','unconfirmed','wrong_formula','manual_conflict','same_frame_conflict'])
def test_alva_reject(case,did=1065):
    args,obs=alva_args()
    q=obs['queries'][1]
    if case=='no_init': args['events'].pop(2)
    elif case=='before_init': obs['queries'][0]['after_occurrence']=2
    elif case=='wrong_owner': args['events'][3]['instance']['source_id']=2
    elif case=='unconfirmed': q['special_shield_from_instances']['confirmed_mapping']=False
    elif case=='wrong_formula': q['formula_id']=10650801
    elif case=='manual_conflict': q['current_units']=[dict(unit_id=2,after_occurrence=4,attributes={'current_special_shield':1})]
    elif case=='same_frame_conflict':
        other=deepcopy(q)
        del other['special_shield_from_instances']
        other['current_units']=[dict(unit_id=2,after_occurrence=4,attributes={'current_special_shield':1})]
        obs['queries'].insert(2,other)
    with pytest.raises(ValueError): replay_team_sequence(**args,formula_observations=obs)


def test_alva_matching_manual_observation(did=1065):
    args,obs=alva_args()
    obs['queries'][1]['current_units']=[dict(unit_id=2,after_occurrence=4,attributes={'current_special_shield':'1750.5'})]
    row=replay_team_sequence(**args,formula_observations=obs)['formula_ledger']['queries'][1]
    assert Fraction(row['exact_raw_fraction'])==Fraction('1.7505')


def test_cli_accepts_both_observation_types(tmp_path,capsys,did=1058):
    from gfl2tool.cli import main
    args=lainie_args()
    args['record_observations']=named_observations()
    path=tmp_path/'sequence.json'
    path.write_text(json.dumps(args))
    main(['combat-team-sequence',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['record_formula_ledger']['named_record_ledger']['transitions'][-1]['exact_match']
    args,obs=alva_args()
    args['formula_observations']=obs
    path.write_text(json.dumps(args))
    main(['combat-team-sequence',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['formula_ledger']['queries'][1]['exact_raw_fraction']=='3501/2000'


def test_named_multiple_owner_rejected(did=1058):
    args=lainie_args()
    args['members'].append(m(2,1058))
    obs=named_observations()
    obs['named_transitions'].insert(1,dict(obs['named_transitions'][0],formula_unit_id=2))
    with pytest.raises(ValueError,match='다중 레이니'):
        replay_team_sequence(**args,record_observations=obs)


def test_named_both_normal_commands(did=1058):
    args=lainie_args()
    obs=named_observations('DmgCount',(105809093,105809094))
    result=replay_team_sequence(**args,record_observations=obs)['record_formula_ledger']['named_record_ledger']
    assert result['transitions'][-1]['exact_match']


def test_alva_two_special_instances_and_key(did=1065):
    # Two same-provider special shields, plus ordinary shield, are tracked separately.
    args,obs=alva_args()
    args['events'][2]['instances'].append(instance(9,500,buff=10650802))
    args['events'][1]['shield']=1000
    rows=replay_team_sequence(**args,formula_observations=obs)['formula_ledger']['queries']
    assert [Fraction(r['exact_raw_fraction']) for r in rows]==[Fraction(1,2),Fraction('2.2505'),Fraction('1.7505'),Fraction('1.7505'),Fraction(1,2)]
    # Raw key=1 formula remains tested independently; an unobserved key is never inferred.
    obs['queries'][1]['observed_absent']=[]
    with pytest.raises(ValueError): replay_team_sequence(**args,formula_observations=obs)


def test_cli_simultaneous_observation_types(tmp_path,capsys,did=1065):
    from gfl2tool.cli import main
    args,obs=alva_args()
    args['members'].append(m(3,1058))
    obs['initial_units'].append(dict(unit_id=3,attributes={}))
    args['events'] += [start(8),e(9,'lainie_hit_observed',unit_id=3,target_id=9,skill_id=10580501,confirmed=True),
                       dict(loss(n=10,hit=9,hp=1000,shield=100),damage_offered='1200.125')]
    rec=named_observations()
    rec['named_transitions'][0]['formula_unit_id']=3
    rec['named_transitions'][1].update(after_occurrence=10,formula_unit_id=3)
    args.update(formula_observations=obs,record_observations=rec)
    path=tmp_path/'combined.json'
    path.write_text(json.dumps(args))
    main(['combat-team-sequence',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['record_formula_ledger']['named_record_ledger']['transitions'][-1]['exact_match']
    assert out['formula_ledger']['queries'][1]['exact_raw_fraction']=='3501/2000'


def test_unmodeled_direct_damage_coverage(did=1058):
    from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
    from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_plan
    from test_combat_dummy_validation import fixture
    args=lainie_args()
    ledger=replay_damage_ledger(**args)
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['total']['missing_occurrences']==[3]
    row=ledger['hits'][0]
    assert row['kind']=='observed_direct_unmodeled' and row['expected_damage'] is None
    assert row['enemy_hit_observation']['observed_damage_applied']==1100
    assert ledger['by_target'][9]['linked_state_observations']['hp_lost']==1000
    assert ledger['critical_only_hypothesis']['all_recorded']['status']=='missing_damage'
    protocol=fixture(turns=2)['protocol']
    plan=prepare_dummy_plan(protocol=protocol,scenario=args)
    assert plan['predicted_expected'] is None and 'unmodeled_direct_damage' in plan['coverage_flags']


@pytest.mark.parametrize('mode',['single','round','branch'])
def test_unmodeled_direct_not_ranked(mode,did=1058):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from gfl2tool.services.doll_combat.team_branches import compare_team_branches
    args=lainie_args()
    fn,extra={'single':(search_team_orders,dict(actions=[],action_count=1)),
              'round':(search_team_rounds,dict(rounds=[])),
              'branch':(compare_team_branches,dict(branches=[]))}[mode]
    with pytest.raises(ValueError,match='미모델 레이니'):
        fn(**args,**extra)
