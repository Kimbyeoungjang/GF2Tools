"""Exact hit reuse and validated buff history reuse must preserve receipts."""
from copy import deepcopy
from decimal import Decimal, localcontext

import pytest

from gfl2tool.services.doll_combat import buff_damage as damage
from gfl2tool.services.doll_combat import team_sequence as sequence
from gfl2tool.services.doll_combat.roster_templates import search_reviewed_account_roster
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_buff_damage import event, hit, run
from test_team_sequence import buff, regular, support, turn, run as team_run
from test_combat_roster_acid_resources import configured
from test_combat_roster_adaptive import large_data
from test_combat_roster_replay_capacity import BOUNDARY


def test_numeric_memo_reduces_formula_calls(monkeypatch):
    calls = []
    original = damage._hit

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(damage, '_hit', counted)
    inputs = [hit() for _ in range(24)]
    output = run([], inputs)
    assert len(calls) == 1
    assert output['expected_total']['after'] == output['hits'][0]['after']['expected_damage'] * 24
    with monkeypatch.context() as m:
        m.setattr(damage, '_hit_memo', lambda: original)
        calls.clear()
        assert run([], inputs) == output
    output['hits'][0]['after']['expected_damage'] = -1
    assert output['hits'][1]['after']['expected_damage'] > 0


def test_changes_in_formula_inputs_do_not_collide(monkeypatch):
    e = [event(1, 1, 10410701, 1, 201103, 1),
         dict(event='confirmed_duration_tick', occurrence=2, recipient_id=1, buff_id=201103),
         dict(event='confirmed_duration_tick', occurrence=3, recipient_id=1, buff_id=201103)]
    inputs = [hit(), hit(1), hit(2), hit(3), hit(3, cover_multiplier=Decimal('.5')),
              hit(3, weakness_count=1), hit(3, target_base_defense=200),
              hit(3, panel=dict(attack=1001, crit_rate=20, crit_damage=150))]
    original = deepcopy((e, inputs))
    result = run(e, inputs)
    monkeypatch.setattr(damage, '_hit_memo', lambda: damage._hit)
    assert run(e, inputs) == result
    assert (e, inputs) == original
    assert result['hits'][0]['after'] == result['hits'][3]['after']
    assert result['hits'][0]['after'] != result['hits'][1]['after']


def test_bad_numeric_input_not_hidden_by_cache():
    with pytest.raises(ValueError, match='약점'):
        run([], [hit(weakness_count=1), hit(weakness_count=True)])
    with pytest.raises(ValueError):
        run([], [hit(cover_multiplier=1), hit(cover_multiplier=True)])


def test_memo_capacity_and_copy(monkeypatch):
    original = damage._hit
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(damage, '_hit', counted)
    h = hit()
    panel = damage._panel(h['panel'])
    common = dict(target_defense=500, skill_multiplier=Decimal('.8'), weakness_count=0, cover_multiplier=1)
    with localcontext() as ctx:
        ctx.prec = 256
        price = damage._hit_memo(max_entries=1)
        first = price(panel, common, h['other_effects'])
        first['expected_damage'] = -1
        assert price(panel, common, h['other_effects'])['expected_damage'] > 0
        for _ in range(2):
            price(panel, dict(common, target_defense=700), h['other_effects'])
        assert len(calls) == 3
        assert damage._hit_memo(max_entries=1)(panel, common, h['other_effects'])['expected_damage'] > 0
        assert len(calls) == 4


def test_sequence_reuses_validated_buff_history(monkeypatch):
    calls = []
    original = sequence._TeamBuffCheckpoint.advance

    def counted(self, events):
        calls.append(len(events))
        return original(self, events)

    monkeypatch.setattr(sequence._TeamBuffCheckpoint, 'advance', counted)
    def unexpected(**kw):
        pytest.fail("validated sequence should not re-run public buff replay")
    monkeypatch.setattr(damage, 'replay_team_buffs', unexpected)
    inputs = [turn(), regular(2), buff(3, 2), support(4, 2),
              dict(event='confirmed_duration_tick', occurrence=5, recipient_id=2, buff_id=201103),
              dict(event='confirmed_duration_tick', occurrence=6, recipient_id=2, buff_id=201103),
              regular(7), support(8, 7)]
    result = team_run(inputs)
    assert calls == [0, 3]
    assert result['hits'][1]['after']['expected_damage'] > result['hits'][3]['after']['expected_damage']
    assert result['team_active_buffs'] == []
    assert team_run([turn(), regular(2)])['team_active_buffs'] == []
    assert calls == [0, 3, 0]


@pytest.mark.parametrize('acid', [True, False])
def test_four_turn_roster_comparison_matches_uncached(monkeypatch, acid):
    if acid:
        bundle, session, data = configured()
        data.update(team_size=3, turns=4, path_budget=12, path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
        def evaluate():
            return search_reviewed_account_roster(bundle, **data, panel_session=session)
    else:
        data = large_data()
        data.update(team_size=6, required=data['pool'], turns=4, path_budget=12, path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
        def evaluate():
            return search_roster(**data)
    expected = evaluate()
    original = sequence._compare_team_buff_damage

    def uncached(**kw):
        kw.pop('_validated_buff_replay', None)
        return original(**kw)

    monkeypatch.setattr(sequence, '_compare_team_buff_damage', uncached)
    monkeypatch.setattr(damage, '_hit_memo', lambda: damage._hit)
    assert evaluate() == expected
