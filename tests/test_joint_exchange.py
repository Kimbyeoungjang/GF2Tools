"""Atomic key exchanges: real part allocator, exact small oracle and ownership gates."""
from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from gfl2tool.services import integrated_formation as integration, panel_part_baseline as baseline
from gfl2tool.services import joint_key_part_refinement as joint
from gfl2tool.services.key_allocation import CRIT_INDEX
from gfl2tool.services.part_allocation import CRIT_EXPECTATION, expected_crit_index
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from test_joint_key_part_refinement import case  # noqa: F401


@pytest.fixture
def exchange(case, monkeypatch):
    p, i, plan, repo, c = case
    i['dolls']['2']['common_key_uids'] = ['b']
    i['common_keys_by_uid']['b']['owner_link'] = dict(reference_status='verified',owner_field_present='1',owner_doll_id='2')
    i['attachments_by_uid'].pop('c')
    c['calculated_panel']['crit_rate'] = D(110)
    c2 = deepcopy(c)
    c2['calculated_panel'].update(crit_rate=D(40),crit_damage=D(205))
    contexts = {1:c,2:c2}
    snap = SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,contexts,snap))
    return p,i,plan,repo,contexts


def preview(exchange):
    p,i,plan,repo,ctx = exchange
    return integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)


def test_exchange_real_allocator_and_oracle(exchange):
    p,i,plan,repo,ctx = exchange
    before = deepcopy((p,i,ctx))
    r = preview(exchange)
    assert r['keys']['joint_exchange'] is True
    assert [row['new_uids'] for row in r['keys']['rows']] == [['b'],['a']]
    assert [row['after'] for row in r['parts']['rows']] == [D(155),D(150)]
    # Only two assignments exist; no free parts or keys, so brute force is exact.
    oracle = max(tuple(expected_crit_index(D(100), D(rate), D(damage))
                       for rate, damage in assignment)
                 for assignment in (((110,150),(40,205)), ((100,155),(50,200))))
    assert tuple(row['after'] for row in r['parts']['rows']) == oracle
    assert r['key_part_refinement']['exchange_trials'] == 1
    assert r['key_part_refinement']['exchange_accepted'] == 1
    assert r['key_part_refinement']['accepted'] == 2
    assert r['audit']['ownership_replay'] == {'keys_checked':2,'part_slots_checked':2}
    assert (p,i,ctx) == before


@pytest.mark.parametrize('bad',['incomplete','skipped','duplicate','outside','unknown','bound'])
def test_atomic_replay_rejects_invalid_exchange(exchange,bad):
    p,i,plan,repo,ctx=exchange
    r=preview(exchange)
    k,parts=deepcopy((r['keys'],r['parts']))
    if bad=='incomplete': p['capture_complete_key_owners']=False
    elif bad=='skipped': parts['rows'][1]['calculated_basis']=False
    elif bad=='duplicate': k['rows'][1]['new_uids']=['b']
    elif bad=='outside': plan['members'].pop()
    elif bad=='unknown': i['common_keys_by_uid']['a']['evolution_observation_status']='invalid'
    elif bad=='bound':
        p['common_key_properties'][0]['id']=911001
        i['common_keys_by_uid']['a']['key_id']=911001
    with pytest.raises(ValueError):
        integration._audit_final_ownership(i,k,parts,plan,payload=p)


def test_no_downgrade(exchange):
    _,_,_,_,ctx=exchange
    ctx[2]['calculated_panel'].update(crit_rate=D(100),crit_damage=D(205))
    r=preview(exchange)
    assert not r['keys'].get('joint_exchange')
    assert r['key_part_refinement']['exchange_trials']==1
    assert r['key_part_refinement']['exchange_accepted']==0


def test_exchange_budget(exchange,monkeypatch):
    monkeypatch.setattr(joint,'MAX_TRIALS',1)
    r=preview(exchange)
    assert r['key_part_refinement']['exchange_trials']==0
    assert r['key_part_refinement']['trials']<=1
