from copy import deepcopy
from decimal import Decimal
import pytest

from gfl2tool.services.doll_combat.team_priority import plan_team_timeline
from test_combat_priority_policy import fixture
from test_team_search import action, hit
from test_batch_search import rounds_config, round_plan, tick


def timeline():
    data=fixture()
    data.pop('round_priorities')
    data['round_slots']=[[dict(unit_id=1,choices=['first'])],[dict(unit_id=1,choices=['second'])]]
    return data


def test_chronology_is_not_optimizer_or_priority_cycle():
    data=timeline(); saved=deepcopy(data)
    out=plan_team_timeline(**data)
    assert out['status']=='replayed'
    assert [p['action_id'] for p in out['selected_path']]==['first','second']
    assert data==saved and out['policy_expected_damage']==Decimal(1980)


def test_no_implicit_fallback_to_unlisted_action():
    data=timeline()
    data['scenario']['action_library'][0]['candidate']['other_requirements_confirmed']=False
    out=plan_team_timeline(**data)
    assert out['status']=='blocked' and not out['selected_path']
    assert out['unrestricted_ranked_orders']>0
    data['round_slots'][0][0]['choices'].append('second')
    assert plan_team_timeline(**data)['status']=='replayed'


def test_repeat_position_is_distinct_but_once_group_persists():
    data=timeline()
    data['round_slots'][1][0]['choices']=['first','second']
    data['once_only']=[dict(unit_id=1,action_ids=['first'])]
    assert [p['action_id'] for p in plan_team_timeline(**data)['selected_path']]==['first','second']


def targets(criterion='lowest_hp',values=(None,None),eligible=(True,True),complete=True):
    return dict(criterion=criterion,complete=complete,targets=[dict(action_id=aid,target_id=t,eligible=e,value=v)
            for aid,t,e,v in zip(('a','b'),(99,100),eligible,values)])


def enemy(n,target,hp,maximum):
    return dict(event='enemy_state_start',occurrence=n,target_id=target,hp=hp,max_hp=maximum,shield=0)


def target_scenario(group=None,*,two_rounds=False,hps=(400,600),maxima=(500,1000),observed=False):
    a=action('a',1,0,1,[hit(1,target=99)])
    b=action('b',1,0,1,[hit(1,target=100)])
    if observed:
        a['events'][0]['hit_observations']=[dict(event='enemy_hit_observed',target_id=99,hp_lost=300,shield_consumed=0)]
    plans=[round_plan([a,b])]
    if two_rounds:plans.append(round_plan([a,b],before=[tick()]))
    args=rounds_config([a,b],plans)
    args['events'] += [enemy(3,99,hps[0],maxima[0]),enemy(4,100,hps[1],maxima[1])]
    return dict(scenario=args,round_slots=[[dict(unit_id=1,choices=[deepcopy(group or targets())])] for _ in plans],once_only=[])


@pytest.mark.parametrize('criterion,values,winner',[
    ('lowest_hp',(None,None),'a'),('highest_hp',(None,None),'b'),
    ('lowest_hp_ratio',(None,None),'b'),('highest_hp_ratio',(None,None),'a'),
    ('nearest',('0.10000001','0.10000002'),'a'),('farthest',(2,3),'b'),
    *[(name,(False,True),'b') for name in ('element_match','weakness_match','has_buff','no_buff','has_debuff','no_debuff')],
])
def test_confirmed_target_conditions(criterion,values,winner):
    data=target_scenario(targets(criterion,values)); saved=deepcopy(data)
    out=plan_team_timeline(**data)
    assert out['status']=='replayed' and out['selected_path'][0]['action_id']==winner
    assert data==saved


@pytest.mark.parametrize('criterion,values,eligible,complete,reason',[
    ('default',(None,None),(True,True),True,'target_tie'),
    ('nearest',(2,2),(True,True),True,'target_tie'),
    ('has_buff',(False,False),(True,True),True,'target_tie'),
    ('weakness_match',(True,None),(True,True),True,'target_evidence_incomplete'),
    ('lowest_hp',(None,None),(True,None),True,'target_evidence_incomplete'),
    ('lowest_hp',(None,None),(True,False),False,'target_evidence_incomplete'),
    ('lowest_hp',(None,None),(True,False),None,'target_evidence_incomplete'),
])
def test_uncertainty_does_not_fallback(criterion,values,eligible,complete,reason):
    data=target_scenario(targets(criterion,values,eligible,complete))
    out=plan_team_timeline(**data)
    assert out['status']=='unresolved' and out['reason']==reason and out['policy_expected_damage'] is None


def test_no_eligible_target_and_single_default():
    data=target_scenario(targets('default',eligible=(False,False)))
    assert plan_team_timeline(**data)['status']=='blocked'
    data=target_scenario(targets('default',eligible=(False,True)))
    assert plan_team_timeline(**data)['selected_path'][0]['action_id']=='b'


def test_hp_tie_exact_ratio():
    data=target_scenario(targets('lowest_hp_ratio'),hps=(1,2),maxima=(3,6))
    assert plan_team_timeline(**data)['reason']=='target_tie'


def test_stale_hp_does_not_reuse_previous_observation():
    data=target_scenario(two_rounds=True)
    out=plan_team_timeline(**data)
    assert out['reason']=='target_evidence_incomplete'
    assert [p['action_id'] for p in out['selected_path']]==['a']


def test_hp_updated_by_previous_observed_hit():
    data=target_scenario(targets('highest_hp'),two_rounds=True,observed=True,hps=(700,600),maxima=(1000,1000))
    out=plan_team_timeline(**data)
    assert out['status']=='replayed' and [p['action_id'] for p in out['selected_path']]==['a','b']
    assert out['decisions'][1]['candidates'][0]['target_selection']['evidence'][0]['hp']==400


@pytest.mark.parametrize('fault',['duplicate_target','wrong_target','wrong_action','unknown_criterion','bad_complete','bad_eligible','negative_distance','bad_match','hp_value','mixed_once','repeated_choice','empty','wrong_owner','different_skill','multiple_hits'])
def test_reject_bad_target_policy(fault):
    data=target_scenario(); entry=data['round_slots'][0][0];group=entry['choices'][0];rows=group['targets']
    if fault=='duplicate_target':rows[1]['target_id']=99
    elif fault=='wrong_target':rows[0]['target_id']=101
    elif fault=='wrong_action':rows[0]['action_id']='missing'
    elif fault=='unknown_criterion':group['criterion']='random'
    elif fault=='bad_complete':group['complete']=1
    elif fault=='bad_eligible':rows[0]['eligible']=1
    elif fault=='negative_distance':group['criterion']='nearest';rows[0]['value']=-1
    elif fault=='bad_match':group['criterion']='has_buff';rows[0]['value']=1
    elif fault=='hp_value':rows[0]['value']=400
    elif fault=='mixed_once':data['once_only']=[dict(unit_id=1,action_ids=['a'])]
    elif fault=='repeated_choice':entry['choices'].append('a')
    elif fault=='empty':entry['choices']=[]
    elif fault=='wrong_owner':entry['unit_id']=2
    elif fault=='different_skill':data['scenario']['rounds'][0]['actions'][1]['candidate']['skill_id']=10210101
    else:data['scenario']['rounds'][0]['actions'][0]['events'].append(hit(1,target=99))
    with pytest.raises(ValueError):plan_team_timeline(**data)


def test_cli(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    p=tmp_path/'timeline.json';p.write_text(json.dumps(target_scenario()),encoding='utf-8')
    main(['combat-team-timeline-plan',str(p)])
    assert json.loads(capsys.readouterr().out)['selected_path'][0]['action_id']=='a'


def test_defeated_target_claim_rejected_not_fallback():
    data=target_scenario(two_rounds=True,observed=True,hps=(300,600),maxima=(1000,1000))
    out=plan_team_timeline(**data)
    assert out['reason']=='target_already_defeated' and len(out['selected_path'])==1
    data['round_slots'][1][0]['choices'][0]['targets'][0]['eligible']=False
    assert [p['action_id'] for p in plan_team_timeline(**data)['selected_path']]==['a','b']


def test_distance_exact_beyond_decimal_context():
    data=target_scenario(targets('nearest',('1.00000000000000000000000000000001','1.00000000000000000000000000000002')))
    assert plan_team_timeline(**data)['selected_path'][0]['action_id']=='a'


def test_target_once_group_consumed_before_unknown_target_selection():
    data=target_scenario(two_rounds=True)
    data['once_only']=[dict(unit_id=1,action_ids=['a','b'])]
    out=plan_team_timeline(**data)
    assert out['status']=='blocked' and out['decisions'][1]['candidates'][0]['status']=='once_only_used'


def test_target_selection_after_other_actor_current_turn():
    a=action('a',1,0,1,[hit(1,target=99)])
    b=action('b',1,0,1,[hit(1,target=100)])
    c=action('c',2,0,1,[hit(2,target=99)])
    c['events'][0]['hit_observations']=[dict(event='enemy_hit_observed',target_id=99,hp_lost=300,shield_consumed=0)]
    args=rounds_config([a,b,c],[round_plan([a,b,c],2)],units=2)
    args['events'] += [enemy(4,99,700,1000),enemy(5,100,600,1000)]
    data=dict(scenario=args,round_slots=[[dict(unit_id=2,choices=['c']),dict(unit_id=1,choices=[targets('highest_hp')])]],once_only=[])
    out=plan_team_timeline(**data)
    assert out['status']=='replayed' and [p['action_id'] for p in out['selected_path']]==['c','b']


def test_explicit_fallback_after_no_eligible_target():
    data=target_scenario(targets(eligible=(False,False)))
    fallback=action('fallback',1,0,1,[hit(1,target=101)])
    data['scenario']['rounds'][0]['actions'].append(fallback)
    data['round_slots'][0][0]['choices'].append('fallback')
    out=plan_team_timeline(**data)
    assert out['status']=='replayed' and out['selected_path'][0]['action_id']=='fallback'
    assert out['decisions'][0]['candidates'][0]['target_selection']['reason']=='no_eligible_target'


def test_selected_blocked_target_does_not_retarget_implicitly():
    data=target_scenario()
    data['scenario']['rounds'][0]['actions'][0]['candidate']['other_requirements_confirmed']=False
    out=plan_team_timeline(**data)
    assert out['status']=='blocked' and not out['selected_path']
    assert out['decisions'][0]['candidates'][-1]['action_id']=='a'
    assert out['unrestricted_ranked_orders']==1


def test_timeline_path_can_be_selected_for_dummy_validation():
    from gfl2tool.services.doll_combat.dummy_validation import select_dummy_path
    from test_combat_dummy_validation import fixture as dummy_fixture
    data=timeline()
    out=plan_team_timeline(**data)
    result=select_dummy_path(scenario=data['scenario'],path=out['selected_path'],protocol=dummy_fixture(turns=2)['protocol'])
    assert result['path']==out['selected_path'] and result['path_engine_delta']==out['policy_expected_damage']
