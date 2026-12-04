from fractions import Fraction
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.buff_reference_data import BUFF_SCALARS
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics

REV='1216453'
GRADES,_=_rank_catalog()
CASES=[(did,rank,sid) for (did,rank),rows in sorted(GRADES.items()) for sid in sorted({r['skill_id'] for r in rows})]
def run(did,rank,mechanic,**state):
    return resolve_doll_mechanics(revision=REV,doll_id=did,rank=rank,mechanic=mechanic,state=state)['result']

@pytest.mark.parametrize('did,rank,sid',CASES)
def test_all_skill_links_and_buff_receipts(did,rank,sid):
    module=BY_DOLL[did]; catalog=module.SKILL_REFERENCE_NODES
    parent=catalog[sid]
    refs={r[2] for r in parent[0]} | {r[1] for r in parent[2] if r[2]} | {sid}
    result=run(did,rank,'skill_links',skill_id=sid)
    assert {n['skill_id'] for n in result['nodes']}==refs
    assert sum(n['is_parent'] for n in result['nodes'])==1
    observations=[];expected=[]
    for node in result['nodes']:
        i=node['skill_id'];f3,grants,calls,unresolved=catalog[i]
        assert [(r['index'],r['raw_tag'],r['skill_id']) for r in node['field3_references']]==list(f3)
        assert [(r['index'],r['raw_operand'],r['exact_skill_id'],tuple(r['raw_flags'])) for r in node['opcode13_references']]==[(j,v,v if yes else None,flags) for j,v,yes,flags in calls]
        for row, (j,selector,bid,amount,flags) in zip(node['buff_commands'],grants,strict=True):
            assert (row['command_index'],row['raw_selector'],row['buff_id'],tuple(row['raw_flags']))==(j,selector,bid,flags)
            assert row['literal_quantity']==(amount if type(amount) is int else None)
            assert row['quantity_formula_id']==(amount[1] if isinstance(amount,tuple) else None)
            observations.append(dict(source_skill_id=i,command_index=j,recipient_id=7,observed_quantity=2));expected.append(bid)
    if observations:
        before=deepcopy(observations)
        rec=run(did,rank,'buff_receipts',skill_id=sid,receipts=observations)['receipts']
        assert observations==before and [r['buff_id'] for r in rec]==expected
        for row in rec:
            assert row['observed_quantity']==2
            assert [(r['property_index'],r['property_name'],r['operand_slot'],r['raw_value']) for r in row['scalar_operands']]==list(BUFF_SCALARS.get(row['buff_id'],()))

SHIELDS=[(did,rank,sid) for did,rank,sid in CASES if sid in getattr(BY_DOLL[did],'SHIELD_RECEIPTS',{})]
@pytest.mark.parametrize('did,rank,sid',SHIELDS)
def test_shields_all_ranks(did,rank,sid):
    bid,basis,rate,cap,step,extra,mode=BY_DOLL[did].SHIELD_RECEIPTS[sid]
    targets=[dict(target_id=1,target_max_hp='3000.25')] if mode=='self' else [dict(target_id=2,target_max_hp='1000.25')]
    count=3 if step else 0
    result=run(did,rank,'shield_receipts',skill_id=sid,source_id=1,source_basis_value='3000.25',recipients=targets,confirmed_other_allies=count)
    v=Fraction('3000.25')*rate/1000;ceiling=Fraction(targets[0]['target_max_hp'])*cap/1000 if cap is not None else None
    assert result['buff_id']==bid and Fraction(result['targets'][0]['nominal_base'])==v
    assert Fraction(result['targets'][0]['base_capped_without_other_modifiers'])==(min(v,ceiling) if ceiling is not None else v)
    assert Fraction(result['displayed_grant_bonus_percent'])==Fraction(step*count+extra,10)

FORMULAS=[]
for did,rank,sid in CASES:
    m=BY_DOLL[did]; n=m.SKILL_REFERENCE_NODES[sid]; ids={sid}|{x[2] for x in n[0]}|{x[1] for x in n[2] if x[2]}
    for i in ids:
        for j,_,_,amount,_ in m.SKILL_REFERENCE_NODES[i][1]:
            if isinstance(amount,tuple):FORMULAS.append((did,rank,sid,i,j,amount[1]))
@pytest.mark.parametrize('did,rank,sid,source,j,formula',FORMULAS)
def test_quantity_formula(did,rank,sid,source,j,formula):
    base,coefs,refs=BY_DOLL[did].BUFF_QUANTITY_FORMULAS[formula]
    for v in (0,1,7):
        result=run(did,rank,'buff_quantity_formula',skill_id=sid,source_skill_id=source,command_index=j,confirmed_arguments=[v]*len(coefs))
        assert result['raw_quantity']==base+v*sum(coefs) and result['source_references']==list(refs)

def test_buff_receipts_duplicates_and_owner():
    row=dict(source_skill_id=10390701,command_index=0,recipient_id=1,observed_quantity=1)
    for receipts in ([row,row],[row|{'source_skill_id':10530401}],[row|{'command_index':999}],[row|{'observed_quantity':True}],[]):
        with pytest.raises(ValueError):run(1039,0,'buff_receipts',skill_id=10390701,receipts=receipts)
    with pytest.raises(ValueError):run(1053,0,'skill_links',skill_id=10390701)

def test_shield_target_restrictions():
    base=dict(skill_id=10390701,source_id=1,source_basis_value=3000,recipients=[dict(target_id=2,target_max_hp=3500)],confirmed_other_allies=0)
    for update in ({'recipients':[dict(target_id=1,target_max_hp=3500)]},{'recipients':base['recipients']*2},{'confirmed_other_allies':1},{'source_basis_value':'NaN'},{'skill_id':10390403}):
        with pytest.raises(ValueError):run(1039,0,'shield_receipts',**(base|update))
    with pytest.raises(ValueError):run(1053,0,'shield_receipts',**(base|{'skill_id':10530401,'recipients':[dict(target_id=1,target_max_hp=3500)]}))

def test_formula_wrong_inputs():
    for args in ([],[True],[-1],[1,2]):
        with pytest.raises(ValueError):run(1043,0,'buff_quantity_formula',skill_id=10430501,source_skill_id=10430501,command_index=1,confirmed_arguments=args)

def test_catalog_counts():
    rows=doll_combat_catalog(revision=REV)['dolls'];assert len(rows)==67
    assert sum(r['rank_skills_with_links'] for r in rows)==412
    assert sum(r['shield_receipt_skills'] for r in rows)==14
    assert sum(r['buff_quantity_formulas'] for r in rows)==4
    assert sum(r['distinct_rank_skill_ids'] for r in rows)==582
