"""Account slot auto binding: never infer variant, target, or readiness."""
from copy import deepcopy
from types import SimpleNamespace
import json
import pytest

from gfl2tool.services.doll_combat.team_account_policy import plan_account_directives, plan_account_loadout_directives
from gfl2tool.services.doll_combat.team_round_search import expand_action_library
from test_combat_account_directives import inputs
from test_combat_account_loadout_directives import inputs as loadout_inputs
from test_combat_variant_casts import CASES, stream
from test_combat_resource_variant_outcome import SPRING, variant_stream
from test_batch_search import single, round_plan
from test_combat_timeline_policy import targets


def auto(data, *, explicit=False):
    result = deepcopy(data)
    result['round_orders'] = []
    for turn in result.pop('round_bindings'):
        entries = []
        for entry in turn:
            positions = entry.pop('positions')
            if explicit:
                entry['slot_choices'] = [dict(position=p['position'], choice=p['choice']) for p in positions]
            entries.append(entry)
        result['round_orders'].append(entries)
    return result


def equivalent(manual, automatic):
    assert automatic.pop('account_binding_scope').startswith('Unique exact skill matches')
    assert manual == automatic


@pytest.mark.parametrize('compact',[True,False])
def test_repeated_timeline_unique_candidates(compact):
    b, data = inputs()
    s = data['scenario']
    s['rounds'][0]['action_ids'] = ['first']
    s['rounds'][1]['action_ids'] = ['second']
    if not compact:
        s['rounds'] = expand_action_library(s['rounds'],s.pop('action_library'))
    new = auto(data)
    before = deepcopy((b.rows,new))
    result = plan_account_directives(b,**new)
    assert result['status']=='replayed'
    assert [r['slots'][0]['position'] for r in result['account_directive_bindings']]==[1,2]
    equivalent(plan_account_directives(b,**data),result)
    assert (b.rows,new)==before


@pytest.mark.parametrize('mode,targeted',[('timeline',False),('priority',False),('timeline',True)])
def test_ambiguity_requires_explicit_override(mode,targeted):
    b,data=inputs(mode,targeted)
    with pytest.raises(ValueError,match='명시 선택 필요'):
        plan_account_directives(b,**auto(data))
    equivalent(plan_account_directives(b,**data),plan_account_directives(b,**auto(data,explicit=True)))


@pytest.mark.parametrize('fault',['none','both','count','unconfirmed','rank','submode','mode','position','duplicate_override','wrong_action','wrong_owner','wrong_skill','missing_slot','no_match','duplicate_action','raw_in_override','repeat_exhausted','invalid_overrides','bool_pos'])
def test_reject_invalid_auto(fault):
    b,data=inputs()
    data=auto(data,explicit=True)
    e=data['round_orders'][0][0]
    p=b.rows['doll_progress.csv'][0]
    if fault=='none':data.pop('round_orders')
    elif fault=='both':data['round_bindings']=[]
    elif fault=='count':data['round_orders'].pop()
    elif fault=='unconfirmed':e['confirmed']=1
    elif fault=='rank':b.rows['dolls.csv'][0]['rank']='1'
    elif fault=='submode':e['submode_raw']=2
    elif fault=='mode':e['mode']='priority'
    elif fault=='position':e['slot_choices'][0]['position']=2
    elif fault=='duplicate_override':e['slot_choices']*=2
    elif fault=='wrong_action':e['slot_choices'][0]['choice']='missing'
    elif fault=='wrong_owner':e['unit_id']=2
    elif fault=='wrong_skill':b.rows['doll_skills.csv'][0]['skill_id']='1'
    elif fault=='missing_slot':b.rows['doll_skills.csv'].pop()
    elif fault=='no_match':
        e.pop('slot_choices');b.rows['doll_skills.csv'][0]['skill_id']='1'
    elif fault=='duplicate_action':data['scenario']['action_library'].append(deepcopy(data['scenario']['action_library'][0]))
    elif fault=='raw_in_override':e['slot_choices'][0]['parameter_raw']=40202
    elif fault=='repeat_exhausted':
        b.rows['doll_skills.csv'].pop();p['skill_active_entry_count']='1';data['round_orders'][1][0].pop('slot_choices')
    elif fault=='invalid_overrides':e['slot_choices']={}
    else:e['slot_choices'][0]['position']=True
    with pytest.raises(ValueError):plan_account_directives(b,**data)


def single_slot(args,did,rank,sid):
    a=args.pop('actions')[0];args.pop('action_count')
    args['rounds']=[round_plan([a])]
    rows={'dolls.csv':[dict(doll_id=str(did),rank=str(rank),rank_reference_status='catalog_consistent')],
          'doll_progress.csv':[dict(doll_id=str(did),skill_present='1',skill_submode_raw='3',skill_mode_raw='259',skill_active_variant_position='1',skill_active_entry_count='1')],
          'doll_skills.csv':[dict(doll_id=str(did),position='1',skill_id=str(sid),parameter_raw='40202')]}
    order=dict(unit_id=1,mode='timeline',submode_raw=3,confirmed=True)
    data=dict(scenario=args,round_orders=[[order]],once_only=[])
    return SimpleNamespace(rows=rows),data


@pytest.mark.parametrize('did,rank,record,source,variant,raw_before,raw_after',CASES)
def test_exact_replacement_not_shared_slot(did,rank,record,source,variant,raw_before,raw_after):
    es=stream(did,rank,record,source,variant)
    args=single(did,rank,source,[dict(event='confirmed_hit',hit=es[3]['hit']),dict(event='team_resource_cast_hits')])
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    b,data=single_slot(args,did,rank,variant)
    result=plan_account_directives(b,**data)
    assert result['status']=='replayed'
    assert result['account_directive_bindings'][0]['slots'][0]['skill_id']==variant
    b.rows['doll_skills.csv'][0]['skill_id']=str(source)
    with pytest.raises(ValueError,match='명시 선택 필요'):plan_account_directives(b,**data)


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
def test_resource_only_replacement(did,rank,sid,amount):
    es=variant_stream(rank,sid)
    args=single(did,rank,sid,[dict(event='team_resource_cast_gain_command',command_index=1,activation_observed=True)])
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    # Use the exact existing reviewed command event, not a new opcode guess.
    args['actions'][0]['events'][0]['event']=es[-1]['event']
    args['events'][0]=es[0]
    b,data=single_slot(args,did,rank,sid+10)
    result=plan_account_directives(b,**data)
    assert result['status']=='replayed' and result['policy_expected_damage']==0


@pytest.mark.parametrize('panel',[True,False])
def test_account_loadout_equivalence(panel):
    b,data,session=loadout_inputs(panel)
    expected=plan_account_loadout_directives(b,**data,panel_session=session)
    result=plan_account_loadout_directives(b,**auto(data),panel_session=session)
    equivalent(expected['result'],result.pop('result'))
    expected.pop('result')
    assert expected==result


@pytest.mark.parametrize('condition,status',[(False,'blocked'),(None,'unresolved')])
def test_automatic_binding_does_not_confirm_readiness(condition,status):
    b,data,session=loadout_inputs()
    data['account']['rounds'][0]['actions'][0]['candidate']['other_requirements_confirmed']=condition
    result=plan_account_loadout_directives(b,**auto(data),panel_session=session)
    assert result['result']['status']==status
    assert result['dummy_status']=='policy_incomplete'


@pytest.mark.parametrize('loadout',[False,True])
def test_cli_auto(tmp_path,monkeypatch,capsys,loadout):
    from gfl2tool.cli import main
    from gfl2tool.services import account_reference_bridge
    if loadout:
        b,data,session=loadout_inputs(True)
    else:
        b,data=inputs();session=None
    p=tmp_path/'auto.json';p.write_text(json.dumps(auto(data,explicit=not loadout)),encoding='utf-8')
    monkeypatch.setattr(account_reference_bridge,'read_application_session',lambda path,include_bundle:(session,b))
    main(['combat-team-account-loadout-directives' if loadout else 'combat-team-account-directives',str(p),'--bundle',str(tmp_path/'account.zip')])
    result=json.loads(capsys.readouterr().out)
    assert (result['result'] if loadout else result)['status']=='replayed'


@pytest.mark.parametrize('blocked',[False,True,None])
def test_distinct_priority_skills(blocked):
    from test_batch_search import cast_action
    from test_team_resources import init,h
    did,rank,sid=1001,0,10010101
    second=10010501
    args=single(did,rank,sid,[dict(event='confirmed_hit',hit=h(1,1,sid,rank)['hit'])])
    a=args['actions'][0]
    a['candidate']['other_requirements_confirmed']=None if blocked is None else not blocked
    b_action=cast_action(second,[dict(event='confirmed_hit',hit=h(1,1,second,rank)['hit'])],name='second')
    args['events'][0]=init(1,1,[(sid,0),(second,0)],points=4)
    b,data=single_slot(args,did,rank,sid)
    b.rows['doll_progress.csv'][0].update(skill_mode_raw='258',skill_submode_raw='2',skill_active_entry_count='2')
    b.rows['doll_skills.csv'].append(dict(doll_id=str(did),position='2',skill_id=str(second),parameter_raw='40202'))
    data['scenario']['rounds'][0]['actions'].append(b_action)
    data['round_orders'][0][0].update(mode='priority',submode_raw=2)
    out=plan_account_directives(b,**data)
    assert out['status']==('unresolved' if blocked is None else 'replayed')
    assert [r['action_id'] for r in out['selected_path']]==([] if blocked is None else ['second' if blocked else a['id']])
    assert [r['skill_id'] for r in out['account_directive_bindings'][0]['slots']]==[sid,second]


@pytest.mark.parametrize('did',[1025,1027,1058])
@pytest.mark.parametrize('rank',range(7))
def test_dedicated_exact_skill(did,rank):
    from test_batch_search import tololo_config,rounds_config
    from test_team_survival import m,start,e
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    from gfl2tool.services.doll_combat.registry import BY_DOLL
    if did==1025:
        args=tololo_config(rank,6)
        a=args['rounds'][0]['actions'][0]
        sid=a['tololo_attacks'][0]['hit']['selection']['skill_id']
    else:
        kind='qiongjiu_ultimate' if did==1027 else 'lainie_summon'
        allowed=BY_DOLL[did].SUPPORT_REPLAY['ultimate_ids'] if did==1027 else BY_DOLL[did].SUMMON_REPLAY
        sid=next(r['skill_id'] for r in _rank_catalog()[0][did,rank] if r['skill_id'] in allowed)
        a=dict(id='dedicated',unit_id=1,dedicated=dict(event=kind,skill_id=sid,other_requirements_confirmed=True))
        if did==1027:a['dedicated']['full_potential']=True
        args=rounds_config([a],[round_plan([a])]);args.update(members=[m(1,did,rank)],events=[start()])
        if did==1058:args['events'].append(e(2,'lainie_state_start',unit_id=1,initial_points=0,point_cap=6,initial_summon_present=False))
    args.pop('rounds');args.update(actions=[a],action_count=1)
    b,data=single_slot(args,did,rank,sid)
    out=plan_account_directives(b,**data)
    assert out['status']=='replayed'
    assert out['account_directive_bindings'][0]['slots'][0]['skill_id']==sid
    assert out['selected_path'][0]['action_id']==a['id']


def test_two_unit_order_and_same_skill_owner_check():
    from test_batch_search import cast_action,rounds_config
    from test_team_survival import m,start
    from test_team_resources import init,h
    a=cast_action(10010101,[dict(event='confirmed_hit',hit=h(1,1,10010101)['hit'])],name='a')
    b=cast_action(10210701,[dict(event='confirmed_hit',hit=h(1,2,10210701)['hit'])],unit=2,name='b')
    args=rounds_config([a,b],[round_plan([a,b],2)],2)
    args.update(members=[m(1,1001),m(2,1021)],events=[init(1,1,[(10010101,0)]),init(2,2,[(10210701,0)]),start(3)])
    rows={'dolls.csv':[],'doll_progress.csv':[],'doll_skills.csv':[]}
    for i,did,sid,sub in [(1,1001,10010101,3),(2,1021,10210701,2)]:
        rows['dolls.csv'].append(dict(doll_id=str(did),rank='0',rank_reference_status='catalog_consistent'))
        rows['doll_progress.csv'].append(dict(doll_id=str(did),skill_present='1',skill_submode_raw=str(sub),skill_mode_raw=str(256+sub),skill_active_variant_position='1',skill_active_entry_count='1'))
        rows['doll_skills.csv'].append(dict(doll_id=str(did),position='1',skill_id=str(sid),parameter_raw='40202'))
    bundle=SimpleNamespace(rows=rows)
    data=dict(scenario=args,once_only=[],round_orders=[[dict(unit_id=2,mode='priority',submode_raw=2,confirmed=True),dict(unit_id=1,mode='timeline',submode_raw=3,confirmed=True)]])
    out=plan_account_directives(bundle,**data)
    assert out['status']=='replayed' and [r['action_id'] for r in out['selected_path']]==['b','a']
    rows['doll_skills.csv'][0]['skill_id']='10210701'
    with pytest.raises(ValueError,match='명시 선택 필요'):plan_account_directives(bundle,**data)
