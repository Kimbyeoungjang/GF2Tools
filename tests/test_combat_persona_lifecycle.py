"""Explicit Persona lifecycle and nominal compound attack receipts."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.sentinel_lainie import PERSONA_CASTS, DIRECT_COMPOUND_SKILLS
from test_combat_named_records import lainie_args, named_observations
from test_team_survival import e
from test_combat_enemy_state import start, loss
from test_team_sequence import turn


def formula(fid):
    return dict(formula_id=fid, confirmed=True, operands={'1:pow,1':'2000.125','1:max_hp,0':3000,
                         '2:1:10580811':2,'2:1:105809099':3})


def scenario(rank=0):
    args = lainie_args(rank)
    sid = PERSONA_CASTS[rank]
    args['events'] = [turn(),start(),e(3,'lainie_state_start',unit_id=1,initial_points=3,point_cap=6,initial_summon_present=False),
                      e(4,'lainie_summon',unit_id=1,skill_id=sid),
                      e(5,'summon_spawn_observed',unit_id=1,summon_instance_id=10,root_type='reviewed_persona_spawn',
                        root_id=sid,source_type='skill',source_id=sid,summon_command_index=0,summon_model_id=10580401),
                      e(6,'summon_attack_observed',unit_id=1,summon_instance_id=10,target_id=9,skill_id=105801011,
                        attack_command_index=0,persona_observation=formula(105801011)),
                      dict(loss(7,6,hp=1000,shield=100),damage_offered='1200.125'),
                      e(8,'lainie_remove',unit_id=1)]
    return args


@pytest.mark.parametrize('rank',range(7))
def test_persona_lifecycle(rank,did=1058):
    args = scenario(rank)
    obs = named_observations()
    obs['named_transitions'][-1]['after_occurrence'] = 7
    old = deepcopy((args,obs))
    result = replay_team_sequence(**args,record_observations=obs)
    row = result['observed_summon_attacks'][0]
    expected = Fraction('2000.125')*Fraction(125,100)+600
    assert Fraction(row['persona_component']['exact_nominal_component']) == expected
    assert row['persona_component']['stat_subject'] == 'persona'
    assert result['unmodeled_persona_hit_occurrences'] == [6]
    assert not result['observed_summon_states'][10]['active']
    assert result['observed_summon_states'][10]['remove_occurrence'] == 8
    assert result['record_formula_ledger']['named_record_ledger']['transitions'][-1]['summon_instance_id'] == 10
    assert (args,obs) == old
    ledger = replay_damage_ledger(**args)
    assert ledger['hits'][0]['persona_component'] == row['persona_component']
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['total']['missing_occurrences'] == [6]


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('slot',[0,1,2])
def test_direct_compound(rank,slot,did=1058):
    sid = [10580101,10580501 if rank<2 else 10580502 if rank<6 else 10580503,10580701][slot]
    args = lainie_args(rank,sid)
    args['events'][2]['formula_observation'] = formula(DIRECT_COMPOUND_SKILLS[sid])
    result = replay_damage_ledger(**args)
    component = result['hits'][0]['compound_component']
    base = [8,16 if rank==6 else 14,12][slot]
    assert Fraction(component['exact_nominal_component']) == Fraction('2000.125')*(base+Fraction(9,2))/10+600
    assert result['total']['all_recorded_expected'] is None


@pytest.mark.parametrize('case',['wrong_model','wrong_rank','wrong_command','no_summon','wrong_owner','wrong_skill',
                                 'wrong_formula','unconfirmed','mixed_input','bad_count','no_receipt','no_offered',
                                 'no_enemy','generic_remove','missing_observation','post_remove','bool_command'])
def test_persona_reject(case,did=1058):
    args = scenario()
    ev = args['events']
    if case=='wrong_model': ev[4]['summon_model_id']=581
    elif case=='wrong_rank': ev[4]['root_id']=10580402
    elif case=='wrong_command': ev[4]['summon_command_index']=1
    elif case=='no_summon': ev.pop(3)
    elif case=='wrong_owner': ev[5]['unit_id']=2
    elif case=='wrong_skill': ev[5]['skill_id']=105807011
    elif case=='wrong_formula': ev[5]['persona_observation']['formula_id']=10580101
    elif case=='unconfirmed': ev[5]['persona_observation']['confirmed']=False
    elif case=='mixed_input': ev[5]['summon_attack']=1000
    elif case=='bad_count': ev[5]['persona_observation']['operands']['2:1:10580811']=5
    elif case=='no_receipt': ev.pop(6)
    elif case=='no_offered': del ev[6]['damage_offered']
    elif case=='no_enemy': ev.pop(1)
    elif case=='generic_remove': ev[-1]=e(8,'summon_remove_observed',unit_id=1,summon_instance_id=10)
    elif case=='missing_observation': del ev[5]['persona_observation']
    elif case=='post_remove': ev.insert(5,e(6,'lainie_remove',unit_id=1)); ev[6]['occurrence']=7; ev[7].update(occurrence=8,trigger_hit=7); ev.pop()
    elif case=='bool_command': ev[4]['summon_command_index']=False
    old=deepcopy(args)
    with pytest.raises(ValueError):
        replay_team_sequence(**args)
    assert args==old


@pytest.mark.parametrize('rank',range(7))
def test_upkeep_removal_and_resummon(rank,did=1058):
    args=scenario(rank)
    ev=args['events']
    ev.pop()
    sid=PERSONA_CASTS[rank]
    # With 3 initial points and rank-specific gain, exactly 1 or 3 rounds are funded.
    paid=1 if rank==0 else 3
    for j in range(paid):
        ev.append(e(8+j,'lainie_round_end',unit_id=1,round=j+1,observed_remaining_if_shortfall=None))
    before=replay_team_sequence(**args)
    assert before['observed_summon_states'][10]['active']
    n=8+paid
    ev.append(e(n,'lainie_round_end',unit_id=1,round=paid+1,observed_remaining_if_shortfall=0))
    ev.extend([e(n+1,'lainie_summon',unit_id=1,skill_id=sid),dict(ev[4],occurrence=n+2,summon_instance_id=11)])
    after=replay_team_sequence(**args)
    assert after['observed_summon_states'][10]['remove_occurrence']==n
    assert after['observed_summon_states'][11]['active']


@pytest.mark.parametrize('mode',['single','round','branch'])
def test_persona_not_ranked(mode,did=1058):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from gfl2tool.services.doll_combat.team_branches import compare_team_branches
    fn,extra={'single':(search_team_orders,dict(actions=[],action_count=1)),
              'round':(search_team_rounds,dict(rounds=[])),
              'branch':(compare_team_branches,dict(branches=[]))}[mode]
    with pytest.raises(ValueError,match='미모델 레이니'):
        fn(**scenario(),**extra)


def test_persona_cli(tmp_path,capsys,did=1058):
    import json
    from gfl2tool.cli import main
    path=tmp_path/'sequence.json'
    path.write_text(json.dumps(scenario()))
    main(['combat-team-sequence',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['observed_summon_attacks'][0]['persona_component']['exact_nominal_component']=='99205/32'
