"""A joint key+part exchange can cross a losing intermediate state."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import product

import pytest
from gfl2tool.services import integrated_formation as integration
from gfl2tool.services import joint_key_part_refinement as joint
from gfl2tool.services.key_allocation import CRIT_INDEX
from gfl2tool.services.part_allocation import CRIT_EXPECTATION, expected_crit_index
from test_joint_exchange import exchange  # noqa: F401
from test_joint_key_part_refinement import case  # noqa: F401


@pytest.fixture
def mixed(exchange):
    p, i, plan, repo, ctx = exchange
    p['capture_complete_part_owners'] = True
    i['attachments_by_uid']['a']['packed_stats'] = 10*256+100
    i['attachments_by_uid']['b']['packed_stats'] = (10*256+100)<<16 | (9*256+50)
    ctx[1]['calculated_panel'].update(crit_rate=D(60), crit_damage=D(140))
    ctx[2]['calculated_panel'].update(crit_rate=D(85), crit_damage=D(235))
    return p, i, plan, repo, ctx


def preview(mixed):
    p, i, _, repo, _ = mixed
    return integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)


def test_joint_mixed_oracle(mixed, monkeypatch):
    original = deepcopy((mixed[0],mixed[1],mixed[4]))
    base = [(50,130),(80,220)]
    keys = [(10,0),(0,5)]
    parts = [(0,10),(5,10)]
    scores = { (k,p): tuple(expected_crit_index(D(100), D(base[i][0]+keys[i^k][0]+parts[i^p][0]),
                     D(base[i][1]+keys[i^k][1]+parts[i^p][1])) for i in range(2))
               for k,p in product(range(2), repeat=2)}
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_MIXED_TRIALS',0)
        old = preview(mixed)
    assert tuple(r['after'] for r in old['parts']['rows']) == scores[0,0]
    assert not old['keys'].get('joint_exchange') and not old['parts'].get('joint_exchange')
    assert any(a<b for a,b in zip(scores[0,1],scores[0,0]))
    assert any(a<b for a,b in zip(scores[1,0],scores[0,0]))
    result = preview(mixed)
    assert result['keys']['joint_exchange'] and result['parts']['joint_exchange']
    assert [r['new_uids'] for r in result['keys']['rows']] == [['b'],['a']]
    assert [s['new_uid'] for r in result['parts']['rows'] for s in r['rows']] == ['b','a']
    final = tuple(r['after'] for r in result['parts']['rows'])
    feasible = [v for v in scores.values() if all(a>=b for a,b in zip(v,scores[0,0]))]
    assert final == max(feasible) == (D('124.75'),D('217'))
    assert result['mixed_exchange']['accepted'] == 1
    assert result['audit']['ownership_replay'] == {'keys_checked':2,'part_slots_checked':2}
    assert result['assumptions']['calculated_key_to_part_count'] == 2
    assert (mixed[0],mixed[1],mixed[4]) == original


@pytest.mark.parametrize('flag',['capture_complete_key_owners','capture_complete_part_owners'])
def test_incomplete_graph(mixed, flag):
    mixed[0][flag] = False
    result = preview(mixed)
    assert result['mixed_exchange']['accepted'] == 0


def test_budget(mixed, monkeypatch):
    monkeypatch.setattr(joint,'MAX_MIXED_TRIALS',1)
    result = preview(mixed)
    assert result['mixed_exchange']['trials'] == 1
    assert result['mixed_exchange']['accepted'] == 1


def test_cancel_and_mismatched_incumbent(mixed, monkeypatch):
    p, i, plan, _, ctx = mixed
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_MIXED_TRIALS',0)
        old = preview(mixed)
    def audit(*args):
        pytest.fail('invalid or cancelled trial must not be audited')
    with pytest.raises(RuntimeError, match='계산 취소'):
        joint.refine_mixed_exchanges(p,p,i,ctx,ctx,old['keys'],old['parts'],audit,
                                     should_cancel=lambda: True)
    old['parts']['rows'][0]['after'] += D(1)
    result = joint.refine_mixed_exchanges(p,p,i,ctx,ctx,old['keys'],old['parts'],audit)
    assert result[:3] == (old['keys'],old['parts'],ctx)
    assert result[3]['trials'] == 0


@pytest.mark.parametrize('mode',['different_set','unknown_stat','unscored_key'])
def test_reject_incompatible_candidates(mixed, monkeypatch, mode):
    p,i,_,_,ctx = mixed
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_MIXED_TRIALS',0)
        old=preview(mixed)
    if mode == 'different_set':
        i['attachments_by_uid']['b']['effect_id'] = 1
    elif mode == 'unknown_stat':
        i['attachments_by_uid']['b']['normalized_affixes'] = None
    else:
        old['keys']['rows'][0]['calculated_basis'] = False
    out = joint.refine_mixed_exchanges(p,p,i,ctx,ctx,old['keys'],old['parts'],
                                       lambda *_:pytest.fail('invalid candidate'))
    assert out[3]['accepted'] == 0
    assert out[:3] == (old['keys'],old['parts'],ctx)
