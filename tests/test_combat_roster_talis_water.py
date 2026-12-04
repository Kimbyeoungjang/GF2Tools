"""Opt-in Talis water projection with explicit timing and bucket hypotheses."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat import roster_springfield as sf
from gfl2tool.services.doll_combat.roster_search import search_roster, _compile, _evaluate_paths
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_talis import talis_case
from test_combat_roster_springfield import replay


def case(rank=6, **kwargs):
    d = talis_case(rank, **kwargs)
    d['templates'][1][sf.TALIS_FIELD][sf.WATER_FIELD] = dict.fromkeys(sf.WATER_FLAGS, True)
    return d


@pytest.mark.parametrize('rank', range(7))
def test_rank_and_opt_in(rank):
    d = case(rank)
    original = deepcopy(d)
    row = search_roster(**d)['results'][0]
    assert row['status'] == 'ranked'
    assert row['mechanic_coverage']['springfield_talis_water_hypothesis'] is True
    result = replay(d, row)
    assert d == original and result['expected_total']['after'] == row['expected_damage']
    projections = [h['nominal_springfield_talis_water'] for h in result['hits'] if 'nominal_springfield_talis_water' in h]
    supports = [h for h in result['hits'] if h['sequence_kind'] == sf.TALIS_SUPPORT]
    if rank < 3:
        assert not projections and not supports
    else:
        assert len(supports) == 1
        p = supports[0]['nominal_springfield_talis_water']
        assert p['tracked_area_percent'] == 10 and p['out_of_turn_percent'] == 40
        assert p['stack_count'] == int(rank == 6)
        assert supports[0]['after']['expected_damage'] == (12400 if rank == 6 else 6000)
        assert all(not p['actual_application_confirmed'] for p in projections)
        assert all(h['element'] == 'water' for h in result['hits'] if 'nominal_springfield_talis_water' in h)
    base = deepcopy(d)
    base['templates'][1][sf.TALIS_FIELD].pop(sf.WATER_FIELD)
    old = search_roster(**base)['results'][0]
    assert row['expected_damage'] >= old['expected_damage']
    assert 'springfield_talis_water_hypothesis' not in old['mechanic_coverage']
    assert 'springfield_talis_water_research' not in replay(base, old)


@pytest.mark.parametrize('fault', ['false', 'missing', 'extra', 'wrong_type'])
def test_invalid_flags(fault):
    d = case()
    cfg = d['templates'][1][sf.TALIS_FIELD]
    flags = cfg[sf.WATER_FIELD]
    if fault == 'false': flags[sf.WATER_FLAGS[0]] = False
    elif fault == 'missing': flags.pop(sf.WATER_FLAGS[0])
    elif fault == 'extra': flags['unknown'] = True
    else: cfg[sf.WATER_FIELD] = True
    with pytest.raises(ValueError):
        search_roster(**d)


def test_stack_cap_refresh_and_independent_expiry():
    d = case(points=0)
    row = search_roster(**d)['results'][0]
    events = deepcopy(row['best_replay_events'])
    cast = next(e for e in events if e.get('receipt', {}).get('skill_id') == sf.talis_skill(6) and e['receipt']['event'] == 'confirmed_skill_cast')
    stream = [e for e in events if e['occurrence'] <= cast['occurrence']]
    attack = next(e for e in events if e['event'] == 'tololo_attack' and e['hit']['element'] == 'water')
    def run():
        return replay_team_sequence(revision=d['revision'], model=SEQUENCE_MODEL, members=row['members'], tololo_initial=row['tololo_initial'], events=stream)
    def add(kind, **fields):
        stream.append(dict(event=kind, occurrence=stream[-1]['occurrence']+1, **fields))
    def fire():
        add('tololo_action_start', unit_id=1, extra_action=run()['tololo_states'][1]['extra_action_pending'])
        add('tololo_attack', **{k:deepcopy(v) for k,v in attack.items() if k not in ('event','occurrence')})
        add(sf.TALIS_SUPPORT, unit_id=2, trigger_hit=stream[-1]['occurrence'])
    for _ in range(5): fire()
    r = run()
    hits = [h for h in r['hits'] if h['sequence_kind'] == sf.TALIS_SUPPORT]
    assert [h['nominal_springfield_talis_water']['stack_count'] for h in hits] == [1,2,3,3]
    assert [h['after']['expected_damage'] for h in hits] == [12400,12800,13200,13200]
    assert r['trace'][-1]['skipped'] == 'limit'
    while run()['tololo_states'][1]['extra_action_pending']: fire()
    add('confirmed_turn_start', turn=2)
    assert run()['springfield_talis_water_research']['stack_count'] == 3
    add('confirmed_turn_start', turn=3)
    assert run()['springfield_talis_water_research']['stack_count'] == 0
    fire()
    while run()['tololo_states'][1]['extra_action_pending']: fire()
    add('confirmed_turn_start', turn=4)
    fire()
    r = run()
    assert r['springfield_talis_research']['remaining_turns'] == 0
    assert r['trace'][-1]['skipped'] == 'inactive'
    p = r['hits'][-1]['nominal_springfield_talis_water']
    assert p['tracked_area_percent'] == p['out_of_turn_percent'] == 0
    assert p['stack_count'] > 0
    while run()['tololo_states'][1]['extra_action_pending']: fire()
    add('confirmed_turn_start', turn=5)
    fire()
    r = run()
    assert r['springfield_talis_water_research']['stack_count'] == 0
    assert 'nominal_springfield_talis_water' not in r['hits'][-1]


def test_projection_channels_and_false_info_combination():
    state = dict(config={sf.WATER_FIELD:dict.fromkeys(sf.WATER_FLAGS,True)},source=2,expiry=4,water_stacks=3,water_expiry=5)
    h = dict(element='water', other_effects=dict(damage_bonus_percent=7))
    original = deepcopy(h)
    info = dict(expires_before_turn=4,rate=20,source_unit_id=2,source_hit_occurrence=100)
    h2, _ = sf.project(info, h, 3)
    h3, p = sf.talis_water_project(state,h2,3,6,sf.TALIS_SUPPORT)
    assert h == original and Decimal(h3['other_effects']['damage_bonus_percent']) == 92
    assert p['stack_vulnerability_percent'] == 15
    h3, p = sf.talis_water_project(state,h2,3,6,'tololo_attack')
    assert Decimal(h3['other_effects']['damage_bonus_percent']) == 52 and p['out_of_turn_percent'] == 0
    physical = dict(h,element='physical')
    assert sf.talis_water_project(state,physical,3,6,sf.TALIS_SUPPORT) == (physical,None)
    assert sf.talis_water_project(state,h,3,2,sf.TALIS_SUPPORT) == (h,None)
    assert sf.talis_water_project(state,h,5,6,sf.TALIS_SUPPORT) == (h,None)


def test_checkpoint_equivalence():
    d = case(turns=2, points=0)
    sc,members = _compile(d['pool'], {a['doll_id']:a for a in d['templates']}, d['target'], d['turns'], d['turn_boundary'])
    args = dict(revision=d['revision'], members=members, **sc)
    a = _evaluate_paths(args,8,'adaptive',_reuse_branches=False)
    b = _evaluate_paths(args,8,'adaptive',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_unit_damage_delta']==b['best_unit_damage_delta'] and a['best_replay_events']==b['best_replay_events']
