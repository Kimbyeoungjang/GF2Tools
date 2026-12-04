"""Synthetic sparse groups and optional externally supplied V35 regression."""
import json
import os
from pathlib import Path

import pytest

from gfl2tool.models import Doll, FormationMember, GameFormation, Remolding
from gfl2tool.repository import Repository
from gfl2tool.services import account_v35
from gfl2tool.services.data_exchange import import_formations_csv, export_formations_csv, import_user_csv_bundle
from gfl2tool.services.formations import FormationService
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
from gfl2tool.services.saved_formations import saved_formations, match_saved_formations, detail_rows, remolding_uids


def fixture():
    slot = dict(formation_position='1', formation_name='A', weapon_uid='', weapon_reference_status='not_observed',
                core_present='1', core_level='20', core_model_id='', core_slots_present='1', skill_setting_present='1',
                movement_directive_status='attack_controlled', skill_mode_code='771')
    slots = [dict(slot, slot_position=str(pos), doll_id=did) for pos, did in [(1,'1001'),(2,''),(3,'1002')]]
    refs = [dict(formation_position='1', slot_position=str(pos), source_field='7.2', reference_kind='remolding',
                 reference_position=str(i), uid=str(pos) if i==1 else '', reference_status='verified' if i==1 else 'empty',
                 key_role='', key_model_id='') for pos in (1,3) for i in range(1,7)]
    variants = [dict(formation_position='1', slot_position='3', variant_position='1', submode_code='3', active='1')]
    skills = [dict(formation_position='1', slot_position='3', variant_position='1', skill_position='2', skill_id='10',
                   reference_status='verified', condition_type_label='default', priority_label='', once_only_candidate='0', parameter_code='20202')]
    return {'rows':{'formation_saved_groups.csv':[dict(formation_position='1', formation_name='A',slot_count='3')],
                    'formation_slots.csv':slots,'formation_slot_equipment_refs.csv':refs,
                    'formation_slot_skill_variants.csv':variants,'formation_slot_skills.csv':skills}}


def prepare(repo):
    repo.replace_dolls([Doll(1001,'A',60,1),Doll(1002,'B',60,1)])
    repo.replace_remoldings([Remolding('1',1,'',[]),Remolding('3',3,'',[])])
    repo.replace_game_formations([GameFormation('A',[FormationMember(1001,'A'),FormationMember(1002,'B')])])


def test_sparse_rc2_projection_and_plan_observation(tmp_path,monkeypatch):
    session = fixture()
    monkeypatch.setattr(account_v35,'read_saved_v35',lambda repo:session)
    with Repository(tmp_path/'db') as repo:
        prepare(repo)
        svc = FormationService(repo)
        game = svc.list_game_formations()[0]
        assert [r['position'] for r in game['members']]==[1,3]
        plan_id = svc.import_game_formation(game['id'],restore_remoldings=True)
        assert [(r['position'],r['remolding_uids']) for r in svc.get(plan_id)['members']]==[(1,['1']),(3,['3'])]
        source = svc.captured_formation(plan_id)
        assert source == game['observation']
        assert len(source['slots'])==3 and source['slots'][1]['doll_id']==''
        assert '미확인' in dict(detail_rows(source, {})['3 · 1002'])['발동 순서 2']
        svc.remove_member(plan_id,3)
        monkeypatch.setattr(account_v35,'read_saved_v35',lambda repo:None)
        assert svc.captured_formation(plan_id)==source
        store = FormationMemberPreferenceStore(tmp_path)
        store.set_skill_actions(plan_id,1,1001,['manual'])
        assert svc.captured_formation(plan_id)==source
        svc.delete(plan_id)
        assert svc.captured_formation(plan_id) is None
        assert not store.load().get('captured_formations')


def test_projection_mismatch_not_attached(tmp_path,monkeypatch):
    monkeypatch.setattr(account_v35,'read_saved_v35',lambda repo:fixture())
    with Repository(tmp_path/'db') as repo:
        prepare(repo)
        repo.replace_game_formations([GameFormation('A',[FormationMember(1002,'B')])])
        svc = FormationService(repo)
        row = svc.list_game_formations()[0]
        assert row['observation'] is None
        with pytest.raises(ValueError):
            svc.import_game_formation(row['id'],restore_remoldings=True)
        assert not svc.list()


def test_remolding_unknown_reject_and_duplicate_rollback(tmp_path,monkeypatch):
    session = fixture()
    group = saved_formations(session['rows'])['1']
    bad = group['slots'][0]
    bad['equipment'][0]['reference_status']='unmatched'
    with pytest.raises(ValueError):
        remolding_uids(bad)
    for row in session['rows']['formation_slot_equipment_refs.csv']:
        if row['uid']=='3':
            row['uid']='1'
    monkeypatch.setattr(account_v35,'read_saved_v35',lambda repo:session)
    with Repository(tmp_path/'db') as repo:
        prepare(repo)
        svc = FormationService(repo)
        gid = svc.list_game_formations()[0]['id']
        with pytest.raises(ValueError):
            svc.import_game_formation(gid,restore_remoldings=True)
        assert not svc.list() and not (tmp_path/'formation_member_preferences.json').exists()
        assert len(svc.get(svc.import_game_formation(gid))['members'])==2


def test_failed_sidecar_write_rolls_back_plan(tmp_path,monkeypatch):
    monkeypatch.setattr(account_v35,'read_saved_v35',lambda repo:fixture())
    with Repository(tmp_path/'db') as repo:
        prepare(repo)
        store = FormationMemberPreferenceStore(tmp_path)
        store.set_skill_actions(50,1,1001,['existing'])
        original = store.path.read_bytes()
        save = FormationMemberPreferenceStore.save_captured_formation
        def fail(self,*args):
            save(self,*args)
            raise OSError('simulated post-write failure')
        monkeypatch.setattr(FormationMemberPreferenceStore,'save_captured_formation',fail)
        svc = FormationService(repo)
        with pytest.raises(OSError):
            svc.import_game_formation(svc.list_game_formations()[0]['id'])
        assert not svc.list() and store.path.read_bytes()==original


def test_sparse_csv_roundtrip(tmp_path):
    csv = tmp_path/'in.csv'
    csv.write_text('formation_name,position,doll_id\nA,1,1001\nA,3,1002\n',encoding='utf-8')
    with Repository(tmp_path/'a'/'db') as repo:
        import_formations_csv(repo,csv)
        export_formations_csv(repo,tmp_path/'out.csv')
    with Repository(tmp_path/'b'/'db') as repo:
        repo.replace_dolls([Doll(1001,'A',60,1),Doll(1002,'B',60,1)])
        import_formations_csv(repo,tmp_path/'out.csv')
        svc=FormationService(repo)
        plan=svc.import_game_formation(svc.list_game_formations()[0]['id'])
        assert [r['position'] for r in svc.get(plan)['members']]==[1,3]


def test_actual_all_saved_formations(tmp_path):
    raw=os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    with Repository(tmp_path/'db') as repo:
        import_user_csv_bundle(repo,Path(raw))
        session=account_v35.read_saved_v35(repo)
        svc=FormationService(repo)
        groups=svc.list_game_formations()
        assert len(groups)==len(session['rows']['formation_saved_groups.csv'])
        for game in groups:
            observation=game['observation']
            assert observation is not None
            assert len(detail_rows(observation,{}))==len(observation['slots'])
            pid=svc.import_game_formation(game['id'],restore_remoldings=True)
            occupied=[r for r in observation['slots'] if r['doll_id']]
            assert [(m['position'],m['doll_id'],m['remolding_uids']) for m in svc.get(pid)['members']]==[(int(r['slot_position']),int(r['doll_id']),remolding_uids(r)) for r in occupied]
            assert svc.captured_formation(pid)==observation
        assert sum(len(g['observation']['slots']) for g in groups)==len(session['rows']['formation_slots.csv'])
        # Persisted projected layout has explicit positions, even without the archive.
        for row in repo.rows('game_formations'):
            assert all('position' in m for m in json.loads(row['members_json']))


def test_captured_formation_user_backup_and_identity_binding(tmp_path,monkeypatch):
    from gfl2tool.services.data_exchange import export_user_data_bundle, import_user_data_bundle
    monkeypatch.setattr(account_v35,'read_saved_v35',lambda repo:fixture())
    keys=('formation_plans','formation_member_preferences','dolls','remoldings')
    with Repository(tmp_path/'a'/'db') as repo:
        prepare(repo)
        svc=FormationService(repo)
        pid=svc.import_game_formation(svc.list_game_formations()[0]['id'],restore_remoldings=True)
        source=svc.captured_formation(pid)
        archive=export_user_data_bundle(repo,tmp_path/'user.zip',keys=keys)
    with Repository(tmp_path/'b'/'db') as repo:
        import_user_data_bundle(repo,archive,keys=keys)
        svc=FormationService(repo)
        assert svc.captured_formation(pid)==source
        assert [m['position'] for m in svc.get(pid)['members']]==[1,3]
        with repo.transaction():
            repo.con.execute('UPDATE formation_plans SET created_at=? WHERE id=?',('different identity',pid))
        assert svc.captured_formation(pid) is None


def test_group_names_and_empty_groups_are_not_merged():
    from gfl2tool.services.saved_formations import group_names
    rows=[{'formation_position':str(i),'formation_name':n} for i,n in enumerate(('','A','A','A (2)'),1)]
    names=group_names(rows)
    assert len(set(names.values()))==4
    groups=saved_formations({'formation_saved_groups.csv':rows})
    assert len(groups)==4 and all(g['slots']==[] for g in groups.values())
