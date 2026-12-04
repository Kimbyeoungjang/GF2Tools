"""Explicit empty-key plans and static-only model/set comparison; fail closed."""
from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from gfl2tool.services import panel_expansion as expansion
from gfl2tool.services.formation_loadouts import FormationLoadouts
from gfl2tool.services.panel_part_baseline import rebase_common_keys
from test_panel_expansion import case  # noqa: F401


def evidence():
    rows = [{'kind':kind,'position':str(i),'value':v} for kind,values in (
        ('common_keys',['901001','0','0']),('common_uids',['k','',''])) for i,v in enumerate(values,1)]
    return SimpleNamespace(complete_key_owners=True, progress={'1':{'common_keys_present':'1','common_uids_present':'1'}},
        key_slots={'1':rows}, keys={'k':{'key_id':'901001'}})


def test_paired_slot_evidence():
    engine=evidence()
    assert FormationLoadouts.observed_empty_key_slots(engine,1)=={1,2}
    for mutate in (lambda e: e.key_slots['1'].pop(), lambda e:e.progress['1'].update(common_keys_present='0'),
                   lambda e:e.key_slots['1'][1].update(value='901001'), lambda e:setattr(e,'complete_key_owners',False),
                   lambda e:e.key_slots['1'][3].update(value='unresolved')):
        engine=evidence(); mutate(engine)
        assert not FormationLoadouts.observed_empty_key_slots(engine,1)


def keys_fixture(case,monkeypatch):
    engine,base,repo,ctx,payload=case
    link=dict(reference_status='detached',owner_field_present='1',owner_doll_id='0')
    bad_link=dict(reference_status='verified',owner_field_present='1',owner_doll_id='9')
    keys={uid:dict(key_id=model,key_type=typ,owner_link=owner,evolution_observation_status='explicit_zero')
          for uid,model,typ,owner in [('goodkey',901001,2,link),('critkey',901002,2,link),('badowner',901003,2,bad_link),
                                     ('bound',911002,2,link),('bond',901003,4,link),('claimed',901003,2,link)]}
    refs=[dict(id=model,property_raw=props) for model,props in [(901001,{'29':50}),(901002,{'9':50}),
                                                              (901003,{'29':999}),(911002,{'29':999})]]
    old_import=expansion.ImportedEquipmentStore(repo).load()
    old_import['common_keys_by_uid']=keys
    monkeypatch.setattr(expansion,'panel_key_payload',lambda *a:{'common_key_properties':refs})
    engine.key_owners={u:r['owner_link'] for u,r in keys.items()}
    engine.key_claims={'claimed':1}
    engine.observed_empty_key_slots=lambda did: {1,2}
    old_choices=engine.choices
    engine.choices=lambda did,kind,slot=None:list(keys) if kind=='keys' else old_choices(did,kind,slot)
    return engine,base,repo,ctx,keys,refs


def test_addition_is_explicit_and_exact(case,monkeypatch):
    engine,base,repo,ctx,keys,refs=keys_fixture(case,monkeypatch)
    base['1']['keys']=[None,None,None]
    original=deepcopy(base)
    f,s,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'])
    assert f['1']['keys']==[None]*3 and not info['filled_keys']
    f,s,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'],fill_empty_keys=True)
    assert f['1']['keys']==[None,'goodkey','critkey'] and info['filled_keys']==2
    expected=(D(352)*D('1.20')+1)*D('1.225')
    assert s['1'][1]==expected
    assert expansion.audit_expanded_plan(repo,engine,base,f,s,info)
    assert base==original
    with pytest.raises(ValueError,match='슬롯 불일치'):
        rebase_common_keys(ctx,[],['goodkey'],keys,{'common_key_properties':refs})
    with pytest.raises(ValueError,match='빈 공용키'):
        expansion.audit_expanded_plan(repo,engine,base,f,s,dict(info,fill_empty_keys=False))
    f['1']['keys']=['goodkey',None,'critkey']
    with pytest.raises(ValueError,match='빈 공용키'):
        expansion.audit_expanded_plan(repo,engine,base,f,s,info)


def test_static_only_model_set_and_audit(case):
    engine,base,repo,*_=case
    assert not expansion.allowed_weapon(engine,'w','other')
    assert expansion.allowed_weapon(engine,'w','other',static_only=True)
    assert not expansion.allowed_weapon(engine,'w','foreign',static_only=True)
    assert not expansion.allowed_weapon(engine,'w','linked',static_only=True)
    f,s,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'],static_only=True)
    assert f['1']['weapon']=='other' and f['1']['parts']['2']=='set'
    assert s['1'][1]==(D(147+322+999)*D('1.15')+1)*D('1.15')
    assert expansion.audit_expanded_plan(repo,engine,base,f,s,info)
    with pytest.raises(ValueError,match='세트 변경'):
        expansion.audit_expanded_plan(repo,engine,base,f,s,dict(info,static_only=False))
    with pytest.raises(ValueError,match='점수 불일치'):
        expansion.audit_expanded_plan(repo,engine,base,f,{'1':(s['1'][0],s['1'][1]+1)},info)
    with pytest.raises(ValueError,match='미평가'):
        expansion.audit_expanded_plan(repo,engine,base,f,{},info)


def test_set_unknown_is_not_treated_as_zero(case):
    engine,base,repo,*_=case
    engine.set_summary=lambda row: ([],1) if 'set' in row['parts'].values() else ([],0)
    f,_,_=expansion.expand_panel_plan(repo,engine,base,base,{},['1'],static_only=True)
    assert f['1']['parts']['2']=='good'


def test_explicit_mode_does_not_fill_unknown_part(case):
    engine,base,repo,*_=case
    base['1']['parts']['2']=None
    f,s,info=expansion.expand_panel_plan(repo,engine,base,base,{},['1'],static_only=True)
    assert f==base and not s and not info['trials']


def test_reserve_conservative_result_for_all_members(case,monkeypatch):
    engine,base,repo,ctx,payload=case
    engine.members['2']='2'
    engine.weapons['w2']=dict(engine.weapons['w'],equipped_doll_id='2')
    engine.dolls['2']={'weapon_uid':'w2'}
    base['2']=deepcopy(base['1']);base['2']['weapon']='w2'
    repo.rows=lambda _: [{'doll_id':1,'level':60},{'doll_id':2,'level':60}]
    from gf2_account_import.reference_data import current
    monkeypatch.setattr(expansion,'_prepare_panel_inputs',lambda *a,**kw:(payload,{1:ctx,2:deepcopy(ctx)},current()))
    # First member's conservative set rule excludes 'set'. Second member can use it.
    engine.set_summary=lambda row: ([('set',1,3,'new')],0) if row['weapon']!='w2' and 'set' in row['parts'].values() else ([],0)
    engine.choices=lambda did,kind,slot=None: [] if kind=='weapon' else (['good','set'] if slot=='2' else [])
    conservative,floors,_=expansion.expand_panel_plan(repo,engine,base,base,{},['1','2'])
    expanded,scores,_=expansion.expand_panel_plan(repo,engine,base,base,{},['1','2'],static_only=True)
    assert conservative['2']['parts']['2']=='set'
    assert expanded['2']['parts']['2']=='set'
    assert all(scores[p][1]>=floors[p][1] for p in floors)


def test_key_only_empty_expansion_does_not_change_other_equipment(case,monkeypatch):
    engine,base,repo,ctx,keys,refs=keys_fixture(case,monkeypatch)
    base['1']['keys']=[None,None,None]
    payload={'common_key_properties':refs,'capture_complete_key_owners':True}
    f,s,info=expansion.expand_key_only_plan(engine,base,base,{},['1'],{1:ctx},keys,payload)
    assert f['1']['weapon']==base['1']['weapon'] and f['1']['parts']==base['1']['parts']
    assert f['1']['keys']==[None,'goodkey','critkey'] and info['filled_keys']==2
    assert s['1']==(D('170.05')*D('1.15'),(D(147)*D('1.20')+1)*D('1.175'))
