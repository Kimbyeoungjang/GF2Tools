from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
import json

import pytest

from gfl2tool.services.combat_key_catalog import KEY_CATALOG
from gfl2tool.services.combat_key_capture import current_key_projection
from gfl2tool.services.combat_key_effects import (REVISION, key_effect_rules, key_confirmation_template,
    resolve_key_effects, validate_key_comparison, unmodeled_key_ids)
from gfl2tool.services.combat_key_events import key_event_rules, replay_key_events
from gfl2tool.services.combat_effect_rules import compare_effect_scenarios, REFERENCE_SHA256
from gfl2tool.services.combat_plan_review import scenario_template, compare_plan_review
from gfl2tool.services.combat_plan_candidates import compare_plan_candidates, SCHEMA
from test_combat_scenarios import panel, group
from test_combat_effect_rules import context


def confirmations(ids, **changes):
    return {key:False for key in key_confirmation_template(ids)} | changes


def resolved(ids, values, **kwargs):
    return resolve_key_effects(revision=REVISION,key_ids=ids,confirmations=values,**kwargs)


def test_catalog_and_rule_coverage():
    assert len(KEY_CATALOG)==684
    assert sum(row[0]==5 for row in KEY_CATALOG.values())==7
    assert len(key_effect_rules())==149
    assert sum(len(rows) for rows in key_effect_rules().values())==161
    assert len(key_event_rules())==41
    assert all(KEY_CATALOG[k][1] for k in key_effect_rules() | key_event_rules())
    assert KEY_CATALOG[92103401][-1]==921034


@pytest.mark.parametrize('key,prop,amount,channel',[(901027,10270907,7,'outround_dam'),(901055,105509071,10,'crit_rate'),(203702,103709051,30,'defense_ignore'),(203406,103409061,10,'attack_buff'),(205806,10580906,5,'crit_mult'),(200906,100909041,20,'heal_auxiliary')])
def test_explicit_property_amount(key,prop,amount,channel):
    row=resolved([key],{f'{key}:{prop}':True})['effects'][0]
    assert row['percent']==amount and row['channel']==channel and row['active']
    assert not resolved([key],{f'{key}:{prop}':False})['effects'][0]['active']


@pytest.mark.parametrize('count',[0,1,2])
def test_confirmed_stack_boundaries(count):
    r=resolved([901042],{'901042:10420919':count})['effects'][0]
    assert r['percent']==5*count


@pytest.mark.parametrize('value',[True,-1,3,'2',None])
def test_stack_bad(value):
    with pytest.raises(ValueError):resolved([901042],{'901042:10420919':value})


@pytest.mark.parametrize('ids',[[901027,901027],[203702,205806],[901027,901021,901022,901025],[9999],[True],[10000]])
def test_bad_loadout(ids):
    with pytest.raises(ValueError):key_confirmation_template(ids)


def test_no_skill_duplicates_preserve_cardinality():
    assert key_confirmation_template([91030,91030])=={}
    assert unmodeled_key_ids([91030,91030])==[91030,91030]
    with pytest.raises(ValueError):validate_key_comparison([91030],[91030,91030])


def test_missing_extra_unmodeled_changes_fail_closed():
    with pytest.raises(ValueError):resolved([901027],{})
    with pytest.raises(ValueError):resolved([901027],{'901027:10270907':1})
    with pytest.raises(ValueError):resolved([901027],{'901027:10270907':False,'extra':False})
    with pytest.raises(ValueError):validate_key_comparison([921015],[])
    with pytest.raises(ValueError):validate_key_comparison([203702],[205806])
    assert validate_key_comparison([901027],[901035]) is None


def test_area_additional_and_penetration_branch():
    for kid,a,b,amount in [(901083,108309071,10830907,10),(921015,101509084,101509082,30)]:
        with pytest.raises(ValueError):resolved([kid],{f'{kid}:{a}':False,f'{kid}:{b}':True})
        r=resolved([kid],{f'{kid}:{a}':True,f'{kid}:{b}':True})
        assert sum(x['percent'] for x in r['effects'])==amount


@pytest.mark.parametrize('key,buff,state',[(901027,10270907,{'out_of_turn':False}),(901023,102309071,{'element':'physical'}),(901073,107309071,{'melee':False}),(901068,106809071,{'damage_kind':'single'}),(921021,102109082,{'element':'ice'})])
def test_hit_context_conflict(key,buff,state):
    with pytest.raises(ValueError):resolved([key],{f'{key}:{buff}':1 if key==921021 else True},hit_state=state)


def test_key_and_weapon_penetration_same_additive_channel():
    c=context(5105836,active_attack=True,ally_same_penetration_effect=False)
    a=c|{'key_ids':[203702],'key_confirmations':{'203702:103709051':True}}
    b=c|{'key_ids':[203702],'key_confirmations':{'203702:103709051':False}}
    g=group(target_defense=100,before_context=b,after_context=a)
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[g])
    assert r['effect_trace'][0]['before']['assumed_defense_ignore_percent']==40
    assert r['effect_trace'][0]['after']['assumed_defense_ignore_percent']==70
    assert r['expected_total']=={'before':Decimal(63),'after':Decimal(77)}


def test_key_does_not_apply_panel_property_or_healing():
    c=context()
    a=c|{'key_ids':[200906,901027],'key_confirmations':{'200906:100909041':True,'901027:10270907':False}}
    g=group(target_defense=0,before_context=a,after_context=a)
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[g])
    assert r['expected_total']=={'before':100,'after':100}
    assert not r['effect_trace'][0]['before']['key_effects']['effects'][0]['included_in_hit']


def make_review(after=901035, active=True):
    before=901027
    members={'1':{'before':panel(100,0),'after':panel(100,0),'equipment':{side:{'weapon_skill_id':0,'set_skill_id':0} for side in ('before','after')},'key_ids':{'before':[before],'after':[after]}}}
    data=scenario_template(members)
    row=group(target_defense=0,before_state=context(out_of_turn=True)['state'],after_state=context(out_of_turn=True)['state'],
        before_key_confirmations={'901027:10270907':True},after_key_confirmations={key:active for key in key_confirmation_template([after])})
    data['scenarios']=[{'name':'one','members':{'1':[row]}}]
    return data


def test_plan_and_candidate_comparison():
    data=make_review();original=deepcopy(data)
    r=compare_plan_review(**data)
    assert data==original and r['key_comparison_included']
    assert r['scenarios'][0]['expected_total']=={'before':107,'after':110}
    assert r['scenarios'][0]['members']['1']['key_effects'][0]['after']['effects'][0]['percent']==10
    other=make_review(after=901051)
    r=compare_plan_candidates(schema=SCHEMA,candidates=[{'name':'a','review':data},{'name':'b','review':other}])
    assert r['unique_research_choice']=='b'
    other['scenarios'][0]['members']['1'][0]['before_key_confirmations']['901027:10270907']=False
    with pytest.raises(ValueError):compare_plan_candidates(schema=SCHEMA,candidates=[{'name':'a','review':data},{'name':'b','review':other}])


def test_template_does_not_assume_confirmation():
    data=scenario_template(make_review()['members'])
    assert data['scenarios'][0]['members']['1'][0]['before_key_confirmations']=={'901027:10270907':None}
    with pytest.raises(ValueError):compare_plan_review(**data)


def test_key_events_explicit_and_duplicate_protection():
    event={'event':'confirmed_battle_start_gain','key_id':202105}
    assert replay_key_events(revision=REVISION,key_ids=[202105],events=[event])['nominal_remolding_points']==3
    assert replay_key_events(revision=REVISION,key_ids=[202105],events=[])['nominal_remolding_points']==0
    for ids,events in [([],[event]),([202105],[event,event]),([202105],[event|{'event':'automatic'}])]:
        with pytest.raises(ValueError):replay_key_events(revision=REVISION,key_ids=ids,events=events)


def bundle():
    rows=[]
    for kind,vals in [('fixed_keys',['202105','0','0']),('common_keys',['91030','91030','0']),('common_uids',['111','222','']),('bond_keys',['0']),('bond_uids',['']),('expansion_keys',['0'])]:
        rows.extend({'doll_id':'1021','kind':kind,'position':str(i),'value':v} for i,v in enumerate(vals,1))
    return SimpleNamespace(manifest={'reference_data':{'sha256':REFERENCE_SHA256}},rows={'common_keys.csv':[{'uid':u,'key_id':'91030','key_type':'2'} for u in ('111','222')],'doll_key_values.csv':rows})


def test_current_projection_and_duplicate_static_models():
    b=bundle();original=deepcopy(b.rows)
    r=current_key_projection(b,revision=REVISION,doll_ids=[1021,1022])
    assert b.rows==original
    assert r['dolls']['1021']['complete_observed_key_ids']==[202105,91030,91030]
    assert r['dolls']['1022']['complete_observed_key_ids'] is None
    assert r['dolls']['1021']['slots'][0]['effect_status']=='event_reviewed'
    assert '111' not in json.dumps(r) and '222' not in json.dumps(r)


def test_current_projection_rejects_uid_mismatch():
    b=bundle();b.rows['common_keys.csv'][0]['key_id']='91031'
    r=current_key_projection(b,revision=REVISION,doll_ids=[1021])['dolls']['1021']
    assert r['complete_observed_key_ids'] is None
    assert r['missing_or_unresolved_slots']==1


def test_cli_readonly(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'key.json'
    path.write_text(json.dumps({'revision':REVISION,'key_ids':[901027],'confirmations':{'901027:10270907':True}}),encoding='utf-8')
    main(['combat-key-effects',str(path)])
    assert json.loads(capsys.readouterr().out)['effects'][0]['percent']=='7'
