"""Resource and buff checkpoints follow the validated common replay clock."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from test_combat_observed_team import run, report, pair, sequence
from test_team_sequence import (REV, SEQUENCE_MODEL, MEMBERS, INITIAL,
                                     turn, event, regular, buff, support, action, attack)
from test_team_resources import init, receipt
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence


def scenario(events, initial=INITIAL):
    return dict(members=deepcopy(MEMBERS), model=SEQUENCE_MODEL,
                tololo_initial=deepcopy(initial), events=events)


def checkpoints(r):
    return {c['occurrence']:c for c in r['observed_context']['checkpoints']}


def test_context_clock():
    s=scenario([init(1,1,[(10410701,2)]),turn(2),buff(3,2),regular(4),support(5,4),
                action(6),attack(7),event(8,'confirmed_duration_tick',recipient_id=2,buff_id=201103),
                receipt(9,1,'confirmed_external_gain',points=1),turn(10,2),
                event(11,'confirmed_duration_tick',recipient_id=2,buff_id=201103),regular(12)])
    saved=deepcopy(s)
    r=report(run(s))['runs'][0]; c=checkpoints(r)
    assert s==saved
    assert c[0]['resources']['tololo'][3]['points']==0
    assert c[1]['resources']['general'][1]['points']==3
    assert c[1]['resources']['general'][1]['cooldowns']==[dict(skill_id=10410701,remaining=2)]
    assert c[3]['active_buffs'][0]['remaining_confirmed_ticks']==2
    assert c[3]['active_buffs'][0]['source_unit_id']==1
    assert c[5]['resources']['qiongjiu'][2]['used']==1
    assert c[7]['resources']['tololo'][3]['points']==3
    assert c[8]['active_buffs'][0]['remaining_confirmed_ticks']==1
    assert c[9]['resources']['general'][1]['points']==4
    assert c[10]['resources']['qiongjiu'][2]['used']==0
    assert c[10]['active_buffs'][0]['remaining_confirmed_ticks']==1
    assert c[10]['resources']['general'][1]['cooldowns']==[dict(skill_id=10410701,remaining=2)]
    assert c[11]['active_buffs']==[]
    assert [h['pre_event_context_occurrence'] for h in r['hits']]==[3,3,5,11]
    assert not r['observed_context']['full_state_confirmed']
    assert not r['observed_context']['automatic_tick']
    assert 'observed_resource_clock' not in replay_team_sequence(revision=REV,**s)


@pytest.mark.parametrize('points',[0,1,3,6])
@pytest.mark.parametrize('cooldown',[0,1,4])
@pytest.mark.parametrize('ticks',[0,1,2])
def test_distinct_context_cohorts(points,cooldown,ticks):
    def make(p,cd,t):
        es=[init(1,1,[(10410701,cd)],points=p),turn(2)]
        if t:
            es.append(buff(3,2)|dict(remaining_confirmed_ticks=t))
        es.append(regular(4))
        return scenario(es)
    out=report(run(make(points,cooldown,ticks),1),run(make(points,cooldown,ticks),2),
               run(make((points+1)%7,cooldown,ticks),3),run(make(points,cooldown+1,ticks),4),
               run(make(points,cooldown,(ticks+1)%3),5))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3],[4],[5]]
    assert all(g['pre_event_context_compared'] and not g['same_battle_conditions_confirmed'] for g in out['path_cohorts'])
    assert len({r['hits'][0]['exact_expected_damage'] for r in out['runs']})==1


def test_event_number_not_context_identity():
    a=scenario([init(1,1),turn(2),buff(3,2),regular(4)])
    b=scenario([init(11,1),turn(12),buff(13,2),regular(14)])
    out=report(run(a,1),run(b,2))
    assert out['path_cohorts'][0]['run_ids']==[1,2]
    assert [r['hits'][0]['pre_event_context_occurrence'] for r in out['runs']]==[3,13]


def test_context_availability_and_quarantine():
    out=report(run(pair('observed_pair_ledger'),mode='pair'),run(sequence(),2),
               run(pair('alva_multi'),3,mode='pair'))
    assert out['quarantined_run_ids']==[3]
    assert [g['pre_event_context_compared'] for g in out['path_cohorts']]==[True,True]
    assert out['runs'][0]['observed_context']['available']
    assert not out['runs'][2]['observed_context']['available']
    assert 'pre_event_context_unavailable' not in out['runs'][0]['coverage_flags']
    assert 'pre_event_context_unavailable' in out['runs'][2]['coverage_flags']


def test_context_cli(capsys):
    from gfl2tool.cli import main
    path=Path(__file__).resolve().parents[1]/'examples'/'observed_context_SYNTHETIC.json'
    main(['combat-team-damage-ledger',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3]]
    assert out['path_cohorts'][0]['applied_damage']['exact_mean']=='1005/2'
