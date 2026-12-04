"""Explicit damage record arithmetic; no guessed runtime counter or HP loss."""
from copy import deepcopy
from fractions import Fraction
import json
import pytest
from gfl2tool.services.doll_combat.raw_formula_operands import calculate_formula_operands
from gfl2tool.services.doll_combat.record_formulas import RECORD_FORMULAS
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_team_survival import REV, m, start, hit

H='1:Currenthurtrecord'; M='1:Maxhurtrecord'; D='1:Dynamicmakepostdamage'
CASES=[(1063,10630402,[3000,1200],750000),(1063,106304021,[3000,1200],1500000),
       (1063,10630905,[1200],-1200),(1063,106307012,[1,3],Fraction(100,3)),
       (1063,106307022,[1,3],60),(1063,106308014,[1200],360000),
       (1063,1063080151,[1200],240000),(1058,105809091,['123.45'],Fraction('12.345')),
       (1058,105809092,['123.45'],Fraction('18.5175'))]

def calc(did,fid,args,rank=0):
    _,_,f3,f4,f7,*_=RECORD_FORMULAS[fid]
    out=calculate_formula_operands(revision=REV,doll_id=did,rank=rank,formula_id=fid,confirmed=True,
                                   operands=dict(zip(f3+f4+f7,args,strict=True)))
    assert not out['damage_scoring'] and not out['runtime_binding_confirmed'] and not out['activation_confirmed']
    return out

@pytest.mark.parametrize('did,fid,args,expected',CASES)
@pytest.mark.parametrize('rank',[0,3,6])
def test_raw_record(did,fid,args,expected,rank):
    out=calc(did,fid,args,rank)
    assert Fraction(out['exact_raw_fraction'])==expected
    assert out['command_reference_found']==(fid not in (106307012,106307022))

@pytest.mark.parametrize('count',range(8))
@pytest.mark.parametrize('record',['0','1.25','1000'])
def test_record_reduction(count,record,did=1063):
    assert Fraction(calc(did,106307121,[record,count])['exact_raw_fraction'])==-Fraction(record)*min(Fraction(1,2),Fraction(count,10))

@pytest.mark.parametrize('did,fid,args',[(1063,106307012,[1,0]),(1063,106307022,[-1,2]),(1063,106307121,[10,1.5]),(1063,106307121,[10,True]),(1063,106307121,[10,10000]),(1058,105809091,['NaN']),(1058,105809092,[-1]),(1063,10630402,[True,100]),(1058,106308014,[100])])
def test_rejected_operands(did,fid,args):
    with pytest.raises(ValueError):calc(did,fid,args)

@pytest.mark.parametrize('did',[1063,1058])
def test_profile_records(did):
    from gfl2tool.services.doll_combat.profile import doll_combat_profile
    rows=doll_combat_profile(revision=REV,doll_id=did,rank=6)['raw_formula_operand_references']
    assert {r['formula_id'] for r in rows if 'field4' in r}=={fid for fid,s in RECORD_FORMULAS.items() if s[0]==did}


def sample(did=1063):
    a=dict(revision=REV,members=[m(1,did),m(2,1022)],model=SEQUENCE_MODEL,tololo_initial=[],events=[start(),hit(2),start(3,2)])
    obs=[]; qs=[]
    for n,value in [(1,0),(2,1200),(3,100)]:
        obs.append(dict(after_occurrence=n,record_unit_id=1,record_scope_id=8,token=H,value=value))
        qs.append(dict(after_occurrence=n,formula_unit_id=1,formula_id=106308014,record_unit_id=1,record_scope_id=8,other_operands={}))
    return a,dict(observations=obs,queries=qs,confirmed=True)


def test_sequence_record_checkpoints(did=1063):
    a,b=sample(); original=deepcopy(b); baseline=replay_team_sequence(**a)
    out=replay_team_sequence(**a,record_observations=b)
    rows=out.pop('record_formula_ledger')['queries']
    assert [r['raw_result'] for r in rows]==[0,360000,30000]
    assert all(r['record_trace'][H]['record_scope_id']==8 for r in rows)
    assert baseline==out and b==original

@pytest.mark.parametrize('case',['missing','duplicate','other_scope','other_unit','future','stale','owner','reverse','unconfirmed','extra','bool','unknown_token','unknown_formula','negative','float_id'])
def test_bad_record_queries(case,did=1063):
    a,b=sample(); obs=b['observations']; qs=b['queries']
    if case=='missing':obs.pop(0)
    elif case=='duplicate':obs.append(deepcopy(obs[0]))
    elif case=='other_scope':qs[0]['record_scope_id']=9
    elif case=='other_unit':qs[0]['record_unit_id']=2
    elif case=='future':obs[-1]['after_occurrence']=4
    elif case=='stale':qs[-1]['after_occurrence']=2
    elif case=='owner':qs[0]['formula_unit_id']=2
    elif case=='reverse':qs.reverse()
    elif case=='unconfirmed':b['confirmed']=False
    elif case=='extra':obs.append(dict(obs[0],record_scope_id=7))
    elif case=='bool':qs[0]['after_occurrence']=True
    elif case=='unknown_token':obs[0]['token']='1:unknown'
    elif case=='unknown_formula':qs[0]['formula_id']=123
    elif case=='negative':obs[0]['value']=-1
    elif case=='float_id':qs[0]['record_scope_id']=8.0
    with pytest.raises(ValueError):replay_team_sequence(**a,record_observations=b)


def test_ratio_scope_and_reuse(did=1063):
    a,b=sample(); b['observations']=b['observations'][1:2]; b['observations'].append(dict(b['observations'][0],token=M,value=3000))
    q=dict(b['queries'][1],formula_id=106307012); b['queries']=[q,dict(q,formula_id=106307022)]
    result=replay_team_sequence(**a,record_observations=b)['record_formula_ledger']['queries']
    assert [r['raw_result'] for r in result]==[40,60]
    b['observations'][1]['record_scope_id']=9
    with pytest.raises(ValueError):replay_team_sequence(**a,record_observations=b)


def test_lainie_record_increments_separate(did=1058):
    a,b=sample(did); b['observations']=[dict(b['observations'][1],token=D,value=2000,record_unit_id=99)]
    q=dict(b['queries'][1],record_unit_id=99,formula_id=105809091); b['queries']=[q,dict(q,formula_id=105809092)]
    rows=replay_team_sequence(**a,record_observations=b)['record_formula_ledger']['queries']
    assert [r['raw_result'] for r in rows]==[200,300]
    assert all(not r['damage_scoring'] for r in rows)


def test_explicit_operand_conflict(did=1063):
    a,b=sample(); b['observations']=b['observations'][1:2]
    q=dict(b['queries'][1],formula_id=10630402,other_operands={'1:max_hp,1':3000})
    b['queries']=[q,dict(q,other_operands={'1:max_hp,1':4000})]
    with pytest.raises(ValueError,match='피연산자 불일치'):replay_team_sequence(**a,record_observations=b)


def test_cli(capsys,tmp_path,did=1063):
    from gfl2tool.cli import main
    p=tmp_path/'record.json'; p.write_text(json.dumps(dict(revision=REV,doll_id=did,rank=0,formula_id=106307121,confirmed=True,operands={H:1000,'2:1:10630702':5})))
    main(['combat-doll-formula-operands',str(p)])
    assert Fraction(json.loads(capsys.readouterr().out)['exact_raw_fraction'])==-500
