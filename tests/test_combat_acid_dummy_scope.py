"""Explicit account receipt counter scope and conditional statistical scheduling."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_dummy_editor import sequence_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_scope_editor import scope_choices
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench, parse_statistical_input
from test_combat_acid_dummy_effects import setup
from test_combat_acid_dummy_sequence import fixture
from test_combat_acid_dummy_statistics import csv_rows

OPTS = dict(confirm_fixed_sequence=True, assume_independent_runs=True)


def entry(raw):
    return parse_statistical_input(raw)['experiments'][0]


def models(e):
    return prepare_acid_dummy_plan(protocol=e['protocol'], scenario=e['scenario'])['pairs'][0]['models']


def test_direct_turn_and_doll_marginals():
    r, rows = fixture()
    args = (r, rows, [1, 1, 2])
    before = deepcopy(args)
    total = models(entry(sequence_editor_bytes(*args, **OPTS)))
    partial = [models(entry(sequence_editor_bytes(*args, **OPTS, damage_filter={'turn': t}))) for t in (1, 2)]
    for m, a, b in zip(total, *partial):
        assert a['receipt_filter_present'] and b['receipt_filter_present']
        assert Fraction(a['expected']) + Fraction(b['expected']) == Fraction(m['expected'])
        assert sum(Fraction(x['probability']) for x in a['outcomes']) == 1
    assert args == before


@pytest.mark.parametrize('leap', [False, True])
def test_support_and_direct_partition(leap):
    args = setup(leap=leap)
    before = deepcopy(args)
    filters = [{'doll_id':1021}, {'doll_id':1021,'source':'declared_cast'}, {'source':'hypothetical_peritya_support'}]
    groups = [models(entry(effect_editor_bytes(*args, **OPTS, damage_filter=f))) for f in filters]
    for total, direct, support in zip(*groups):
        assert all(m['receipt_filter_present'] for m in (total,direct,support))
        assert Fraction(total['expected']) == Fraction(direct['expected']) + Fraction(support['expected'])
        assert Fraction(support['expected']) > 0
    assert args == before


def test_preview_only_and_explicit_fixed_sample():
    args = setup()
    opts = dict(OPTS, damage_filter={'doll_id':1021})
    a = StatisticalWorkbench(effect_editor_bytes(*args, **opts))
    b = StatisticalWorkbench(effect_editor_bytes(*args, **opts, assume_receipt_counter_matches=True))
    assert a.plan['plan_token'] != b.plan['plan_token']
    assert a.plan['total_requested_runs'] == 0
    assert a.plan['scoped_damage_previews'][0]['receipt_scope_requires_game_counter_check']
    assert b.plan['total_requested_runs'] > 0
    p = b.plan['experiments'][0]
    assert p['protocol']['assume_receipt_counter_matches'] is True
    import json
    b.verify_record(json.dumps(b.plan).encode())
    b.attach(p['label'], csv_rows([p['distribution_groups'][0]['outcomes'][0]['damage']]*p['fixed_runs']))
    result = b.compare()
    assert result['complete'] and not result['rule_identified']
    assert 'receipt-counter mapping assumptions' in result['scope']
    assert result['results'][0]['damage_filter'] == {'doll_id':1021}
    assert result['results'][0]['assume_receipt_counter_matches'] is True


@pytest.mark.parametrize('selector', [{}, {'doll_id':999}, {'turn':2,'doll_id':1051}, {'source':'hypothetical_peritya_support'}, {'skill_id':True}, {'unknown':1}])
def test_invalid_direct_scope(selector):
    r, rows = fixture()
    with pytest.raises(ValueError):
        sequence_editor_bytes(r, rows, [1,1,2], **OPTS, damage_filter=selector)


def test_confirm_without_filter_rejected():
    r, rows = fixture()
    with pytest.raises(ValueError):
        sequence_editor_bytes(r, rows, [1,1,2], **OPTS, assume_receipt_counter_matches=True)


@pytest.mark.parametrize('change', [{'damage_filter':{}}, {'assume_receipt_counter_matches':False}, {'mode':'auto'}, {'coverage_confirmed':False}])
def test_protocol_confirmation_guards(change):
    e = entry(effect_editor_bytes(*setup(), **OPTS, damage_filter={'doll_id':1021}, assume_receipt_counter_matches=True))
    e['protocol'].update(change)
    with pytest.raises(ValueError):
        models(e)


def test_missing_support_scope_never_scheduled():
    r, rows, turns, effects = setup()
    for row in rows:
        row['hp']='100'
    from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_template
    effects['sequence_token']=effect_template(r,rows,turns,support=True,acid=True)['sequence_token']
    w=StatisticalWorkbench(effect_editor_bytes(r,rows,turns,effects,**OPTS,
        damage_filter={'source':'hypothetical_peritya_support'}, assume_receipt_counter_matches=True))
    preview=w.plan['scoped_damage_previews'][0]
    assert not preview['distribution_groups'] and len(preview['excluded_candidate_ids'])==18
    assert w.plan['total_requested_runs']==0


def test_support_candidates_follow_enabled_rules():
    _, rows, turns, effects=setup(leap=True)
    effects['support']['rules'][0]['enabled']=False
    support=[k for k in scope_choices(rows,turns,effects) if k['source']=='hypothetical_peritya_support']
    assert {k['skill_id'] for k in support}=={102108011,102109081}
    assert len(support)==2
