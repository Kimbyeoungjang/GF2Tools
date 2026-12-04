"""Direct part exchanges preserve exact panel scores and the entire owner graph."""
from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from gfl2tool.services import integrated_formation as integration, panel_part_baseline as baseline
from gfl2tool.services.key_allocation import ATTACK_RATIO
from gfl2tool.services.part_allocation import CRIT_EXPECTATION, expected_crit_index
from gfl2tool.services.part_exchange import refine_part_exchanges
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from test_joint_key_part_refinement import case  # noqa: F401


@pytest.fixture
def parts_case(case, monkeypatch):
    p,i,plan,repo,c = case
    p['capture_complete_part_owners'] = True
    i['attachments_by_uid'].pop('c')
    i['attachments_by_uid']['a']['packed_stats'] = 9*256+100
    i['attachments_by_uid']['b']['packed_stats'] = 10*256+50
    c['calculated_panel'].update(crit_rate=D(110), crit_damage=D(150))
    c2 = deepcopy(c)
    c2['calculated_panel'].update(crit_rate=D(40), crit_damage=D(205))
    contexts = {1:c,2:c2}
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,contexts,SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)))
    return p,i,plan,repo,contexts


def preview(case):
    p,i,plan,repo,contexts = case
    return integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=ATTACK_RATIO,part_objective=CRIT_EXPECTATION,include_remoldings=False)


def test_real_allocator_pair_oracle(parts_case):
    p,i,plan,repo,contexts = parts_case
    original = deepcopy((p,i,contexts))
    r = preview(parts_case)
    assert r['parts']['joint_exchange'] is True
    rows = r['parts']['rows']
    assert [s['new_uid'] for row in rows for s in row['rows']] == ['b','a']
    assert [row['before'] for row in rows] == [D(150),D(142)]
    assert [row['after'] for row in rows] == [D(155),D(150)]
    assert tuple(row['after'] for row in rows) == max(tuple(expected_crit_index(D(100),D(c),D(d)) for c,d in x)
             for x in (((110,150),(40,205)),((100,155),(50,200))))
    assert r['part_exchange']['accepted'] == 1
    assert r['audit']['ownership_replay']['part_slots_checked'] == 2
    assert (p,i,contexts) == original


@pytest.mark.parametrize('bad',['incomplete','unscored','duplicate','outside','set','model','state','value'])
def test_atomic_audit_rejects_invalid(parts_case,bad):
    p,i,plan,repo,contexts = parts_case
    r = preview(parts_case)
    if bad == 'incomplete': p['capture_complete_part_owners'] = False
    elif bad == 'unscored': r['parts']['rows'][1]['calculated_basis'] = False
    elif bad == 'duplicate': r['parts']['rows'][1]['rows'][0]['new_uid'] = 'b'
    elif bad == 'outside': plan['members'].pop()
    elif bad == 'set': i['attachments_by_uid']['b']['effect_id'] = 2
    elif bad == 'model': i['attachments_by_uid']['b']['part_id'] = 12
    elif bad == 'state': i['attachments_by_uid']['b']['state_raw'] = 3
    elif bad == 'value': i['attachments_by_uid']['b']['normalized_affixes'] = None
    with pytest.raises(ValueError):
        integration._audit_final_ownership(i,r['keys'],r['parts'],plan,payload=p)


@pytest.mark.parametrize('gate',['incomplete','set','state','loss'])
def test_no_exchange(parts_case,gate):
    p,i,plan,repo,contexts = parts_case
    if gate == 'incomplete': p['capture_complete_part_owners'] = False
    elif gate == 'set': i['attachments_by_uid']['b']['effect_id'] = 2
    elif gate == 'state': i['attachments_by_uid']['b']['state_raw'] = 3
    elif gate == 'loss': contexts[2]['calculated_panel']['crit_rate'] = D(100)
    r = preview(parts_case)
    assert not r['parts'].get('joint_exchange')
    assert r['part_exchange']['accepted'] == 0


def test_replay_mismatch_and_cancel(parts_case):
    p,i,plan,repo,contexts = parts_case
    p['capture_complete_part_owners'] = False
    r = preview(parts_case)['parts']
    p['capture_complete_part_owners'] = True
    with pytest.raises(RuntimeError,match='계산 취소'):
        refine_part_exchanges(p,i,contexts,r,lambda _:None,should_cancel=lambda:True)
    r['rows'][0]['after'] += D(1)
    updated, info = refine_part_exchanges(p,i,contexts,r,lambda _:pytest.fail('invalid replay'))
    assert updated is r and info['pairs_evaluated'] == 0
