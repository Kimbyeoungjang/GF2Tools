from copy import deepcopy
from decimal import Decimal as D
from itertools import permutations

import pytest
from gfl2tool.services import general_loadout_search as search
from gfl2tool.services.integrated_formation import _audit_final_ownership
from gfl2tool.services.key_allocation import CRIT_INDEX, allocate_keys
from gfl2tool.services.panel_part_baseline import build_context
from gfl2tool.services.panel_calculation import AccountPanel
from gf2_account_import.account_panel import term, primary_projection
from test_key_cycles import key_cycle, oracle  # noqa: F401
from test_part_cycles import cycle  # noqa: F401
from test_joint_key_part_refinement import case  # noqa: F401
from test_auto_part_baseline import synthetic


def test_profiles():
    assert search.search_budgets('fast') == (1024,4096,16384)
    assert search.search_budgets('balanced') == (4096,16384,65536)
    assert search.search_budgets('deep') == (16384,65536,262144)
    with pytest.raises(ValueError, match='탐색 깊이'):
        search.search_budgets('invalid')


def test_key_only_rotation(key_cycle):
    p,i,plan,_,ctx=key_cycle
    original=deepcopy((p,i,ctx))
    keys=allocate_keys(p,i,[(n,60) for n in (1,2,3)],objective=CRIT_INDEX,panel_contexts=ctx)
    floors=tuple(r['after'] for r in keys['rows'])
    assert floors==oracle((0,1,2))
    def audit(r):
        return _audit_final_ownership(i,r,{},plan,payload=p,key_only=True)
    r,info=search.refine_general_keys(p,i,ctx,keys,audit)
    assert tuple(row['after'] for row in r['rows'])==max(oracle(order) for order in permutations(range(3)) if all(a>=b for a,b in zip(oracle(order),floors)))
    assert [row['new_uids'] for row in r['rows']]==[['b'],['c'],['a']]
    assert info['complete'] and info['accepted']==1 and info['local_trials']==9
    assert audit(r)=={'keys_checked':3,'part_slots_checked':0}
    assert (p,i,ctx)==original
    with pytest.raises(ValueError,match='평가 대상'):
        _audit_final_ownership(i,r,{},plan,payload=p)


def test_key_only_limited_cancel_and_external(key_cycle,monkeypatch):
    p,i,plan,_,ctx=key_cycle
    keys=allocate_keys(p,i,[(n,60) for n in (1,2)],objective=CRIT_INDEX,panel_contexts=ctx)
    def audit(r):
        return _audit_final_ownership(i,r,{},plan,payload=p,key_only=True)
    r,info=search.refine_general_keys(p,i,ctx,keys,audit)
    assert all('c' not in row['new_uids'] for row in r['rows'])
    monkeypatch.setattr(search,'MAX_TOTAL_LOCAL_TRIALS',2)
    r,info=search.refine_general_keys(p,i,ctx,keys,audit)
    assert r==keys and not info['complete']
    with pytest.raises(RuntimeError,match='계산 취소'):
        search.refine_general_keys(p,i,ctx,keys,audit,should_cancel=lambda:True)


def test_empty_parts_only_with_zero_verified_terms():
    _,i,s=synthetic()
    for row in i['attachments_by_uid'].values():
        row['weapon_uid']=0
    metrics=s['panel']['private_results'][1]['metrics']
    assert build_context(AccountPanel(s),i,1,allow_empty_parts=True) is None
    metrics['attack']=primary_projection({'doll':term(400,'growth'),'remolding':term(0,'growth'),'parts':term(0,'observed')},
                                         {'doll':term(0,'rate'),'remolding':term(0,'rate'),'parts':term(0,'observed')},term(1,'emblem'))
    panel=AccountPanel(s)
    assert build_context(panel,i,1) is None
    ctx=build_context(panel,i,1,allow_empty_parts=True)
    assert ctx['calculated_panel']['attack']==D(401)
