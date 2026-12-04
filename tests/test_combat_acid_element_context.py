"""Explicit element, weakness and observed break state on the acid team clock."""
from copy import deepcopy

import pytest

from test_combat_acid_target_context import setup as target_setup, snapshot, buff
from test_combat_klukai_allies import fixture, result
from test_combat_observed_team import report, run


def element(n, i, target, eid=4, **changes):
    r = dict(occurrence=n,hit_index=i,target_id=target,isolated_observed=True,element_id=eid,
             element_weakness=True,weapon_weakness=False,resistance_raw=0,broken_before=False,broken_after=True)
    r.update(changes)
    return r


def setup(rank=6):
    s = target_setup(rank)
    s['element_context_observations'] = [element(1,i,t) for i,t in ((1,91),(2,91),(3,92))]
    s['target_context_observations'][1]['stability'] = dict(maximum=10,before=0,after=0)
    s['element_context_observations'][1]['broken_before'] = True
    return s


@pytest.mark.parametrize('rank',range(7))
def test_rank(rank):
    s = setup(rank)
    old = deepcopy(s)
    r = result(s)
    assert s == old
    assert not r['support_observations']['element_context']['incomplete']
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '400'
    c = r['hits'][0]['acid_element_context']
    assert c['source_element_id'] == 4 and c['source_resistance_property_id'] == 47
    assert c['source_attack_property_id'] == 39 and c['observed_weakness_count'] == 1
    assert c['observed_break_transition'] and not c['break_formula_confirmed']
    assert not c['resistance_formula_confirmed'] and not c['weakness_formula_confirmed']
    assert r['hits'][1]['acid_element_context']['same_occurrence_gap']['stability_delta'] == 0


def test_physical_and_acid_allies():
    s = fixture()
    s['target_context_observations'] = setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(4,1,93)]
    s['target_context_observations'][3]['target_buffs'].append(buff(341101,source=3))
    s['element_context_observations'] = setup()['element_context_observations']+[element(2,1,91,0,resistance_raw=-50),element(3,1,92),element(4,1,93)]
    r = result(s)
    a,b,c = [h['acid_element_context'] for h in r['hits'][3:]]
    assert a['source_element_id'] == 0 and a['source_resistance_property_id'] == 48
    assert a['target_poison_modifier_records'] == [dict(buff_id=341101,raw_value=-250)]
    assert not a['relevant_to_source_element'] and a['observed_resistance_raw'] == -50
    assert b['source_element_id'] == c['source_element_id'] == 4
    assert not r['support_observations']['element_context']['incomplete']
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '650'


@pytest.mark.parametrize('dreaming',[False,True])
def test_mechty_weakness_and_fixed(dreaming):
    from test_combat_mechty_attacks import fixture as mechty_fixture
    s = mechty_fixture(dreaming=dreaming)
    n = s['ally_attacks'][-1]['loss_occurrences'][0]
    s['target_context_observations'] = setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(n,1,93)]
    s['element_context_observations'] = setup()['element_context_observations']+[element(2,1,91),element(3,1,92),element(n,1,93,4 if dreaming else 0)]
    r = result(s)
    a = r['hits'][-1]['acid_element_context']
    assert a['source_element_id'] == (4 if dreaming else 0)
    assert a['mechty_weakness_debuff_candidate'] == 341101
    assert all('acid_element_context' not in h for h in r['non_hit_damage'])
    s['element_context_observations'][-1]['element_weakness'] = False
    assert result(s)['support_observations']['element_context']['unresolved_hits'][-1]['reasons'] == ['mechty_weakness_disagreement']
    if dreaming:
        s['element_context_observations'].append(element(4,1,91))
        with pytest.raises(ValueError): result(s)


@pytest.mark.parametrize('field', ['element_id','element_weakness','weapon_weakness','resistance_raw','broken_before','broken_after'])
def test_unknown(field):
    s = setup()
    s['element_context_observations'][0][field] = None
    assert result(s)['support_observations']['element_context']['incomplete']


@pytest.mark.parametrize('field,value', [('element_id',True),('element_id',8),('element_id',-1),('element_weakness',1),('weapon_weakness',0),('resistance_raw',True),('resistance_raw','0'),('resistance_raw',10**9+1),('broken_before',1),('broken_after',0),('target_id',93),('occurrence',9),('hit_index',5),('isolated_observed',1)])
def test_invalid(field,value):
    s = setup()
    s['element_context_observations'][0][field] = value
    with pytest.raises(ValueError): result(s)


def test_zero_distinct_from_break():
    s = setup()
    s['element_context_observations'][0]['broken_after'] = False
    s['element_context_observations'][1]['broken_before'] = False
    c = result(s)['hits'][0]['acid_element_context']
    assert c['zero_after'] and not c['observed_broken_after'] and not c['observed_break_transition']


def test_same_occurrence_gap():
    s = setup()
    s['target_context_observations'][1]['stability']['before'] = 2
    r = result(s)['support_observations']['element_context']
    assert r['same_occurrence_gaps'] == [dict(occurrence=1,hit_index=2,stability_delta=2,break_state_changed=False)]
    assert r['incomplete']


def test_cohorts():
    a,b,c,d,e,f = (setup() for _ in range(6))
    b['element_context_observations'][0]['resistance_raw'] = -250
    c['element_context_observations'][0]['weapon_weakness'] = True
    d['element_context_observations'][0]['element_id'] = 0
    e['element_context_observations'].pop()
    f['element_context_observations'][0]['element_weakness'] = False
    out = report(*(run(s,i,mode='klukai') for i,s in enumerate((a,b,c,d,e,f),1)))
    assert [g['run_ids'] for g in out['path_cohorts']] == [[1],[2],[3]]
    assert out['pending_run_ids'] == [4,5,6]
    assert out['runs'][3]['support_observations']['element_context']['unresolved_hits'][0]['reasons'] == ['element_source_disagreement']
    assert out['runs'][5]['support_observations']['element_context']['unresolved_hits'][0]['reasons'] == ['cover_ignore_without_observed_weakness']


def test_legacy_and_duplicate():
    s = setup()
    del s['element_context_observations']
    assert 'element_context' not in result(s)['support_observations']
    s['element_context_observations'] = []
    assert result(s)['support_observations']['element_context']['incomplete']
    s = setup()
    s['element_context_observations'].append(deepcopy(s['element_context_observations'][0]))
    with pytest.raises(ValueError): result(s)
    s = setup()
    del s['target_context_observations']
    with pytest.raises(ValueError): result(s)
    s = setup()
    s['target_context_observations'].pop()
    with pytest.raises(ValueError): result(s)
