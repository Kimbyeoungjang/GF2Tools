"""Explicit pre-cap healing and instance-damage integration."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.dummy_state_validation import resource_checkpoints
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_team_survival import REV, ally, e, m, run, start
from test_team_remolding import gear, init, trig
from test_combat_observed_lifecycle import instance, change


def scenario(did=1047, offered=1500, recovered=1200, hp=1800):
    event = e(3, 'ally_heal_overflow_observed', unit_id=1, target_id=2,
              hp_offered=offered, hp_recovered=recovered, confirmed_no_overlap=True)
    return dict(revision=REV, members=[m(1, did), m(2, 1022)], model=SEQUENCE_MODEL,
                tololo_initial=[], events=[start(), ally(2, 2, hp=hp), event])


def records(fid):
    return dict(confirmed=True, observations=[], heal_overflow_links=[dict(after_occurrence=3,
                record_unit_id=2, record_scope_id=8, confirmed_mapping=True)],
                queries=[dict(after_occurrence=3, formula_unit_id=1, formula_id=fid, record_unit_id=2,
                              record_scope_id=8, other_operands={})])


@pytest.mark.parametrize('did,fid,factor', [(1047,10470701,1),(1073,107320041,1000)])
@pytest.mark.parametrize('offered,recovered,hp', [(1500,1200,1800),(0,0,1800),(500,500,1800),(1200,1200,1800),
                                                ('1200.125',1200,1800),(100,0,3000)])
def test_linked_overflow(did,fid,factor,offered,recovered,hp):
    args = scenario(did, offered, recovered, hp)
    rec = records(fid)
    original = deepcopy(rec)
    out = replay_team_sequence(**args, record_observations=rec)
    query = out.pop('record_formula_ledger')['queries'][0]
    assert Fraction(query['exact_raw_fraction']) == (Fraction(offered)-Fraction(recovered))*factor
    assert query['record_trace']['2:ReceiverGetHpOverflow']['kind'] == 'linked_heal_overflow'
    assert query['record_trace']['2:ReceiverGetHpOverflow']['healer_id'] == 1
    assert out == replay_team_sequence(**args) and rec == original
    assert out['ally_survival_states'][2]['hp'] == hp+recovered
    assert out['expected_total']['after'] == 0
    assert resource_checkpoints(out['trace'])[-1]['values'][0]['value'] == hp+recovered


def test_direct_heal_offered():
    args = scenario()
    args['events'][2] = e(3,'team_heal',unit_id=1,skill_id=10470701,command_index=0,basis_value=900,
                          recipients=[dict(target_id=2,hp_recovered=1200,hp_offered=1500)])
    out = replay_team_sequence(**args, record_observations=records(10470701))
    assert out['record_formula_ledger']['queries'][0]['raw_result'] == 300
    assert out['team_heal_receipts'][0]['nominal_receipt']['components'][0]['targets'][0]['nominal_value'] == 900


@pytest.mark.parametrize('case', ['wrong_recovery','negative','boolean','unconfirmed','dead','wrong_target','wrong_time',
                                  'wrong_scope','unmapped','duplicate','manual_duplicate','wrong_owner','unused','stale'])
def test_invalid(case):
    args = scenario()
    rec = records(10470701)
    event = args['events'][2]
    link = rec['heal_overflow_links'][0]
    if case == 'wrong_recovery': event['hp_recovered'] = 1100
    elif case == 'negative': event['hp_offered'] = -1
    elif case == 'boolean': event['hp_offered'] = True
    elif case == 'unconfirmed': event['confirmed_no_overlap'] = False
    elif case == 'dead': args['events'][1]['hp'] = 0
    elif case == 'wrong_target': link['record_unit_id'] = 1
    elif case == 'wrong_time': link['after_occurrence'] = 2
    elif case == 'wrong_scope': rec['queries'][0]['record_scope_id'] = 9
    elif case == 'unmapped': link['confirmed_mapping'] = False
    elif case == 'duplicate': rec['heal_overflow_links'].append(dict(link,record_scope_id=9))
    elif case == 'manual_duplicate': rec['observations'] = [dict(after_occurrence=3,record_unit_id=2,record_scope_id=8,token='2:ReceiverGetHpOverflow',value=300)]
    elif case == 'wrong_owner':
        args['members'].append(m(3,1047))
        rec['queries'][0]['formula_unit_id'] = 3
    elif case == 'unused': rec['queries'] = []
    elif case == 'stale':
        args['events'].append(start(4,2))
        rec['queries'][0]['after_occurrence'] = 4
    with pytest.raises(ValueError):
        replay_team_sequence(**args, record_observations=rec)


@pytest.mark.parametrize('hp_lost', [0,100])
def test_instance_damage_remolding(hp_lost):
    es = [gear(ids=[2101103]),init(),start(3),ally(4,1,shield=200),
          e(5,'ally_shield_instances_start',unit_id=1,instances=[instance(11,200)]),
          e(6,'ally_shield_instances_damage',unit_id=1,hp_lost=hp_lost,changes=[change(11,200,100)]),
          trig(7,'eligible_received_hit',source_occurrence=6,attack=1000,max_hp=3000)]
    out = run(es,[m(1,1022)])
    assert out['team_dynamic_remolding_states'][1]['nominal_totals']['reflected_fixed_damage'] == 180
    assert out['ally_survival_states'][1]['hp'] == 1800-hp_lost
    assert out['ally_survival_states'][1]['shield'] == 100


def test_multiple_recipients_and_atomic_invalid_heal():
    from gfl2tool.services.doll_combat.team_survival import TeamSurvival
    roster = {1:m(1,1047),2:m(2,1022),3:m(3,1022)}
    ledger = TeamSurvival(REV, roster)
    ledger.apply(ally(2,2),1)
    ledger.apply(ally(3,3,hp=2900),1)
    event = e(4,'team_heal',unit_id=1,skill_id=10470701,command_index=0,basis_value=1000,
              recipients=[dict(target_id=2,hp_recovered=1200,hp_offered=1500),
                          dict(target_id=3,hp_recovered=100,hp_offered=200)])
    bad = deepcopy(event)
    bad['recipients'][1]['hp_recovered'] = 99
    before = deepcopy(ledger.result())
    with pytest.raises(ValueError):
        ledger.apply(bad,1)
    assert ledger.result() == before
    out = ledger.apply(event,1)
    assert [r['derived_hp_overflow'] for r in out['observed_changes']] == [300,100]


def test_heal_overflow_in_round_search():
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_batch_search import round_plan, rounds_config, cast_action
    from test_team_resources import init as resource_init
    from test_integrated_search import witness
    sid = 10470701
    action = cast_action(sid,[dict(event='team_heal',command_index=0,basis_value=1000,
                         recipients=[dict(target_id=2,hp_recovered=1200,hp_offered=1500)])],cost=0)
    args = rounds_config([action],[round_plan([action])])
    args.update(members=[m(1,1047),m(2,1022)],events=[resource_init(1,1,[(sid,0)]),start(2),ally(3,2)])
    out = search_team_rounds(**args)
    assert out['branches'][-1]['snapshot']['survival'][2]['hp'] == 3000
    assert witness(args,out)['team_heal_receipts'][0]['observed_changes'][0]['derived_hp_overflow'] == 300


def test_shield_removal_is_not_damage():
    es = [gear(ids=[2101103]),init(),start(3),ally(4,1,shield=200),
          e(5,'ally_shield_instances_start',unit_id=1,instances=[instance(11,200)]),
          e(6,'ally_shield_instances_remove',unit_id=1,changes=[change(11,200,100)]),
          trig(7,'eligible_received_hit',source_occurrence=6,attack=1000,max_hp=3000)]
    with pytest.raises(ValueError):
        run(es,[m(1,1022)])
