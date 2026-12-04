"""Independent source arithmetic and observation-only state binding."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import pytest

from gfl2tool.services.doll_combat.raw_formula_operands import calculate_formula_operands
from gfl2tool.services.doll_combat.formula_context import calculate_formula_context
from gfl2tool.services.doll_combat.formula_ledger import calculate_formula_ledger
from test_combat_formula_ledger import scenario, query, REV

CASES = [
    (1067,106708010,0,'1:shield_armor,1','current_defense','actor',15,100,None),
    (1067,106708020,2,'1:shield_armor,1','current_defense','actor',3,10,None),
    (1067,106708031,6,'1:shield_armor,1','current_defense','actor',7,10,None),
    (1042,10420823,3,'1:shield_armor,0','initial_defense','source',3,10,None),
    (1084,10840403,0,'1:shield_armor,0','initial_defense','holder',15,100,150),
    (1058,10580821,0,'1:max_hp,0','initial_max_hp','actor',1,12,300),
    (1058,10580822,3,'1:max_hp,0','initial_max_hp','actor',1,6,600),
]

@pytest.mark.parametrize('did,fid,rank,token,basis,role,num,den,cap',CASES)
@pytest.mark.parametrize('value',['0','0.125','999.999','1000','3599.999','3600','3600.001','1e12'])
def test_scalar_arithmetic(did,fid,rank,token,basis,role,num,den,cap,value):
    row=calculate_formula_operands(revision=REV,doll_id=did,rank=rank,formula_id=fid,operands={token:value},confirmed=True)
    expected=Fraction(value)*num/den
    if cap is not None: expected=min(expected,cap)
    assert Fraction(row['exact_raw_fraction'])==expected
    assert row['decimal_approximate']==(Fraction(row['raw_result'])!=expected)
    assert not row['damage_scoring'] and not row['activation_confirmed']


@pytest.mark.parametrize('did,fid,rank,token,basis,role,num,den,cap',CASES)
def test_state_binding(did,fid,rank,token,basis,role,num,den,cap):
    a=scenario(did,rank)
    uid=2 if role=='holder' else 1
    roles={role:uid,'recipient':1}
    a['initial_units'][uid-1]['attributes']['base_defense']=800
    a['initial_units'][uid-1]['attributes']['initial_defense']=1000
    current=[dict(unit_id=uid,after_occurrence=0,attributes={'current_defense':2000})]
    if basis=='initial_max_hp': a['initial_units'][uid-1]['attributes'][basis]=2501
    a['queries']=[query(fid,0,roles,current=current)]
    before=deepcopy(a)
    result=calculate_formula_ledger(**a)['queries'][0]
    assert a==before
    val={'current_defense':2000,'initial_defense':1000,'initial_max_hp':2501}[basis]
    expected=Fraction(val)*num/den
    if cap is not None: expected=min(expected,cap)
    assert Fraction(result['exact_raw_fraction'])==expected
    assert result['binding_trace'][token]['unit_id']==uid
    assert result['operand_provenance'][token]['kind']==('current_observation' if basis.startswith('current') else 'pinned_initial_basis')
    if basis=='current_defense': a['queries'][0]['current_units']=[]
    else: del a['initial_units'][uid-1]['attributes'][basis]
    with pytest.raises(ValueError): calculate_formula_ledger(**a)


@pytest.mark.parametrize('did,fid,rank,valid',[(1067,106708010,1,True),(1067,106708010,2,False),
    (1067,106708020,1,False),(1067,106708020,5,True),(1067,106708031,5,False),
    (1067,106708031,6,True),(1042,10420823,2,False),(1042,10420823,6,True),
    (1058,10580821,3,False),(1058,10580822,2,False),(1058,10580822,6,True)])
def test_rank_context(did,fid,rank,valid):
    _,_,_,_,basis,role,*_=next(c for c in CASES if c[1]==fid)
    a=dict(revision=REV,doll_id=did,rank=rank,formula_id=fid,confirmed=True,bindings={},
           snapshot=dict(frame_id=1,roles={role:1},units=[dict(unit_id=1,frame_id=1,attributes={basis:1234},buff_counts=[])]))
    if valid: assert calculate_formula_context(**a)['raw_result']>0
    else:
        with pytest.raises(ValueError,match='돌파 범위'): calculate_formula_context(**a)


@pytest.mark.parametrize('fid',[10650821,10650822])
@pytest.mark.parametrize('key',[0,1])
@pytest.mark.parametrize('shield',['0','499.999','500','999.999','1000','2350.125'])
def test_shield_raw(fid,key,shield,did=1065):
    result=calculate_formula_operands(revision=REV,doll_id=did,rank=6,formula_id=fid,confirmed=True,
                       operands={'2:shield_hp_type3,1':shield,'2:1:10650908':key})
    assert Fraction(result['exact_raw_fraction'])==Fraction(shield)/(1000-500*key)
    assert not result['stack_rounding_confirmed'] and not result['damage_scoring']


@pytest.mark.parametrize('fid',[10650821,10650822])
def test_shield_ledger(fid,did=1065):
    a=scenario(did,0)
    binding={'2:shield_hp_type3,1':'recipient','2:1:10650908':'recipient'}
    a['queries']=[query(fid,0,{'source':1,'recipient':2},binding,absent=[(2,10650908)],
        current=[dict(unit_id=2,after_occurrence=0,attributes={'current_special_shield':'1750.5'})])]
    result=calculate_formula_ledger(**a)['queries'][0]
    assert result['raw_result']==Decimal('1.7505')
    assert result['operand_provenance']['2:1:10650908']['kind']=='explicit_absence'
    for field in ('bindings','current_units','observed_absent'):
        b=deepcopy(a); b['queries'][0][field]={} if field=='bindings' else []
        with pytest.raises(ValueError): calculate_formula_ledger(**b)


@pytest.mark.parametrize('key',[-1,2,True])
def test_shield_key_reject(key,did=1065):
    with pytest.raises(ValueError): calculate_formula_operands(revision=REV,doll_id=did,rank=0,formula_id=10650821,confirmed=True,
                       operands={'2:shield_hp_type3,1':1000,'2:1:10650908':key})


def test_holder_not_owner(did=1084):
    a=scenario(did); a['initial_units'][1]['attributes']['initial_defense']=500
    a['queries']=[query(10840403,0,{'holder':2,'recipient':1})]
    assert calculate_formula_ledger(**a)['queries'][0]['raw_result']==75
    a['queries'][0]['roles']['recipient']=2
    with pytest.raises(ValueError,match='소유 역할'): calculate_formula_ledger(**a)


def test_initial_defense_cannot_be_overwritten(did=1042):
    a=scenario(did,3); a['initial_units'][0]['attributes']['initial_defense']=1000
    a['queries']=[query(10420823,0,{'source':1},current=[dict(unit_id=1,after_occurrence=0,attributes={'initial_defense':3000})])]
    with pytest.raises(ValueError): calculate_formula_ledger(**a)
