"""Verified empty slots, same-model weapons and exact full-panel deltas."""
from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from gf2_account_import.reference_data import current
from gfl2tool.services import panel_expansion as expansion
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled


def weapon(level, owner='0', status='no_link_observed', rank='1', model='11047'):
    return dict(item_id=model, level=str(level), rank=rank, equipped_doll_id=owner,
                owner_reference_status=status, level_reference_status='within_observed_positive_range',
                rank_reference_status='within_observed_positive_range')


@pytest.fixture
def case(monkeypatch):
    engine = SimpleNamespace(members={'1':'1'}, weapons={'w':weapon(1,'1','verified'), 'up':weapon(46),
        'foreign':weapon(60,'9','verified'), 'other':weapon(60,model='11044'), 'rank':weapon(60,rank='2'),
        'linked':weapon(60)}, dolls={'1':{'weapon_uid':'w'}}, parts={'busy':{'weapon_uid':'linked'}}, weapon_slots={})
    base = {'1':{'weapon':'w','parts':{'1':'','2':'','3':''},'keys':['','','']}}
    parts = {'good':{'weapon_uid':0,'state_raw':1,'vector':(D(20),D(0),D(10),D(0))},
             'set':{'weapon_uid':0,'state_raw':1,'vector':(D(999),D(0),D(0),D(0))},
             'unknown':{'weapon_uid':0,'state_raw':None,'vector':(D(999),D(0),D(0),D(0))},
             'busy':{'weapon_uid':7,'state_raw':1,'vector':(D(999),D(0),D(0),D(0))}}
    engine.choices=lambda did,kind,slot=None: list(engine.weapons) if kind=='weapon' else list(parts) if slot=='2' else []
    engine.set_summary=lambda row: ([('set',1,3,'new')],0) if 'set' in row['parts'].values() else ([],0)
    engine.validate=deepcopy
    context={'calculated_panel':{'fixed':D(147),'bonus_percent':D(15),'crit_rate':D(30),'crit_damage':D(150),
                                'attack':D('170.05'),'emblem':D(1)},'weapon_vector':expansion.weapon_vector(engine.weapons['w'])}
    imported={'attachments_by_uid':parts,'common_keys_by_uid':{}}
    payload={'capture_complete_part_owners':True,'capture_complete_key_owners':True}
    repo=SimpleNamespace(rows=lambda _: [{'doll_id':1,'level':60}])
    monkeypatch.setattr(expansion,'ImportedEquipmentStore',lambda _: SimpleNamespace(load=lambda:imported))
    monkeypatch.setattr(expansion,'_prepare_panel_inputs',lambda *a,**kw:(payload,{1:context},current()))
    monkeypatch.setattr(expansion,'panel_key_payload',lambda *a:{'common_key_properties':[]})
    monkeypatch.setattr(expansion,'part_vector',lambda row:row.get('vector'))
    return engine,base,repo,context,payload


def test_real_weapon_reference_growth():
    assert expansion.weapon_vector(weapon(1))[:2]==(D(47),D(15))
    assert expansion.weapon_vector(weapon(46))[:2]==(D(232),D(15))
    assert expansion.weapon_vector(weapon(60,model='11044'))[0]==369
    assert expansion.weapon_vector(weapon(61)) is None
    assert expansion.weapon_vector(dict(weapon(46),rank_reference_status='mismatch')) is None


def test_mixed_expansion_exact_and_no_mutation(case):
    engine,base,repo,ctx,_=case
    original=deepcopy(base)
    before=D('170.05')*D('1.15')
    final,scores,info=expansion.expand_panel_plan(repo,engine,base,base,{'1':(before,before)},['1'])
    assert final['1']['weapon']=='up' and final['1']['parts']['2']=='good'
    expected=(D(147+185+20)*D('1.15')+1)*D('1.20')
    assert scores=={'1':(before,expected)}
    assert info['weapons']==info['filled_parts']==1 and not info['complete']
    assert base==original and ctx['calculated_panel']['fixed']==147


@pytest.mark.parametrize('uid',['foreign','other','rank','linked','w'])
def test_reject_unsafe_weapon(case,uid):
    engine,*_=case
    assert not expansion.allowed_weapon(engine,'w',uid)


def test_unobserved_slot_and_incomplete_ownership(case):
    engine,base,repo,_,payload=case
    base['1']['parts']['2']=None
    final,scores,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'])
    assert final==base and not scores and not info['trials']
    base['1']['parts']['2']=''
    payload['capture_complete_part_owners']=False
    final,scores,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'])
    assert final==base and not scores and not info['trials']


def test_mismatch_and_cancel(case):
    engine,base,repo,ctx,_=case
    with pytest.raises(ValueError,match='점수 불일치'):
        expansion.expand_panel_plan(repo,engine,base,base,{'1':(D(1),D(1))},['1'])
    with pytest.raises(AssignmentCancelled):
        expansion.expand_panel_plan(repo,engine,base,base,{},['1'],should_cancel=lambda:True)
    ctx['weapon_vector']=(D(999),D(0),D(0),D(0))
    final,_,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'])
    assert final['1']['weapon']=='w' and info['weapons']==0


