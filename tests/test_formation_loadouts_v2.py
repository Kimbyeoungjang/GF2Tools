"""No private account is distributed; optional actual backup stays outside source."""
import os
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.formation_loadouts import FormationLoadouts, compatibility, FIELDS
from gfl2tool.services.formations import FormationService
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore


def test_public_compatibility_catalog():
    ref = compatibility()
    assert ref['schema']==1 and len(ref['reference_sha256'])==64
    assert all(v[0] in set(ref['dolls'].values()) for v in ref['weapons'].values())
    assert all(str(v[0]) in ref['types'] for v in ref['parts'].values())
    assert all(len({v[1] for v in ref['types'].values() if v[0]==t})==4 for t in set(ref['dolls'].values()))


def test_store_preserves_equipment_and_removes_on_delete(tmp_path):
    store=FormationMemberPreferenceStore(tmp_path)
    data=store.load()
    data['equipment_plans']={'1':{'binding':{},'loadouts':{}}}
    store.save(data)
    store.set_skill_actions(1,1,1001,['A'])
    assert store.load()['equipment_plans']==data['equipment_plans']
    store.remove_captured_formation(1)
    assert not store.load().get('equipment_plans')
    assert store.skill_actions(1,1,1001)==['A']


def test_actual_loadouts(tmp_path):
    raw=os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    with Repository(tmp_path/'db') as repo:
        import_user_csv_bundle(repo,Path(raw))
        svc=FormationService(repo)
        store=FormationMemberPreferenceStore(tmp_path)
        groups=svc.list_game_formations()
        for g in groups:
            pid=svc.import_game_formation(g['id'])
            engine=FormationLoadouts.from_repo(repo,pid)
            current=engine.validate(engine.current())
            saved=engine.validate(engine.captured())
            valid, unavailable = engine.available_sources(store)
            assert valid == ['current', 'captured'] and set(unavailable) == {'saved'}
            for pos in saved:
                for mode in (False,True):
                    result=engine.compare(saved[pos],saved[pos],hypotheses=mode)
                    assert set(result)==set(FIELDS)
                    assert all(delta in (None,Fraction(0)) for _,_,delta in result.values())
                if current[pos]['weapon'] is None:
                    assert all(v is None for v in engine.contributions(current[pos])['weapon'].values())
            before=deepcopy(svc.captured_formation(pid))
            engine.save(repo,saved)
            assert engine.read(store)==saved
            assert engine.available_sources(store) == (['current', 'captured', 'saved'], {})
            assert svc.captured_formation(pid)==before
            assert engine.current()==current
        # Use an observed plan with at least two members. Duplicate keys and wrong weapon types reject.
        positions=list(saved)
        first,second=positions[:2]
        key=next(iter(engine.choices(engine.members[first],'keys')))
        invalid=deepcopy(saved)
        invalid[first]['keys'][0]=invalid[second]['keys'][0]=key
        with pytest.raises(ValueError,match='중복'):
            engine.validate(invalid)
        invalid=deepcopy(saved)
        invalid[first]['weapon']='not-owned'
        with pytest.raises(ValueError,match='호환'):
            engine.validate(invalid)
        assert engine.read(store)==saved
        svc.remove_member(pid, int(first))
        fresh=FormationLoadouts.from_repo(repo,pid)
        assert fresh.read(store) is None
        with pytest.raises(ValueError,match='변경'):
            engine.save(repo,saved)
        svc.delete(pid)
        assert str(pid) not in store.load().get('equipment_plans',{})


def test_validation_and_unknown_without_private_data():
    from types import SimpleNamespace
    catalog={'schema':1,'reference_sha256':'test','dolls':{'1':1,'2':1},
             'weapons':{'10':[1,'W'],'11':[2,'Other']},'parts':{'20':[30,'P']},
             'types':{'30':[1,1,'Slot']},'key_names':{}}
    session={'bundle_sha256':'archive','reference_data':{'sha256':'test'},'rows':{
        'weapons.csv':[{'uid':'10','item_id':'10'},{'uid':'11','item_id':'11'}],
        'attachments.csv':[{'uid':'20','part_id':'20'}],
        'common_keys.csv':[{'uid':'40','key_id':'40','key_type':'2'}]}}
    plan={'id':1,'created_at':'test','members':[{'position':1,'doll_id':1},{'position':3,'doll_id':2}]}
    engine=FormationLoadouts(session,SimpleNamespace(sha256='test'),plan,catalog=catalog)
    draft=engine.current()
    assert set(draft)=={'1','3'}
    assert draft['1']=={'weapon':None,'parts':{'1':None},'keys':[None]*3}
    assert engine.validate(draft)==draft
    draft['1']['weapon']='11'
    with pytest.raises(ValueError,match='호환'):
        engine.validate(draft)
    draft['1']['weapon']='10'
    draft['1']['parts']['1']='20'
    assert engine.validate(draft)==draft
    draft['3']['weapon']='10'
    with pytest.raises(ValueError,match='중복'):
        engine.validate(draft)
    with pytest.raises(ValueError,match='버전'):
        FormationLoadouts(session,SimpleNamespace(sha256='wrong'),plan,catalog=catalog)


def test_save_rejects_stale_editor_but_preserves_unrelated_preferences(tmp_path, monkeypatch):
    from test_final_panel_joint import setup
    from gfl2tool.services.data_operation_guard import exclusive_data_root, DataOperationBusy
    engine, draft, *_ = setup(monkeypatch)
    engine.plan['id'] = 1
    monkeypatch.setattr(FormationLoadouts, 'from_repo', lambda *_: engine)
    with Repository(tmp_path/'db') as repo:
        store = FormationMemberPreferenceStore(tmp_path)
        opened = engine.saved_entry(store)
        assert opened is None
        store.set_skill_actions(1, 1, 1001, ['A'])
        engine.save(repo, draft, expected_entry=opened)
        saved = engine.saved_entry(store)
        assert saved['loadouts'] == draft
        assert store.skill_actions(1,1,1001) == ['A']
        with pytest.raises(ValueError, match='변경'):
            engine.save(repo, draft, expected_entry=opened)
        assert engine.saved_entry(store) == saved
        engine.save(repo, draft, expected_entry=saved)
        with exclusive_data_root(tmp_path):
            with pytest.raises(DataOperationBusy):
                engine.save(repo, draft, expected_entry=saved)
        assert engine.saved_entry(store) == saved
