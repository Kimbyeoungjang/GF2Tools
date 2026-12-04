"""Joint optimization counterexample, exact small oracle, and safety gates."""
from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from gfl2tool.services import integrated_formation as integration, panel_part_baseline as baseline
from gfl2tool.services.key_allocation import CRIT_INDEX, allocate_keys
from gfl2tool.services.part_allocation import CRIT_EXPECTATION, allocate_parts
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from gfl2tool.services.joint_key_part_refinement import refine_joint_keys_parts
from gf2_account_import import reference_data
from test_integrated_formation_joint_resources import _scenario


@pytest.fixture
def case(monkeypatch):
    p,i,plan,repo,optimizer = _scenario()
    p.update(panel_reference_sha256=VALIDATED_PANEL_REFERENCE, capture_complete_key_owners=True,
             common_key_properties=[{'id':1,'property_raw':{'9':100}},
                                    {'id':2,'property_raw':{'10':50}}])
    i['dolls']['1'].update(common_key_uids=['a'],common_uids_observed=True)
    i['dolls']['2']['common_uids_observed']=True
    i['common_keys_by_uid'] = {
        'a':dict(key_id=1,key_type='2',evolution_observation_status='field_absent',
                 owner_link=dict(reference_status='verified',owner_field_present='1',owner_doll_id='1')),
        'b':dict(key_id=2,key_type='2',evolution_observation_status='field_absent',
                 owner_link=dict(reference_status='detached',owner_field_present='0',owner_doll_id=''))}
    # Keep attack identical, change only crit rate of the replacement part.
    i['attachments_by_uid']['c']['packed_stats']= (9*256+200)<<16 | (256+10)
    c = {'calculated_panel':dict(fixed=D(100),bonus_percent=D(0),emblem=D(0),attack=D(100),crit_rate=D(90),crit_damage=D(150))}
    snap=SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)
    monkeypatch.setattr(reference_data,'current',lambda:snap)
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,{1:c},snap))
    monkeypatch.setattr(baseline,'panel_key_payload',lambda *a:p)
    monkeypatch.setattr(integration,'FormationService',lambda repo:SimpleNamespace(get=lambda pid:plan))
    monkeypatch.setattr(integration,'EquipmentOptimizer',optimizer)
    monkeypatch.setattr(integration,'expand_linked_owned_doll_rows',lambda rows:rows)
    return p,i,plan,repo,c


def test_joint_recovers_crit_cap_counterexample(case):
    p,i,plan,repo,c=case
    original=deepcopy((p,i,c))
    k=allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,panel_contexts={1:c})
    assert k['rows'][0]['new_uids']==['a'] and k['rows'][0]['after']==D(145)
    sequential=allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION,contexts={1:c})
    assert sequential['rows'][0]['after']==D(150)
    r=integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)
    assert r['keys']['rows'][0]['new_uids']==['b']
    assert r['keys']['rows'][0]['after']==D(144)
    assert r['parts']['rows'][0]['before']==D(144)
    assert r['parts']['rows'][0]['after']==D(155)
    assert r['parts']['rows'][0]['rows'][0]['new_uid']=='c'
    oracle=max(D(100)*(1+min(D(100),D(rate))/100*(D(dmg)/100-1))
               for rate,dmg in [(90,150),(110,150),(80,155),(100,155)])
    assert r['parts']['rows'][0]['after']==oracle
    assert r['key_part_refinement']['accepted']==1
    assert r['audit']['ownership_replay']=={'keys_checked':1,'part_slots_checked':1}
    assert (p,i,c)==original


@pytest.mark.parametrize('mode',['lower_member_loss','missing_member','unverified','unchanged'])
def test_reject_unsafe_or_nonimproving_trial(case,mode):
    p,i,plan,repo,c=case
    keys=allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,panel_contexts={1:c})
    parts={'rows':[dict(doll_id=1,after=D(150),calculated_basis=True),
                   dict(doll_id=2,after=D(100),calculated_basis=True)]}
    before=deepcopy((keys,parts,c))
    def evaluate(_):
        rows=[dict(doll_id=1,after=D(155) if mode!='unchanged' else D(150),calculated_basis=mode!='unverified')]
        if mode!='missing_member': rows.append(dict(doll_id=2,after=D(99) if mode=='lower_member_loss' else D(100),calculated_basis=True))
        return {'rows':rows}
    def audit(*args): pytest.fail('unsafe trial reached audit')
    k,r,_,info=refine_joint_keys_parts(p,i,{1:c},{1:c},keys,parts,evaluate,audit)
    assert k==keys and r==parts and info['accepted']==0 and info['trials']==1
    assert (keys,parts,c)==before


def test_cancel(case):
    p,i,_,_,c=case
    keys=allocate_keys(p,i,[(1,60)],objective=CRIT_INDEX,panel_contexts={1:c})
    parts={'rows':[dict(doll_id=1,after=D(150),calculated_basis=True)]}
    with pytest.raises(RuntimeError,match='계산 취소'):
        refine_joint_keys_parts(p,i,{1:c},{1:c},keys,parts,lambda _:None,lambda *_:None,should_cancel=lambda:True)
