"""Reviewed raw overflow/record operands, isolated from predicted damage."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.raw_formula_operands import calculate_formula_operands, raw_formula_references
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_record_formulas import sample
from test_team_survival import REV

CASES = [
    (1047, 10470701, '2:ReceiverGetHpOverflow', 1),
    (1056, 10561001, '3:Dynamicmakeoverflowdamage', 50),
    (1056, 10561002, '3:Dynamicmakeoverflowdamage', 80),
    (1065, 106504122, '1:Dynamicmakepostdamage', 200),
    (1065, 106505015, '1:Dynamicmakepostdamage', 200),
    (1065, 106505025, '1:Dynamicmakepostdamage', 300),
    (1073, 107320041, '2:ReceiverGetHpOverflow', 1000),
    (1080, 10800422, '2:Dynamicpostdamage', 100),
]


@pytest.mark.parametrize('did,fid,token,multiplier', CASES)
@pytest.mark.parametrize('rank', [0, 3, 6])
@pytest.mark.parametrize('value', [0, '123.456', 10**12])
def test_exact_raw_component(did, fid, token, multiplier, rank, value):
    out = calculate_formula_operands(revision=REV, doll_id=did, rank=rank, formula_id=fid,
                                     operands={token: value}, confirmed=True)
    assert Fraction(out['exact_raw_fraction']) == Fraction(value) * multiplier
    assert out['command_reference_found']
    assert not out['damage_scoring'] and not out['activation_confirmed'] and not out['runtime_binding_confirmed']
    assert any(r['formula_id'] == fid and r['field4'] == [token] for r in raw_formula_references(did, rank))


@pytest.mark.parametrize('did,fid,token,multiplier', CASES)
def test_observed_record_replay(did, fid, token, multiplier):
    args, record = sample(did)
    for row in record['observations']:
        row['token'] = token
    for q in record['queries']:
        q['formula_id'] = fid
    original = deepcopy(record)
    result = replay_team_sequence(**args, record_observations=record)
    rows = result.pop('record_formula_ledger')['queries']
    assert [Fraction(r['exact_raw_fraction']) for r in rows] == [0, 1200*multiplier, 100*multiplier]
    assert all(r['record_trace'][token]['record_scope_id'] == 8 for r in rows)
    assert result == replay_team_sequence(**args)
    assert record == original


@pytest.mark.parametrize('did,fid,token,multiplier', CASES)
@pytest.mark.parametrize('bad', [True, -1, 'NaN', 'Infinity', 10**12+1])
def test_reject_invalid_records(did, fid, token, multiplier, bad):
    with pytest.raises(ValueError):
        calculate_formula_operands(revision=REV, doll_id=did, rank=0, formula_id=fid,
                                   operands={token: bad}, confirmed=True)


@pytest.mark.parametrize('did,fid,token,multiplier', CASES)
def test_reject_different_record_kind(did, fid, token, multiplier):
    args, record = sample(did)
    # Same numeric value and same time cannot substitute for another reference type.
    wrong = '1:Currenthurtrecord'
    for row in record['observations']:
        row['token'] = wrong
    for q in record['queries']:
        q['formula_id'] = fid
    with pytest.raises(ValueError, match='관측 누락'):
        replay_team_sequence(**args, record_observations=record)
    with pytest.raises(ValueError):
        calculate_formula_operands(revision=REV, doll_id=did, rank=0, formula_id=fid,
                                   operands={wrong: 1200}, confirmed=True)
