from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
import pytest

from gfl2tool.services.doll_combat.team_account_policy import plan_account_directives
from test_combat_priority_policy import fixture
from test_combat_timeline_policy import target_scenario, targets


def inputs(mode='timeline', targeted=False):
    data = target_scenario(targets('lowest_hp')) if targeted else fixture()
    scenario = data['scenario']
    sid = (scenario['rounds'][0]['actions'][0] if targeted else scenario['action_library'][0])['candidate']['skill_id']
    submode = 3 if mode == 'timeline' else 2
    did = scenario['members'][0]['doll_id']
    raw = 16817418
    rows = {'dolls.csv': [dict(doll_id=str(did), rank='0', rank_reference_status='catalog_consistent')],
            'doll_progress.csv': [dict(doll_id=str(did), skill_present='1', skill_submode_raw=str(submode),
                skill_mode_raw=str(256+submode), skill_active_variant_position='2', skill_active_entry_count='2')],
            'doll_skills.csv': [dict(doll_id=str(did), position=str(i), skill_id=str(sid), parameter_raw=str(raw if i==1 else 40202)) for i in (1,2)]}
    def bind(i, choice):
        return dict(position=i, skill_id=sid, parameter_raw=raw if i==1 else 40202, choice=choice)
    bindings = [[dict(unit_id=1, mode=mode, submode_raw=submode, confirmed=True,
        positions=([bind(1, targets('lowest_hp'))] if targeted else
                   [bind(j, 'first' if j==1 else 'second') for j in ((1,2) if mode=='priority' else (i,))]))]
        for i in range(1,len(scenario['rounds'])+1)]
    return SimpleNamespace(rows=rows), dict(scenario=scenario, round_bindings=bindings, once_only=[])


def test_repeated_skill_positions_preserved():
    bundle, data=inputs()
    before=deepcopy((bundle.rows,data))
    out=plan_account_directives(bundle,**data)
    assert out['status']=='replayed'
    assert [r['action_id'] for r in out['selected_path']]==['first','second']
    trace=[r['slots'][0] for r in out['account_directive_bindings']]
    assert [r['position'] for r in trace]==[1,2]
    assert trace[0]['skill_id']==trace[1]['skill_id']
    assert [r['once_flag_candidate'] for r in trace]==[1,0]
    assert out['policy_expected_damage']==Decimal(1980)
    assert (bundle.rows,data)==before


def test_priority_uses_confirmed_once_group_not_raw_bit():
    bundle,data=inputs('priority')
    assert [r['action_id'] for r in plan_account_directives(bundle,**data)['selected_path']]==['first','first']
    data['once_only']=[dict(unit_id=1,action_ids=['first'])]
    assert [r['action_id'] for r in plan_account_directives(bundle,**data)['selected_path']]==['first','second']


def test_target_group_uses_fresh_state():
    bundle,data=inputs(targeted=True)
    assert plan_account_directives(bundle,**data)['selected_path'][0]['action_id']=='a'


@pytest.mark.parametrize('fault',['position','skill','raw','boolean_raw','unconfirmed','rank','mode','submode','missing','count','duplicate','wrong_action','wrong_actual','repeat','owner','no_variant','absent'])
def test_reject_inconsistent_binding(fault):
    bundle,data=inputs()
    entry=data['round_bindings'][0][0]
    slot=entry['positions'][0]
    p=bundle.rows['doll_progress.csv'][0]
    if fault=='position':slot['position']=2
    elif fault=='skill':slot['skill_id']+=1
    elif fault=='raw':slot['parameter_raw']=0
    elif fault=='boolean_raw':slot['parameter_raw']=True
    elif fault=='unconfirmed':entry['confirmed']=False
    elif fault=='rank':bundle.rows['dolls.csv'][0]['rank']='1'
    elif fault=='mode':entry['mode']='priority'
    elif fault=='submode':entry['submode_raw']=2
    elif fault=='missing':bundle.rows['doll_skills.csv'].pop()
    elif fault=='count':p['skill_active_entry_count']='3'
    elif fault=='duplicate':bundle.rows['doll_skills.csv'].append(deepcopy(bundle.rows['doll_skills.csv'][0]))
    elif fault=='wrong_action':slot['choice']='unknown'
    elif fault=='wrong_actual':data['scenario']['action_library'][0]['candidate']['skill_id']+=1
    elif fault=='repeat':data['round_bindings'][1][0]['positions'][0]['position']=1
    elif fault=='owner':entry['unit_id']=2
    elif fault=='no_variant':p['skill_active_variant_position']=''
    else:p['skill_present']='0'
    with pytest.raises(ValueError):plan_account_directives(bundle,**data)


def test_cli_uses_account_reference_bridge(tmp_path,monkeypatch,capsys):
    import json
    from gfl2tool.cli import main
    from gfl2tool.services import account_reference_bridge
    bundle,data=inputs()
    path=tmp_path/'input.json'
    path.write_text(json.dumps(data),encoding='utf-8')
    def reader(p, *, include_bundle):
        assert p==tmp_path/'account.zip' and include_bundle
        return None,bundle
    monkeypatch.setattr(account_reference_bridge,'read_application_session',reader)
    main(['combat-team-account-directives',str(path),'--bundle',str(tmp_path/'account.zip')])
    assert json.loads(capsys.readouterr().out)['status']=='replayed'


def test_inspection_preserves_positions_and_does_not_infer_rank():
    from gfl2tool.services.doll_combat.team_account_policy import inspect_account_directives
    bundle, _ = inputs()
    rows = inspect_account_directives(bundle)['entries']
    assert [r['position'] for r in rows] == [1, 2]
    assert {r['compatibility'] for r in rows} == {'reviewed_general_cast'}
    bundle.rows['dolls.csv'][0]['rank_reference_status'] = 'unconfirmed'
    assert {r['compatibility'] for r in inspect_account_directives(bundle)['entries']} == {'rank_unobserved'}
