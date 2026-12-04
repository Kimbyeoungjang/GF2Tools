from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.combat_remolding_effects import aggregate_remolding_option_ids, resolve_plan_remolding
from gfl2tool.services.combat_plan_review import compare_plan_review, scenario_template, reviewed_plan_members
from gfl2tool.services.combat_plan_candidates import compare_plan_candidates, SCHEMA
from test_combat_plan_review import make_review


def test_aggregate_level_before_lookup_and_cap():
    rows = aggregate_remolding_option_ids([1400203,1400203,1400202,2200302,2200302,1100101])
    assert rows == [
        dict(option_id=1100101,raw_level=1,level=1,overcap=0,hit_supported=False),
        dict(option_id=1400206,raw_level=8,level=6,overcap=2,hit_supported=True),
        dict(option_id=2200304,raw_level=4,level=4,overcap=0,hit_supported=True),
    ]
    assert aggregate_remolding_option_ids([])==[]


@pytest.mark.parametrize('ids', [[0],[True],[1400201]*19,[9999999],None])
def test_invalid_rolls(ids):
    with pytest.raises(ValueError):
        aggregate_remolding_option_ids(ids)


def data_with_traits():
    data = make_review()
    data['members']['1']['current_remolding_ids'] = [1400206,1200206,1100101]
    data['members']['2']['current_remolding_ids'] = []
    for scenario in data['scenarios']:
        for side in ('before','after'):
            scenario['members']['1'][0][side+'_state']['target_boss'] = True
    return data


def test_plan_effects_and_excluded_trace():
    data = data_with_traits()
    snapshot = deepcopy(data)
    result = compare_plan_review(**data)
    assert result['current_remolding_included'] is True
    assert result['unmodeled_remolding_ids']=={'1':[1100101],'2':[]}
    assert result['scenarios'][0]['members']['1']['expected_total']=={'before':Decimal(121),'after':Decimal(117)}
    trace = result['scenarios'][0]['members']['1']['remolding_effects'][0]['before']
    assert trace['assumed_additive_totals']=={'damage_bonus_percent':Decimal('5.5'),'crit_damage_bonus_pp':Decimal(5)}
    assert snapshot==data
    assert 'target_boss' in scenario_template(data['members'])['scenarios'][0]['members']['1'][0]['before_state']


@pytest.mark.parametrize('change',['missing','partial','duplicate','invalid','bool','per_hit'])
def test_invalid_review(change):
    data = data_with_traits()
    if change=='missing':
        data['scenarios'][0]['members']['1'][0]['before_state'].pop('target_boss')
    if change=='partial':
        data['members']['2'].pop('current_remolding_ids')
    if change=='duplicate':
        data['members']['1']['current_remolding_ids'].append(1400201)
    if change=='invalid':
        data['members']['1']['current_remolding_ids'].append(9999999)
    if change=='bool':
        data['scenarios'][0]['members']['1'][0]['before_state']['target_boss']=1
    if change=='per_hit':
        data['scenarios'][0]['members']['1'][0]['current_remolding_ids']=[]
    with pytest.raises(ValueError):
        compare_plan_review(**data)


def test_distance_boundaries_and_shared_fields():
    ids = [2201003,2401003,2400705,2400305]
    def resolve(distance,active=True):
        return resolve_plan_remolding(revision='1216453',stacking_model='assume_additive',ids=ids,
            state=dict(target_distance=distance,active_skill=active,element='acid'))['assumed_additive_totals']['damage_bonus_percent']
    assert resolve(3)==Decimal('4.4')
    assert resolve(4)==Decimal('3.2')
    assert resolve(6)==Decimal('3.2')
    assert resolve(7)==Decimal('4.4')
    assert resolve(7,False)==Decimal('2.6')
    with pytest.raises(ValueError):
        resolve(-1)


def test_candidate_requires_same_current_traits():
    a=data_with_traits()
    b=deepcopy(a)
    b['members']['1']['current_remolding_ids']=[1400205,1200206,1100101]
    with pytest.raises(ValueError):
        compare_plan_candidates(schema=SCHEMA,candidates=[dict(name='a',review=a),dict(name='b',review=b)])
    result=compare_plan_candidates(schema=SCHEMA,candidates=[dict(name='a',review=a),dict(name='b',review=deepcopy(a))])
    assert len(result['candidates'])==2


def test_preview_explicit_opt_in():
    members=make_review()['members']
    preview={'names':{'1':'A','2':'B'},'panel_details':{p:{s:r[s] for s in ('before','after')} for p,r in members.items()},
             'reviewed_effect_selection':{p:r['equipment'] for p,r in members.items()},
             'current_remolding_details':{'1':aggregate_remolding_option_ids([1400203,1400203]),'2':[]}}
    assert reviewed_plan_members(preview)==members
    assert reviewed_plan_members(preview,include_current_remolding=True)['1']['current_remolding_ids']==[1400206]
    preview['current_remolding_details'].pop('2')
    with pytest.raises(ValueError):
        reviewed_plan_members(preview,include_current_remolding=True)


def test_auxiliary_scope_partition_and_no_damage_inference():
    from collections import Counter
    from gf2_account_import.remolding_catalog import options
    from gfl2tool.services.combat_remolding_auxiliary import auxiliary_remolding_rules, inspect_remolding_loadout
    from gfl2tool.services.combat_remolding_effects import supported_remolding_hit_rules
    aux = auxiliary_remolding_rules()
    hit = supported_remolding_hit_rules()
    assert Counter(r['scope'] for r in aux.values()) == {'auxiliary':63,'nonstacking_ally_aura':42,'panel_unresolved':33}
    assert not set(aux)&set(hit)
    assert len(set(options())-set(aux)-set(hit))==26
    result = inspect_remolding_loadout(revision='1216453',rolled_option_ids=[1100303,1100303,1300103,1300103,1200103,2201101,1400201])
    rows = {r['option_id']:r for r in result['traits']}
    assert rows[1100306]['rule']['channels']=={'received_damage':-55}
    assert rows[1300106]['scope']=='nonstacking_ally_aura'
    assert rows[1200103]['scope']=='panel_unresolved'
    assert rows[2201101]['scope']=='explicit_dynamic_event'
    assert rows[1400201]['scope']=='conditional_hit'
    assert aux[2100105]['channels']=={'received_damage':-10}
    assert aux[1300306]['channels']=={'healing_given':50,'shield_given':50}


def test_cli_loadout(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    path = tmp_path/'traits.json'
    path.write_text(json.dumps({'revision':'1216453','rolled_option_ids':[1400203,1400203]}))
    main(['combat-remolding-loadout',str(path)])
    result=json.loads(capsys.readouterr().out)
    assert result['traits'][0]['option_id']==1400206
    assert result['traits'][0]['rule']['units_tenth_percent']==55


def test_capture_requires_slots_ownership_and_reference(monkeypatch):
    from types import SimpleNamespace
    from gf2_account_import import equipment_graph_audit
    from gfl2tool.services.combat_remolding_capture import current_remolding_levels
    graph={'source_ready':True,'target_ready':True,'counts':{'positive_claims':1,'matching_owner':1}}
    monkeypatch.setattr(equipment_graph_audit,'audit_equipment_graph',lambda _: {'current_doll_remoldings':graph})
    bundle=SimpleNamespace(complete_capture=True,rows={
        'doll_progress.csv':[{'doll_id':'1','core_slots_present':'1','core_model_reference_status':'catalog_consistent'},
                             {'doll_id':'2','core_slots_present':'0','core_model_reference_status':'catalog_consistent'}],
        'remolding_details.csv':[{'uid':'123','model_reference_status':'catalog_consistent'}],
        'doll_core_slots.csv':[{'doll_id':'1','slot':str(i),'uid':'123' if i==1 else ''} for i in range(1,7)],
        'remolding_options.csv':[{'uid':'123','position':'1','option_id':'1400203','feature_group_id':'14002','option_level':'3','option_reference_status':'catalog_consistent'}],
    })
    assert current_remolding_levels(bundle,[1,2])=={1:aggregate_remolding_option_ids([1400203])}
    bundle.rows['remolding_options.csv'][0]['option_level']='2'
    assert current_remolding_levels(bundle,[1,2])=={}
    bundle.rows['remolding_options.csv'][0]['option_level']='3'
    bundle.rows['doll_core_slots.csv'].pop()
    assert current_remolding_levels(bundle,[1,2])=={}
    graph['counts']['matching_owner']=0
    assert current_remolding_levels(bundle,[1,2])=={}
