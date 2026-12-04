"""Modern dialog service bridge: verified score units, local plan and export."""
from copy import deepcopy
from decimal import Decimal as D

import pytest
from gfl2tool import reference
from gfl2tool.services import integrated_formation, integrated_loadouts as service
from gfl2tool.services.key_allocation import CRIT_INDEX, ATTACK_RATIO
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from test_integrated_loadouts_v2 import scenario  # noqa: F401
from test_integrated_apply_v2 import prepared, token  # noqa: F401


def audited(draft):
    return {'keys': {'rows': [{'doll_id': 1, 'criterion': CRIT_INDEX, 'calculated_basis': True,
        'old_uids': ['a'], 'new_uids': ['b'], 'before': D(100), 'after': D(110)}]},
        'parts': {'objective': CRIT_EXPECTATION, 'rows': [dict(doll_id=int(pos),
            before=D(110 if pos=='1' else 200), after=D(110 if pos=='1' else 200),
            calculated_basis=True, crit_estimate=True, rows=[dict(old_uid=u,new_uid=u,same_model_effect=True)
                for u in row['parts'].values() if u]) for pos,row in draft.items()]},
        'audit': {'not_written_to_account':True, 'distinct_within_each_category': True,
                  'ownership_replay': {'keys_checked': 1,'part_slots_checked':8}},
        'remoldings': {'members':{1:{'doll_id':1,'remolding_uids':['r1']},2:{'doll_id':2,'remolding_uids':['r2']}}},
        'general_refinement': {'complete':True}, 'warnings':['검증된 슬롯 범위']}


def test_modern_panel_preview_and_exports(scenario, monkeypatch, tmp_path):
    engine,draft,repo,calls = scenario
    engine.identity = VALIDATED_PANEL_REFERENCE
    raw = audited(draft)
    original = deepcopy((draft,raw))
    monkeypatch.setattr(reference,'account_reference',lambda: {})
    def calculate(*args, **kw):
        assert kw['key_objective']==CRIT_INDEX and kw['part_objective']==CRIT_EXPECTATION
        assert kw['priority_keys']==['char2','char1']
        assert repo.con.execute('PRAGMA query_only').fetchone()[0] == 1
        return raw
    monkeypatch.setattr(integrated_formation,'preview_formation',calculate)
    result = service.preview_integrated_loadouts(repo,1,objective_mode='panel_crit',priority_keys=['char2','char1'])
    assert result['parts'] is None and result['keys'] is None
    assert result['loadouts']['1']['keys']==['b','',None]
    assert result['panel_scores']=={'1':(D(100),D(110)), '2':(D(200),D(200))}
    assert result['panel_diagnostics']['complete'] and calls==[]
    assert (draft,raw)==original and repo.con.execute('PRAGMA query_only').fetchone()[0]==0
    for ext in ('md','csv'):
        dest=tmp_path/f'preview.{ext}'
        service.save_integrated_loadout_report(dest,result)
        data=dest.read_text(encoding='utf-8-sig')
        assert '치명 기대 지표' in data and '가중 점수' not in data and '#b' not in data


@pytest.mark.parametrize('kind',['wrong_criterion','wrong_part_goal','duplicate','mismatch','decrease','unverified','external'])
def test_bridge_fails_closed(scenario, monkeypatch, kind):
    engine,draft,repo,_ = scenario
    engine.identity=VALIDATED_PANEL_REFERENCE
    raw=audited(draft)
    key=raw['keys']['rows'][0]; part=raw['parts']['rows'][0]
    if kind=='wrong_criterion': key['criterion']=ATTACK_RATIO
    elif kind=='wrong_part_goal': raw['parts']['objective']=-999
    elif kind=='duplicate': key['new_uids']=['b','b']
    elif kind=='mismatch': part['before']=D(999)
    elif kind=='decrease': part['after']=D(99)
    elif kind=='unverified': key['calculated_basis']=False
    elif kind=='external': key['new_uids']=['c']
    monkeypatch.setattr(reference,'account_reference',lambda:{})
    monkeypatch.setattr(integrated_formation,'preview_formation',lambda *a,**kw:raw)
    with pytest.raises(ValueError):
        service.preview_integrated_loadouts(repo,1,objective_mode='panel_crit',priority_keys=[])
    assert repo.con.execute('PRAGMA query_only').fetchone()[0]==0


@pytest.mark.parametrize('kw',[{'source':'saved'},{'preserve_sets':False},{'protect_external':False},
                              {'hypotheses':True},{'required_sets':{'1':1}},{'priorities':{'1':2}}])
def test_unsupported_panel_options(scenario, kw):
    _,_,repo,_=scenario
    with pytest.raises(ValueError,match='현재 장비'):
        service.preview_integrated_loadouts(repo,1,objective_mode='panel_crit',**kw)


def test_panel_local_apply(prepared, monkeypatch):
    repo,svc,pid,other,store,engine,result=prepared
    for row in engine.parts.values(): row['weapon_uid']='0'
    monkeypatch.setattr(engine,'current',lambda:deepcopy(result['baseline']))
    result.update(objective_mode='panel_crit',protect_external=True)
    inventory=repo.rows('remoldings')
    saved=service.apply_integrated_loadouts(repo,pid,result,expected_token=token(repo))
    assert engine.read(store)==result['loadouts'] and saved==svc.get(pid)
    assert repo.rows('remoldings')==inventory
