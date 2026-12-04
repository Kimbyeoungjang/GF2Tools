"""Observed team aggregation never promotes a partial replay into a forecast."""
from copy import deepcopy
import json
from pathlib import Path
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.team_observed_pair import replay_observed_pair_ledger
from test_combat_makiatto_targets import mixed
from test_combat_makiatto_sequence import scenario, ev


def report(state, rank=6):
    return replay_observed_pair_ledger(revision='1216453', observed_pair=dict(rank=rank, state=state))


def state_for(events):
    return dict(owner_id=2, key_ids=[921034,92103401], events=events)


def example(name):
    raw=json.loads((Path(__file__).resolve().parents[1]/'examples'/f'{name}_SYNTHETIC.json').read_text(encoding='utf-8'))
    state=raw['state']
    return report(state['runs'][0]['state'] if 'runs' in state else state,raw['rank'])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('provider_rank',range(7))
@pytest.mark.parametrize('remaining',[0,200])
def test_team_attribution(rank,provider_rank,remaining):
    state=state_for(mixed(rank,provider_rank,remaining))
    original=deepcopy(state)
    out=report(state,rank)
    assert state==original
    assert len(out['hits'])==2
    assert out['total']['applied_damage']['exact_all_recorded']=='1500'
    assert out['total']['hp_lost']['exact_all_recorded']=='1300'
    assert out['total']['shield_consumed']['exact_all_recorded']=='200'
    assert out['by_unit'][1]['applied_damage']['exact_all_recorded']=='600'
    assert out['by_unit'][2]['applied_damage']['exact_all_recorded']=='900'
    assert out['total']==out['by_turn'][1]==out['by_target'][91]
    assert out['total']['continuity_count']==2
    assert len(out['shield_conversion_observations'])==1
    assert Fraction(out['shield_support_by_recipient'][2]['exact_observed_shield_gain'])>0
    assert not out['full_battle_confirmed'] and not out['damage_scoring']
    assert out['enemy_survival_states'][91]['hp']==remaining


def test_missing_and_pending_are_not_zero():
    out=report(state_for(scenario(4)),4)
    assert len(out['hits'])==2
    assert out['total']['unconfirmed_count']==1
    assert out['total']['applied_damage']['known_count']==0
    assert out['total']['applied_damage']['exact_known_subtotal'] is None
    assert out['total']['applied_damage']['exact_all_recorded'] is None
    assert 'missing_applied_damage' in out['coverage_flags']


def test_miss_known_zero_and_unobserved_offered():
    es=scenario(4,nested=False)[:6]
    es[-1]['hit_observed']=False
    es.append(ev(7,'enemy_action_end',action_id=1,outcome='executed'))
    out=report(state_for(es),4)
    assert out['total']['missed_count']==1
    assert out['total']['applied_damage']['exact_all_recorded']=='0'
    assert out['total']['offered_damage']['exact_all_recorded'] is None


@pytest.mark.parametrize('name,expected,offered',[('makiatto_damage_chain','200',None),('pro','600','650'),
    ('alva_thorn','700','800'),('alva_ultimate_bridge','600','1000'),('alva_echo','2400','4000')])
def test_existing_examples(name,expected,offered):
    out=example(name)
    assert out['total']['applied_damage']['exact_all_recorded']==expected
    assert out['total']['offered_damage']['exact_all_recorded']==offered
    if name=='alva_thorn':
        assert len(out['thorn_conversion_observations'])==1
        assert out['total']['recorded_hit_count']==2
        assert 'thorn_final_formula_unconfirmed' in out['coverage_flags']
    if name=='alva_echo':
        assert len(out['hits'])==4
        echo=[r for r in out['hits'] if r['event']=='alva_echo_hit']
        assert len({r['occurrence'] for r in echo})==1
        assert {r['hit_index'] for r in echo}=={1,2,3}
    if name=='alva_ultimate_bridge':
        assert len(out['shield_conversion_observations'])==2
        assert out['resource_by_unit']=={1:0,2:4}


def test_quarantine_hypothetical():
    out=example('alva_multi')
    assert out['hypothetical_replay'] and out['hits']==[]
    assert out['total']['applied_damage']['exact_all_recorded'] is None
    assert out['excluded_hypothetical_total']['applied_damage']['exact_all_recorded']=='1800'
    assert len(out['excluded_hypothetical_hits'])==3
    assert out['enemy_survival_states']==out['resource_by_unit']==out['ally_survival_by_unit']=={}


def test_survival_and_interruption():
    out=example('ally_survival')
    assert out['total']['recorded_hit_count']==0
    assert out['ally_survival_by_unit'][2]['exact_known_applied_damage']=='1100'
    assert out['ally_survival_by_unit'][1]['exact_known_applied_damage']=='1300'
    assert out['ally_hit_resolutions'][0]['observed']==4
    partial=example('action_interruption')
    assert partial['ally_hit_resolutions'][0]['unexecuted']==4


def test_open_replay_and_bad_revision_rejected():
    with pytest.raises(ValueError): report(state_for(scenario(4)[:5]),4)
    with pytest.raises(ValueError): replay_observed_pair_ledger(revision='bad',observed_pair=dict(rank=4,state=state_for(scenario(4))))


def test_cli_dispatch(capsys):
    from gfl2tool.cli import main
    src=Path(__file__).resolve().parents[1]/'examples'/'observed_pair_ledger_SYNTHETIC.json'
    main(['combat-team-damage-ledger',str(src)])
    out=json.loads(capsys.readouterr().out)
    assert out['model']=='observed_makiatto_alva_pair'
    assert out['total']['applied_damage']['exact_all_recorded']=='1500'
