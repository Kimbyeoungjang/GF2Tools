from fractions import Fraction
from pathlib import Path
import struct
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from audit_calculate_metadata import (audit, evaluate_candidates, interval_matches,
                                           interval_profile, parse_intervals, reference_inventory)


def row(expr='{0}', template='{0}', constants=(), intervals=None):
    r={1:[1],2:[expr.encode()],17:[template.encode()],18:[struct.pack('<'+'d'*len(constants),*constants)]}
    if intervals is not None:
        r[12]=[';'.join(intervals).encode()]
    return r


@pytest.mark.parametrize('tokens,value,expected', [
    (['[,0]:500','[0,1]:600','[1,2]:700'], 0, [[0,1],[1],[0]]),
    (['[0,1]:150','(1,2]:300','[3,]:600'], 1, [[0],[1],[0]]),
    (['[0,1]:150','(1,2]:300','[3,]:600'], Fraction(5,2), [[],[],[]]),
    (['[-100,0]:500','[-200,-100]:1000','[,-200]:2000'], -100, [[0,1],[0],[1]]),
    (['[0,3]:1','[3,]:0'], 3, [[0,1],[1],[0]]),
    (['[,]:1'], 0, [[0],[0],[0]]),
    (['[0,0]:1'], 0, [[0],[],[]]),
])
def test_boundary_candidates(tokens,value,expected):
    rules=parse_intervals(tokens)
    for p, matches in zip(('literal','left_closed','right_closed'),expected):
        assert [i for i,r in enumerate(rules) if interval_matches(r,value,p)] == matches


@pytest.mark.parametrize('tokens',[[],['[2,1]:1'],['[0,1]:nan'],['[0,1]:$(1;2)'],['[0,1]:$(x)'],['[0,1]:'],['[0,1]1'],['[0,1]:$(1+2']])
def test_bad_interval(tokens):
    with pytest.raises(ValueError):
        parse_intervals(tokens)


def test_dynamic_original_shape():
    # CalculateData 106608123: operand 2 occurs only in the interval branch.
    tokens=['[,0]:0','[0,]:$((({0}-{1})*5*0.1d)>({2}*3*0.1d)?({2}*3*0.1d):(({0}-{1})*5*0.1d))']
    r=row('{0}-{1}','{0}-{1}',intervals=tokens)
    out=evaluate_candidates(r,{0:2000,1:1000,2:1200})
    assert out['body']=={'numerator':1000,'denominator':1}
    assert out['argument_indexes']==[0,1,2]
    assert out['interval_hypotheses']['literal']['candidates'][0]['result']=={'numerator':360,'denominator':1}
    assert not out['final_value_confirmed'] and not out['damage_scoring']
    with pytest.raises(ValueError):
        evaluate_candidates(r,{0:2000,1:1000})


@pytest.mark.parametrize('value,expected', [(0,0),(4,400),(5,500),(6,500)])
def test_dynamic_cap(value,expected):
    r=row('{0}*100','{0}*{p1}',(100,),['[500,]:500','[0,500]:$({0}*100)'])
    out=evaluate_candidates(r,{0:value})
    assert {c['result']['numerator'] for c in out['interval_hypotheses']['literal']['candidates']}=={expected}


def test_branch_error_is_not_numeric():
    out=evaluate_candidates(row(intervals=['[0,]:$(1/{1})']),{0:1,1:0})
    assert out['interval_hypotheses']['literal']['candidates'][0]['error']=='division by zero'
    assert not out['final_value_confirmed']


@pytest.mark.parametrize('values',[{}, {0:True}, {0:1,1:2}, {False:1}, {0:'NaN'}])
def test_strict_operands(values):
    with pytest.raises(ValueError):
        evaluate_candidates(row(),values)


def test_body_only_and_mismatch():
    r=row('{0}*50','{0}*{p1}',(50,)) | {4:[b'1:Dynamicpotentialconsume']}
    out=evaluate_candidates(r,{0:3})
    assert out['body']['numerator']==150 and out['interval_hypotheses']=={}
    assert out['metadata_fields']==[4] and not out['final_value_confirmed']
    with pytest.raises(ValueError,match='template mismatch'):
        evaluate_candidates(row('{0}*50','{0}*{p1}',(20,)),{0:3})


def test_sparse_arguments_not_filled():
    assert evaluate_candidates(row('{0}+{3}','{0}+{3}'),{0:2,3:4})['body']['numerator']==6
    with pytest.raises(ValueError):
        evaluate_candidates(row('{0}+{3}','{0}+{3}'),{0:2,1:0,2:0,3:4})


def test_interval_probes_detect_gaps_and_overlaps():
    probes=interval_profile(parse_intervals(['[0,1]:100','[1,2]:200','[3,]:300']))
    assert any(p['matches']['literal']==[0,1] for p in probes)
    assert any(p['value']=={'numerator':5,'denominator':2} and not p['matches']['literal'] for p in probes)


def test_reference_collision_no_dereference():
    r=row() | {7:[b'2:1:100'],3:[b'1:pow,0']}
    tables={'CalculateData':{1:r,100:row('1','{p1}',(1,)) | {1:[100]}},'BattleBuffData':{100:{}},'BattleSkillData':{100:{}}}
    inv=reference_inventory(tables)
    assert inv['field7_id_matches']==[dict(prefix='2',subtype='1',tables=['BattleBuffData','BattleSkillData','CalculateData'],count=1)]
    result=audit(tables)
    assert result['record_count']==2 and not result['runtime_binding_confirmed']


def test_exact_command_occurrences():
    from audit_calculate_metadata import command_occurrences
    tables={'BattleBuffData':{5:{21:[b'101,pow,#12;101,pow,#123;101,pow,#12,#12']}},'BattleSkillData':{7:{17:[b'1,2,#12']}}}
    refs=command_occurrences(tables,{12})[12]
    assert [(x['table'],x['command_index']) for x in refs]==[('BattleBuffData',0),('BattleBuffData',2),('BattleBuffData',2),('BattleSkillData',0)]
    assert refs[1]['offset']!=refs[2]['offset']
