from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
import json

import pytest

from gfl2tool.services.combat_skill_coefficient_catalog import SKILL_COEFFICIENTS
from gfl2tool.services.combat_skill_coefficients import (coefficient_reference, inspect_skill_coefficients,
                                                         current_skill_coefficients)
from gfl2tool.services.combat_scenarios import compare_combat_scenarios
from gfl2tool.services.combat_effect_rules import REFERENCE_SHA256, compare_effect_scenarios
from gfl2tool.services.combat_plan_review import compare_plan_review
from gfl2tool.services.combat_plan_candidates import compare_plan_candidates, SCHEMA
from test_combat_scenarios import panel, group
from test_combat_effect_rules import context
from test_combat_keys import make_review

REVISION='1216453'
ID=next(i for i,v in SKILL_COEFFICIENTS.items() if v[0]==1200)


def selected(hit, skill_id=ID):
    return {k:v for k,v in hit.items() if k!='skill_multiplier'}|{'skill_coefficient_id':skill_id}


def test_catalog_count_and_explicit_numeric_candidate():
    assert len(SKILL_COEFFICIENTS)==1039
    r=coefficient_reference(ID)
    assert r['attack_percent']==120 and r['multiplier']==Decimal('1.2')
    assert coefficient_reference(999999999)['multiplier'] is None
    assert inspect_skill_coefficients(revision=REVISION,skill_ids=[ID])['references']==[r]


@pytest.mark.parametrize('bad',[True,0,-1,'123'])
def test_invalid_skill_id(bad):
    with pytest.raises(ValueError):coefficient_reference(bad)


def test_selected_coefficient_exact_matches_manual():
    g=group(target_defense=100,skill_multiplier=Decimal('1.2'),count=3)
    a=compare_combat_scenarios(panel(100,100),panel(120,50),[g])
    b=compare_combat_scenarios(panel(100,100),panel(120,50),[selected(g)])
    assert a['expected_total']==b['expected_total']
    assert b['groups'][0]['skill_coefficient_reference']['skill_id']==ID


def test_selected_coefficient_and_key_gear_comparison():
    g=selected(group(target_defense=0,before_context=context(),after_context=context(5100011)))
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[g])
    assert r['expected_total']=={'before':120,'after':138}
    assert r['groups'][0]['skill_coefficient_reference']['attack_percent']==120


@pytest.mark.parametrize('bad',['unknown','both','override','bool'])
def test_bad_coefficient_inputs(bad):
    g=selected(group())
    if bad=='unknown':g['skill_coefficient_id']=999999999
    if bad=='both':g['skill_multiplier']=1
    if bad=='override':g['after']['skill_multiplier']=1
    if bad=='bool':g['skill_coefficient_id']=True
    with pytest.raises(ValueError):compare_combat_scenarios(panel(),panel(),[g])


def test_plan_preserves_coefficient_trace_and_candidate_identity():
    data=make_review()
    data['scenarios'][0]['members']['1'][0]=selected(data['scenarios'][0]['members']['1'][0])
    r=compare_plan_review(**data)
    assert r['scenarios'][0]['members']['1']['skill_coefficient_references'][0]['skill_id']==ID
    other=deepcopy(data)
    other['scenarios'][0]['members']['1'][0]=selected(other['scenarios'][0]['members']['1'][0],next(i for i,v in SKILL_COEFFICIENTS.items() if i!=ID and v[0]==1200))
    with pytest.raises(ValueError):compare_plan_candidates(schema=SCHEMA,candidates=[{'name':'a','review':data},{'name':'b','review':other}])


def test_observed_skill_entries_preserve_repetition_and_unknown_rank():
    rows={'dolls.csv':[{'doll_id':'1001','rank':''}],'doll_skills.csv':[{'doll_id':'1001','position':str(i),'skill_id':str(ID)} for i in (1,2)],'additional_doll_skills.csv':[{'doll_id':'1075','variant_position':'2','position':'1','skill_id':str(ID)}]}
    b=SimpleNamespace(manifest={'reference_data':{'sha256':REFERENCE_SHA256}},rows=rows)
    r=current_skill_coefficients(b,revision=REVISION,doll_ids=[1001,1008,1075])['dolls']
    assert r['1001']['rank'] is None and len(r['1001']['observed_tactic_entries'])==2
    assert r['1008']['status']=='unobserved_tactics'
    assert r['1075']['observed_tactic_entries'][0]['variant_position']==2


def test_cli_coefficient_lookup(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'coefficient.json'
    path.write_text(json.dumps({'revision':REVISION,'skill_ids':[ID]}),encoding='utf-8')
    main(['combat-skill-coefficients',str(path)])
    assert json.loads(capsys.readouterr().out)['references'][0]['multiplier']=='1.2'
