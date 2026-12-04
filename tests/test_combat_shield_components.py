"""Reviewed nominal shield components, with no actual state mutation."""
from fractions import Fraction
import json

import pytest

from gfl2tool.services.doll_combat.shield_components import calculate_shield_component, SHIELD_COMPONENTS
from test_team_survival import REV


@pytest.mark.parametrize('bid,rate', [(65072,100),(620105011,120),(620105021,130),(620105031,150),
                                     (67842801,100),(67132011,1200),(67132021,1200),(628338031,500),
                                     (689500241,100),(689500251,150),(67827021,50),(6000221,500)])
@pytest.mark.parametrize('value',[0,'0.125',2500,10**12])
def test_nominal_shield(bid,rate,value):
    out=calculate_shield_component(revision=REV,buff_id=bid,operands={'amount_basis':value},confirmed=True)
    assert Fraction(out['exact_nominal_amount'])==Fraction(value)*rate/1000
    assert out['exact_capped_amount']==out['exact_nominal_amount']
    assert out['exact_nominal_cap'] is None
    assert not out['shield_mutation'] and not out['damage_scoring']


@pytest.mark.parametrize('attack,hp,expected',[(2000,5000,3000),(4000,1000,3000),(2000,1000,3000),
                                               ('0.125','0.5','0.1875'),(0,1,0),(1000,0,0)])
def test_cap(attack,hp,expected):
    out=calculate_shield_component(revision=REV,buff_id=202100031,
                                   operands={'amount_basis':attack,'cap_basis':hp},confirmed=True)
    assert Fraction(out['exact_capped_amount'])==Fraction(expected)
    assert Fraction(out['exact_nominal_amount'])==Fraction(attack)*Fraction(3,2)
    assert Fraction(out['exact_nominal_cap'])==Fraction(hp)*3


@pytest.mark.parametrize('bid,rate',[(10650801,2),(10650802,2),(10650803,3)])
@pytest.mark.parametrize('atk',[0,'123.456',2000,10**12])
def test_alva_cap_only(bid,rate,atk,did=1065):
    out=calculate_shield_component(revision=REV,buff_id=bid,operands={'cap_basis':atk},confirmed=True)
    assert Fraction(out['exact_nominal_cap'])==Fraction(atk)*rate
    assert out['exact_nominal_amount'] is None and out['exact_capped_amount'] is None


@pytest.mark.parametrize('value',[True,-1,'NaN','Infinity',10**12+1])
def test_invalid_basis(value):
    with pytest.raises(ValueError):
        calculate_shield_component(revision=REV,buff_id=6000221,operands={'amount_basis':value},confirmed=True)


@pytest.mark.parametrize('bid,operands',[(10650801,{'amount_basis':1,'cap_basis':2}),
                                        (202100031,{'amount_basis':1}),(65072,{}),(999999,{})])
def test_invalid_shape(bid,operands):
    with pytest.raises(ValueError):
        calculate_shield_component(revision=REV,buff_id=bid,operands=operands,confirmed=True)


def test_catalog_count():
    assert len(SHIELD_COMPONENTS)==16


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'shield.json'
    path.write_text(json.dumps(dict(revision=REV,buff_id=6000221,operands={'amount_basis':3000},confirmed=True)))
    main(['combat-shield-component',str(path)])
    assert json.loads(capsys.readouterr().out)['exact_nominal_amount']=='1500'
