from fractions import Fraction
from pathlib import Path
import struct
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from calculate_data_expression import evaluate, indexes, parse
from audit_calculate_data import describe, calculate, audit
from gfl2tool.services.doll_combat.raw_formula_operands import FORMULAS, calculate_formula_operands
from gfl2tool.services.combat_key_effects import REVISION


@pytest.mark.parametrize('expression,values,expected', [
    ('2+3*4', {}, 14), ('(2+3)*4', {}, 20), ('12/3/2', {}, 2),
    ('{0}*0.1d', {0: '0.3'}, Fraction(3,100)), ('1/3', {}, Fraction(1,3)),
    ('-7%3', {}, -1), ('7%-3', {}, 1), ('-7%-3', {}, -1),
    ('1<2?3:1/0', {}, 3), ('1>2?1/0:4', {}, 4),
    ('1<2?3<4?5:6:7', {}, 5), ('1>2?3:4>5?6:7', {}, 7),
    ('{0}>=3?600:{0}*200', {0: 3}, 600), ('{0}>=3?600:{0}*200', {0: 2}, 400),
    ('{0}==20?200:100', {0: 20}, 200), ('{0}<=0.01?0:1000-{0}', {0: '0.02'}, Fraction('999.98')),
    ('1+ -2* -3', {}, 7), ('{0}+{2}', {0: 2,2: 4}, 6),
])
def test_arithmetic(expression, values, expected):
    assert evaluate(parse(expression), values) == expected


@pytest.mark.parametrize('expression', ['', '1;2', '__import__("os")', '1**2', '{00}', '{p1}', '{100}', '1.2.3', '1?2', '(1+2', '1 2', '1e9', '1/ /2', '1+2)', '('*40+'1'+')'*40, '9'*100, '1+'*130+'1'])
def test_reject_grammar(expression):
    with pytest.raises(ValueError):
        parse(expression)


@pytest.mark.parametrize('expression,values', [('1/0', {}), ('1%0', {}), ('1<2', {}), ('1?2:3', {}), ('(1<2)+3', {}), ('{0}', {0: True}), ('{0}', {0: 1.0}), ('{0}', {0: 'NaN'}), ('{0}', {0: 'Infinity'}), ('{0}', {0: '1e5'}), ('{0}', {}), ('{0}', {0: 1,1: 2}), ('{0}', {False: 1})])
def test_reject_invalid_values(expression, values):
    with pytest.raises(ValueError):
        evaluate(parse(expression), values)


def row(fid=1, expr=b'{0}*50', template=b'{0}*{p1}', constants=(50,)):
    return {1:[fid],2:[expr],7:[b'2:1:100'],17:[template],18:[struct.pack('<'+'d'*len(constants),*constants)],19:[len(template)]}


def test_metadata_and_template_gates():
    r = row()
    assert describe(r)['status'] == 'positional_only'
    assert describe(row(constants=(20,)))['status'] == 'metadata_or_template_review'
    assert describe(r | {12:[b'[0,3]:1;[3,]:0']})['status'] == 'metadata_or_template_review'
    assert describe(r | {20:[b'1']})['status'] == 'metadata_or_template_review'
    assert describe(r | {7:[b'2:1:100;']})['status'] == 'metadata_or_template_review'
    assert describe(r | {14:[1]})['other_numeric_fields'] == {'14':[1]}
    assert calculate({'CalculateData':{1:r}},1,{0:3})['numerator'] == 150
    with pytest.raises(ValueError):
        calculate({'CalculateData':{1:r | {12:[b'[0,3]:1']}}},1,{0:3})
    with pytest.raises(ValueError):
        calculate({'CalculateData':{1:r}},2,{0:3})


def test_reference_inventory_no_binding_claim():
    tables = {'CalculateData':{1:row(),2:row(fid=2)}, 'BattleBuffData':{100:{21:[b'101,pow,#1,,0'],30:[b'5,2,100,#12'] }}, 'BattleSkillData':{200:{17:[b'1,2,pow,#1']}}}
    result = audit(tables)
    assert result['record_count'] == 2
    assert result['formulas_with_matching_buff_commands'] == result['formulas_with_matching_skill_commands'] == 1
    assert result['synthetic_smoke'] == {'numeric_result':10}
    assert result['records'][0]['matching_buff_command_ids'] == [100]
    assert result['records'][0]['matching_skill_command_ids'] == [200]
    assert result['field7_buff_id_matches'] == [dict(prefix='2',subtype='1',match='buff_id_exists',count=2)]
    assert not result['records'][0]['runtime_binding_confirmed']


@pytest.mark.parametrize('fid', sorted(FORMULAS))
@pytest.mark.parametrize('value', [0,1,3])
def test_reviewed_arithmetic_matches(fid,value):
    did, expression, f3, f7, _ = FORMULAS[fid]
    values = [str(2500 + value)]*len(f3) + [min(value,1) if fid in (10800811,10800511,10650821,10650822,106308011) else value]*len(f7)
    if fid == 108008018:
        values = [str(-250*value)]
    result = calculate_formula_operands(revision=REVISION,doll_id=did,rank=6,formula_id=fid,operands=dict(zip(f3+f7,values)),confirmed=True)
    assert indexes(parse(expression)) == set(range(len(values)))
    # Later reviewed formulas preserve exact rational output for repeating decimals.
    exact = Fraction(result.get('exact_raw_fraction', result['raw_result']))
    assert evaluate(parse(expression),dict(enumerate(values))) == exact
    if 'decimal_approximate' in result:
        assert result['decimal_approximate'] == (Fraction(result['raw_result']) != exact)
