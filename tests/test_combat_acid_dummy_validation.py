"""Conditional acid-policy counter delta comparison; never infer game AI."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan, compare_acid_dummy_runs
from test_combat_acid_action_matrix_dynamic import config, condition
from test_combat_acid_action_matrix_order_policy import setup_policy, B, ULT
from test_combat_acid_action_matrix_retarget import share
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_vitals import state


def inputs(hp=1000, **opts):
    protocol=dict(stage='dummy',game_build='test',setup_label='local',turns=1,mode='manual_replay',damage_scope='predicted_damage',coverage_confirmed=True)
    protocol.update(opts)
    policy=setup_policy()
    scenario=dict(config=config([condition(1,attack=100,critical=None,rate=25),condition(2,attack=100)],critical_branching=share(64),skill_policy=policy),
        states={1:state(hp,0)},alternatives=[dict(pair_id=1)],timelines={1:[_hit(ULT,cid=1,action=2),_hit(B,cid=2,action=3)]},
        checkpoint=(1,1),future_actions={1:[dict(turn=1,action_index=2,doll_id=1052,skill_id=ULT,kind='primary'),dict(turn=1,action_index=3,doll_id=1051,skill_id=B,kind='primary')]},compare_intermediate=False,chain_rank=0)
    return protocol,scenario


def model(plan):
    return next(m for m in plan['pairs'][0]['models'] if m['model']=='additive_floor' and m['break_timing']=='immediate_zero')


def csv(*rows):
    return ('run_id,same_setup,completed,turns,damage,path_matches\n'+'\n'.join(rows)+'\n').encode()


def compare(p,s,*rows):
    plan=prepare_acid_dummy_plan(protocol=p,scenario=s)
    return compare_acid_dummy_runs(protocol=p,scenario=s,plan_token=plan['plan_token'],raw_csv=csv(*rows))


def test_distribution_and_no_mutation():
    p,s=inputs()
    before=deepcopy((p,s))
    plan=prepare_acid_dummy_plan(protocol=p,scenario=s)
    m=model(plan)
    assert m['complete'] and m['expected']=='485/2'
    assert m['outcomes']==[dict(damage=230,probability='3/4'),dict(damage=280,probability='1/4')]
    assert m['variance']=='1875/4'
    assert sum(Fraction(r['probability']) for r in m['outcomes'])==1
    assert (p,s)==before and not plan['optimizer_changed']
    assert plan['start_checkpoint']==[1,1]


def test_exact_comparison_and_diagnostic():
    p,s=inputs()
    m=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    a,b=[r['damage'] for r in m['outcomes']]
    result=compare(p,s,f'1,true,true,1,{a},true',f'2,true,true,1,{b},true','3,true,true,1,999,true','4,false,false,0,,')
    m=model(result)
    assert m['outside_conditional_support_run_ids']==[3]
    assert Fraction(result['observed']['mean'])==Fraction(a+b+999,3)
    assert Fraction(m['observed_minus_predicted'])==Fraction(a+b+999,3)-Fraction(m['expected'])
    assert result['attempt_count']==4 and len(result['excluded_attempts'])==1


@pytest.mark.parametrize('opts',[dict(mode='auto'),dict(coverage_confirmed=False)])
def test_no_diagnostic_for_unconfirmed_scope_or_auto(opts):
    p,s=inputs(**opts)
    r=compare(p,s,'1,true,true,1,999,true')
    assert r['status']=='descriptive_only' and model(r)['outside_conditional_support_run_ids'] is None


def test_unknown_path_not_used_for_support():
    p,s=inputs()
    r=compare(p,s,'1,true,true,1,999,','2,true,true,1,998,false')
    assert model(r)['checked_count']==0 and r['observed']['count']==2


def test_hp_loss_scope_differs_from_damage():
    p,s=inputs(hp=180)
    raw=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    p['damage_scope']='effective_hp_loss'
    effective=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    assert effective['maximum']<=180 and Fraction(raw['expected'])>Fraction(effective['expected'])


def test_incomplete_no_numeric_prediction():
    p,s=inputs()
    s['config']['conditions'].pop()
    m=model(compare(p,s,'1,true,true,1,100,true'))
    assert not m['complete'] and m['expected'] is None and m['observed_minus_predicted'] is None


@pytest.mark.parametrize('change',['turn','truncated','duplicate','checkpoint','no_branch','late_hit','missing_timeline'])
def test_invalid_window(change):
    p,s=inputs()
    if change=='turn': p['turns']=2
    elif change=='truncated': s['config']['max_actions']=1
    elif change=='duplicate': s['future_actions'][1][1]['action_index']=2
    elif change=='checkpoint': s['checkpoint']=(1,2)
    elif change=='late_hit': s['timelines'][1].append(_hit(B,cid=3,action=4))
    elif change=='missing_timeline': s['timelines']={}
    else: del s['config']['critical_branching']
    with pytest.raises(ValueError): prepare_acid_dummy_plan(protocol=p,scenario=s)


def test_token_mismatch():
    p,s=inputs()
    token=prepare_acid_dummy_plan(protocol=p,scenario=s)['plan_token']
    p['setup_label']='changed'
    with pytest.raises(ValueError,match='토큰'):
        compare_acid_dummy_runs(protocol=p,scenario=s,plan_token=token,raw_csv=csv('1,true,true,1,100,true'))


@pytest.mark.parametrize('rows',[('1,true,true,1,100,true','1,true,true,1,100,true'),('1,false,true,1,100,true',),('1,true,true,1,,true',),('1,true,true,1,1000000000001,true',)])
def test_invalid_runs(rows):
    p,s=inputs()
    with pytest.raises(ValueError): compare(p,s,*rows)


def test_fixed_uncertain_critical_rejected():
    p,s=inputs()
    s['config']['conditions'][0]['critical']=True
    with pytest.raises(ValueError,match='치명타 고정'):
        prepare_acid_dummy_plan(protocol=p,scenario=s)


def test_cli_round_trip(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    p,s=inputs()
    payload=dict(protocol=p,scenario=s)
    source=tmp_path/'plan.json'
    source.write_text(json.dumps(payload),encoding='utf-8')
    main(['combat-acid-dummy-plan',str(source)])
    plan=json.loads(capsys.readouterr().out)
    payload['plan_token']=plan['plan_token']
    source.write_text(json.dumps(payload),encoding='utf-8')
    observations=tmp_path/'runs.csv'
    observations.write_bytes(csv('1,true,true,1,230,true','2,true,true,1,280,true'))
    main(['combat-acid-dummy-compare',str(source),'--runs-csv',str(observations)])
    result=json.loads(capsys.readouterr().out)
    assert result['observed']['mean']=='255'
    assert model(result)['observed_minus_predicted']=='25/2'
