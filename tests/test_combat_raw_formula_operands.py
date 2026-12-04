"""Exact raw arithmetic, independent of game operand binding and damage scoring."""
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.raw_formula_operands import FORMULAS, calculate_formula_operands
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from test_team_survival import REV


def calc(did, rank, fid, operands):
    r=calculate_formula_operands(revision=REV,doll_id=did,rank=rank,formula_id=fid,operands=operands,confirmed=True)
    assert not r['runtime_binding_confirmed'] and not r['damage_scoring'] and not r['legal_state_confirmed']
    assert r['formula_id']==fid
    return Fraction(r['raw_result'])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('initial',[0,59,60,599,600,2500,Decimal('2999.125'),3000,5000])
@pytest.mark.parametrize('sync',[0,1])
def test_asteria_bond(rank,initial,sync,did=1080):
    assert calc(did,rank,10800811,{'1:pow,0':initial,'3:1:10800501':sync})==min(Fraction(initial)*(1+sync)/10,300*(1+sync))


@pytest.mark.parametrize('raw',[1000,0,-1,-299,-600,-601,-1000,Decimal('-599.25')])
def test_asteria_reduction(raw,did=1080):
    assert calc(did,0,108008018,{'1:behit_damage,1':raw})==max(-300,min(0,Fraction(raw)/2))


@pytest.mark.parametrize('count',[0,1])
def test_asteria_calm(count,did=1080):
    assert calc(did,0,10800511,{'1:1:10800521':count})==-(300+100*count)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',range(5))
def test_suomi(rank,stacks,did=1039):
    assert calc(did,rank,103907012,{'1:shield_armor,0':'1234.567','3:1:103907012':stacks})==Fraction('1234.567')*Fraction(3,10)*stacks


@pytest.mark.parametrize('rank',[5,6])
@pytest.mark.parametrize('value',['0','1234.567','3000'])
def test_agent(rank,value,did=1083):
    assert calc(did,rank,1083080311,{'1:pow,0':value})==Fraction(value)*Fraction(3,100)


@pytest.mark.parametrize('initial',[0,59,60,119,599,600,601,2999,3000,Decimal('59.9999')])
def test_passive_raw_no_clamp(initial,did=1072):
    assert calc(did,0,107208011,{'1:pow,0':initial})==Fraction(initial)//60


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[0,1,10])
@pytest.mark.parametrize('stacks',[0,1,3,999])
def test_paired_coefficients(rank,count,stacks,did=1072):
    keys=FORMULAS[10720101][3]
    vals=dict(zip(keys,[count,stacks if rank<3 else 0,0,0,stacks if rank>=3 else 0]))
    expected=900+count*50+stacks*(100 if rank<3 else 200)
    assert calc(did,rank,10720101,vals)==expected
    assert calc(did,rank,10721401,vals)==expected+200


@pytest.mark.parametrize('patch',[{'confirmed':False},{'confirmed':1},{'rank':True},{'rank':7},{'doll_id':1039},{'formula_id':0},{'revision':'wrong'}, {'operands':{'1:pow,0':2000}}, {'operands':{'1:pow,0':2000,'3:1:10800501':2}}, {'operands':{'1:pow,0':True,'3:1:10800501':1}}, {'operands':{'1:pow,0':'NaN','3:1:10800501':1}}, {'operands':{'1:pow,0':-1,'3:1:10800501':0}}, {'operands':{'1:pow,0':2000,'3:1:10800501':False}}, {'operands':{'1:pow,0':2000,'3:1:10800501':1,'extra':0}}])
def test_bad_inputs(patch,did=1080):
    args=dict(revision=REV,doll_id=did,rank=0,formula_id=10800811,operands={'1:pow,0':2000,'3:1:10800501':1},confirmed=True)
    with pytest.raises(ValueError): calculate_formula_operands(**(args|patch))


@pytest.mark.parametrize('rank',range(5))
def test_agent_rank_reject(rank,did=1083):
    with pytest.raises(ValueError): calc(did,rank,1083080311,{'1:pow,0':2500})


@pytest.mark.parametrize('did',[1039,1072,1080,1083,1022])
@pytest.mark.parametrize('rank',range(7))
def test_profile(did,rank):
    rows=doll_combat_profile(revision=REV,doll_id=did,rank=rank)['raw_formula_operand_references']
    assert {r['formula_id'] for r in rows if 'field4' not in r}=={fid for fid,spec in FORMULAS.items() if spec[0]==did and (fid!=1083080311 or rank>=5)}
    assert all(not r['damage_scoring'] for r in rows)


def test_cli(capsys,did=1080):
    from gfl2tool.cli import main
    sample=Path(__file__).resolve().parents[1]/'examples/raw_formula_SYNTHETIC.json'
    main(['combat-doll-formula-operands',str(sample)])
    row=json.loads(capsys.readouterr().out)
    assert Decimal(row['raw_result'])==500
    assert not row['damage_scoring']


@pytest.mark.parametrize('did',[1047,1061,1064])
@pytest.mark.parametrize('rank',range(7))
def test_summon_basis_cli(tmp_path,capsys,did,rank):
    from gfl2tool.cli import main
    from test_combat_summon_basis import source, observation
    from gfl2tool.services.doll_combat.summon_sources import BASIS_COMPONENTS, observed_summon_basis_component
    src,sid,_=source(did,rank)
    payload=dict(revision=REV,doll_id=did,rank=rank,**src,skill_id=sid,
                 attack_command_index=BASIS_COMPONENTS[sid][0],basis_observation=observation(sid))
    path=tmp_path/'sample.json'
    path.write_text(json.dumps(payload),encoding='utf-8')
    main(['combat-doll-summon-component',str(path)])
    out=json.loads(capsys.readouterr().out)
    expected=observed_summon_basis_component(**payload)
    assert Fraction(out['nominal_basis_component'])==Fraction(expected['nominal_basis_component'])
    assert not out['runtime_activation_confirmed']
    path.write_text(json.dumps(payload|{'summon_attack':1000}),encoding='utf-8')
    with pytest.raises(SystemExit): main(['combat-doll-summon-component',str(path)])
