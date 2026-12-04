import copy
import json
from pathlib import Path
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.formula_context import calculate_formula_context
from gfl2tool.services.doll_combat.raw_formula_operands import FORMULAS

ROOT = Path(__file__).resolve().parents[1]


def suomi():
    return json.loads((ROOT/'examples/formula_context_SYNTHETIC.json').read_text())


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('count',range(5))
def test_suomi(rank,count,did=1039):
    args=suomi(); args['rank']=rank
    args['snapshot']['units'][1]['buff_counts'][0]['count']=count
    result=calculate_formula_context(**args)
    assert result['raw_result']==450*count
    assert result['binding_trace']['1:shield_armor,0']['unit_id']==101
    assert not result['runtime_binding_confirmed'] and not result['damage_scoring']


@pytest.mark.parametrize('did,fid,rank,attributes,counts,bindings,expected',[
    (1072,107208011,0,{'initial_attack':599,'current_attack':1200},[],{'1:pow,0':'actor'},9),
    (1083,1083080311,5,{'initial_attack':2500,'current_attack':5000},[],{'1:pow,0':'recipient'},75),
    (1080,10800811,0,{'initial_attack':2500},[(10800501,1)],{'1:pow,0':'source','3:1:10800501':'owner'},500),
    (1080,108008018,0,{'current_raw_behit_damage_permille':-700},[],{'1:behit_damage,1':'source'},-300),
    (1080,10800511,0,{},[(10800521,1)],{'1:1:10800521':'owner'},-400),
])
def test_other_formulas(did,fid,rank,attributes,counts,bindings,expected):
    args=dict(revision='1216453',doll_id=did,rank=rank,formula_id=fid,confirmed=True,
              snapshot=dict(frame_id=1,roles={r:1 for r in bindings.values()},units=[dict(unit_id=1,frame_id=1,attributes=attributes,buff_counts=[dict(buff_id=b,count=c) for b,c in counts])]),bindings=bindings)
    assert calculate_formula_context(**args)['raw_result']==expected


@pytest.mark.parametrize('fid',[10720101,10721401])
@pytest.mark.parametrize('rank',range(7))
def test_coefficients(fid,rank,did=1072):
    tokens=FORMULAS[fid][3]; counts=[10,3 if rank<3 else 0,0,3 if rank>=3 else 0,0]
    args=dict(revision='1216453',doll_id=did,rank=rank,formula_id=fid,confirmed=True,
        snapshot=dict(frame_id=1,roles={'owner':1,'actor':2},units=[dict(unit_id=1,frame_id=1,attributes={},buff_counts=[dict(buff_id=int(t.rsplit(':',1)[1]),count=c) for t,c in zip(tokens,counts)]),dict(unit_id=2,frame_id=1,attributes={},buff_counts=[])]),bindings={t:'owner' for t in tokens})
    assert calculate_formula_context(**args)['raw_result']==(900 if fid==10720101 else 1100)+500+3*(100 if rank<3 else 200)
    args['bindings'][tokens[0]]='actor'
    with pytest.raises(ValueError): calculate_formula_context(**args)


@pytest.mark.parametrize('case',['stale','bool_frame','duplicate_unit','duplicate_buff','missing_count','missing_basis','wrong_role','unobserved_role','unknown_binding','extra_binding','wrong_rank','wrong_revision','count_cap','invalid_count','negative_basis','unconfirmed'])
def test_reject(case,did=1039):
    a=suomi(); s=a['snapshot']; u=s['units']; b=a['bindings']
    if case=='stale': u[0]['frame_id']=3
    elif case=='bool_frame': u[0]['frame_id']=True
    elif case=='duplicate_unit': u.append(copy.deepcopy(u[0]))
    elif case=='duplicate_buff': u[1]['buff_counts']*=2
    elif case=='missing_count': u[1]['buff_counts']=[]
    elif case=='missing_basis': del u[0]['attributes']['base_defense']
    elif case=='wrong_role': b['1:shield_armor,0']='recipient'
    elif case=='unobserved_role': s['roles']['source']=999
    elif case=='unknown_binding': b['1:shield_armor,0']='other'
    elif case=='extra_binding': b['extra']='source'
    elif case=='wrong_rank': a['rank']=7
    elif case=='wrong_revision': a['revision']='other'
    elif case=='count_cap': u[1]['buff_counts'][0]['count']=5
    elif case=='invalid_count': u[1]['buff_counts'][0]['count']=True
    elif case=='negative_basis': u[0]['attributes']['base_defense']=-1
    elif case=='unconfirmed': a['confirmed']=False
    with pytest.raises(ValueError): calculate_formula_context(**a)


def test_cli(capsys,did=1039):
    from gfl2tool.cli import main
    main(['combat-doll-formula-operands',str(ROOT/'examples/formula_context_SYNTHETIC.json')])
    out=json.loads(capsys.readouterr().out)
    assert Decimal(out['raw_result'])==1350 and out['frame_id']==4


def test_reviewed_roles_auto_and_no_mutation(did=1039):
    args=suomi(); args['bindings']={}
    before=copy.deepcopy(args)
    out=calculate_formula_context(**args)
    assert out['raw_result']==1350 and all(t['role_defaulted'] for t in out['binding_trace'].values())
    assert args==before


def test_partial_reviewed_roles(did=1080):
    args=dict(revision='1216453',doll_id=did,rank=0,formula_id=10800811,confirmed=True,
              snapshot=dict(frame_id=1,roles={'source':1,'recipient':2},units=[dict(unit_id=1,frame_id=1,attributes={'initial_attack':2500},buff_counts=[]),dict(unit_id=2,frame_id=1,attributes={'initial_attack':1000},buff_counts=[dict(buff_id=10800501,count=1)])]),bindings={'3:1:10800501':'recipient'})
    out=calculate_formula_context(**args)
    assert out['raw_result']==500 and out['binding_trace']['1:pow,0']['role_defaulted']
    assert not out['binding_trace']['3:1:10800501']['role_defaulted']
    args['bindings']={}
    with pytest.raises(ValueError): calculate_formula_context(**args)
