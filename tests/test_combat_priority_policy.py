from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.team_priority import plan_team_priority
from test_combat_action_library import scenario, compact


def fixture():
    args=compact(scenario())
    first=args['action_library'][0]
    first['id']='first'
    second=deepcopy(first)
    second['id']='second'
    args['action_library'].append(second)
    for row in args['rounds']:
        row['action_ids']=['first','second']
    return dict(scenario=args,round_priorities=[[dict(unit_id=1,action_ids=['first','second'])] for _ in args['rounds']],once_only=[])


def test_priority_policy_replay_and_input_isolation():
    data=fixture();original=deepcopy(data)
    out=plan_team_priority(**data)
    assert out['status']=='replayed'
    assert [r['action_id'] for r in out['selected_path']]==['first','first']
    assert out['policy_expected_damage']==out['unrestricted_best_expected_damage']==Decimal(1980)
    assert out['difference_from_unrestricted_best']==0 and data==original


def test_once_only_falls_back_and_stays_consumed():
    data=fixture();data['once_only']=[dict(unit_id=1,action_ids=['first'])]
    out=plan_team_priority(**data)
    assert out['status']=='replayed'
    assert [r['action_id'] for r in out['selected_path']]==['first','second']
    assert out['decisions'][1]['candidates'][0]['status']=='once_only_used'


def test_once_only_aliases_share_group():
    data=fixture();data['once_only']=[dict(unit_id=1,action_ids=['first','second'])]
    out=plan_team_priority(**data)
    assert out['status']=='blocked' and len(out['selected_path'])==1
    assert out['policy_expected_damage'] is None


@pytest.mark.parametrize('condition,expected',[(False,'replayed'),(None,'unresolved')])
def test_blocked_fallback_but_unknown_stops(condition,expected):
    data=fixture();data['scenario']['action_library'][0]['candidate']['other_requirements_confirmed']=condition
    out=plan_team_priority(**data)
    assert out['status']==expected
    assert out['decisions'][0]['candidates'][0]['status']==('blocked' if condition is False else 'unknown')
    assert [r['action_id'] for r in out['selected_path']]==(['second','second'] if condition is False else [])


def test_shared_cooldown_blocks_both():
    data=fixture();data['scenario']['rounds'][1]['before']=[]
    out=plan_team_priority(**data)
    assert out['status']=='blocked'
    assert [r['status'] for r in out['decisions'][1]['candidates']]==['blocked','blocked']


@pytest.mark.parametrize('fault',['round_count','missing','duplicate','other_unit','group_overlap','wrong_owner','unknown_action','boolean_id'])
def test_reject_ambiguous_policy(fault):
    data=fixture();entry=data['round_priorities'][0][0]
    if fault=='round_count':data['round_priorities'].pop()
    elif fault=='missing':entry['action_ids'].pop()
    elif fault=='duplicate':entry['action_ids']=['first','first']
    elif fault=='other_unit':entry['unit_id']=2
    elif fault=='group_overlap':data['once_only']=[dict(unit_id=1,action_ids=['first','first'])]
    elif fault=='wrong_owner':data['once_only']=[dict(unit_id=2,action_ids=['first'])]
    elif fault=='unknown_action':data['once_only']=[dict(unit_id=1,action_ids=['missing'])]
    else:entry['unit_id']=True
    with pytest.raises(ValueError):plan_team_priority(**data)


def test_cli(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    p=tmp_path/'policy.json';p.write_text(json.dumps(fixture()),encoding='utf-8')
    main(['combat-team-priority-plan',str(p)])
    assert json.loads(capsys.readouterr().out)['status']=='replayed'


def test_policy_not_damage_optimizer():
    data=fixture()
    data['scenario']['action_library'][0]['events']=[]
    out=plan_team_priority(**data)
    assert out['status']=='replayed'
    assert out['policy_expected_damage']==0
    assert out['unrestricted_best_expected_damage']==Decimal(1980)
    assert out['difference_from_unrestricted_best']==Decimal(1980)


def test_actor_order_is_independent_of_template_order():
    from test_batch_search import rounds_config, round_plan
    from test_team_search import action, hit
    actions=[action('a',1,0,0,[hit(1)]),action('b',2,0,0,[hit(2)])]
    args=rounds_config(actions,[round_plan(actions,2)],units=2)
    policy=[[dict(unit_id=2,action_ids=['b']),dict(unit_id=1,action_ids=['a'])]]
    result=plan_team_priority(scenario=args,round_priorities=policy,once_only=[])
    assert result['status']=='replayed'
    assert [r['unit_id'] for r in result['selected_path']]==[2,1]


def test_invalid_branch_not_silently_skipped():
    data=fixture()
    data['scenario']['action_library'][0]['events'][0]['hit']['target_id']=1
    result=plan_team_priority(**data)
    assert result['status']=='unresolved'
    assert result['reason']=='invalid_branch' and not result['selected_path']
