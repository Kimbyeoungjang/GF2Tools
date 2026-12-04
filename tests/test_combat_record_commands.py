"""Source-position arithmetic and opt-in raw return comparison (synthetic)."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import struct
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from research_record_commands import ANCHOR_FIELDS, audit, calculate, inventory
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_record_formulas import sample


@pytest.fixture
def rows():
    # Synthetic table encoding, deliberately overlapping numeric IDs.
    def row(fid, expression, template, constants, token):
        return {1:[fid], 2:[expression.encode()], 4:[token.encode()],
                17:[template.encode()], 18:[struct.pack('<'+'d'*len(constants), *constants)]}
    return inventory({'CalculateData':{
        168:row(168,'{0}*1','{0}*{p1}',(1,),'1:Dynamicpostsuppressdamage'),
        61000571:row(61000571,'{0}/2000','{0}/{p1}',(2000,),'1:DynamicPostShieldhp'),
        169:row(169,'{0}*1','{0}*{p1}',(2,),'1:Dynamicpostsuppressdamage'),
        170:row(170,'{0}*1','{0}*{p1}',(1,),'1:Dynamicpostsuppressdamage')},
        'BattleBuffData':{168:{30:[b'2,#168 ,0,1,;2,#1680,0,1,;5,1,352,#61000571,0,0;2,#169,0,1,']}},
        'BattleSkillData':{168:{17:[b'2,#168,0,1,']}}})


def request(rows, fid):
    return dict(formula_id=fid, anchor={k:rows[fid]['command_occurrences'][0][k] for k in ANCHOR_FIELDS},
                operands=['123.456'], confirmed=True)


@pytest.mark.parametrize('fid,divisor', [(168,1),(61000571,2000)])
@pytest.mark.parametrize('value', [0, 1, '123.456', 10**12, -1])
def test_command_arithmetic(rows,fid,divisor,value):
    q=request(rows,fid)
    q['operands']=[value]
    result=calculate(rows,**q)
    assert Fraction(result['exact_raw_fraction'])==Fraction(value)/divisor
    assert not result['runtime_binding_confirmed'] and not result['damage_scoring']


def test_command_inventory(rows):
    out=audit(rows)
    assert (out['formulas'],out['eligible'],out['linked'],out['command_positions'])==(4,2,3,4)
    assert out['synthetic_computed']==15
    assert len(rows[168]['command_occurrences'])==2


@pytest.mark.parametrize('field,value',[('table','BattleSkillData'),('row_id',169),('field',17),
                                       ('command_index',1),('offset',3),('offset',True),('row_id',168.0)])
def test_wrong_anchor(rows,field,value):
    q=request(rows,168)
    q['anchor'][field]=value
    with pytest.raises(ValueError):
        calculate(rows,**q)


@pytest.mark.parametrize('fid',[169,170])
def test_blocked_formula(rows,fid):
    q=request(rows,168)
    q['formula_id']=fid
    with pytest.raises(ValueError):
        calculate(rows,**q)


@pytest.mark.parametrize('values',[[],[1,2],[True],['NaN'],{'0':1}])
def test_invalid_operand(rows,values):
    q=request(rows,168)
    q['operands']=values
    with pytest.raises(ValueError):
        calculate(rows,**q)


@pytest.mark.parametrize('observed,match,delta',[('123.456',True,'0'),('123',False,'-57/125'),('124',False,'68/125')])
def test_raw_observation_comparison(rows,observed,match,delta):
    q=request(rows,168)
    out=calculate(rows,**q,observed_raw_return=observed)
    assert out['comparison']['exact_match'] is match
    assert out['comparison']['observed_minus_calculated']==delta


@pytest.mark.parametrize('observed,match,delta', [(360000,True,'0'),(359999,False,'-1'),('360000.125',False,'1/8')])
def test_replay_comparison_isolated(observed,match,delta,did=1063):
    args,record=sample(did)
    base=replay_team_sequence(**args)
    record['queries'][1]['observed_raw_return']=observed
    original=deepcopy(record)
    out=replay_team_sequence(**args,record_observations=record)
    query=out.pop('record_formula_ledger')['queries'][1]
    assert query['raw_return_comparison']['exact_match'] is match
    assert query['raw_return_comparison']['observed_minus_calculated']==delta
    assert not query['raw_return_comparison']['damage_scoring']
    assert out==base and record==original


@pytest.mark.parametrize('observed',[True,None,1.5,'NaN','Infinity','1e101','not a number','1e-101',10**18+1])
def test_invalid_replay_return(observed,did=1063):
    args,record=sample(did)
    record['queries'][1]['observed_raw_return']=observed
    with pytest.raises(ValueError):
        replay_team_sequence(**args,record_observations=record)


def test_conflicting_replay_return(did=1063):
    args,record=sample(did)
    record['queries'][1]['observed_raw_return']=360000
    record['queries'].insert(2,dict(record['queries'][1],observed_raw_return=359999))
    with pytest.raises(ValueError,match='관측 반환값 불일치'):
        replay_team_sequence(**args,record_observations=record)


def test_signed_raw_return(did=1063):
    args,record=sample(did)
    record['queries'][1].update(formula_id=10630905,observed_raw_return=-1200)
    out=replay_team_sequence(**args,record_observations=record)
    assert out['record_formula_ledger']['queries'][1]['raw_return_comparison']['exact_match']
