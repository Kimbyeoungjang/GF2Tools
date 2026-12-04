from copy import deepcopy
import json

import pytest

from gfl2tool.services.final_panel_joint import KINDS, optimize_final_panel_joint
from gfl2tool.services.final_panel_presets import FinalPanelPresetStore, MAX_PRESETS
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
from gfl2tool.services.data_exchange import export_user_dataset, import_user_dataset
from gfl2tool.repository import Repository
from test_final_panel_joint import setup
from test_final_panel_sets import known_sets


GOALS = {'1':'attack','2':'hp'}
ORDER = ['2','1']


def options(**kwargs):
    return dict(dict(kinds=KINDS,locked_members=(),required_slots={},fill_empty_keys=False,allow_set_changes=False),**kwargs)


def test_named_roundtrip_and_joint_replay(tmp_path,monkeypatch):
    e,d,p,*_=setup(monkeypatch)
    known_sets(monkeypatch,e)
    before=deepcopy(d)
    store=FinalPanelPresetStore(tmp_path)
    opts=options(required_slots={('1','weapon',None):'12',('2','keys',0):'b',('1','parts','1'):'c'},allow_set_changes=True)
    store.save(e,' 공격 제대 ',GOALS,ORDER,opts)
    store.save(e,'체력 제대',GOALS,ORDER,options(kinds=('keys',),locked_members=('1',)))
    assert store.names(e)==['공격 제대','체력 제대']
    loaded=FinalPanelPresetStore(tmp_path).load(e,'공격 제대')
    assert loaded==(GOALS,ORDER,opts)
    direct=optimize_final_panel_joint(e,p,d,GOALS,ORDER,complete_part_owners=True,**opts)
    replay=optimize_final_panel_joint(e,p,d,loaded[0],loaded[1],complete_part_owners=True,**loaded[2])
    assert direct==replay and d==before
    loaded[0]['1']='hp'; loaded[2]['required_slots'].clear()
    assert store.load(e,'공격 제대')==(GOALS,ORDER,opts)
    with pytest.raises(ValueError,match='같은 이름'):
        store.save(e,'공격 제대',GOALS,ORDER,options())
    store.save(e,'공격 제대',GOALS,ORDER,options(),overwrite=True)
    assert store.load(e,'공격 제대')[2]==options()
    store.delete(e,'공격 제대')
    assert store.names(e)==['체력 제대']


@pytest.mark.parametrize('attr',['digest','identity'])
def test_stale_snapshot_goals_only(tmp_path,monkeypatch,attr):
    e,_,_,*_=setup(monkeypatch)
    store=FinalPanelPresetStore(tmp_path)
    store.save(e,'test',GOALS,ORDER,options(fill_empty_keys=True,required_slots={('1','keys',1):'c'},locked_members=('2',)))
    setattr(e,attr,'changed')
    with pytest.raises(ValueError,match='변경'):
        store.load(e,'test')
    assert store.load(e,'test',goals_only=True)==(GOALS,ORDER,options())


@pytest.mark.parametrize('change',['member','created'])
def test_changed_formation_rejects_even_goals_only(tmp_path,monkeypatch,change):
    e,*_=setup(monkeypatch); store=FinalPanelPresetStore(tmp_path)
    store.save(e,'test',GOALS,ORDER,options())
    if change=='member': e.members['1']='3'
    else: e.plan['created_at']='new'
    for only in (False,True):
        with pytest.raises(ValueError,match='제대'):
            store.load(e,'test',goals_only=only)


@pytest.mark.parametrize('opts',[
    options(kinds=()), options(kinds=('weapon',),fill_empty_keys=True),
    options(kinds=('keys',),allow_set_changes=True),options(locked_members=('1','2')),
    options(locked_members=('1',),required_slots={('1','weapon',None):'10'}),
    options(required_slots={('1','keys',0):'c',('2','keys',0):'c'}),
    options(required_slots={('1','keys',1):'c'}),options(required_slots={('1','weapon',None):'missing'}),
    options(required_slots={('1','parts','3'):'a'}), options(required_slots={('1','keys',True):'a'}),
    options(fill_empty_keys=1),
])
def test_invalid_settings_do_not_write(tmp_path,monkeypatch,opts):
    e,*_=setup(monkeypatch); store=FinalPanelPresetStore(tmp_path)
    store.save(e,'safe',GOALS,ORDER,options()); before=store.store.path.read_bytes()
    with pytest.raises(ValueError):
        store.save(e,'bad',GOALS,ORDER,opts)
    assert store.store.path.read_bytes()==before


@pytest.mark.parametrize('goals,order',[(GOALS,['1','1']),({'1':'attack'},ORDER),({'1':'invalid','2':'hp'},ORDER)])
def test_invalid_priority(tmp_path,monkeypatch,goals,order):
    e,*_=setup(monkeypatch)
    with pytest.raises(ValueError): FinalPanelPresetStore(tmp_path).save(e,'bad',goals,order,options())


def test_shared_preferences_and_backup(tmp_path,monkeypatch):
    e,*_=setup(monkeypatch)
    root=tmp_path/'source'; dest=tmp_path/'dest'
    store=FinalPanelPresetStore(root); prefs=FormationMemberPreferenceStore(root)
    prefs.set_skill_actions(1,1,1,['manual'])
    prefs.save_captured_formation(1,'test',{'slots':[]})
    payload=prefs.load(); payload['equipment_plans']={'1':{'binding':e._binding()}}; prefs.save(payload)
    store.save(e,'test',GOALS,ORDER,options())
    prefs.set_skill_actions(1,1,1,['updated'])
    assert store.load(e,'test')==(GOALS,ORDER,options())
    assert prefs.skill_actions(1,1,1)==['updated'] and '1' in prefs.load()['equipment_plans']
    file=tmp_path/'prefs.json'
    with Repository(root/'db') as repo: export_user_dataset(repo,'formation_member_preferences',file)
    with Repository(dest/'db') as repo: import_user_dataset(repo,'formation_member_preferences',file,replace=True)
    assert FinalPanelPresetStore(dest).load(e,'test')==(GOALS,ORDER,options())
    prefs.remove_captured_formation(1)
    assert store.names(e)==[] and prefs.skill_actions(1,1,1)==['updated']


def test_corruption_not_overwritten(tmp_path,monkeypatch):
    e,*_=setup(monkeypatch); store=FinalPanelPresetStore(tmp_path)
    store.store.path.write_text('{not json',encoding='utf-8')
    before=store.store.path.read_bytes()
    with pytest.raises(ValueError): store.save(e,'test',GOALS,ORDER,options())
    assert store.store.path.read_bytes()==before


def test_duplicate_addresses_and_missing_uid_on_restore(tmp_path,monkeypatch):
    e,*_=setup(monkeypatch); store=FinalPanelPresetStore(tmp_path)
    store.save(e,'test',GOALS,ORDER,options(required_slots={('1','weapon',None):'12'}))
    raw=json.loads(store.store.path.read_text(encoding='utf-8'))
    rows=raw['final_panel_presets']['1']['test']['options']['required_slots']
    rows.append(rows[0][:]); store.store.save(raw)
    with pytest.raises(ValueError,match='중복'): store.load(e,'test')
    rows.pop(); store.store.save(raw)
    e.weapons.pop('12')
    with pytest.raises(ValueError,match='호환'): store.load(e,'test')


def test_maximum_and_atomic_write_failure(tmp_path,monkeypatch):
    e,*_=setup(monkeypatch); store=FinalPanelPresetStore(tmp_path)
    for i in range(MAX_PRESETS): store.save(e,str(i),GOALS,ORDER,options())
    before=store.store.path.read_bytes()
    with pytest.raises(ValueError,match='최대'): store.save(e,'extra',GOALS,ORDER,options())
    def fail(*args,**kwargs): raise OSError('failure')
    monkeypatch.setattr('gfl2tool.atomic_io.os.replace',fail)
    with pytest.raises(OSError): store.save(e,'0',GOALS,ORDER,options(),overwrite=True)
    assert store.store.path.read_bytes()==before
