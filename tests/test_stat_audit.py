"""RC30: show provenance, math sensitivities and uncertainty, not fabricated final stats."""
from decimal import Decimal as D
import copy

from gfl2tool.services.equipment_planner import scenario_totals, scenario_audit, contribution_summary
from test_equipment_planner import fixture


def test_audit_exactly_tracks_existing_what_if_formula():
    summary = {'base':{'attack':100, 'hp':200, 'defense':50},
               'weapon':{'fixed':{'attack':20,'hp':0,'defense':0}, 'ratio':{'attack':D(10),'hp':D(0),'defense':D(0)}},
               'core':{'attack':30,'hp':0,'defense':0}, 'promotion':None,
               'parts':{1:D(15),29:D(5)}, 'part_count':1,'unknown_option_codes':{},
               'emblem':{'attack':1,'hp':4,'defense':1}}
    extra_fixed={'attack':10,'hp':0,'defense':0}
    extra_pct={'attack':20,'hp':0,'defense':0}
    audit=scenario_audit(summary,extra_fixed,extra_pct)
    expected = D(175)*D('1.35')+D(1)
    assert audit['values']['attack']==expected
    assert audit['values']==scenario_totals(summary,extra_fixed,extra_pct)
    a=audit['stats']['attack']
    assert a['plus_one_flat']==D('1.35')
    assert a['plus_one_percentage_point']==D('1.75')
    assert a['alternate_emblem_inside']-a['known_formula_result']==D('.35')
    assert '승급 기여 미반영' in a['warnings']
    assert '체력·방어력 파츠 옵션 미반영' in audit['stats']['hp']['warnings']

def test_missing_weapon_or_parts_remain_partial():
    summary={'base':{'attack':100,'hp':100,'defense':100},'weapon':None, 'core':None,
             'parts':None,'part_count':None,'emblem':{}}
    a=scenario_audit(summary,{k:0 for k in ('attack','hp','defense')},
                     {k:0 for k in ('attack','hp','defense')})
    assert a['values']['attack']==100
    assert '장착 무기 수치 미반영' in a['stats']['attack']['warnings']
    assert '파츠 데이터 미확인' in a['stats']['attack']['warnings']
    assert a['reason'].startswith('가정 기반 부분 합산')

def test_unknown_code_only_blocks_affected_stat_and_original_is_unchanged():
    from gfl2tool.services.equipment_planner import scenario_audit
    p,i=fixture()
    p['doll_base_properties']=[{'id':1,'property_raw':{'2':100,'3':200,'5':50}}]
    p['doll_level_rates']=[{'id':60,'property_raw':{'2':1000,'3':1000,'5':1000}}]
    original=copy.deepcopy(i)
    i['attachments_by_uid']['a']['packed_calibration']=100
    initial=contribution_summary(p,i,1,60)
    assert initial['unknown_option_codes']=={1:1}
    extra={k:0 for k in ('attack','hp','defense')}
    audit=scenario_audit(initial,extra,extra)
    assert '공격력 파츠 옵션 일부 미해독' in audit['stats']['attack']['warnings']
    assert audit['stats']['attack']['known_formula_result'] == audit['values']['attack']
    assert i['attachments_by_uid']['a']['packed_calibration']==100
    assert len(i['attachments_by_uid'])==len(original['attachments_by_uid'])

def test_bad_base_returns_uncomputable_without_zero_filling():
    s={'base':None}
    a=scenario_audit(s,{k:0 for k in ('attack','hp','defense')},
                     {k:0 for k in ('attack','hp','defense')})
    assert a['values'] is None and a['stats']=={}
