from copy import deepcopy
import json
import pytest

from gfl2tool.services.doll_combat.team_account_policy import plan_account_loadout_directives, plan_account_directives
from gfl2tool.services.doll_combat.team_account import prepare_account_round_input
from gfl2tool.services.doll_combat.dummy_validation import compare_dummy_runs
from test_observed_search import account_panel_input, account_input
from test_team_account import equipped


def inputs(panel=False):
    b,account = account_panel_input() if panel else account_input()
    session = account.pop('panel_session',None)
    did = account['doll_ids'][0]
    a = account['rounds'][0]['actions'][0]
    sid = a['candidate']['skill_id']
    b.rows['doll_progress.csv'][0].update(skill_present='1',skill_submode_raw='3',skill_mode_raw='259',
        skill_active_variant_position='1',skill_active_entry_count='1')
    b.rows['doll_skills.csv'] = [dict(doll_id=str(did),position='1',skill_id=str(sid),parameter_raw='40202')]
    bindings = [[dict(unit_id=1,mode='timeline',submode_raw=3,confirmed=True,
                      positions=[dict(position=1,skill_id=sid,parameter_raw=40202,choice=a['id'])])]]
    protocol=dict(stage='SYNTHETIC',game_build='SYNTHETIC',setup_label='fixed',turns=1,mode='auto',
                  damage_scope='engine_hits',coverage_confirmed=True)
    return b,dict(account=account,round_bindings=bindings,once_only=[],protocol=protocol),session


@pytest.mark.parametrize('panel',[False,True])
def test_prepared_policy_and_dummy_match(panel):
    b,data,session=inputs(panel)
    before=deepcopy((b.rows,data,session))
    out=plan_account_loadout_directives(b,**data,panel_session=session)
    prepared=prepare_account_round_input(b,**data['account'],panel_session=session)
    assert out['result']==plan_account_directives(b,scenario=prepared['scenario'],round_bindings=data['round_bindings'],once_only=[])
    assert out['panel_coverage']==prepared['panel_coverage']
    assert out['dummy_status']=='prepared_selected_path'
    dummy=out['dummy_validation']
    assert dummy['path']==out['result']['selected_path']
    assert dummy['path_engine_delta']==out['result']['policy_expected_damage']
    assert dummy['scenario']['events'][0]['event']=='team_key_loadout'
    assert (b.rows,data,session)==before
    if panel:
        assert out['panel_coverage'][0]['panel']==dict(attack='228.766',crit_rate='34.5',crit_damage='154.5')
        assert next(e['hit']['panel'] for e in dummy['scenario']['events'] if e['event']=='confirmed_hit')==out['panel_coverage'][0]['panel']
    expected=dummy['plan']['predicted_expected']
    result=compare_dummy_runs(protocol=dummy['protocol'],scenario=dummy['scenario'],plan_token=dummy['plan']['plan_token'],
        runs=[dict(run_id=i,same_setup=True,completed=True,turns=1,damage=int(expected)+i-2,path_matches=True) for i in range(1,4)])
    assert result['statistics']['mean']==int(expected)


@pytest.mark.parametrize('confirmed,status',[(False,'blocked'),(None,'unresolved')])
def test_no_dummy_for_incomplete_policy(confirmed,status):
    b,data,_=inputs()
    data['account']['rounds'][0]['actions'][0]['candidate']['other_requirements_confirmed']=confirmed
    out=plan_account_loadout_directives(b,**data)
    assert out['result']['status']==status
    assert out['dummy_status']=='policy_incomplete' and out['dummy_validation'] is None


@pytest.mark.parametrize('fault',['rank','keys','archive','overlap','override','equipment','phenomenon','raw','protocol','turns','injected_session','members'])
def test_fail_closed(fault):
    b,data,session=inputs(True)
    a=data['account']
    if fault=='rank':b.rows['dolls.csv'][0]['rank']=''
    elif fault=='keys':b.rows['doll_key_values.csv'].pop()
    elif fault=='archive':b.archive_sha256='other'
    elif fault=='overlap':a['confirmed_account_panel_no_overlap']=False
    elif fault=='override':a['events'].append(dict(event='team_key_loadout',occurrence=102,unit_id=1,key_ids=[]))
    elif fault=='equipment':a['confirm_equipment']=[1051]
    elif fault=='phenomenon':a['confirm_phenomena']=[1051]
    elif fault=='raw':data['round_bindings'][0][0]['positions'][0]['parameter_raw']=0
    elif fault=='protocol':data['protocol']['mode']='unknown'
    elif fault=='turns':data['protocol']['turns']=2
    elif fault=='injected_session':a['panel_session']=session
    else:a['members']=[]
    with pytest.raises(ValueError):plan_account_loadout_directives(b,**data,panel_session=session)


def test_optional_equipment_and_phenomena():
    b,data,_=inputs()
    actual,_=equipped()
    actual.rows['doll_skills.csv']=b.rows['doll_skills.csv']
    actual.rows['doll_progress.csv'][0].update({k:v for k,v in b.rows['doll_progress.csv'][0].items() if k.startswith('skill_')})
    data['account'].update(confirm_equipment=[1051],confirm_phenomena=[1051])
    data.pop('protocol')
    out=plan_account_loadout_directives(actual,**data)
    assert out['registration_count']==3
    assert out['loadout_coverage'][0]['equipment_registered'] and out['loadout_coverage'][0]['phenomenon_registered']
    assert out['dummy_status']=='not_requested'


def test_cli(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    from gfl2tool.services import account_reference_bridge
    b,data,session=inputs(True)
    p=tmp_path/'scenario.json';p.write_text(json.dumps(data),encoding='utf-8')
    monkeypatch.setattr(account_reference_bridge,'read_application_session',lambda path,include_bundle:(session,b))
    main(['combat-team-account-loadout-directives',str(p),'--bundle',str(tmp_path/'account.zip')])
    out=json.loads(capsys.readouterr().out)
    assert out['dummy_status']=='prepared_selected_path'


@pytest.mark.parametrize('condition',[True,False,None])
def test_selected_replay_prunes_unrelated_paths(condition):
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_combat_priority_policy import fixture
    scenario=fixture()['scenario']
    scenario['action_library'][1]['candidate']['other_requirements_confirmed']=condition
    path=[dict(turn=i,unit_id=1,action_id='second') for i in (1,2)]
    full=search_team_rounds(**scenario,selected_path=path)
    pruned=search_team_rounds(**scenario,selected_path=path,selected_path_only=True)
    assert full['selected_path']==pruned['selected_path']
    assert pruned['search_scope']=='selected_path_only'
    assert pruned['visited_nodes']<full['visited_nodes']
    assert pruned['replay_calls']<=full['replay_calls']
    assert pruned['ranked_orders']<=1


@pytest.mark.parametrize('extra',[dict(selected_path_only=True),dict(selected_path_only=1)])
def test_selected_only_requires_explicit_path(extra):
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_combat_priority_policy import fixture
    with pytest.raises(ValueError):search_team_rounds(**fixture()['scenario'],**extra)
