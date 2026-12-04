from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gfl2tool.services.data_operation_guard import DataOperationBusy, exclusive_data_root
from gfl2tool.services.data_backup import (create_data_backup, create_program_data_backup,
    prepare_data_restore, restore_program_data_backup)
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
from gfl2tool.services.formation_loadouts import FormationLoadouts
from test_job_lifecycle import methods


def test_backup_and_catalog_cannot_overlap_across_workers(tmp_path):
    root = tmp_path / 'data'
    root.mkdir()
    alias = root / '..' / 'data'
    catalog = RemoteCatalogBootstrap(alias)
    backup = tmp_path / 'test.zip'
    operations = [lambda: create_data_backup(root/'db', backup),
                  lambda: create_program_data_backup(data_dir=root, destination=backup),
                  lambda: prepare_data_restore(root/'db', backup),
                  lambda: restore_program_data_backup(root, backup),
                  catalog.ensure_placeholder, catalog.startup_sync, catalog.check_for_update,
                  catalog.sync_now, lambda: catalog.install_offline_package(backup)]
    with exclusive_data_root(root), ThreadPoolExecutor(max_workers=2) as pool:
        for op in operations:
            with pytest.raises(DataOperationBusy):
                pool.submit(op).result(timeout=5)
        with exclusive_data_root(tmp_path/'other'):
            pass
        assert not backup.exists()
        assert not catalog.config_path.exists()
    assert catalog.startup_sync().configured
    assert create_program_data_backup(root, backup)['files'] >= 1


def test_guard_released_on_error(tmp_path):
    catalog = RemoteCatalogBootstrap(tmp_path)
    with pytest.raises(ValueError):
        catalog.install_offline_package(tmp_path/'missing.zip')
    assert catalog.ensure_placeholder().configured


def test_direct_uid_validation_matches_choice_lists():
    catalog = {'schema':1,'reference_sha256':'test','dolls':{'1':1,'2':2},
               'weapons':{'10':[1,'W'],'11':[2,'Other']},'parts':{'20':[30,'P'],'21':[31,'P2']},
               'types':{'30':[1,1,'Slot'],'31':[2,2,'Slot2']},'key_names':{}}
    session = {'bundle_sha256':'archive','reference_data':{'sha256':'test'},'rows':{
        'weapons.csv':[{'uid':'10','item_id':'10'},{'uid':'11','item_id':'11'},{'uid':'12','item_id':'99'}],
        'attachments.csv':[{'uid':'20','part_id':'20'},{'uid':'21','part_id':'21'},{'uid':'22','part_id':'99'}],
        'common_keys.csv':[{'uid':'40','key_id':'40','key_type':'2'},{'uid':'41','key_id':'41','key_type':'1'}]}}
    plan = {'id':1,'created_at':'test','members':[{'position':1,'doll_id':1},{'position':2,'doll_id':2}]}
    engine = FormationLoadouts(session,SimpleNamespace(sha256='test'),plan,catalog=catalog)
    for did in ('1','2'):
        for kind, slots, pool in [('weapon',[None],engine.weapons),('parts',['1','2','3'],engine.parts),('keys',[None],engine.keys)]:
            for slot in slots:
                expected = set(engine.choices(did, kind, slot))
                for uid in [*pool, 'missing']:
                    assert engine._compatible_uid(did,kind,slot,uid) == (uid in expected)
    draft = engine.current()
    draft['1'] = {'weapon':'10','parts':{'1':'20'},'keys':['40',None,None]}
    engine.choices = Mock(side_effect=AssertionError('full inventory scan'))
    assert engine.validate(draft) == draft


def test_old_activity_timer_cannot_clear_same_owner_new_job():
    timer = Mock()
    fn = methods('mainwindow.py','MainWindow','_clear_background_activity',QTimer=timer)._clear_background_activity
    page = SimpleNamespace(_background_activity_owner='auto-backup',_background_activity_generation=1,
                           background_activity_frame=Mock(),background_activity_label=Mock(),
                           background_activity_cancel=Mock())
    fn(page,'auto-backup',delay_ms=100)
    callback = timer.singleShot.call_args.args[1]
    page._background_activity_generation = 2
    callback()
    assert page._background_activity_owner == 'auto-backup'
    page.background_activity_frame.setVisible.assert_not_called()
    fn(page,'auto-backup')
    assert page._background_activity_owner is None


def test_auto_backup_deferral_coalesces_retries(tmp_path):
    timer = Mock()
    fn = methods('mainwindow.py','MainWindow','_maybe_start_auto_backup', QTimer=timer,
                 auto_backup_due=lambda *args: True)._maybe_start_auto_backup
    page = SimpleNamespace(_close_prepared=False,_auto_backup_running=False,_auto_backup_retry_pending=False,
                           _app_update_checking=False,_background_activity_owner=None,
                           _has_user_data_for_backup=lambda:True,
                           settings=SimpleNamespace(automatic_backup_enabled=lambda:True,automatic_backup_interval_days=lambda:1),
                           repo=SimpleNamespace(path=tmp_path/'db'),
                           pages={'data_sync':SimpleNamespace(close_block_reason=lambda:'busy'),
                                  'backup':SimpleNamespace(close_block_reason=lambda:'')})
    page._maybe_start_auto_backup = lambda **kwargs: fn(page,**kwargs)
    for _ in range(5):
        fn(page,reason='startup')
    assert timer.singleShot.call_count == 1
    assert page._auto_backup_retry_pending
    page._close_prepared = True
    timer.singleShot.call_args.args[1]()
    assert not page._auto_backup_retry_pending
    assert timer.singleShot.call_count == 1


def test_user_exchange_guard_and_pending_restore(tmp_path, monkeypatch):
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_backup import PENDING_RESTORE_NAME
    from gfl2tool.services.data_exchange import (export_user_data_bundle, import_user_data_bundle,
        export_user_dataset, import_user_dataset, TACTIC_BACKUP_DATASETS)
    from gfl2tool.services.remote_catalog import CatalogRecoveryError
    with Repository(tmp_path/'data'/'db') as repo:
        bundle = tmp_path/'tactics.zip'
        single = tmp_path/'tactics.json'
        export_user_data_bundle(repo,bundle,keys=TACTIC_BACKUP_DATASETS)
        export_user_dataset(repo,'tactics',single)
        original = bundle.read_bytes()
        writes = (lambda:import_user_data_bundle(repo,bundle,keys=TACTIC_BACKUP_DATASETS),
                  lambda:import_user_dataset(repo,'tactics',single))
        reads = (lambda:export_user_data_bundle(repo,bundle,keys=TACTIC_BACKUP_DATASETS),
                 lambda:export_user_dataset(repo,'tactics',single))
        with exclusive_data_root(repo.path.parent):
            for op in (*reads,*writes):
                with pytest.raises(DataOperationBusy):
                    op()
        assert bundle.read_bytes() == original
        marker = tmp_path/PENDING_RESTORE_NAME
        marker.write_text('{"schema":1,"phase":"prepared"}', encoding='utf-8')
        catalog = RemoteCatalogBootstrap(repo.path.parent)
        monkeypatch.setattr(catalog,'_download',lambda *a:pytest.fail('network request during restore'))
        for op in writes:
            with pytest.raises(ValueError,match='전체 복원'):
                op()
        result = catalog.sync_now()
        assert result.failed and not result.changed and '전체 복원' in result.message
        with pytest.raises(CatalogRecoveryError,match='전체 복원'):
            catalog.install_offline_package(bundle)
        assert not catalog.config_path.exists()
        assert marker.is_file()
        # Read-only backups remain available before a scheduled restart.
        for op in reads:
            op()
        marker.unlink()
        assert 'tactics' in writes[0]()


@pytest.mark.parametrize('journal_name',['.gfl2_account_import.json','.gfl2_integrated_apply.json'])
def test_partial_backup_and_restore_do_not_touch_unresolved_journal(tmp_path,journal_name):
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import export_user_data_bundle, import_user_data_bundle
    with Repository(tmp_path/'data'/'db') as repo:
        bundle=tmp_path/'dolls.zip'
        export_user_data_bundle(repo,bundle,keys=('dolls',))
        journal=repo.path.parent/journal_name
        journal.write_text('recovery evidence',encoding='utf-8')
        original=bundle.read_bytes()
        for op in (export_user_data_bundle,import_user_data_bundle):
            with pytest.raises(RuntimeError,match='복구'):
                op(repo,bundle,keys=('dolls',))
        assert journal.read_text()=='recovery evidence' and bundle.read_bytes()==original
