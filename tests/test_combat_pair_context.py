"""Pair pre-activation context and exact independent-run dispersion."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from test_combat_observed_team import pair, report, run, sequence
from test_combat_makiatto_alva_ultimate import scenario


def ultimate(points=4, ally=3, rank=6):
    return dict(rank=6,state=dict(owner_id=2,key_ids=[921034,92103401],
        vitals=dict(point_cap=6,initial_points=ally,initial_shield=0,shield_effect_observed=False),
        events=scenario(rank,points,ally)))


def result(s):
    return report(run(s,mode='pair'))['runs'][0]


def cp(r):
    return {c['occurrence']:c for c in r['observed_context']['checkpoints']}


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[1,4,12])
@pytest.mark.parametrize('ally',[0,3,6])
def test_spend_and_gain_context(rank,points,ally):
    s=ultimate(points,ally,rank)
    original=deepcopy(s)
    r=result(s)
    hit=r['hits'][0]
    before=cp(r)[hit['pre_event_context_occurrence']]
    after=cp(r)[r['observed_context']['final_context_occurrence']]
    assert before['resources']['alva']['points']==points
    assert before['resources']['makiatto']['points']==ally
    assert after['resources']['alva']['points']==0
    assert after['resources']['makiatto']['points']==min(6,ally+int(rank>=2))
    assert before['occurrence']<hit['source_occurrence']
    if rank>=4:
        assert before['pair_effects']['recipient_frost']['amount']=='1000'
        assert after['pair_effects']['recipient_frost']['amount']=='1200'
    assert s==original


def test_delayed_receipts_reference_activation():
    r=result(pair('observed_pair_ledger'))
    a,b=r['hits']
    assert (a['source_occurrence'],a['occurrence'])==(7,8)
    assert a['pre_event_context_occurrence']==6
    assert cp(r)[6]['resources']['alva']['counters_this_turn']==0
    assert cp(r)[7]['resources']['alva']['counters_this_turn']==1
    assert b['pre_event_context_occurrence']==9
    assert cp(r)[9]['pair_effects']['recipient_frost']['amount']=='1300'
    assert cp(r)[6]['active_buffs'][0]['buffs'][0]['stacks']==2
    assert cp(r)[6]['active_buffs'][1]['buffs']==[]


def test_cohorts_split_points_not_occurrence_or_instance_id():
    a=ultimate(); b=deepcopy(a)
    for e in b['state']['events']:
        e['occurrence']+=10
        if 'instance_id' in e:
            e['instance_id']+=100
        for i in e.get('shield_instances_after',[]):
            i['instance_id']+=100
    out=report(run(a,1,mode='pair'),run(b,2,mode='pair'),run(ultimate(2),3,mode='pair'),run(ultimate(4,5),4,mode='pair'))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3],[4]]
    assert out['path_cohorts'][0]['applied_damage_dispersion']['exact_sample_variance']=='0'


def test_ice_duration_separates_pair_cohorts():
    a=pair('observed_pair_ledger'); b=deepcopy(a)
    b['state']['events'][2]['receipt']['buffs'][0]['remaining_turns']=2
    out=report(run(a,1,mode='pair'),run(b,2,mode='pair'))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1],[2]]


def test_multi_echo_uses_one_pre_event_context():
    r=result(pair('alva_echo'))
    hits=[h for h in r['hits'] if h['event']=='alva_echo_hit']
    assert len(hits)==3
    assert len({h['pre_event_context_occurrence'] for h in hits})==1
    before=cp(r)[hits[0]['pre_event_context_occurrence']]
    after=cp(r)[hits[0]['source_occurrence']]
    assert before['pair_effects']['active_thorn'] is None
    assert after['pair_effects']['active_thorn']['summon_id']==10650703
    assert before['resources']['alva']['points']!=after['resources']['alva']['points']


def test_quarantine_context():
    r=result(pair('alva_multi'))
    assert r['observed_context']==dict(available=False,full_state_confirmed=False,reason='hypothetical_replay_quarantined')
    assert not r['hits']


def test_dispersion_missing_runs():
    out=report(run(sequence(),1),run(sequence(shift=1),2),run(sequence(missing=True),3))
    d=out['path_cohorts'][0]['applied_damage_dispersion']
    assert d['complete_run_count']==2 and d['exact_sample_variance']=='25/2'
    assert report(run(sequence()))['path_cohorts'][0]['applied_damage_dispersion']['exact_sample_variance'] is None


def test_cli(capsys):
    from gfl2tool.cli import main
    main(['combat-team-damage-ledger',str(Path(__file__).resolve().parents[1]/'examples'/'pair_context_SYNTHETIC.json')])
    out=json.loads(capsys.readouterr().out)
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3]]


def test_attack_key_and_thorn_snapshots():
    r=result(pair('alva_keys'))
    hit=r['hits'][-1]
    before=cp(r)[hit['pre_event_context_occurrence']]
    assert before['resources']['alva']['attack_stacks']==3
    assert 206504 in before['resources']['alva']['key_ids']
    assert before['pair_effects']['active_thorn'] is not None
    r=result(pair('alva_thorn'))
    hit=r['hits'][-1]
    before=cp(r)[hit['pre_event_context_occurrence']]
    assert before['pair_effects']['thorn_shields'][0]['absorbed']==500
    assert before['pair_effects']['thorn_shields'][0]['remaining']==0
    assert not before['pair_effects']['thorn_shields'][0]['followup_used']
    assert cp(r)[r['observed_context']['final_context_occurrence']]['pair_effects']['thorn_shields'][0]['followup_used']


def test_unobserved_shield_and_points_are_not_zero():
    r=result(pair('observed_pair_ledger'))
    initial=cp(r)[0]
    assert initial['resources']['alva']['points'] is None
    assert initial['resources']['makiatto']['points'] is None
    assert initial['pair_effects']['recipient_frost'] is None
    assert cp(r)[6]['pair_effects']['recipient_frost']['amount']=='1000'
