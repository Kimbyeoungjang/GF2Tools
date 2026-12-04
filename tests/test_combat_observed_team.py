"""Common observed team reporting, independent run clocks and exact losses."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.team_observed import replay_observed_team_ledger
from test_team_sequence import REV, SEQUENCE_MODEL, turn, event, regular, action, attack
from test_combat_buff_chain_transitions import example, observation, enemy, numbered, init, events, ally, m


def sequence(size=5, offered=True, missing=False, shift=0):
    members=[dict(unit_id=i,doll_id=d,rank=r) for i,(d,r) in enumerate(
        [(1041,0),(1027,0),(1025,2),(1052,0),(1047,0)][:size],1)]
    es=[turn(),event(2,'enemy_state_start',target_id=9,max_hp=100000,hp=100000,shield=0)]
    for u in range(1,size+1):
        n=len(es)+1
        if u==3:
            es.append(action(n));n+=1
            es.append(attack(n))
        else:
            es.append(regular(n,u=u,sid=members[u-1]['doll_id']*10000+101))
        if not (missing and u==size):
            es.append(event(n+1,'enemy_hit_observed',target_id=9,trigger_hit=n,hp_lost=100+shift,shield_consumed=0,
                            **({'damage_offered':100+shift} if offered else {})))
    return dict(members=members,model=SEQUENCE_MODEL,tololo_initial=[dict(unit_id=3,initial_points=0,initial_stacks=0)],events=es)


def run(scenario, rid=1, cohort=1, mode='sequence'):
    return dict(run_id=rid,cohort_id=cohort,mode=mode,scenario=scenario)


def report(*runs):
    return replay_observed_team_ledger(revision=REV,observed_team=dict(runs=list(runs)))


@pytest.mark.parametrize('size',[3,4,5])
@pytest.mark.parametrize('offered',[True,False])
@pytest.mark.parametrize('missing',[True,False])
def test_team_members(size,offered,missing):
    s=sequence(size,offered,missing);saved=deepcopy(s)
    out=report(run(s)); r=out['runs'][0]; group=r['total']
    assert s==saved and len(r['members'])==size and len(r['hits'])==size
    assert group['hits']['applied_damage']['known_count']==size-int(missing)
    assert group['applied_damage_including_transitions']['exact_known_subtotal']==str(100*(size-int(missing)))
    assert group['applied_damage_including_transitions']['exact_all_recorded']==(None if missing else str(100*size))
    c=group['expectation_comparison']
    assert c['matched_count']==(size-int(missing) if offered else 0)
    assert not c['formula_accuracy_confirmed'] and not out['damage_scoring']
    assert r['by_unit'][3]['hits']['applied_damage']['exact_all_recorded']==('100' if size>3 or not missing else None)


def test_repeat_mean_and_path_isolation():
    out=report(run(sequence(5),1),run(sequence(5,shift=1),2),run(sequence(5,missing=True),3),
               run(sequence(4),4),run(sequence(5),5,2))
    groups=out['path_cohorts'];assert len(groups)==3
    g=groups[0]; assert g['run_ids']==[1,2,3]
    assert g['applied_damage']==dict(complete_run_count=2,missing_run_count=1,exact_mean='1005/2',exact_min='500',exact_max='505')
    assert g['by_unit'][1]['exact_mean']=='301/3'
    assert not g['same_battle_conditions_confirmed']
    assert [r['run_ids'] for r in groups[1:]]==[[4],[5]]


def pair(name):
    data=json.loads((Path(__file__).resolve().parents[1]/'examples'/f'{name}_SYNTHETIC.json').read_text(encoding='utf-8'))
    if 'observed_pair' in data: return data['observed_pair']
    state=data['state'];return dict(rank=data['rank'],state=state['runs'][0]['state'] if 'runs' in state else state)


def test_pair_and_quarantine():
    out=report(run(pair('observed_pair_ledger'),mode='pair'),run(sequence(),2),run(pair('alva_multi'),3,mode='pair'))
    assert out['quarantined_run_ids']==[3] and len(out['path_cohorts'])==2
    a,b,c=out['runs'];assert a['total']['applied_damage_including_transitions']['exact_all_recorded']=='1500'
    assert a['total']['expectation_comparison']['matched_count']==0
    assert b['total']['expectation_comparison']['matched_count']==5
    assert c['hits']==[] and c['total']['applied_damage_including_transitions']['exact_all_recorded'] is None
    assert c['enemy_survival_states']==c['ally_survival_by_unit']=={}


def test_non_hit_chain_damage():
    did,rank,bid,cmd,path=example(1)
    es=numbered(init(1,2,[(10210701,3)]),events()[0],enemy(),ally(1,2),*path,observation(bid,cmd))
    s=dict(members=[m(1,did,rank),m(2,1021)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    r=report(run(s))['runs'][0]
    assert r['hits']==[] and len(r['non_hit_damage'])==1
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='543/4'
    assert not r['non_hit_damage'][0]['direct_hit_confirmed']


def test_survival_and_support():
    from test_team_survival import MS, grant, heal, damage
    s=dict(members=MS,model=SEQUENCE_MODEL,tololo_initial=[],events=[turn(),ally(2,2),grant(),damage(),heal()])
    r=report(run(s))['runs'][0]
    a=r['ally_survival_by_unit'][2]
    assert a['exact_known_hp_lost']=='700' and a['exact_known_shield_lost']=='1000'
    assert len(r['support_observations']['heals'])==len(r['support_observations']['shields'])==1
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] is None


@pytest.mark.parametrize('bad',[[],[{}],[dict(run_id=True,cohort_id=1,mode='sequence',scenario={})],
    [dict(run_id=1,cohort_id=0,mode='sequence',scenario={})], [dict(run_id=1,cohort_id=1,mode='other',scenario={})]])
def test_bad_runs(bad):
    with pytest.raises(ValueError): replay_observed_team_ledger(revision=REV,observed_team=dict(runs=bad))


def test_duplicate_runs():
    with pytest.raises(ValueError): report(run(sequence()),run(sequence()))


def test_cli(capsys):
    from gfl2tool.cli import main
    path=Path(__file__).resolve().parents[1]/'examples'/'observed_team_SYNTHETIC.json'
    main(['combat-team-damage-ledger',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['model']=='observed_team_common' and len(out['runs'])==3


@pytest.mark.parametrize('offered,expected_delta', [('1500','620'),('1000','120'),('1234.125','2833/8')])
def test_capped_damage_expectation_comparison(offered,expected_delta):
    from test_combat_dummy_validation import fixture
    args=fixture([turn(),event(2,'enemy_state_start',target_id=9,hp=1000,max_hp=1000,shield=0),regular(3),
                  event(4,'enemy_hit_observed',target_id=9,trigger_hit=3,hp_lost=1000,shield_consumed=0,damage_offered=offered)])['scenario']
    args.pop('revision')
    r=report(run(args))['runs'][0]
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1000'
    assert r['total']['expectation_comparison']['exact_matched_offered_minus_expected']==expected_delta
    assert r['hits'][0]['exact_normal_hit']=='800' and r['hits'][0]['exact_critical_hit']=='1200'


def test_summon_missing_model_not_zero():
    from test_observed_summon_callbacks import PAPA, LOTTA, spawn, attack as summon_attack
    es=[turn(),event(2,'enemy_state_start',target_id=99,hp=10000,max_hp=10000,shield=100),spawn(3),summon_attack(4),
        event(5,'enemy_hit_observed',target_id=99,trigger_hit=4,hp_lost='100.25',shield_consumed='12.5',damage_offered='112.75')]
    r=report(run(dict(members=[PAPA,LOTTA],model=SEQUENCE_MODEL,tololo_initial=[],events=es)))['runs'][0]
    assert r['hits'][0]['kind']=='summon' and r['hits'][0]['unit_id']==1
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='451/4'
    assert r['total']['expectation_comparison']['matched_count']==0
    assert r['total']['expectation_comparison']['missing_expected_count']==1


def test_pending_excluded_from_cohort():
    s=sequence(3)
    s['events']=[turn(),action(2)]
    out=report(run(s))
    assert out['pending_run_ids']==[1] and out['path_cohorts']==[]
    assert 'pending_followup' in out['runs'][0]['coverage_flags']
