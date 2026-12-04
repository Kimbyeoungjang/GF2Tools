"""AI static catalog + imported account skill sequence, without invented parameter semantics."""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import zipfile

from gfl2tool.services.account_reference import validate_account_reference, empty_reference
from gfl2tool.services.observed_helix import analyze_skill_observation, format_skill_entries, decode_skill_parameter


def test_r7_static_labels_and_old_reference_compatibility():
    r7 = {'ai_strategies':[{'id':1,'name_ko':'기본 전략'},
                           {'id':2,'name_ko':'우선순위 전략'},
                           {'id':3,'name_ko':'시간 순서 전략'}],
          'ai_condition_limit':30,
          'skill_names':[{'id':10220403,'name_ko':'하이라이트','level':3}]}
    priority = {'mode_raw':770,'submode_raw':2,
                'entries':[{'skill_id':10220403,'parameter_raw':60202}]}
    state = analyze_skill_observation(priority,r7)
    assert state['strategy_label']=='우선순위 전략'
    assert state['strategy_screen_verified']
    assert state['strategy_static_verified']
    assert state['behavior_known'] is False
    assert '1. 하이라이트 Lv.3 · 원시 조건 60202' in format_skill_entries(priority,r7)
    assert '1. 스킬 ID 10220403 · 원시 조건 60202' in format_skill_entries(priority, {})
    base = empty_reference()
    assert validate_account_reference(base) is base


def test_unobserved_strategy_is_not_labeled_screenshot_verified():
    p={'ai_strategies':[{'id':1,'name_ko':'기본 전략'}], 'ai_condition_limit':30}
    result=analyze_skill_observation({'mode_raw':769,'submode_raw':1,'entries':[]},p)
    assert result['strategy_label']=='기본 전략'
    assert result['strategy_screen_verified'] is False
    assert result['strategy_static_verified'] is True


def test_preserves_unknown_parameters_and_bad_source_data():
    p={'skill_names':[{'id':55,'name_ko':'시험','level':2}]}
    setting={'mode_raw':999,'submode_raw':9,'entries':[
        {'skill_id':55,'parameter_raw':41008},
        {'skill_id':56,'parameter_raw':-1},
    ]}
    text=format_skill_entries(setting,p)
    assert '시험 Lv.2 · 원시 조건 41008' in text
    assert '스킬 ID 56 · 원시 조건 미확인' in text
    assert '1회 발동 여부는 미해독' in text
    assert '모드 999' in text


def test_real_332_skill_rows_if_available():
    path=os.environ.get('GF2_RC26_ACCOUNT_ZIP')
    static=os.environ.get('GF2_RC26_ACCOUNT_REFERENCE')
    if not path or not static:
        return
    with zipfile.ZipFile(Path(path)) as z:
        skills=list(csv.DictReader(io.StringIO(z.read('doll_skills.csv').decode('utf-8-sig'))))
        progress={int(r['doll_id']):r for r in csv.DictReader(
            io.StringIO(z.read('doll_progress.csv').decode('utf-8-sig')))}
    payload=validate_account_reference(json.loads(Path(static).read_text(encoding='utf-8')))
    names={r['id']:r for r in payload['skill_names']}
    assert len(skills)==332
    assert all(int(r['skill_id']) in names for r in skills)
    for did in {int(r['doll_id']) for r in skills}:
        seq=sorted((r for r in skills if int(r['doll_id'])==did),key=lambda r:int(r['position']))
        assert [int(r['position']) for r in seq]==list(range(1,len(seq)+1))
        setting={'mode_raw':int(progress[did]['skill_mode_raw']),
                 'submode_raw':int(progress[did]['skill_submode_raw']),
                 'entries':[{'skill_id':int(r['skill_id']), 'parameter_raw':int(r['parameter_raw'])} for r in seq]}
        note=format_skill_entries(setting,payload)
        assert all(names[int(r['skill_id'])]['name_ko'] in note for r in seq)
        assert all(decode_skill_parameter(int(r['parameter_raw']),payload) for r in seq)
        assert f'조건 {len(seq)}/30' in note
    priority = [r for r in skills if r['doll_id']=='1022']
    assert [names[int(r['skill_id'])]['name_ko'] for r in priority] == [
        '하이라이트','완벽한 고음 처리','그루브 피버','사랑의 화살']


def test_movement_and_strategy_byte_candidate_with_static_labels():
    ref={'ai_movements':[{'id':1,'name_ko':'밸런스형'},
                         {'id':2,'name_ko':'방어형'},
                         {'id':3,'name_ko':'공격형'}],
         'ai_strategies':[{'id':2,'name_ko':'우선순위 전략'},
                          {'id':3,'name_ko':'시간 순서 전략'}]}
    for raw, sub, strat in ((0x302,2,'우선순위 전략'), (0x303,3,'시간 순서 전략')):
        state=analyze_skill_observation({'mode_raw':raw,'submode_raw':sub,'entries':[]},ref)
        assert state['movement_id']==3
        assert state['movement_label']=='공격형'
        assert state['movement_static_verified']
        assert state['strategy_label']==strat
        assert state['strategy_static_verified']
    # An unseen movement mode is catalog-labelled but not screen-verified.
    state=analyze_skill_observation({'mode_raw':0x102,'submode_raw':2,'entries':[]},ref)
    assert state['movement_label']=='밸런스형'
    assert state['strategy_label']=='우선순위 전략'
    assert not state['strategy_screen_verified']
    # A mismatch between composite low byte and the secondary field is not decoded.
    bad=analyze_skill_observation({'mode_raw':0x302,'submode_raw':3,'entries':[]},ref)
    assert bad['movement_label'] is None
    assert bad['strategy_label'] is None



def test_ai_parameters_all_seven_match_exact_static_rules_if_available():
    static=os.environ.get('GF2_RC26_ACCOUNT_REFERENCE')
    if not static:
        return
    catalog=json.loads(Path(static).read_text(encoding='utf-8'))
    rows={20202:(10101,'기본값'),20404:(10202,'체력이 가장 높은 유닛 우선'),
          40202:(20101,'기본값'),40404:(20202,'체력이 가장 높은 유닛 우선'),
          41002:(20501,'탁류 약점을 가진 유닛 우선'),
          41008:(20504,'전도 약점을 가진 유닛 우선'),
          60202:(30101,'기본값')}
    for raw,(expected_id,expected_label) in rows.items():
        item=decode_skill_parameter(raw,catalog)
        assert item and (item['rule_id'],item['name_ko']) == (expected_id,expected_label)
        assert item['mapping_provisional']
    assert decode_skill_parameter(12345,catalog) is None
    assert decode_skill_parameter(40404,{'ai_target_rules':[]}) is None
    assert decode_skill_parameter(40404,{'ai_target_rules':[{'id':20202,'name_ko':'잘못된 참조',
             'condition_id':99,'selector_role_raw':2,'selection_index_raw':2}]}) is None


def test_once_flag_candidate_preserves_exact_static_rule():
    raw=16817418
    ref={'ai_target_rules':[{'id':20101,'name_ko':'기본값','selector_role_raw':2,'condition_id':1,'selection_index_raw':1}]}
    normal=decode_skill_parameter(40202,ref)
    flagged=decode_skill_parameter(raw,ref)
    assert normal['rule_id']==flagged['rule_id']==20101
    assert not normal['once_only_candidate'] and flagged['once_only_candidate']
    assert flagged['once_only_verified'] is False
    assert decode_skill_parameter(raw+2,ref) is None
    assert decode_skill_parameter(raw+(1<<25),ref) is None
    assert decode_skill_parameter(True,ref) is None
    display=format_skill_entries({'mode_raw':259,'submode_raw':3,'entries':[{'skill_id':10010101,'parameter_raw':raw}]},ref)
    assert '원시 조건 16817418' in display and '1회 발동 플래그 후보(미확정)' in display
    assert '1회 발동 여부는 미해독' in display
