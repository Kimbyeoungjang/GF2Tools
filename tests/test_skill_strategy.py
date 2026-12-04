"""In-game conditional instruction screenshots / RC25 strategy labels."""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path
import zipfile

from gfl2tool.services.observed_helix import (
    analyze_skill_observation,
    format_skill_observation,
)


def _observe(mode, submode, count):
    return analyze_skill_observation({
        'mode_raw': mode,
        'submode_raw': submode,
        'entries': [{'skill_id': i + 1, 'parameter_raw': 40202} for i in range(count)],
    })


def test_screenshot_strategy_labels_only_for_observed_pairs():
    priority = _observe(770, 2, 4)
    time = _observe(771, 3, 11)
    assert priority['strategy_label'] == '우선순위 전략'
    assert time['strategy_label'] == '시간 순서 전략'
    assert format_skill_observation(priority).startswith('우선순위 전략 · 조건 4/30')
    assert format_skill_observation(time).startswith('시간 순서 전략 · 조건 11/30')
    assert priority['strategy_screen_verified'] and time['strategy_screen_verified']
    assert not priority['behavior_known'] and not time['behavior_known']
    assert '세부 조건값 미해독' in format_skill_observation(priority)
    assert '세부 조건값 미해독' in format_skill_observation(time)


def test_unknown_pair_stays_raw_and_does_not_decode_parameters():
    for mode, submode in ((770, 3), (771, 2), (772, 4), (770, 0)):
        state = _observe(mode, submode, 1)
        assert state['strategy_label'] is None
        assert state['strategy_screen_verified'] is False
        assert format_skill_observation(state).startswith(f'모드 {mode} · 순서 1개')
        assert '동작 의미 미확정' in format_skill_observation(state)


def test_real_capture_screenshot_rows_when_available():
    path = os.environ.get('GF2_RC25_ACCOUNT_ZIP')
    if not path:
        return
    with zipfile.ZipFile(Path(path)) as archive:
        def rows(name):
            return list(csv.DictReader(io.StringIO(archive.read(name).decode('utf-8-sig'))))
        progress = {int(r['doll_id']): r for r in rows('doll_progress.csv')}
        step_rows = rows('doll_skills.csv')
        expected = {
            1022: (770, 2, 4, [10220403, 10220712, 10220502, 10220101]),
            1047: (771, 3, 11, [10470413, 10470702, 10470502, 10470702,
                                  10470413, 10470502, 10470702, 10470502,
                                  10470413, 10470502, 10470702]),
        }
        # IDs are copied exactly as exported, and their order is checked.
        for did, (mode, submode, count, ids) in expected.items():
            row = progress[did]
            assert (int(row['skill_mode_raw']), int(row['skill_submode_raw'])) == (mode, submode)
            actual = sorted((r for r in step_rows if int(r['doll_id']) == did), key=lambda r: int(r['position']))
            assert len(actual) == count
            assert [int(r['position']) for r in actual] == list(range(1, count + 1))
            assert [int(r['skill_id']) for r in actual] == ids
            state = analyze_skill_observation({
                'mode_raw': mode, 'submode_raw': submode,
                'entries': [{'skill_id': int(r['skill_id']), 'parameter_raw': int(r['parameter_raw'])} for r in actual],
            })
            assert state['strategy_screen_verified']
            assert not state['behavior_known']
