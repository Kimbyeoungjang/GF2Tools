from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.combat_plan_review import compare_plan_review, reviewed_plan_members, scenario_template
from test_combat_scenarios import group, panel
from test_combat_effect_rules import state


def make_review():
    eq = {'before': {'weapon_skill_id': 5100011, 'set_skill_id': 0}, 'after': {'weapon_skill_id': 0, 'set_skill_id': 0}}
    members = {'1': dict(before=panel(100,0),after=panel(110,0),equipment=eq),
               '2': dict(before=panel(100,0),after=panel(150,0),equipment={side:dict(weapon_skill_id=0,set_skill_id=0) for side in ('before','after')})}
    data = scenario_template(members)
    for name,hp in [('full',1000),('injured',500)]:
        hits={pos:[group(target_defense=0,before_state=state(hp_permille=hp),after_state=state(hp_permille=hp))] for pos in members}
        if name=='full':
            data['scenarios']=[]
        data['scenarios'].append(dict(name=name,members=hits))
    return data


def test_complete_plan_does_not_hide_individual_regression():
    data=make_review(); original=deepcopy(data)
    out=compare_plan_review(**data)
    assert out['regression_count']==1
    assert not out['all_members_non_decreasing'] and out['any_improvement']
    assert out['member_scenario_comparisons']==4
    assert out['scenarios'][0]['declining_positions']==['1']
    assert out['scenarios'][0]['expected_total']=={'before':Decimal(215),'after':Decimal(260)}
    assert out['scenarios'][0]['difference']==45
    assert out['scenarios'][1]['difference']==60
    assert data==original


def test_template_fails_until_explicit_inputs_are_filled():
    data=scenario_template(make_review()['members'])
    with pytest.raises(ValueError):compare_plan_review(**data)


@pytest.mark.parametrize('change',['missing_member','duplicate_name','override','missing_state','bad_revision','unknown_gear','extra_field','bad_panel'])
def test_invalid_review_rejected(change):
    data=make_review(); row=data['scenarios'][0]['members']['1'][0]
    if change=='missing_member':data['scenarios'][0]['members'].pop('2')
    if change=='duplicate_name':data['scenarios'][1]['name']='full'
    if change=='override':row['after_context']={}
    if change=='missing_state':row['after_state'].pop('hp_permille')
    if change=='bad_revision':data['revision']='invalid'
    if change=='unknown_gear':data['members']['1']['equipment']['after']['weapon_skill_id']=999999
    if change=='extra_field':row['mystery']=1
    if change=='bad_panel':data['members']['1']['before']['attack']=-1
    with pytest.raises(ValueError):compare_plan_review(**data)


def test_preview_extraction_requires_every_member_and_uses_fixed_ids():
    members=make_review()['members']
    preview={'names':{'1':'A','2':'B'},'panel_details':{pos:{side:row[side] for side in ('before','after')} for pos,row in members.items()},'reviewed_effect_selection':{pos:row['equipment'] for pos,row in members.items()}}
    assert reviewed_plan_members(preview)==members
    preview['names']['3']='C'
    with pytest.raises(ValueError):reviewed_plan_members(preview)


def test_cli_review(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    path=tmp_path/'review.json'
    path.write_text(json.dumps(make_review()),encoding='utf-8')
    main(['combat-plan-review',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['regression_count']==1
