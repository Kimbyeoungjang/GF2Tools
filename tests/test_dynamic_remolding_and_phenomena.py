from copy import deepcopy
from decimal import Decimal

import pytest

from gf2_account_import.remolding_catalog import options
from gfl2tool.services.combat_remolding_dynamic import dynamic_remolding_rules, replay_remolding_events
from gfl2tool.services.combat_remolding_auxiliary import auxiliary_remolding_rules, inspect_remolding_auras
from gfl2tool.services.combat_remolding_effects import supported_remolding_hit_rules
from gfl2tool.services.combat_plan_review import compare_plan_review, scenario_template
from gfl2tool.services.combat_plan_candidates import compare_plan_candidates, SCHEMA
from gfl2tool.services.combat_phenomenon_effects import (
    resolve_phenomenon_hit, compare_phenomenon_hit_scenarios, known_phenomenon_skills,
    supported_phenomenon_hit_rules,
)
from test_combat_plan_review import make_review
from test_combat_scenarios import group, panel


REV = '1216453'


def replay(ids, events, initial=None):
    return replay_remolding_events(revision=REV, rolled_option_ids=ids,
                                    initial=initial or {'attack':1000,'max_hp':3000}, events=events)


def event(kind, turn=1, **stats):
    return dict(event=kind,turn=turn,**stats)


def test_trait_partition_complete():
    dynamic, aux, hit = set(dynamic_remolding_rules()),set(auxiliary_remolding_rules()),set(supported_remolding_hit_rules())
    assert len(dynamic)==26 and len(aux)==138 and len(hit)==124
    assert len(dynamic|aux|hit)==len(dynamic)+len(aux)+len(hit)==len(options())==288
    assert dynamic|aux|hit==set(options())


def test_initial_conversion_uses_independent_initial_stats_and_cap():
    result = replay([2300703,2300703,2300803,2300802,1400201],[])
    assert result['initial_conversion']=={'flat_attack':Decimal(30),'flat_max_hp':Decimal(10)}
    assert result['excluded_option_ids']==[1400201]


@pytest.mark.parametrize('hp,attack,amount', [(1000,1000,60),(100000,1000,1000),(123,3000,Decimal('7.38'))])
def test_reflect_fixed_cap(hp,attack,amount):
    result = replay([2101103],[event('eligible_received_hit',attack=attack,max_hp=hp)])
    assert result['events'][0]['effects'][0]['amount']==amount


def test_self_heal_not_rounded_and_no_health_mutation():
    result = replay([2201103],[event('eligible_attack',attack=123)])
    assert result['events'][0]['effects'][0]['amount']==Decimal('7.38')
    assert 'heal' in result['events'][0]['effects'][0]['channel']


def test_turn_limits_independent_effects():
    events = [event('eligible_action_end',max_hp=3333),event('eligible_first_damage'),
              event('eligible_action_end',max_hp=3333),event('eligible_first_damage'),
              event('eligible_first_damage',2),event('eligible_action_end',2,max_hp=3333)]
    original = deepcopy(events)
    result = replay([2300902,2301003,2200902],events)['events']
    assert {x['channel']:x['amount'] for x in result[0]['effects']}=={'self_stability_recovery':2,'self_heal':Decimal('49.995')}
    assert result[1]['effects'][0]['amount']==2
    assert set(result[2]['once_per_turn_skipped'])=={2300902,2301003}
    assert result[3]['once_per_turn_skipped']==[2200902]
    assert result[4]['effects'][0]['amount']==2 and len(result[5]['effects'])==2
    assert events==original


def test_cleanse_duration_refresh_and_explicit_elapsed():
    events = [event('eligible_ally_cleanse'),event('full_turn_elapsed'),event('eligible_attack',2,attack=100),
              event('eligible_ally_cleanse',2),event('full_turn_elapsed',2),event('full_turn_elapsed',3)]
    rows = replay([2301103],events)['events']
    assert [x['cleanse_buff_remaining_after'] for x in rows]==[2,1,1,2,1,0]
    assert [x['cleanse_buff_percent_after'] for x in rows]==[3,3,3,3,3,0]
    assert replay([2301101],[event('eligible_ally_cleanse'),event('clear_cleanse_buff')])['events'][-1]['cleanse_buff_percent_after']==0


@pytest.mark.parametrize('events', [[event('eligible_attack',attack=True)],[event('eligible_attack',attack=-1)],
    [event('eligible_attack',attack=1),event('eligible_first_damage',0)], [event('full_turn_elapsed'),event('full_turn_elapsed')],
    [event('eligible_attack')], [event('unknown')], [event('eligible_first_damage',turn=True)], [event('eligible_first_damage',x=1)]])
def test_invalid_event_inputs(events):
    with pytest.raises(ValueError):
        replay([2201101],events)


def test_aura_unequal_providers_no_implicit_winner_or_sum():
    members={'1':[1300106,2300305],'2':[1300103,2300305],'3':[]}
    result=inspect_remolding_auras(revision=REV,members=members,selected_providers={})
    attack=result['groups']['13001']
    assert attack['possible_percent_values']==[Decimal('0.6'),Decimal(1)]
    assert attack['priority_needed'] and attack['selected_channels_tenth_percent'] is None
    assert result['groups']['23003']['possible_percent_values']==[Decimal('0.9')]
    result=inspect_remolding_auras(revision=REV,members=members,selected_providers={'13001':'2'})
    assert result['groups']['13001']['selected_channels_tenth_percent']=={'attack_bonus':6}
    with pytest.raises(ValueError):
        inspect_remolding_auras(revision=REV,members=members,selected_providers={'13001':'3'})


def changed_review(before_ids, after_ids):
    data=make_review()
    data['members']['1']['remolding_ids']={'before':before_ids,'after':after_ids}
    data['members']['2']['remolding_ids']={'before':[],'after':[]}
    for s in data['scenarios']:
        for side in ('before','after'):
            s['members']['1'][0][side+'_state']['target_boss']=True
    return data


def test_changed_traits_review_and_template():
    review=changed_review([1400201,1100101],[1400206,1100101])
    snapshot=deepcopy(review)
    out=compare_plan_review(**review)
    assert out['remolding_comparison_mode']=='explicit_changed_conditional'
    assert out['unmodeled_remolding_ids_by_side']['1']=={'before':[1100101],'after':[1100101]}
    trace=out['scenarios'][0]['members']['1']['remolding_effects'][0]
    assert trace['before']['assumed_additive_totals']['damage_bonus_percent']==2
    assert trace['after']['assumed_additive_totals']['damage_bonus_percent']==Decimal('5.5')
    assert scenario_template(review['members'])['scenarios'][0]['members']['1'][0]['after_state']['target_boss'] is None
    assert review==snapshot


def test_changed_traits_reject_unmodeled_difference():
    with pytest.raises(ValueError,match='직접 타격 외'):
        compare_plan_review(**changed_review([1400201,1100101],[1400206,1100102]))


def test_candidate_compare_different_after_same_before_and_reject_changed_baseline():
    a=changed_review([1400201],[1400206]); b=changed_review([1400201],[1400204])
    result=compare_plan_candidates(schema=SCHEMA,candidates=[dict(name='a',review=a),dict(name='b',review=b)])
    assert len(result['candidates'])==2
    b['members']['1']['remolding_ids']['before']=[1400202]
    with pytest.raises(ValueError):
        compare_plan_candidates(schema=SCHEMA,candidates=[dict(name='a',review=a),dict(name='b',review=b)])


def phen(ids, **state):
    return resolve_phenomenon_hit(revision=REV,stacking_model='assume_additive',active_skill_ids=ids,state=state)


@pytest.mark.parametrize('sid,field,values,expected', [
    (40000010,'target_stability_broken',[False,True],[0,10]),
    (40000020,'hit_target_count',[1,2],[12,0]),
    (40000040,'hit_target_count',[1,2],[0,12]),
    (40000030,'target_distance',[5,6],[0,12]),
    (40000060,'target_distance',[3,4],[12,0]),
    (40000050,'target_hp_permille',[500,501],[10,0]),
    (40010300,'hp_permille',[500,501],[3,0]),
    (40020120,'element',['physical','ice'],[0,5]),
    (40020070,'element',['acid','ice'],[5,0]),
    (40010020,'support_attack',[True,False],[5,0]),
    (40010310,'shielded',[True,False],[5,0])])
def test_phenomenon_boundaries(sid,field,values,expected):
    assert [phen([sid],**{field:v})['damage_bonus_percent'] for v in values]==expected


def test_phenomenon_scope_and_selection():
    assert len(known_phenomenon_skills())==62 and len(supported_phenomenon_hit_rules())==31
    result=phen([40000010,40020070,40020010],target_stability_broken=True,element='acid')
    assert result['damage_bonus_percent']==15 and result['excluded_skill_ids']==[40020010]
    for ids,state in [([40000010],{}),([40000010],{'target_stability_broken':1}),([40000010]*2,{'target_stability_broken':True}),([1],{}),([40000050],{'target_hp_permille':1001})]:
        with pytest.raises(ValueError):
            phen(ids,**state)


def test_phenomenon_scenario_comparison_no_unmodeled_delta():
    args=dict(revision=REV,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),
              before_skill_ids=[40020010],after_skill_ids=[40020010,40020070],hits=[group(target_defense=0,before_state={},after_state={'element':'acid'})])
    out=compare_phenomenon_hit_scenarios(**args)
    assert out['expected_total']=={'before':100,'after':105}
    args['after_skill_ids']=[40020070]
    with pytest.raises(ValueError):
        compare_phenomenon_hit_scenarios(**args)


def test_cli_new_commands(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    path=tmp_path/'input.json'
    path.write_text(json.dumps(dict(revision=REV,rolled_option_ids=[2200901],initial={'attack':100,'max_hp':100},events=[event('eligible_first_damage')])))
    main(['combat-remolding-events',str(path)])
    assert json.loads(capsys.readouterr().out)['effective_option_ids']==[2200901]
    path.write_text(json.dumps(dict(revision=REV,members={'1':[1300106]},selected_providers={})))
    main(['combat-remolding-auras',str(path)])
    assert json.loads(capsys.readouterr().out)['groups']['13001']['possible_percent_values']==['1']
    main(['combat-phenomenon-rules'])
    assert json.loads(capsys.readouterr().out)['known_skill_count']==62


def test_same_model_detached_replacement_projection(monkeypatch):
    from types import SimpleNamespace
    from gf2_account_import import equipment_graph_audit
    from gfl2tool.services.combat_remolding_capture import preview_single_remolding_replacement
    graph={'source_ready':True,'target_ready':True,'counts':{'positive_claims':1,'matching_owner':1}}
    monkeypatch.setattr(equipment_graph_audit,'audit_equipment_graph',lambda _: {'current_doll_remoldings':graph})
    def roll(uid,oid):
        return dict(uid=uid,position='1',option_id=str(oid),feature_group_id=str(oid//100),option_level=str(oid%100),option_reference_status='catalog_consistent')
    rows={'doll_progress.csv':[dict(doll_id='1',core_slots_present='1',core_model_reference_status='catalog_consistent')],
          'doll_core_slots.csv':[dict(doll_id='1',slot=str(i),uid='123' if i==1 else '') for i in range(1,7)],
          'remolding_details.csv':[dict(uid=u,model_id='42',model_reference_status='catalog_consistent') for u in ('123','456')],
          'remolding_options.csv':[roll('123',1400202),roll('456',1400302)],
          'equipment_owner_links.csv':[dict(kind='remolding',uid='456',owner_field_present='0',owner_doll_id='',reference_status='detached')]}
    bundle=SimpleNamespace(complete_capture=True,rows=rows)
    snapshot=deepcopy(rows)
    result=preview_single_remolding_replacement(bundle,doll_id=1,slot=1,replacement_uid='456')
    assert result['conditional_comparison_eligible']
    assert result['factor_levels']['before']==result['factor_levels']['after']
    assert result['before'][0]['option_id']==1400202 and result['after'][0]['option_id']==1400302
    assert snapshot==rows
    rows['remolding_options.csv'][-1]=roll('456',1400102)
    result=preview_single_remolding_replacement(bundle,doll_id=1,slot=1,replacement_uid='456')
    assert result['blocking_reasons']==['unmodeled_traits_changed']
    rows['remolding_options.csv'][-1]=roll('456',1400303)
    assert preview_single_remolding_replacement(bundle,doll_id=1,slot=1,replacement_uid='456')['blocking_reasons']==['phenomenon_factors_changed']
    rows['equipment_owner_links.csv'][0]['reference_status']='verified'
    with pytest.raises(ValueError):
        preview_single_remolding_replacement(bundle,doll_id=1,slot=1,replacement_uid='456')


def test_cli_replacement_uses_explicit_bundle(monkeypatch,tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    from gfl2tool.services import account_reference_bridge,combat_remolding_capture
    sentinel=object()
    path=tmp_path/'input.json'
    path.write_text(json.dumps(dict(doll_id=1,slot=1,replacement_uid='456')))
    bundle_path=tmp_path/'capture.zip'
    def read(p,*,include_bundle):
        assert p==bundle_path and include_bundle
        return {},sentinel
    def project(bundle,**kwargs):
        assert bundle is sentinel and kwargs==dict(doll_id=1,slot=1,replacement_uid='456')
        return {'conditional_comparison_eligible':True}
    monkeypatch.setattr(account_reference_bridge,'read_application_session',read)
    monkeypatch.setattr(combat_remolding_capture,'preview_single_remolding_replacement',project)
    main(['combat-remolding-replacement',str(path),'--bundle',str(bundle_path)])
    assert json.loads(capsys.readouterr().out)['conditional_comparison_eligible']
