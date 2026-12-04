from copy import deepcopy
from decimal import Decimal as D
from itertools import combinations
from types import SimpleNamespace

import pytest
from gf2_account_import import reference_data
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from gfl2tool.services.panel_part_baseline import rebase_common_keys
from gfl2tool.services.key_allocation import allocate_keys, CRIT_INDEX, score_uids, _panel_critical_base, instance_score_properties
from gfl2tool.services.part_allocation import expected_crit_index
from gfl2tool.services.integrated_formation import _audit_final_ownership
from test_key_panel_rebase import fixture


@pytest.fixture
def scenario(monkeypatch):
    monkeypatch.setattr(reference_data, 'current', lambda: SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE))
    c, k, p = fixture()
    p.update(panel_reference_sha256=VALIDATED_PANEL_REFERENCE, capture_complete_key_owners=True)
    k['a']['owner_link'] = {'reference_status':'verified','owner_field_present':'1','owner_doll_id':'1'}
    k['b']['owner_link'] = {'reference_status':'detached','owner_field_present':'0','owner_doll_id':''}
    i = {'dolls':{'1':{'common_key_uids':['a']}},'common_keys_by_uid':k}
    return c, p, i


@pytest.mark.parametrize('rate', ['30','100','103'])
def test_exact_full_score_and_rebase(scenario,rate):
    c,p,i = scenario
    c['calculated_panel']['crit_rate']=D(rate)
    before=deepcopy((c,p,i))
    r=allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,panel_contexts={1:c})
    assert not r['reason'] and not r['skipped']
    row=r['rows'][0]
    assert row['calculated_basis'] and row['search_mode']=='exhaustive'
    def score(ctx):
        t=ctx['calculated_panel']
        return expected_crit_index(t['attack'],t['crit_rate'],t['crit_damage'])
    assert row['before']==score(c)
    updated=rebase_common_keys(c,row['old_uids'],row['new_uids'],i['common_keys_by_uid'],p)
    assert row['after']==score(updated)
    assert row['after']==max(score(rebase_common_keys(c,['a'],list(u),i['common_keys_by_uid'],p)) for u in combinations(['a','b'],1))
    assert row['gain']>=0 and row['new_uids']==['b']
    assert _audit_final_ownership(i,r,{}, {'members':[{'doll_id':1}]},payload=p)['keys_checked']==1
    assert (c,p,i)==before


@pytest.mark.parametrize('bad', ['missing_crit','bad_total','negative_residual','unknown_current'])
def test_incomplete_baseline_skips(scenario,bad):
    c,p,i=scenario
    if bad=='missing_crit': c['calculated_panel'].pop('crit_rate')
    elif bad=='bad_total': c['calculated_panel']['attack']+=D(1)
    elif bad=='negative_residual': c['calculated_panel']['crit_rate']=D(1)
    elif bad=='unknown_current': i['common_keys_by_uid']['a']['evolution_observation_status']='invalid'
    r=allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,panel_contexts={1:c})
    assert not r['rows'] and len(r['skipped'])==1


def test_modern_rejects_unsafe_modes_and_flat_candidate(scenario):
    c,p,i=scenario
    for kwargs in ({}, {'panel_contexts':{1:c},'fill_empty':True}, {'panel_contexts':{1:c},'allow_reassign':True}, {'panel_contexts':{1:c},'include_combined':True}):
        assert allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,**kwargs)['reason']
    p['common_key_properties'][1]['property_raw']['2']=1000
    r=allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,panel_contexts={1:c})
    assert r['rows'][0]['new_uids']==['a']


def test_score_helper_matches_baseline_with_emblem(scenario):
    c,p,i=scenario
    keys=i['common_keys_by_uid']
    cached={uid:instance_score_properties(p['common_key_properties'][j],row,CRIT_INDEX) for j,(uid,row) in enumerate(keys.items())}
    base=_panel_critical_base(c,['a'],cached)
    assert base==dict(attack=D(420),ratio=D(5),crit=D(28),damage=D(135),emblem=D(1))
    assert score_uids(p,keys,['a'],base=base,objective=CRIT_INDEX,cached=cached)==D('502.333')


def test_integrated_preview_rebases_critical_part_score(scenario,monkeypatch):
    from test_integrated_formation_joint_resources import _scenario
    from gfl2tool.services import integrated_formation as integration, panel_part_baseline as baseline
    from gfl2tool.services.part_allocation import CRIT_EXPECTATION
    c,kp,account=scenario
    p,i,plan,repo,optimizer=_scenario()
    i['dolls']['1'].update(common_key_uids=['a'],common_uids_observed=True)
    i['dolls']['2']['common_uids_observed']=True
    i['common_keys_by_uid']=account['common_keys_by_uid']
    p.update(kp)
    snapshot=SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,{1:c},snapshot))
    monkeypatch.setattr(baseline,'panel_key_payload',lambda *a:p)
    monkeypatch.setattr(integration,'FormationService',lambda repo:SimpleNamespace(get=lambda pid:plan))
    monkeypatch.setattr(integration,'EquipmentOptimizer',optimizer)
    monkeypatch.setattr(integration,'expand_linked_owned_doll_rows',lambda rows:rows)
    original=deepcopy(i)
    r=integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)
    assert r['keys']['rows'][0]['new_uids']==['b']
    assert r['assumptions']['calculated_key_to_part_count']==1
    assert r['parts']['rows'][0]['before']==r['keys']['rows'][0]['after']
    assert r['audit']['ownership_replay']=={'keys_checked':1,'part_slots_checked':1}
    assert i==original
