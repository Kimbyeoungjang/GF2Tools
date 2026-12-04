"""Safety regressions: do not confuse helix unlock with equipped key/stats."""
from __future__ import annotations

import csv
import io
import zipfile
from collections import Counter
from pathlib import Path

from gfl2tool.services.observed_helix import (
    decode_helix_state, format_observed_helix,
    analyze_skill_observation, format_skill_observation,
)


def test_screenshot_crosswalk_voymastina_springfield_lewis():
    a=decode_helix_state([0x1FFF],[0])
    b=decode_helix_state([0x3FFF],[921047])
    c=decode_helix_state([0x3FFF],[0])
    assert a['node3_unlocked_inferred'] is False
    assert b['node3_unlocked_inferred'] is True
    assert c['node3_unlocked_inferred'] is True
    assert a['equipment_status']=='empty'
    assert b['equipment_status']=='equipped'
    assert c['equipment_status']=='empty'
    assert not any(r['stats_auto_applied'] for r in (a,b,c))
    assert '#03 활성 추정' in format_observed_helix(c)[0]
    assert '미장착' in format_observed_helix(c)[1]


def test_missing_and_unexpected_states_are_not_invented():
    missing=decode_helix_state(None,None)
    assert missing['node3_unlocked_inferred'] is None
    assert format_observed_helix(missing)==('미수집','미수집')
    unknown=decode_helix_state([0x2000],[0],1)
    assert unknown['node3_unlocked_inferred'] is None
    assert '미검증 형식' in format_observed_helix(unknown)[0]
    assert '별도 단계 원시 1' in format_observed_helix(unknown)[0]
    bad=decode_helix_state([8191,16383],[17,-1])
    assert bad['raw'] is None and bad['equipment_status']=='invalid'
    assert decode_helix_state([0x3FFF],[])['equipment_status']=='empty'
    assert decode_helix_state([0x3FFF],None)['equipment_status']=='missing'
    assert '미판정' in format_observed_helix(decode_helix_state([0x1FFF],None))[1]


def test_skill_mode_is_only_raw_relation_and_strict_repetition():
    data={'mode_raw':771,'submode_raw':3,'entries':[
        {'skill_id':1,'parameter_raw':40202}, {'skill_id':2,'parameter_raw':40404},
        {'skill_id':1,'parameter_raw':40202}, {'skill_id':2,'parameter_raw':40404},
    ]}
    state=analyze_skill_observation(data)
    assert state['mode_submode_link'] is True
    assert state['strict_period']==2
    assert state['repeated_entries']==2
    assert not state['behavior_known']
    assert state['strategy_label'] == '시간 순서 전략'
    assert '세부 조건값 미해독' in format_skill_observation(state)
    assert analyze_skill_observation({'mode_raw':770,'submode_raw':5,'entries':[]})['mode_submode_link'] is False
    assert analyze_skill_observation({'entries':[{'skill_id':[]}]}) is None
    assert analyze_skill_observation(None) is None


def test_real_latest_csv_crosswalk_when_available():
    import os
    name=os.environ.get('GF2_RC24_ACCOUNT_ZIP')
    if not name:
        return
    with zipfile.ZipFile(Path(name)) as archive:
        def rows(path):
            return list(csv.DictReader(io.TextIOWrapper(archive.open(path),encoding='utf-8-sig')))
        helix={int(r['doll_id']):int(r['value_raw']) for r in rows('doll_helix.csv')}
        equipped={}
        for r in rows('doll_key_values.csv'):
            if r['kind']=='expansion_keys':
                equipped.setdefault(int(r['doll_id']),[]).append(int(r['value']))
        pattern=Counter()
        for did,mask in helix.items():
            state=decode_helix_state([mask],equipped.get(did))
            assert state['node3_unlocked_inferred'] is not None
            pattern[(mask,state['equipment_status'])]+=1
        assert len(helix)==60
        assert pattern=={
            (0x1FFF,'empty'):19, (0x1FFF,'missing'):7,
            (0x3FFF,'equipped'):33, (0x3FFF,'empty'):1,
        }
        assert helix[1062]==0x3FFF and equipped[1062]==[0]
        progress={int(r['doll_id']):r for r in rows('doll_progress.csv')}
        from collections import defaultdict
        skill_rows=defaultdict(list)
        for row in rows('doll_skills.csv'):
            skill_rows[int(row['doll_id'])].append({
                'skill_id':int(row['skill_id']),
                'parameter_raw':int(row['parameter_raw']) if row['parameter_raw'] else None,
            })
        profiles=[]
        for did,row in progress.items():
            if row['skill_present'] != '1':
                continue
            state=analyze_skill_observation({
                'mode_raw':int(row['skill_mode_raw']),
                'submode_raw':int(row['skill_submode_raw']),
                'entries':skill_rows[did],
            })
            profiles.append(state)
        assert len(profiles)==33
        assert sum(x['entry_count'] for x in profiles)==332
        assert all(x['mode_submode_link'] for x in profiles)
        assert Counter(x['mode_raw'] for x in profiles)=={770:8,771:25}
        assert Counter(x['mode_raw'] for x in profiles if x['strict_period'])=={771:8}
        assert sum(1 for r in progress.values() if r['expansion_stage_raw']=='1')==3
