"""Known APC examples and conservative no-write comparison tests."""
import base64
from pathlib import Path

import pytest

from gfl2tool.services.apc_share import compare_apc_cycle, decode_apc

SAMPLES = [
    ('springfield-first', 'AewoygAhPgj2Ew4Q9hM+CPYTDhD2Ez4IAA==', 1047, '321232123'),
    ('springfield-second', 'AewoygAhPgj2Ew4Q9hM+CA4Q9hMOED4I9hMA', 1047, '3212312132'),
    ('nikita-zero', 'ATwpIgAhDhD2Ez4IDhD2Ez4IDhD2Ez4IDhAA', 1055, '1231231231'),
    ('nikita-one', 'ATwpIgAh9hMOEPYTPgj2Ez4I9hM+CPYTPgj2Ez4I9hM+CAA=', 1055, '21232323232323'),
    ('florence-zero', 'AZYppgAh9hM+CPYTPgj2Ez4I9hMA', 1064, '2323232'),
    ('florence-one', 'AZYppgAh9hP2Ez4I9hP2Ez4I9hMA', 1064, '2232232'),
]

@pytest.mark.parametrize('name,code,doll,sequence', SAMPLES)
def test_known_shares(name,code,doll,sequence):
    share = decode_apc('APC:' + code)
    assert share.doll_id_candidate == doll, name
    assert ''.join(str(x) for x in share.skills) == sequence
    assert decode_apc(share.canonical_code).raw == share.raw
    assert share.raw[-1] == 0


def test_unknown_actions_preserved():
    public = decode_apc('APC:AewoaAAhPgj2E3wQ9hOsCHIQ9hMOED4I9hMA')
    assert {4220, 2220, 4210} <= set(public.unknown_words)
    assert None in public.skills
    assert public.metadata_word == 0x68


def test_exact_local_match():
    share=decode_apc(SAMPLES[2][1])
    result=compare_apc_cycle(share,list('1231231231'),expected_doll_id=1055)
    assert result.state == 'match' and result.matched == 10 and result.checked == 10


def test_no_cross_doll_or_unverified_conflation():
    share=decode_apc(SAMPLES[2][1])
    assert compare_apc_cycle(share,list('1231231231'),expected_doll_id=1047).state == 'different_doll'
    partial=compare_apc_cycle(share,['스킬 1','2','이동','1','2','3','1','2','3','1'],expected_doll_id=1055)
    assert partial.state == 'partial'
    assert partial.unknown_local == (1,3)
    assert partial.checked == 8


def test_disagreement_and_length():
    share=decode_apc(SAMPLES[2][1])
    wrong=compare_apc_cycle(share, ['0']+list('231231231'),expected_doll_id=1055)
    assert wrong.state == 'mismatch' and wrong.mismatched == (1,)
    short=compare_apc_cycle(share,['1','2'],expected_doll_id=1055)
    assert short.state=='different_length'


def test_missing_local_cycle():
    assert compare_apc_cycle(decode_apc(SAMPLES[2][1]),[]).state=='no_local_cycle'


@pytest.mark.parametrize('text', ['APC:', 'APC:!!!!', 'APC:한글', 'APC:AAAAAAAAA\nAAAAAAAA', 'APC:'+'A'*5000])
def test_invalid_input(text):
    with pytest.raises(ValueError):decode_apc(text)


def test_rejects_wrong_version_and_trailer():
    valid=bytearray(decode_apc(SAMPLES[2][1]).raw)
    for index,change in [(0,2),(-1,1),(5,0)]:
        corrupted=valid.copy(); corrupted[index]=change
        with pytest.raises(ValueError):decode_apc('APC:'+base64.b64encode(corrupted).decode())


def test_gui_entry_is_read_only_integration():
    root=Path(__file__).resolve().parents[1]/'src/gfl2tool/qtui/dialogs'
    editor=(root/'doll_skill_cycles.py').read_text(encoding='utf-8')
    gui=(root/'apc_analyzer.py').read_text(encoding='utf-8')
    assert 'QPushButton("APC 분석")' in editor
    assert 'APCAnalyzerDialog(doll_id=self.doll_id, local_actions=self._actions' in editor
    assert 'decode_apc(' in gui and 'compare_apc_cycle(' in gui
    assert '.set_actions(' not in gui and '.save(' not in gui


def test_cli_read_only_json_output():
    import subprocess,sys,json
    root=Path(__file__).resolve().parents[1]
    out=subprocess.run([sys.executable,str(root/'tools/analyze_apc.py'),'--json',SAMPLES[2][1]],capture_output=True,text=True,check=True,timeout=10)
    d=json.loads(out.stdout)
    assert d['doll_id_candidate']==1055
    assert d['known_skills']==[int(x) for x in SAMPLES[2][3]]

def test_cli_failure_does_not_write():
    import subprocess,sys
    root=Path(__file__).resolve().parents[1]
    out=subprocess.run([sys.executable,str(root/'tools/analyze_apc.py'),'APC:invalid.'],capture_output=True,text=True,timeout=10)
    assert out.returncode!=0
    assert 'APC' in out.stderr
