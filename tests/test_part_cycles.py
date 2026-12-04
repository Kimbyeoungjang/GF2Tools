"""Atomic three-member rotations recover improvements unavailable to pair swaps."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import permutations
from types import SimpleNamespace

import pytest
from gfl2tool.services import integrated_formation as integration, panel_part_baseline as baseline
from gfl2tool.services import part_exchange as exchange
from gfl2tool.services.key_allocation import ATTACK_RATIO
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from test_joint_key_part_refinement import case  # noqa: F401

BASES = [(80, 60, 170), (130, 90, 130), (150, 60, 200)]
PARTS = [(10, 10, 5), (20, 0, 0), (0, 10, 20)]


@pytest.fixture
def cycle(case, monkeypatch):
    p, i, plan, repo, _ = case
    p['capture_complete_part_owners'] = True
    i['dolls']['3'] = {'weapon_uid':83, 'common_key_uids':[], 'common_uids_observed':True}
    i['weapons_by_uid']['83'] = {'item_id':123,'level':60,'equipped_doll_id':3}
    i['attachments_by_uid']['c']['weapon_uid'] = 83
    plan['members'].append({'position':3,'doll_id':3,'doll_name':'인형3','remolding_uids':[]})
    prior_rows = repo.rows
    repo.rows = lambda table: prior_rows(table)+[{'doll_id':3,'level':60}] if table=='dolls' else prior_rows(table)
    contexts = {}
    for n, (base, part, uid) in enumerate(zip(BASES, PARTS, 'abc'), 1):
        a,c,d = (x+y for x,y in zip(base,part))
        contexts[n] = {'calculated_panel':dict(fixed=D(a),bonus_percent=D(0),emblem=D(0),attack=D(a),crit_rate=D(c),crit_damage=D(d))}
        packed = 0
        for code, value in zip((1,9,10),(part[0],part[1]*10,part[2]*10)):
            if value:
                packed = (packed << 16) | (code*256+value)
        i['attachments_by_uid'][uid]['packed_stats'] = packed
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,contexts,SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)))
    return p,i,plan,repo,contexts


def preview(cycle):
    p,i,_,repo,_ = cycle
    return integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2','char3'],
        key_objective=ATTACK_RATIO,part_objective=CRIT_EXPECTATION,include_remoldings=False)


def oracle(order):
    scores = []
    for base, part_index in zip(BASES, order):
        a,c,d = (D(x+y) for x,y in zip(base,PARTS[part_index]))
        scores.append(a*(1+min(c,D(100))/100*(d/100-1)))
    return tuple(scores)


def test_three_cycle_exhaustive_oracle(cycle, monkeypatch):
    original = deepcopy((cycle[0],cycle[1],cycle[4]))
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(exchange,'MAX_CYCLE_TRIALS',0)
        before = preview(cycle)
    current = oracle((0,1,2))
    assert tuple(r['after'] for r in before['parts']['rows']) == current
    assert before['part_exchange']['accepted'] == 0
    all_scores = {order:oracle(order) for order in permutations(range(3))}
    feasible = {order:scores for order,scores in all_scores.items() if all(a>=b for a,b in zip(scores,current))}
    assert set(feasible) == {(0,1,2),(1,2,0)}
    r = preview(cycle)
    assert r['part_cycles']['accepted'] == 1
    assert r['parts']['joint_exchange'] is True
    assert tuple(row['after'] for row in r['parts']['rows']) == max(feasible.values()) == (D('142'),D('195'),D('277.6'))
    assert [s['new_uid'] for row in r['parts']['rows'] for s in row['rows']] == ['b','c','a']
    assert r['audit']['ownership_replay']['part_slots_checked'] == 3
    assert (cycle[0],cycle[1],cycle[4]) == original


@pytest.mark.parametrize('gate',['incomplete','different_set','state','unknown_stat','mismatched_score'])
def test_cycle_rejects_unverified_inputs(cycle, monkeypatch, gate):
    p,i,_,_,ctx = cycle
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(exchange,'MAX_CYCLE_TRIALS',0)
        before = preview(cycle)['parts']
    if gate == 'incomplete': p['capture_complete_part_owners'] = False
    elif gate == 'different_set': i['attachments_by_uid']['c']['effect_id'] = 2
    elif gate == 'state': i['attachments_by_uid']['c']['state_raw'] = 3
    elif gate == 'unknown_stat': i['attachments_by_uid']['c']['normalized_affixes'] = None
    elif gate == 'mismatched_score': before['rows'][0]['after'] += D(1)
    r,info = exchange.refine_part_cycles(p,i,ctx,before,lambda _:pytest.fail('invalid candidate'))
    assert r is before and info['accepted'] == 0


def test_cycle_budget_and_cancellation(cycle, monkeypatch):
    p,i,_,_,ctx = cycle
    monkeypatch.setattr(exchange,'MAX_CYCLE_TRIALS',1)
    r = preview(cycle)
    assert r['part_cycles']['trials'] == 1
    assert r['part_cycles']['accepted'] == 1
    assert r['part_cycles']['budget_exhausted'] is True
    with pytest.raises(RuntimeError,match='계산 취소'):
        exchange.refine_part_cycles(p,i,ctx,r['parts'],lambda _:None,should_cancel=lambda:True)


@pytest.mark.parametrize('bad',['duplicate','outside','set'])
def test_cycle_ownership_audit(cycle,bad):
    p,i,plan,_,_ = cycle
    r = preview(cycle)
    if bad == 'duplicate': r['parts']['rows'][1]['rows'][0]['new_uid'] = 'b'
    elif bad == 'outside': plan['members'].pop()
    elif bad == 'set': i['attachments_by_uid']['c']['effect_id'] = 2
    with pytest.raises(ValueError):
        integration._audit_final_ownership(i,r['keys'],r['parts'],plan,payload=p)


def test_reverse_rotation(cycle):
    p,i,_,repo,_ = cycle
    r = integration.preview_formation(repo,p,i,5,priority_keys=['char1','char3','char2'],
        key_objective=ATTACK_RATIO,part_objective=CRIT_EXPECTATION,include_remoldings=False)
    assert [row['doll_id'] for row in r['parts']['rows']] == [1,3,2]
    assert [s['new_uid'] for row in r['parts']['rows'] for s in row['rows']] == ['b','a','c']
    assert r['part_cycles']['accepted'] == 1
