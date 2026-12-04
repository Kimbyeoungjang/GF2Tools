"""RC29: APC header/action differentials without protocol overclaims."""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from gfl2tool.services.apc_share import (
    OBSERVED_SPECIAL_WORDS,
    compare_apc_shares,
    decode_apc,
)

SPRING_A = 'APC:AewoygAhPgj2Ew4Q9hM+CPYTDhD2Ez4IAA=='
SPRING_B = 'APC:AewoygAhPgj2Ew4Q9hM+CA4Q9hMOED4I9hMA'
SPRING_PUBLIC = 'APC:AewoaAAhPgj2E3wQ9hOsCHIQ9hMOED4I9hMA'
NIKITA_A = 'APC:ATwpIgAhDhD2Ez4IDhD2Ez4IDhD2Ez4IDhAA'
NIKITA_B = 'APC:ATwpIgAh9hMOEPYTPgj2Ez4I9hM+CPYTPgj2Ez4I9hM+CAA='


def test_same_doll_different_action_arrays_same_metadata():
    a, b = decode_apc(SPRING_A), decode_apc(SPRING_B)
    delta = compare_apc_shares(a, b)
    assert a.metadata_word == b.metadata_word == 202
    assert a.actions_raw != b.actions_raw
    assert delta.state == 'actions_only'
    assert not delta.changed_header_fields
    assert sum(len(e.before_raw) + len(e.after_raw) for e in delta.action_changes) > 0


def test_same_doll_changed_metadata_and_actions():
    delta = compare_apc_shares(decode_apc(SPRING_A), decode_apc(SPRING_PUBLIC))
    assert delta.state == 'header_and_actions'
    assert delta.changed_header_fields == ('metadata_word',)
    assert delta.same_doll_id and delta.same_character_variant


def test_special_action_words_preserved_with_uncertain_candidates():
    public = decode_apc(SPRING_PUBLIC)
    assert set(public.unknown_words) == OBSERVED_SPECIAL_WORDS
    assert public.special_action_candidates == (
        (3, 4220, 1, 220),
        (5, 2220, 3, 220),
        (6, 4210, 1, 210),
    )
    assert public.skills[2] is None
    assert public.skills[4] is None
    assert public.skills[5] is None


def test_identical_share_and_safe_copy():
    share = decode_apc(NIKITA_A)
    assert compare_apc_shares(share, decode_apc(share.canonical_code)).state == 'identical'
    assert not compare_apc_shares(share, share).action_changes


def test_changed_cycle_header_stays_constant():
    a, b = decode_apc(NIKITA_A), decode_apc(NIKITA_B)
    assert a.header_hex == b.header_hex
    delta = compare_apc_shares(a, b)
    assert delta.state == 'actions_only'
    assert delta.length_before == 10 and delta.length_after == 14
    assert all(edit.kind in ('replace', 'insert', 'delete') for edit in delta.action_changes)


def test_different_doll_not_interpreted_as_local_change():
    delta = compare_apc_shares(decode_apc(SPRING_A), decode_apc(NIKITA_A))
    assert delta.state == 'different_doll'
    assert not delta.same_doll_id
    assert 'character_key' in delta.changed_header_fields


def test_header_only_manipulation_is_not_reclassified_as_game_valid():
    share = decode_apc(SPRING_A)
    raw = bytearray(share.raw)
    raw[3:5] = (0x0068).to_bytes(2, 'little')
    modified = decode_apc(base64.b64encode(raw).decode('ascii'))
    delta = compare_apc_shares(share, modified)
    assert delta.state == 'header_only'
    assert delta.changed_header_fields == ('metadata_word',)
    assert not delta.action_changes


def test_bogus_second_code_is_rejected():
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run(
        [sys.executable, str(root/'tools/analyze_apc.py'), SPRING_A, '--compare', 'invalid!', '--json'],
        capture_output=True, text=True, timeout=10,
    )
    assert run.returncode != 0 and 'APC' in run.stderr


def test_cli_json_differential():
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run(
        [sys.executable, str(root/'tools/analyze_apc.py'), SPRING_A, '--compare', SPRING_PUBLIC, '--json'],
        capture_output=True, text=True, check=True, timeout=10,
    )
    parsed = json.loads(run.stdout)
    assert parsed['comparison']['state'] == 'header_and_actions'
    assert parsed['comparison']['changed_header_fields'] == ['metadata_word']
    assert parsed['comparison']['after_metadata_word'] == 104
    assert parsed['comparison']['action_changes']
    assert not parsed['special_action_candidates']


def test_cli_prints_special_unknowns_without_claiming_confirmed_skill():
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run(
        [sys.executable, str(root/'tools/analyze_apc.py'), SPRING_PUBLIC, '--json'],
        capture_output=True, text=True, check=True, timeout=10,
    )
    parsed = json.loads(run.stdout)
    assert parsed['known_skills'].count(None) == 3
    assert len(parsed['special_action_candidates']) == 3
    assert parsed['unknown_action_words'] == [2220,4210,4220]


def test_gui_source_is_read_only_and_has_second_code_entry():
    root = Path(__file__).resolve().parents[1]
    gui = (root/'src/gfl2tool/qtui/dialogs/apc_analyzer.py').read_text(encoding='utf-8')
    assert 'self.second_entry' in gui
    assert 'compare_apc_shares(' in gui
    assert '.save(' not in gui and '.set_actions(' not in gui
