"""Numeric mirage catalog, explicit paired stats and compound formula boundaries."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.mirage_sources import mirage_catalog, compare_mirage_stats, rank_mirage_references, model_reference
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.raw_formula_operands import FORMULAS, calculate_formula_operands
from gfl2tool.services.doll_combat.formula_ledger import calculate_formula_ledger
from test_combat_formula_ledger import scenario, query, REV


def test_catalog():
    out = mirage_catalog(revision=REV)
    assert len(out['models']) == 17
    assert sum(len(r['replacements']) for r in out['models']) == 125
    assert len(out['formula_spawn_commands']) == 3
    assert sum(len(r['literal_spawn_commands']) for r in out['models']) == 10
    assert out['unassigned_model_ids'] == [423,424,1001,6775611,6902918]
    assert model_reference(424)['replacements'][-1]['replacement_skill_id'] is None
    assert model_reference(10840802)['field9_values'] == [0,0]
    assert model_reference(10840801)['field9_values'] == [800,800,800,0,0]
    out['models'][0]['replacements'].clear()
    assert len(mirage_catalog(revision=REV)['models'][0]['replacements']) == 2


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('did',[1058,1077,1084])
def test_rank_profiles(rank,did):
    expected = 581+rank if did==1058 else (10770501 if rank<2 else 10770502) if did==1077 else (10840801 if rank<2 else 10840802 if rank<5 else 10840803)
    ref, = rank_mirage_references(did,rank)
    assert ref['model_id']==expected
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['reviewed_mirage_references']==[ref]
    assert not ref['activation_confirmed'] and not ref['inheritance_confirmed']


def observed(rank=0):
    return dict(revision=REV,doll_id=1084,rank=rank,model_id=10840801 if rank<2 else 10840802 if rank<5 else 10840803,
                frame_id=1,source_unit_id=2,mirage_unit_id=3,confirmed=True,
                observations=[dict(property='pow',source_value='1000.125',mirage_value='800.1'),
                              dict(property='max_hp',source_value=0,mirage_value=500)])


@pytest.mark.parametrize('rank',range(7))
def test_paired_stats(rank,did=1084):
    args=observed(rank)
    saved=deepcopy(args)
    r=compare_mirage_stats(**args)
    assert args==saved
    assert r['comparisons'][0]['exact_ratio']=='4/5'
    assert r['comparisons'][0]['raw_field9']==(800 if rank<2 else None)
    assert r['comparisons'][1]['exact_ratio'] is None
    assert not r['damage_scoring'] and not r['comparisons'][0]['inheritance_confirmed']


@pytest.mark.parametrize('case',['wrong_model','rank','bool_id','same_unit','unconfirmed','wrong_revision','duplicate','negative','nan','unknown','missing','bad_frame'])
def test_invalid_pairs(case,did=1084):
    a=observed()
    if case=='wrong_model': a['model_id']=10840803
    elif case=='rank': a['rank']=2
    elif case=='bool_id': a['source_unit_id']=True
    elif case=='same_unit': a['mirage_unit_id']=2
    elif case=='unconfirmed': a['confirmed']=False
    elif case=='wrong_revision': a['revision']='other'
    elif case=='duplicate': a['observations'].append(a['observations'][0])
    elif case=='negative': a['observations'][0]['source_value']=-1
    elif case=='nan': a['observations'][0]['mirage_value']='NaN'
    elif case=='unknown': a['observations'][0]['property']='not_a_property'
    elif case=='missing': del a['observations'][0]['mirage_value']
    elif case=='bad_frame': a['frame_id']=0
    with pytest.raises(ValueError): compare_mirage_stats(**a)


def calc(did,fid,values,rank=0):
    return calculate_formula_operands(revision=REV,doll_id=did,rank=rank,formula_id=fid,confirmed=True,
                                      operands=dict(zip(FORMULAS[fid][2]+FORMULAS[fid][3],values,strict=True)))


@pytest.mark.parametrize('n',[0,1,2,5,999])
def test_mityl_resonance(n,did=1077):
    assert Fraction(calc(did,10770800,[n])['exact_raw_fraction'])==400+200*n


@pytest.mark.parametrize('fid,threshold,base,execute',[(108407011,35,1000,6000),(108407021,50,1600,7000)])
@pytest.mark.parametrize('delta',['-0.001','0','0.001'])
@pytest.mark.parametrize('flag',[0,1,2])
@pytest.mark.parametrize('markers',[(0,0),(1,2),(3,0)])
def test_collapse(fid,threshold,base,execute,delta,flag,markers,did=1084):
    hp=str(Fraction(threshold)+Fraction(delta)) if delta=='0' else str(threshold+float(delta))
    r=calc(did,fid,[100,hp,flag,*markers])
    assert Fraction(r['exact_raw_fraction'])==(execute if flag and Fraction(delta)<0 else base)*sum(markers)
    assert not r['damage_scoring']


@pytest.mark.parametrize('n',range(5))
@pytest.mark.parametrize('already',range(5))
def test_gain_cap(n,already,did=1084):
    assert Fraction(calc(did,1084070111,[n,already])['exact_raw_fraction'])==max(0,min(n,3-already))


@pytest.mark.parametrize('values',[[0,0,0,1,1],[100,101,0,1,1],[100,-1,1,1,1],[100,10,True,1,1],[100,10,1,1000,1]])
def test_invalid_formula(values,did=1084):
    with pytest.raises(ValueError):calc(did,108407011,values)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('fid',[108407011,108407021])
def test_collapse_ledger(rank,fid,did=1084):
    a=scenario(did,rank)
    tokens=FORMULAS[fid][3]
    a['queries']=[query(fid,0,{'source':1,'target':2},{t:'target' for t in tokens},[(2,int(t.rsplit(':',1)[1])) for t in tokens],
                        current=[dict(unit_id=2,after_occurrence=0,attributes={'current_hp':34,'current_max_hp':100})])]
    if (rank<3)==(fid==108407011):
        r=calculate_formula_ledger(**a)['queries'][0]
        assert r['raw_result']==0 and r['binding_trace']['2:hp,1']['unit_id']==2
        assert not r['runtime_binding_confirmed']
    else:
        with pytest.raises(ValueError,match='돌파 범위'):calculate_formula_ledger(**a)


def test_cli(tmp_path,capsys,did=1084):
    import json
    from gfl2tool.cli import main
    p=tmp_path/'observations.json'
    p.write_text(json.dumps(observed()),encoding='utf-8')
    main(['combat-mirage-stats',str(p)])
    assert json.loads(capsys.readouterr().out)['comparisons'][0]['exact_ratio']=='4/5'
    p.write_text(json.dumps({'revision':REV}),encoding='utf-8')
    main(['combat-mirage-catalog',str(p)])
    assert len(json.loads(capsys.readouterr().out)['models'])==17
    p.write_text(json.dumps(dict(observed(),extra=True)),encoding='utf-8')
    with pytest.raises(SystemExit):main(['combat-mirage-stats',str(p)])
