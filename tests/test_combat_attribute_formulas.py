"""Independent arithmetic and frame/ledger integration; no inferred activation."""
from copy import deepcopy
from fractions import Fraction
from decimal import Decimal
import pytest

from gfl2tool.services.doll_combat.raw_formula_operands import ATTRIBUTE_FORMULAS, calculate_formula_operands
from gfl2tool.services.doll_combat.formula_context import calculate_formula_context
from gfl2tool.services.doll_combat.formula_ledger import calculate_formula_ledger
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from test_combat_formula_ledger import scenario, query, REV

# Independent expected values and known contextual ranks, not generated from implementation.
CASES = [
    (1080,10800702,6,'1:crit_mult,0','initial_raw_critical_damage_permille','source',3,10,None),
    (1084,10840401,0,'1:pow,0','initial_attack','source',5,100,100),
    (1084,10840402,4,'1:pow,0','initial_attack','source',15,100,300),
    (1065,10650801,0,'1:pow,0','initial_attack','source',2000,1,None),
    (1065,10650803,6,'1:pow,0','initial_attack','source',3000,1,None),
    (1081,108105011,5,'1:pow,0','initial_attack','recipient',5,100,None),
    (1081,108105021,6,'1:pow,0','initial_attack','recipient',20,100,None),
    (1070,10700501,0,'2:max_hp,0','initial_max_hp','recipient',3,10,None),
]


@pytest.mark.parametrize('did,fid,rank,token,basis,role,num,den,cap',CASES)
@pytest.mark.parametrize('value',['0','0.125','1999.999','2000','2000.001','5000','1000000000000'])
def test_arithmetic(did,fid,rank,token,basis,role,num,den,cap,value):
    result=calculate_formula_operands(revision=REV,doll_id=did,rank=rank,formula_id=fid,
                                     operands={token:value},confirmed=True)
    expected=Fraction(value)*num/den
    if cap is not None:
        expected=min(expected,cap)
    assert Fraction(result['raw_result'])==expected
    assert result['reference_basis']==basis and result['reference_role']==role
    assert not result['activation_confirmed'] and not result['attribute_application_confirmed']
    assert not result['damage_scoring'] and not result['runtime_binding_confirmed']


def frame(did,fid,rank,basis,role):
    return dict(revision=REV,doll_id=did,rank=rank,formula_id=fid,confirmed=True,bindings={},
                snapshot=dict(frame_id=5,roles={role:1,'target':2},units=[
                    dict(unit_id=1,frame_id=5,attributes={basis:'2500.125','current_attack':9000},buff_counts=[]),
                    dict(unit_id=2,frame_id=5,attributes={basis:100},buff_counts=[])]))


@pytest.mark.parametrize('did,fid,rank,token,basis,role,num,den,cap',CASES)
def test_frame_and_ledger(did,fid,rank,token,basis,role,num,den,cap):
    a=frame(did,fid,rank,basis,role)
    before=deepcopy(a)
    out=calculate_formula_context(**a)
    assert a==before
    assert out['binding_trace'][token]['unit_id']==1 and out['binding_trace'][token]['role_defaulted']
    expected=Fraction('2500.125')*num/den
    if cap is not None:
        expected=min(expected,cap)
    assert Fraction(out['raw_result'])==expected
    s=scenario(did,rank)
    s['initial_units'][0]['attributes'][basis]='2500.125'
    s['queries']=[query(fid,0,{role:1,'target':2})]
    original=deepcopy(s)
    row=calculate_formula_ledger(**s)['queries'][0]
    assert s==original and Fraction(row['raw_result'])==expected
    assert row['operand_provenance'][token]['kind']=='pinned_initial_basis'
    assert not row['activation_confirmed'] and not row['damage_scoring']
    s['queries'][0]['roles'][role]=2
    with pytest.raises(ValueError,match='소유 역할'):
        calculate_formula_ledger(**s)


@pytest.mark.parametrize('did,fid,rank,token,basis,role,num,den,cap',CASES)
@pytest.mark.parametrize('case',['wrong_role','missing_basis','stale','negative','unconfirmed','wrong_doll'])
def test_frame_reject(did,fid,rank,token,basis,role,num,den,cap,case):
    a=frame(did,fid,rank,basis,role)
    if case=='wrong_role': a['bindings'][token]='target'
    elif case=='missing_basis': del a['snapshot']['units'][0]['attributes'][basis]
    elif case=='stale': a['snapshot']['units'][0]['frame_id']=4
    elif case=='negative': a['snapshot']['units'][0]['attributes'][basis]=-1
    elif case=='unconfirmed': a['confirmed']=False
    elif case=='wrong_doll': a['doll_id']=1022
    with pytest.raises(ValueError): calculate_formula_context(**a)


@pytest.mark.parametrize('did,fid,rank,basis,role',[(1081,108105011,6,'initial_attack','recipient'),
    (1081,108105021,5,'initial_attack','recipient'),(1065,10650803,5,'initial_attack','source')])
def test_context_rank_reject(did,fid,rank,basis,role):
    with pytest.raises(ValueError,match='돌파 범위'):
        calculate_formula_context(**frame(did,fid,rank,basis,role))


@pytest.mark.parametrize('did,fid,rank,token,basis,role,num,den,cap',CASES)
def test_profile(did,fid,rank,token,basis,role,num,den,cap):
    rows=doll_combat_profile(revision=REV,doll_id=did,rank=rank)['raw_formula_operand_references']
    row=next(r for r in rows if r['formula_id']==fid)
    assert row['reviewed_source_buff_ids']==list(ATTRIBUTE_FORMULAS[fid][-2])
    assert row['reference_basis']==basis and not row['activation_confirmed']


@pytest.mark.parametrize('did,fid,basis,role',[(1080,10800702,'initial_raw_critical_damage_permille','source'),
    (1070,10700501,'initial_max_hp','recipient')])
def test_static_basis_cannot_be_overridden(did,fid,basis,role):
    s=scenario(did,0)
    s['initial_units'][0]['attributes'][basis]=2500
    s['queries']=[query(fid,0,{role:1},current=[dict(unit_id=1,after_occurrence=0,attributes={basis:1000})])]
    with pytest.raises(ValueError): calculate_formula_ledger(**s)


def test_cli(tmp_path,capsys,did=1070):
    import json
    from gfl2tool.cli import main
    a=frame(did,10700501,0,'initial_max_hp','recipient')
    p=tmp_path/'scenario.json'
    p.write_text(json.dumps(a),encoding='utf-8')
    main(['combat-doll-formula-operands',str(p)])
    assert Decimal(json.loads(capsys.readouterr().out)['raw_result'])==Decimal('750.0375')
