"""Mirage selector mappings and observed named-record release."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.sentinel_lainie import PERSONA_ATTACK_PAIRS, PERSONA_ATTACK_FORMULAS
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from test_combat_persona_lifecycle import scenario, formula
from test_combat_named_records import lainie_args, named_row
from test_combat_enemy_state import start, loss
from test_team_survival import e


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('slot',range(6))
def test_mirage_attack(rank,slot,did=1058):
    args=scenario(rank)
    parent,sid=list(PERSONA_ATTACK_PAIRS[rank].items())[slot]
    fid=PERSONA_ATTACK_FORMULAS[sid]
    obs=formula(fid)
    area=fid in (105805011,105805031)
    if area:
        obs['operands']['2:1:105805013']=4
    args['events'][5].update(skill_id=sid,persona_observation=obs)
    result=replay_damage_ledger(**args)
    component=result['hits'][0]['persona_component']
    base={105801011:8,105805011:14,105805031:16,105807011:12}[fid]
    expected=Fraction('2000.125')*(base+Fraction(9,2)-(6 if area else 0))/10+600
    assert Fraction(component['exact_nominal_component'])==expected
    assert component['mirage_selector']==581+rank and component['parent_skill_id']==parent
    assert not component['activation_confirmed'] and result['total']['all_recorded_expected'] is None
    profile=doll_combat_profile(revision=args['revision'],doll_id=1058,rank=rank)
    assert profile['reviewed_persona_attack_reference']['selector_id']==581+rank
    assert any(r['skill_id']==sid and r['formula_id']==fid for r in profile['reviewed_persona_attack_reference']['attacks'])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[1,2,3,4])
def test_area_raw_count(rank,count,did=1058):
    args=scenario(rank)
    sid=PERSONA_ATTACK_PAIRS[rank][10580501 if rank<2 else 10580502 if rank<6 else 10580503]
    obs=formula(PERSONA_ATTACK_FORMULAS[sid])
    obs['operands'].update({'2:1:105805013':count,'2:1:105809099':0,'2:1:10580811':0,'1:pow,1':1000})
    args['events'][5].update(skill_id=sid,persona_observation=obs)
    r=replay_team_sequence(**args)['observed_summon_attacks'][0]['persona_component']
    assert Fraction(r['exact_nominal_component'])==100*( (16 if rank==6 else 14)-2*(count-1))


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('case',['wrong_rank','wrong_callback','missing_count','excess_count'])
def test_mirage_invalid(rank,case,did=1058):
    args=scenario(rank)
    sid=PERSONA_ATTACK_PAIRS[rank][10580501 if rank<2 else 10580502 if rank<6 else 10580503]
    obs=formula(PERSONA_ATTACK_FORMULAS[sid])
    obs['operands']['2:1:105805013']=2
    if case=='wrong_rank':
        sid=105805031 if rank<6 else 105805011
        obs['formula_id']=PERSONA_ATTACK_FORMULAS[sid]
    elif case=='wrong_callback':
        sid=105805131 if rank<6 else 105805111
        obs['formula_id']=PERSONA_ATTACK_FORMULAS[sid]
    elif case=='missing_count':
        del obs['operands']['2:1:105805013']
    else:
        obs['operands']['2:1:105805013']=5
    args['events'][5].update(skill_id=sid,persona_observation=obs)
    saved=deepcopy(args)
    with pytest.raises(ValueError): replay_team_sequence(**args)
    assert args==saved


def release_scenario(rank,persona):
    args=scenario(rank) if persona else lainie_args(rank)
    hit=6 if persona else 3
    idx=5 if persona else 2
    args['events'][idx].update(skill_id=105809091)
    args['events'][idx]['persona_observation' if persona else 'formula_observation']=dict(formula_id=105809090,operands={'2:DmgCountLene':'300.03125'},confirmed=True)
    rows=[named_row(0,'start',None,'300.03125'),named_row(hit+1,'reset','300.03125',0,command_skill_id=105809091,confirmed_mapping=True,trigger_hit=hit)]
    args['record_observations']=dict(confirmed=True,observations=[],queries=[],named_transitions=rows)
    return args


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('persona',[False,True])
def test_linked_release(rank,persona,did=1058):
    args=release_scenario(rank,persona)
    saved=deepcopy(args)
    state=replay_team_sequence(**args)
    row=state['record_formula_ledger']['named_record_ledger']['transitions'][-1]
    assert row['triggered_skill_replayed'] and row['exact_after']=='0'
    assert Fraction(row['exact_raw_before_reset'])==Fraction('300.03125')*1000
    assert row.get('summon_instance_id')==(10 if persona else None)
    ledger=replay_damage_ledger(**args)
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['hits'][0]['skill_id']==105809091 and args==saved


@pytest.mark.parametrize('persona',[False,True])
@pytest.mark.parametrize('case',['no_records','unlinked','wrong_value','wrong_hit','wrong_checkpoint','wrong_name','wrong_formula','unconfirmed','negative','reset_nonzero','no_observation','stale_record'])
def test_release_invalid(persona,case,did=1058):
    args=release_scenario(0,persona)
    hit=6 if persona else 3
    event=args['events'][5 if persona else 2]
    obs=event['persona_observation' if persona else 'formula_observation']
    rows=args['record_observations']['named_transitions']
    if case=='no_records': del args['record_observations']
    elif case=='unlinked': del rows[-1]['trigger_hit']
    elif case=='wrong_value': obs['operands']['2:DmgCountLene']=300
    elif case=='wrong_hit': rows[-1]['trigger_hit']=hit-1
    elif case=='wrong_checkpoint': rows[-1]['after_occurrence']=hit+2
    elif case=='wrong_name': rows[0]['record_name']=rows[-1]['record_name']='DmgCount'
    elif case=='wrong_formula': obs['formula_id']=105809091
    elif case=='unconfirmed': obs['confirmed']=False
    elif case=='negative': obs['operands']['2:DmgCountLene']=-1
    elif case=='reset_nonzero': rows[-1]['after']=1
    elif case=='no_observation': del event['persona_observation' if persona else 'formula_observation']
    elif case=='stale_record': rows.insert(1,named_row(hit,'observe','300.03125','300.03125'))
    with pytest.raises(ValueError): replay_team_sequence(**args)
