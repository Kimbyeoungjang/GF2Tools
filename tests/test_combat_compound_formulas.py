"""Compound raw arithmetic and observation-only bindings, never final damage."""
from fractions import Fraction
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.raw_formula_operands import calculate_formula_operands, FORMULAS
from gfl2tool.services.doll_combat.formula_context import calculate_formula_context
from gfl2tool.services.doll_combat.formula_ledger import calculate_formula_ledger
from test_combat_formula_ledger import scenario, query, REV

LA = [(10580101,80,False),(105801011,80,False),(10580501,140,False),(10580503,160,False),
      (10580701,120,False),(105807011,120,False),(105805011,140,True),(105805031,160,True)]

def calc(did,fid,values,rank=0):
    row=calculate_formula_operands(revision=REV,doll_id=did,rank=rank,formula_id=fid,confirmed=True,
        operands=dict(zip(FORMULAS[fid][2]+FORMULAS[fid][3],values,strict=True)))
    assert not row['damage_scoring'] and not row['runtime_binding_confirmed'] and not row['activation_confirmed']
    return Fraction(row['exact_raw_fraction'])

@pytest.mark.parametrize('fid,base,area',LA)
@pytest.mark.parametrize('attack,hp,h,n,k', [('0','0',0,1,0),('1234.125','3456.789',1,1,0),('2000','3000',3,3,6),('99.99','100.01',4,4,2)])
def test_lainie_arithmetic(fid,base,area,attack,hp,h,n,k,did=1058):
    operands=[attack,hp,h]+([n] if area else [])+[k]
    expected=Fraction(attack)*(base+15*k-(20*(n-1) if area else 0))*10+Fraction(hp)*h*100
    assert calc(did,fid,operands)==expected

@pytest.mark.parametrize('fid,base,step,cap',[(10630701,1000,10,1600),(10630702,1200,15,2700)])
@pytest.mark.parametrize('count',[0,1,59,60,61,99,100,101,9999])
def test_welrod_coefficients(fid,base,step,cap,count,did=1063):
    assert calc(did,fid,[count])==min(cap,base+step*count)

@pytest.mark.parametrize('current,initial,expected',[(0,3,0),(2000,3000,0),(3000,3000,0),(4500,3000,50),(3001,3000,Fraction(1,30)),(7500,3000,150)])
def test_growth(current,initial,expected,did=1063):
    assert calc(did,10630711,[current,initial])==expected

@pytest.mark.parametrize('values,expected',[([0,100,0,200],1),([50,100,100,200],1),([49,100,100,200],0),([51,100,100,200],1),(['0.1','0.3','0.2','0.6'],1)])
def test_hp_comparison(values,expected,did=1063):
    assert calc(did,10630907,values)==expected

@pytest.mark.parametrize('did,fid,values',[(1063,10630711,[3000,0]),(1063,10630907,[0,0,0,1]),(1063,10630907,[3,2,1,1]),(1063,10630907,[1,2,3,2]),(1063,10630702,[10000]),(1063,10630701,[59.5]),(1058,10580101,[100,200,5,0]),(1058,10580101,[100,200,0,7]),(1058,105805011,[100,200,0,5,0])])
def test_reject_invalid(did,fid,values):
    with pytest.raises(ValueError):calc(did,fid,values)

@pytest.mark.parametrize('fid,base,area',LA)
@pytest.mark.parametrize('actor',[1,3])
def test_lainie_ledger(fid,base,area,actor,did=1058):
    a=scenario(did,6)
    if actor==3:a['initial_units'].append(dict(unit_id=3,attributes={}))
    next(r for r in a['initial_units'] if r['unit_id']==actor)['attributes']['initial_max_hp']=3000
    tokens=FORMULAS[fid][3]
    roles={'source':1,'actor':actor,'holder':actor}
    a['queries']=[query(fid,0,roles,{t:'holder' for t in tokens},[(actor,int(t.rsplit(':',1)[1])) for t in tokens],current=[dict(unit_id=actor,after_occurrence=0,attributes={'current_attack':2000})])]
    original=deepcopy(a)
    out=calculate_formula_ledger(**a)['queries'][0]
    assert a==original and out['raw_result']==2000*(base+(20 if area else 0))*10
    assert out['binding_trace']['1:pow,1']['unit_id']==actor
    assert out['operand_provenance']['1:max_hp,0']['kind']=='pinned_initial_basis'
    assert not out['legal_state_confirmed']
    a['queries'][0]['roles']['source']=2
    with pytest.raises(ValueError):calculate_formula_ledger(**a)

@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('fid',[10630701,10630702])
def test_welrod_rank_count_context(rank,fid,did=1063):
    a=scenario(did,rank);a['queries']=[query(fid,0,{'actor':1},{'2:1:106307111':'actor'},[(1,106307111)])]
    if (rank<4)==(fid==10630701):
        assert calculate_formula_ledger(**a)['queries'][0]['raw_result']==(1000 if rank<4 else 1200)
    else:
        with pytest.raises(ValueError,match='돌파 범위'):calculate_formula_ledger(**a)


def test_growth_ledger_no_synthetic_count(did=1063):
    a=scenario(did);a['initial_units'][0]['attributes']['initial_max_hp']=3000
    a['queries']=[query(10630711,0,{'actor':1},current=[dict(unit_id=1,after_occurrence=0,attributes={'current_max_hp':3001})])]
    assert Fraction(calculate_formula_ledger(**a)['queries'][0]['exact_raw_fraction'])==Fraction(1,30)
    a['queries'].append(query(10630701,0,{'actor':1},{'2:1:106307111':'actor'}))
    with pytest.raises(ValueError,match='미관측'):calculate_formula_ledger(**a)


def test_hp_comparison_ledger(did=1063):
    a=scenario(did); a['queries']=[query(10630907,0,{'actor':1,'target':2},current=[
        dict(unit_id=1,after_occurrence=0,attributes={'current_hp':1000,'current_max_hp':3000}),
        dict(unit_id=2,after_occurrence=0,attributes={'current_hp':2000,'current_max_hp':6000})])]
    out=calculate_formula_ledger(**a)['queries'][0]
    assert out['raw_result']==1 and out['binding_trace']['2:hp,1']['unit_id']==2
    a['queries'][0]['current_units'][1]['after_occurrence']=1
    with pytest.raises(ValueError):calculate_formula_ledger(**a)


def test_welrod_large_count_context(did=1063):
    out=calculate_formula_context(revision=REV,doll_id=did,rank=4,formula_id=10630702,confirmed=True,
        bindings={'2:1:106307111':'actor'},snapshot={'frame_id':1,'roles':{'actor':1},'units':[
        dict(unit_id=1,frame_id=1,attributes={},buff_counts=[dict(buff_id=106307111,count=9999)])]})
    assert out['raw_result']==2700

@pytest.mark.parametrize('rank',range(7))
def test_welrod_observed_count_lifecycle(rank,did=1063):
    from test_combat_reference_scalars import path, events
    a=scenario(did,rank)
    rows=path(did,rank,106307111,recipient=1)
    rows[-1]['observed_stacks']=50
    a['events']=events(*rows)[1:]
    a['events'] += [dict(event='observe_stack_delta',occurrence=4,recipient_id=1,buff_id=106307111,stacks_before=50,delta=51),
                    dict(event='observe_stack_delta',occurrence=5,recipient_id=1,buff_id=106307111,stacks_before=101,delta=-101)]
    fid=10630701 if rank<4 else 10630702
    a['queries']=[query(fid,n,{'actor':1},{'2:1:106307111':'actor'}) for n in (3,4,5)]
    out=calculate_formula_ledger(**a)['queries']
    assert [r['raw_result'] for r in out]==([1500,1600,1000] if rank<4 else [1950,2700,1200])
    assert [r['operand_provenance']['2:1:106307111']['kind'] for r in out]==['active_ledger','active_ledger','observed_removal']


def test_compound_cli(tmp_path,capsys,did=1063):
    import json
    from gfl2tool.cli import main
    a=scenario(did);a['initial_units'][0]['attributes']['initial_max_hp']=3000
    a['queries']=[query(10630711,0,{'actor':1},current=[dict(unit_id=1,after_occurrence=0,attributes={'current_max_hp':3001})])]
    p=tmp_path/'scenario.json';p.write_text(json.dumps(a))
    main(['combat-doll-formula-operands',str(p)])
    assert Fraction(json.loads(capsys.readouterr().out)['queries'][0]['exact_raw_fraction'])==Fraction(1,30)
