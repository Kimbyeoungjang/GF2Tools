"""Qiongjiu: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1027, "sentinel_qiongjiu", rank)


@pytest.mark.parametrize('rank',range(7))
def test_integrated_support_credited_to_owner_exactly_once(rank):
    from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
    from test_team_sequence import REV,SEQUENCE_MODEL,turn,regular,support
    from test_team_followup_mechanics import member
    hit=support(3,2,rank=rank)
    out=replay_damage_ledger(revision=REV,members=[member(1,1041,0),member(2,1027,rank)],model=SEQUENCE_MODEL,
                            tololo_initial=[],events=[turn(),regular(2),hit])
    assert out['total']['all_recorded_expected']==1870
    assert out['by_unit'][2]['categories']['engine_hit']['expected_subtotal']==990
    assert out['total']['categories']['callback']['count']==0


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('did',[1008,1022,1056])
def test_dedicated_direct_attack_observed_followup(rank,did):
    from fractions import Fraction
    from test_integrated_search import rounds_config,round_plan,m,start,sequence_hit,witness,search_team_rounds
    from test_status_callbacks import row
    from test_summon_callback_components import observed
    from test_observed_damage_callbacks import CTX,independent
    from test_team_sequence import event
    h=sequence_hit(1,10270101,rank,'physical')
    if did==1008:
        f=observed(unit_id=2,damage_context=CTX,target_id=h['target_id'])
        events=[start()]
    else:
        f=row(did,rank,unit_id=2,target_id=h['target_id'])
        events=[event(1,'team_key_loadout',unit_id=2,key_ids=[202202] if did==1022 else []),start(2)]
    f={k:v for k,v in f.items() if k not in ('occurrence','trigger_hit')}
    a=dict(id='basic',unit_id=1,dedicated=dict(event='qiongjiu_attack',skill_id=10270101,other_requirements_confirmed=True,hit=h,followups=[f]))
    args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,1027,rank),m(2,did,rank)],events=events)
    out=search_team_rounds(**args)
    state=witness(args,out)
    hit=state['observed_callback_attacks'][0]
    assert hit['trigger_hit']==state['hits'][0]['sequence_occurrence']
    assert Fraction(hit['modeled_damage']['expected_damage'])==independent('1000.125',600 if did==1056 else 800,CTX)[2]
    assert state['expected_total']['after']==880
    a['dedicated']['followups'].append(dict(f))
    args['rounds']=[round_plan([a])]
    with pytest.raises(ValueError): search_team_rounds(**args)


def test_dummy_support_count_checkpoint():
    from test_combat_dummy_validation import fixture,turn,regular,support,member
    from test_combat_dummy_state_validation import compare,obs
    args=fixture([turn(),regular(2),support(3,2)],[member(1,1041,0),member(2,1027,0)])
    assert compare(args,[obs(3,'support_remaining',2)])['matched_count']==1


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('conditional',[False,True])
def test_support_stability_operand(rank,conditional):
    from test_team_sequence import run,turn,regular,support,event
    from test_team_stability import gauge,loss
    from test_team_followup_mechanics import member
    cb=support(4,3,rank=rank)
    if conditional: cb['event']='qiongjiu_support_if_available'
    es=[turn(),gauge(target=9),regular(3),cb,loss(5,trigger_hit=4,current_after=6)]
    out=run(es,[member(1,1041,0),member(2,1027,rank)],[])
    assert out['stability_receipts'][0]['nominal_receipt']['source_skill_id']==102701011
    assert out['stability_states'][9]['current']==6


def test_skipped_support_does_not_change_stability():
    from test_team_sequence import run,turn,regular,support,event
    from test_team_stability import gauge,loss
    from test_team_followup_mechanics import member
    es=[turn(),gauge(target=9)]
    for i in (3,5,7): es.extend([regular(i),support(i+1,i)])
    es.extend([regular(9),support(10,9)|dict(event='qiongjiu_support_if_available'),
               event(11,'optional_hit_observation',hit_occurrence=10,observation=dict(event='stability_hit',command_index=1,current_after=0,broken_after=True))])
    ms=[member(1,1041,0),member(2,1027,0)]
    out=run(es,ms,[])
    assert out['stability_states'][9]['current']==8 and not out['stability_receipts']
    with pytest.raises(ValueError): run(es[:-1]+[loss(11,trigger_hit=10)],ms,[])


def test_dummy_support_reset_and_skipped_support():
    from test_combat_dummy_validation import fixture,turn,regular,support,member
    from test_combat_dummy_state_validation import compare,obs
    events=[turn()]
    for n in (2,4,6):
        events.extend([regular(n),support(n+1,n)])
    events.extend([regular(8),support(9,8)|dict(event='qiongjiu_support_if_available'),turn(10,2)])
    args=fixture(events,[member(1,1041,0),member(2,1027,0),member(3,1027,0)],turns=2)
    out=compare(args,[obs(1,'support_remaining',3)|dict(target_id=2),obs(7,'support_remaining',0),obs(9,'support_remaining',0),
                      obs(10,'support_remaining',3)|dict(target_id=2),obs(10,'support_remaining',3)|dict(target_id=3)])
    assert out['matched_count']==5 and out['reviewed_transition_match_count']==4
    assert out['results'][2]['provenance']=='replayed_snapshot'
    with pytest.raises(ValueError,match='target_id'): compare(args,[obs(10,'support_remaining',3)])


@pytest.mark.parametrize('record',[102701,102705])
def test_variant_direct_stability_without_general_resource_ledger(record):
    rank=0
    from test_team_sequence import turn,run,regular
    from test_team_stability import gauge,loss
    from test_team_followup_mechanics import member
    from test_combat_variant_casts import replace
    variant=10270511
    selection=replace(rank,record,10270501,variant)['selection']
    es=[turn(),gauge(target=9),regular(3,selection=selection),loss(current_after=6)]
    out=run(es,[member(1,1027,rank)],[])
    assert out['stability_receipts'][0]['nominal_receipt']['source_skill_id']==variant
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==3


def test_qiongjiu_dead_target_optional_no_count_and_observation_skip():
    from test_combat_enemy_state import start,loss
    from test_team_sequence import turn,regular,support,run,event,action,attack as tololo_attack
    events=[turn(),start(),regular(3),loss(hp=1000),support(5,3)]
    with pytest.raises(ValueError): run(events)
    events[-1]['event']='qiongjiu_support_if_available'
    state=run(events+[event(6,'optional_hit_observation',hit_occurrence=5,observation=dict(event='stability_hit',command_index=2,current_after=0,broken_after=True))])
    assert state['trace'][-2]['skipped']=='target_dead' and state['trace'][-1]['skipped']=='origin_hit_skipped'
    assert state['qiongjiu_states'][2]['used']==0

