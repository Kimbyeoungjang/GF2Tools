"""End-to-end V35 import using only fabricated inventory and static reference IDs."""
import csv
import hashlib
import json
import zipfile

import pytest

from gf2_account_import import attachment_affixes, doll_growth_catalog, key_catalog, key_evolution, item_catalog, weapon_growth_catalog
from gf2_account_import.account_csv import CSV_SCHEMA, serialize
from gf2_account_import.account_export_scope import LEGACY_EXPORT_TYPES, CORE_ACCOUNT_TYPES, account_packet_coverage
from gf2_account_import.dataset_catalog import HEADERS, build_catalog
from gf2_account_import.dorm_costumes import DormCostumeObservation
from gf2_account_import.equipment_owner_links import build_owner_links
from gf2_account_import.formation_slots import export_saved_formations
from gf2_account_import.progress_snapshot import ProgressSnapshot, PROGRESS_FILES
from gf2_account_import.reference_data import baseline
from gf2_account_import.support_integrity import build_support_audit
from gf2_account_import.weapon_skin_catalog import known_weapon_part_skin_ids
from gfl2tool.repository import Repository
from gfl2tool.services import account_v35, data_exchange
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
from test_v2_account_csv_validation import support_document


def synthetic_bundle(directory, *, level=60, bad_owner=False, achievement_states=None, panel_ready=False, vowed=False):
    directory.mkdir()
    did, wid, aid, kid = 1008, 101, 201, 301
    weapon_model, part_model, key_model = 10001, 50001, 91001
    doc = support_document()
    doll = dict.fromkeys(('costume_id costume_state_raw affinity core fixed_key_ids_raw common_key_ids_raw common_key_uids_raw helix_values_raw expansion_key_ids_raw expansion_stage_raw bond_key_ids_raw bond_key_uids_raw skill_setting_raw').split())
    doll.update(doll_id=did, common_key_ids_raw=[key_model], common_key_uids_raw=[str(kid)])
    if panel_ready:
        from gf2_account_import.helix_effect_catalog import doll_references
        doll.update(affinity={'level': 9, 'cumulative_xp': 41500} if vowed else {'level': 1, 'cumulative_xp': 0},
                    core={'model_id': doll_growth_catalog.core_models()[did], 'level': 60, 'remolding_slots': [None]*6},
                    helix_values_raw=[(1 << len(doll_references(did))) - 1], bond_key_ids_raw=[], bond_key_uids_raw=[])
        doc['sections']['support_chips']['special']['200']['current_player_amplification_level'] = 2 if vowed else 1
        if vowed:
            doll.update(bond_key_ids_raw=[911008], bond_key_uids_raw=['302'])
    doc['sections']['dolls']['rows'] = {str(did): doll}
    doc['sections']['remoldings'] = {'401': {'uid':'401','model_id':983101,'option_ids':[1400103]}}
    if achievement_states is not None:
        doc['sections']['achievement_states'] = {'rows': {str(i): {'achievement_id': i, 'state_raw': state} for i, state in achievement_states.items()}, 'counted_state1': sum(state == 1 for state in achievement_states.values())}
    ext = serialize(doc)
    for name, raw in ext.items():
        (directory / name).write_bytes(raw)
    def write(name, rows):
        with (directory / name).open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, HEADERS[name]); writer.writeheader(); writer.writerows(rows)
    rank_id, rank_status = doll_growth_catalog.rank_projection(did, 0)
    write('dolls.csv', [dict(doll_id=did, level=level, rank=0, weapon_uid=wid,
        class_stage=5 if panel_ready else None, class_stage_reference_status='catalog_consistent' if panel_ready else 'field_absent', grade_record_id_candidate=rank_id, rank_reference_status=rank_status)])
    wp = weapon_growth_catalog.growth_projection(weapon_model, 1, 1)
    write('weapons.csv', [dict(uid=wid,item_id=weapon_model,level=1,rank=1,equipped_doll_id=did,
        owner_reference_status='verified' if not bad_owner else 'no_link_observed', weapon_skin_reference_status='field_absent',
        **dict(zip(('static_level_cap','static_rank_cap','level_reference_status','rank_reference_status'),wp)))])
    parts, affixes, affix_meta = attachment_affixes.project_inventory({aid:dict(uid=aid,part_id=part_model,weapon_uid=wid,packed_stats=0 if panel_ready else None)}, available=True)
    write('attachments.csv', parts); write('attachment_affixes.csv', affixes)
    key_inventory = {kid: {'key_id': key_model}}
    if vowed:
        key_inventory[302] = {'key_id': 911008}
    key_rows = []
    for uid, key in key_inventory.items():
        model = key['key_id']
        kind, status = key_catalog.project(model)
        key_rows.append(dict(uid=uid, key_id=model, key_type=kind, key_type_reference_status=status,
            **dict(zip(key_evolution.FIELDS,key_evolution.projection(model,0 if panel_ready else None)))))
    write('common_keys.csv', key_rows)
    inventory = [(300003, 12)] + ([(1500001, 1), (1500002, 1)] if panel_ready else [])
    write('items.csv', [dict(item_id=i,quantity=q,**dict(zip(item_catalog.FIELDS,item_catalog.projection(i)))) for i,q in inventory])
    slots, formation_meta = export_saved_formations([('Synthetic', [dict(doll_id=None,core=None,strategy=None,weapon_uid=None,keys={},refs={}), dict(doll_id=did,core=None,strategy=None,weapon_uid=wid,keys={},refs={})])],
        weapons={wid:{}},attachments={aid:{}},common_keys=key_inventory,remoldings={'401':{}},available={'weapon','attachment','common_key','remolding'})
    for name, rows in slots.items(): write(name, rows)
    owners, owner_meta = build_owner_links({(11138,uid,3):[(0,did)] for uid in key_inventory},common_keys=key_inventory,remoldings={'401':{}},dolls={did:{}},doll_extension=doc['sections']['dolls'],available=CORE_ACCOUNT_TYPES)
    write('equipment_owner_links.csv',owners)
    states = achievement_states or {}
    progress = ProgressSnapshot(b'',(dict(group_position=1,group_id_raw=50,field4_count=len(states),field5_count=0,field6_count=0,other_fields_count=0),),tuple(
        dict(group_position=1, group_id_raw=50, source_field=4, entry_position=pos, value1_raw=i, value2_raw=state, decoded_pair=int(state is not None), value2_parse_status='field_absent' if state is None else 'observed')
        for pos, (i, state) in enumerate(states.items(), 1)))
    write(PROGRESS_FILES[0],progress.groups); write(PROGRESS_FILES[1],progress.public_entries())
    progress_meta = progress.manifest(); progress_meta['schema_version']=5
    progress_meta['csv_sha256']={n:hashlib.sha256((directory/n).read_bytes()).hexdigest() for n in PROGRESS_FILES}
    slot_rows = [dict(weapon_uid=wid,wire_position=1,attachment_uid=aid,attachment_skin_reference_status='field_absent')]
    if panel_ready:
        slot_rows.extend(dict(slot_rows[0],wire_position=i,attachment_uid=0) for i in (2,3,4))
    write('weapon_slot_observations.csv',slot_rows)
    slot_meta = dict(schema_version=4,status='validated_observed_links',file='weapon_slot_observations.csv',
        csv_sha256=hashlib.sha256((directory/'weapon_slot_observations.csv').read_bytes()).hexdigest(),
        weapons_with_field8=1,weapons_with_supported_structure=1,unsupported_weapons=0,observed_positions=len(slot_rows),
        nonempty_attachment_refs=1,validated_attachment_references=1,unknown_attachment_references=0,
        conflicting_attachment_references=0,duplicate_attachment_references=0,unknown_weapon_references=0,unmatched_equipped_attachments=0,
        secondary_values=0,observed_skin_item_ids=0,catalog_verified_skin_item_ids=0,unrecognized_skin_values_suppressed=0,
        skin_catalog_total_ids=len(known_weapon_part_skin_ids()),suppressed_unverified_secondary_values=True,
        skin_semantic_status='unverified_or_unobserved',csv_release_policy='release_only_if_all_observed_links_valid',semantic_status='attachment_uid_verified_secondary_unknown')
    _, dorm_meta = DormCostumeObservation(status='not_observed').projection(dolls={did:{}},doll_snapshot_ok=True)
    manifest = dict(schema_id='gfl2-user-csv-backup',schema_version=1,account_data_contract=35,exporter_version='1.6.0',
        reference_data=baseline().metadata(),account_extension_status=doc['status'],account_extension_export_error=False,
        account_csv_schema=CSV_SCHEMA,account_csv_files=sorted(ext),support_data_audit=build_support_audit(doc),
        payload_counts={str(n):1 for n in LEGACY_EXPORT_TYPES},decode_errors={},
        account_packet_coverage=account_packet_coverage({n:1 for n in LEGACY_EXPORT_TYPES},{},CORE_ACCOUNT_TYPES,doc['status'],progress_snapshot_status='observed',schema_version=1),
        counts=dict(dolls=1,weapons=1,attachments=1,common_keys=len(key_inventory),items=len(inventory)),
        talent_key_reference_audit=key_catalog.audit(doc,key_inventory,inventory_available=True),
        saved_formation_slots={'status':'observed',**formation_meta},attachment_affix_audit=affix_meta,
        progress_snapshot_10833=progress_meta,current_equipment_owner_links=owner_meta,
        dorm_costume_observations=dorm_meta,additional_doll_observation=dict(status='not_observed',semantic_status='separate_record_promotion_link_candidate_not_active_form_proof',rows=0,file=None),
        additional_doll_details=dict(status='parent_unavailable',projection=None),
        weapon_slot_observations=slot_meta,weapon_owner_reference_counts={'verified' if not bad_owner else 'no_link_observed':1},
        weapon_skin_reference_counts={k:int(k=='field_absent') for k in ('catalog_verified','retained_catalog_verified','explicit_zero','field_absent','field_unobserved','unrecognized')})
    manifest['datasets']=build_catalog(directory,[p.name for p in directory.iterdir()],manifest)
    archive=directory.with_suffix('.zip')
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json',json.dumps(manifest))
        for path in directory.iterdir(): z.write(path,path.name)
    return archive


@pytest.fixture
def bundle(tmp_path):
    return synthetic_bundle(tmp_path/'fixture')


def test_synthetic_v35_import_roundtrip(tmp_path,bundle):
    with Repository(tmp_path/'source'/'test.db') as repo:
        counts=data_exchange.import_user_csv_bundle(repo,bundle)
        assert counts['dolls']==counts['weapons']==counts['attachments_by_uid']==counts['common_keys_by_uid']==counts['remoldings']==1
        assert json.loads(repo.rows('game_formations')[0]['members_json'])[0]['position']==2
        session=account_v35.read_saved_v35(repo)
        assert session['bundle_sha256']==hashlib.sha256(bundle.read_bytes()).hexdigest()
        assert session['panel']['confirmed_final_values']==0
        equipment=ImportedEquipmentStore(repo).load()
        assert equipment['attachments_by_uid']['201']['weapon_uid']==101
        assert equipment['dolls']['1008']['common_key_uids']==[301]
        backup=data_exchange.export_user_csv_bundle(repo,tmp_path/'own.zip')
    with Repository(tmp_path/'restored'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo,backup)
        assert json.loads(repo.rows('game_formations')[0]['members_json'])[0]['position']==2
        restored=ImportedEquipmentStore(repo).load()
        for k in ('attachments_by_uid','common_keys_by_uid','items_by_id','dolls','weapons_by_uid'):
            assert restored[k]==equipment[k]


def test_synthetic_v35_failure_keeps_prior_data(tmp_path,bundle,monkeypatch):
    bad=synthetic_bundle(tmp_path/'bad',bad_owner=True)
    replacement=synthetic_bundle(tmp_path/'replacement',level=50)
    with Repository(tmp_path/'source'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo,bundle)
        target=ImportedEquipmentStore(repo).path
        before=target.read_bytes()
        old_dolls=[tuple(r) for r in repo.rows('dolls')]
        captures=[tuple(r) for r in repo.con.execute('SELECT * FROM account_captures')]
        with pytest.raises(ValueError,match='inconsistent weapon owner projection'):
            data_exchange.import_user_csv_bundle(repo,bad)
        def fail(*args,**kwargs): raise OSError('injected save failure')
        monkeypatch.setattr(account_v35,'atomic_write_json',fail)
        with pytest.raises(OSError,match='injected save failure'):
            data_exchange.import_user_csv_bundle(repo,replacement)
        assert target.read_bytes()==before
        assert [tuple(r) for r in repo.rows('dolls')]==old_dolls
        assert [tuple(r) for r in repo.con.execute('SELECT * FROM account_captures')]==captures


def test_source_replaced_after_classification(tmp_path,bundle,monkeypatch):
    replacement=synthetic_bundle(tmp_path/'replacement',level=50)
    original=data_exchange._inspect_user_manifest
    def replace_source(source,root):
        manifest=original(source,root)
        bundle.write_bytes(replacement.read_bytes())
        return manifest
    monkeypatch.setattr(data_exchange,'_inspect_user_manifest',replace_source)
    with Repository(tmp_path/'source'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo,bundle)
        assert repo.rows('dolls')[0]['level']==60


def test_digest_failure_and_merge_rejection(tmp_path,bundle):
    tampered=tmp_path/'tampered.zip'
    with zipfile.ZipFile(bundle) as source, zipfile.ZipFile(tampered,'w') as out:
        for name in source.namelist():
            raw=source.read(name)
            out.writestr(name,raw+b'\n' if name=='dolls.csv' else raw)
    with Repository(tmp_path/'source'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo,bundle)
        before=repo.inventory_summary()
        data=ImportedEquipmentStore(repo).path.read_bytes()
        with pytest.raises(ValueError,match='dataset digest mismatch'):
            data_exchange.import_user_csv_bundle(repo,tampered)
        with pytest.raises(ValueError,match='전체 교체'):
            data_exchange.import_user_csv_bundle(repo,bundle,replace=False)
        assert repo.inventory_summary()==before
        assert ImportedEquipmentStore(repo).path.read_bytes()==data


def test_initial_save_failure_creates_no_partial_inventory(tmp_path,bundle,monkeypatch):
    def fail(*args,**kwargs): raise OSError('injected save failure')
    monkeypatch.setattr(account_v35,'atomic_write_json',fail)
    with Repository(tmp_path/'source'/'test.db') as repo:
        before=repo.inventory_summary()
        with pytest.raises(OSError,match='injected save failure'):
            data_exchange.import_user_csv_bundle(repo,bundle)
        assert repo.inventory_summary()==before
        assert not ImportedEquipmentStore(repo).path.exists()
        assert not repo.con.execute('SELECT 1 FROM account_captures').fetchall()


def _with_embedded_state(bundle, destination, *, fault=None, panel_values=None):
    import io
    from gf2_account_import import panel_state, equipment_state, embedded_states
    def encode(fields, rows):
        buf = io.StringIO(newline='')
        writer = csv.writer(buf)
        writer.writerow(fields)
        writer.writerows(rows)
        return buf.getvalue().encode('utf-8-sig')
    with zipfile.ZipFile(bundle) as base, zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as out:
        binding = hashlib.sha256(base.read('manifest.json')).hexdigest()
        panel_values = (1, 'both_absent', 'observed', 10, 0, 0, 0, 0) if panel_values is None else panel_values
        panel = encode(panel_state.FIELDS, [(panel_state.SCHEMA, binding, 1008, *panel_values)])
        equipment = encode(equipment_state.FIELDS, [
            (equipment_state.SCHEMA, binding, 'weapon', 101, 10001, 'explicit_zero', 0, 0, 0),
            (equipment_state.SCHEMA, binding, 'attachment', 201, 50002 if fault == 'model' else 50001, 'observed', 1, 0, '')])
        files = {'panel-state.csv': panel, 'equipment-state.csv': equipment}
        meta = {'schema': embedded_states.SCHEMA, 'base_manifest_sha256': binding,
                'files': {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()} for name, raw in files.items()}}
        for name in base.namelist():
            out.writestr(name, base.read(name))
        for name, raw in files.items():
            out.writestr(name, raw + b'\n' if fault == 'digest' and name == 'equipment-state.csv' else raw)
        out.writestr(embedded_states.STATE_MANIFEST, json.dumps(meta))
    return destination


def test_embedded_v35_state_roundtrip(tmp_path, bundle):
    integrated = _with_embedded_state(bundle, tmp_path/'integrated.zip')
    with Repository(tmp_path/'data'/'test.db') as repo:
        counts = data_exchange.import_user_csv_bundle(repo, integrated)
        session = account_v35.read_saved_v35(repo)
        assert session['sidecar_status'] == {'panel_state':'valid', 'equipment_state':'valid'}
        assert counts['v35_csv_count'] == len(session['rows']) + 2
        assert session['panel']['confirmed_final_values'] == 0
        assert session['panel']['private_results'][1008]['food_state_candidate'] is not None
        assert session['semantics']['equipment_state']['weapons'][0]['lock_candidate'] == 0
        assert ImportedEquipmentStore(repo).load()['attachments_by_uid']['201']['state_raw'] == 1
        own = data_exchange.export_user_csv_bundle(repo, tmp_path/'backup.zip')
    with Repository(tmp_path/'restored'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, own)
        # Own CSV backups retain the exact original but intentionally mark it
        # historical; they are not equivalent to a new direct V35 import.
        import base64
        snapshot = json.loads(ImportedEquipmentStore(repo).path.read_bytes())['v35_snapshot']
        assert base64.b64decode(snapshot['archive_b64']) == integrated.read_bytes()
        assert snapshot['sidecar_status'] == session['sidecar_status']
        assert account_v35.read_saved_v35(repo) is None
        data_exchange.import_user_csv_bundle(repo, integrated)
        assert account_v35.read_saved_v35(repo) == session


@pytest.mark.parametrize('fault', ['digest', 'model'])
def test_invalid_embedded_states_preserve_existing(tmp_path, bundle, fault):
    invalid = _with_embedded_state(bundle, tmp_path/'invalid.zip', fault=fault)
    with Repository(tmp_path/'data'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, bundle)
        old = ImportedEquipmentStore(repo).path.read_bytes()
        capture = [tuple(row) for row in repo.rows('dolls')]
        with pytest.raises(ValueError):
            data_exchange.import_user_csv_bundle(repo, invalid)
        assert ImportedEquipmentStore(repo).path.read_bytes() == old
        assert [tuple(row) for row in repo.rows('dolls')] == capture


_IMPORT_CHILD = r'''
import os, sys
from gfl2tool.repository import Repository
from gfl2tool.services import account_v35, data_exchange, integrated_apply_recovery as recovery
repo = Repository(sys.argv[1]); phase = sys.argv[3]
module = account_v35 if sys.argv[4] == 'v35' else data_exchange
if phase == 'prepared':
    prepare = recovery.prepare_account
    def interrupted(*a, **kw):
        prepare(*a, **kw)
        os._exit(84)
    recovery.prepare_account = interrupted
elif phase == 'written':
    writer = module.atomic_write_json
    def interrupted(*a, **kw):
        writer(*a, **kw)
        os._exit(84)
    module.atomic_write_json = interrupted
elif phase == 'committed':
    recover = recovery.recover_account
    def interrupted(repo):
        if (repo.path.parent / recovery.ACCOUNT_JOURNAL_NAME).exists():
            os._exit(84)
        return recover(repo)
    recovery.recover_account = interrupted
    data_exchange.recover_account = interrupted
# Use the complete public import, not just the recovery helper.
data_exchange.import_user_csv_bundle(repo, sys.argv[2])
'''


def _interrupt_import(db, archive, phase, kind='v35'):
    import os
    import subprocess
    import sys
    from pathlib import Path
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]/'src'))
    child = subprocess.run([sys.executable, '-c', _IMPORT_CHILD, str(db), str(archive), phase, kind],
                           env=env, capture_output=True, timeout=30)
    assert child.returncode == 84, child.stderr.decode(errors='replace')


@pytest.mark.parametrize('phase', ['prepared', 'written', 'committed'])
@pytest.mark.parametrize('existing', [False, True])
def test_v35_process_interruption(tmp_path, bundle, phase, existing):
    from gfl2tool.services.integrated_apply_recovery import ACCOUNT_JOURNAL_NAME
    from gfl2tool.services.data_backup import create_data_backup
    db = tmp_path/'data'/'test.db'
    replacement = synthetic_bundle(tmp_path/'replacement', level=50)
    with Repository(db) as repo:
        if existing:
            data_exchange.import_user_csv_bundle(repo, bundle)
        target = ImportedEquipmentStore(repo).path
        previous = target.read_bytes() if target.exists() else None
    _interrupt_import(db, replacement, phase)
    journal = db.parent / ACCOUNT_JOURNAL_NAME
    assert journal.is_file()
    with pytest.raises(RuntimeError, match='계정 가져오기 복구'):
        create_data_backup(db, tmp_path/'blocked.zip')
    with Repository(db) as repo:
        assert not journal.exists()
        if phase == 'committed':
            assert repo.rows('dolls')[0]['level'] == 50
            assert account_v35.read_saved_v35(repo)['bundle_sha256'] == hashlib.sha256(replacement.read_bytes()).hexdigest()
        elif existing:
            assert repo.rows('dolls')[0]['level'] == 60
            assert target.read_bytes() == previous
        else:
            assert not repo.rows('dolls') and not target.exists()
            assert not repo.con.execute('SELECT 1 FROM account_captures').fetchall()


def test_legacy_csv_interruption_and_conflict(tmp_path, bundle):
    from gfl2tool.services.integrated_apply_recovery import ACCOUNT_JOURNAL_NAME
    db = tmp_path/'data'/'test.db'
    with Repository(tmp_path/'other'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, bundle)
        legacy = data_exchange.export_user_csv_bundle(repo, tmp_path/'legacy.zip')
    with Repository(db):
        pass
    _interrupt_import(db, legacy, 'written', 'legacy')
    journal = db.parent / ACCOUNT_JOURNAL_NAME
    target = db.parent/'master_data'/'tactic_equipment_user.json'
    known = target.read_bytes()
    target.write_bytes(b'independent edit')
    with pytest.raises(RuntimeError, match='복구 실패'):
        Repository(db)
    assert target.read_bytes() == b'independent edit' and journal.exists()
    target.write_bytes(known)
    with Repository(db) as repo:
        assert not repo.rows('dolls') and not target.exists() and not journal.exists()


def test_account_recovery_missing_db(tmp_path, bundle):
    from gfl2tool.services.integrated_apply_recovery import ACCOUNT_JOURNAL_NAME
    db = tmp_path/'data'/'test.db'
    with Repository(db):
        pass
    _interrupt_import(db, bundle, 'prepared')
    db.unlink()
    with pytest.raises(RuntimeError, match='DB가 없습니다'):
        Repository(db)
    assert not db.exists() and (db.parent/ACCOUNT_JOURNAL_NAME).exists()


@pytest.mark.parametrize('embedded', [False, True])
def test_v35_validates_bundle_once(tmp_path, bundle, monkeypatch, embedded):
    from gf2_account_import import account_import_session, bundle_import
    from gfl2tool.services.account_reference_bridge import read_application_bundle, read_application_session
    archive = _with_embedded_state(bundle, tmp_path/'integrated.zip') if embedded else bundle
    expected = read_application_bundle(archive, tmp_path)
    session, paired = read_application_session(archive, tmp_path, include_bundle=True)
    assert paired == expected
    assert session['rows'] is paired.rows
    original = account_import_session.read_bundle
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(account_import_session, 'read_bundle', counted)
    monkeypatch.setattr(bundle_import, 'read_bundle', counted)
    with Repository(tmp_path/'single'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, archive)
        assert calls == [1]
        assert repo.rows('dolls')[0]['level'] == 60
        assert json.loads(repo.rows('game_formations')[0]['members_json'])[0]['position'] == 2


def test_streaming_archive_digest(tmp_path, monkeypatch):
    import io
    from types import SimpleNamespace
    from gf2_account_import import bundle_import
    data = b'abc' * (1024 * 1024)
    expected = hashlib.sha256(data).hexdigest()
    archive = tmp_path/'digest.bin'
    archive.write_bytes(data)
    bound = SimpleNamespace(archive_sha256=expected)

    class LimitedRead(io.BytesIO):
        def read(self, size=-1):
            assert 0 <= size <= 1024 * 1024
            return super().read(size)

    assert bundle_import.bound_archive_digest(archive, bound) == expected
    stream = LimitedRead(data)
    stream.seek(42)
    assert bundle_import.bound_archive_digest(stream, bound) == expected
    with pytest.raises(ValueError, match='snapshot mismatch'):
        bundle_import.bound_archive_digest(LimitedRead(data + b'x'), bound)
    monkeypatch.setattr(bundle_import, 'MAX_ARCHIVE', len(data))
    assert bundle_import.bound_archive_digest(LimitedRead(data), bound) == expected
    with pytest.raises(ValueError, match='input size or type'):
        bundle_import.bound_archive_digest(LimitedRead(data + b'x'), bound)
    with pytest.raises(ValueError, match='input size or type'):
        bundle_import.bound_archive_digest(io.StringIO('abc'), bound)


@pytest.mark.parametrize('extra', [None, '../escape.csv', 'DOLLS.CSV'])
def test_v35_never_extracts_payload(tmp_path, bundle, monkeypatch, extra):
    if extra:
        with zipfile.ZipFile(bundle, 'a') as archive:
            archive.writestr(extra, 'bad')
    def forbidden(*args, **kwargs):
        raise AssertionError('V35 must not extract files')
    monkeypatch.setattr(zipfile.ZipFile, 'extractall', forbidden)
    with Repository(tmp_path/'source'/'test.db') as repo:
        if extra:
            with pytest.raises(ValueError):
                data_exchange.import_user_csv_bundle(repo, bundle)
            assert not repo.rows('dolls')
        else:
            assert data_exchange.import_user_csv_bundle(repo, bundle)['dolls'] == 1


def test_duplicate_contract_cannot_route_to_legacy(tmp_path, bundle):
    altered = tmp_path/'ambiguous.zip'
    with zipfile.ZipFile(bundle) as source, zipfile.ZipFile(altered,'w') as out:
        for name in source.namelist():
            raw = source.read(name)
            if name == 'manifest.json':
                raw = raw.rstrip()[:-1] + b', "account_data_contract": 35}'
            out.writestr(name, raw)
    with Repository(tmp_path/'source'/'test.db') as repo:
        with pytest.raises(ValueError, match='중복 키'):
            data_exchange.import_user_csv_bundle(repo, altered)
        assert not repo.rows('dolls')


@pytest.mark.parametrize('vowed', [False, True])
def test_complete_panel_automatic_csv_to_repository(tmp_path, vowed):
    """Synthetic inputs; expected components hand-derived from static tables."""
    from fractions import Fraction as F
    from gfl2tool.services.panel_calculation import AccountPanel
    from math import ceil
    original = synthetic_bundle(tmp_path/'fixture', panel_ready=True, vowed=vowed)
    integrated = _with_embedded_state(original, tmp_path/'integrated.zip', panel_values=(
        36, 'positive_flag' if vowed else 'both_absent', 'observed', 50 if vowed else 10, 0, 0, 0, 0))
    # Static model 1008 at 60 with all helix nodes, class 5 and core model 2.
    # 91001 contributes attack and crit +3 pp; 911008 at affinity 9
    # contributes attack, HP, crit damage +4.5 pp each. No equipment affixes.
    base_expected = {'doll': (703, 463, 1656), 'weapon': (41, 0, 0),
                     'helix': (173, 81, 291), 'keys': (0, 0, 0), 'parts': (0, 0, 0),
                     'affinity': (100, 94, 255) if vowed else (0, 0, 0),
                     'remolding': (210, 196, 595), 'management': (231, 222, 519),
                     'food': (15 if vowed else 5, 0, 0), 'oath': (0, 0, 0), 'cooperation': (0, 0, 0)}
    rates_expected = {k: (0, 0, 0) for k in base_expected}
    rates_expected.update(weapon=(15, 0, 0), helix=(22, 12, 12),
                          keys=(F(15,2), 0, F(9,2)) if vowed else (3, 0, 0),
                          oath=(5, 5, 5) if vowed else (0, 0, 0),
                          cooperation=(F(21,5),)*3 if vowed else (4,)*3)
    with Repository(tmp_path/'db'/'test.db') as repo:
        data_exchange.import_user_csv_bundle(repo, integrated)
        session = account_v35.read_saved_v35(repo)
        assert session['sidecar_status'] == {'panel_state':'valid', 'equipment_state':'valid'}
        panel = AccountPanel.from_repo(repo)
        for i, name in enumerate(('attack', 'defense', 'hp')):
            e = (1, 1, 4)[i]
            b = sum(v[i] for v in base_expected.values())
            p = sum(v[i] for v in rates_expected.values())
            total = b*(1+F(p,100))+e
            result = panel.metric(1008, name, display_mode='detail')
            assert not result['remaining'] and result['manual_count'] == 0
            assert not result['confirmed'] and result['rules'] == ()
            assert result['modeled'] == total
            actual = {r['key']:r['value'] for r in result['rows']}
            assert actual == {**{('base', k):v[i] for k,v in base_expected.items()},
                              **{('bonus_pp', k):v[i] for k,v in rates_expected.items()}, ('emblem','emblem'):e}
            raw = session['panel']['private_results'][1008]['metrics'][name]
            assert F(raw['total_candidate']) == total  # still a model candidate, not a verified stat
            assert sum(F(t['value']) for t in raw['contributions'].values()) == total
            assert panel.metric(1008, name, display_mode='overview')['predicted'] == ceil(total)
        for name, expected in [('crit_pp', 23), ('crit_damage_pp', F(643,5) if vowed else 124)]:
            result = panel.metric(1008, name)
            assert result['modeled'] == expected and not result['remaining'] and not result['confirmed']
        # Reimporting the exact base ZIP without the optional states must
        # invalidate the stored result, not reuse values from the earlier ZIP.
        data_exchange.import_user_csv_bundle(repo, original)
        result = AccountPanel.from_repo(repo).metric(1008, 'attack')
        assert ('base', 'food') in result['remaining'] and ('base', 'management') in result['remaining']
        assert result['modeled'] is None


@pytest.mark.parametrize('status,known', [('explicit_zero', True), ('field_absent', True), ('withheld_unrecognized', False)])
def test_key_enhancement_zero_and_unknown_distinct(tmp_path, status, known):
    from gf2_account_import.bundle_import import read_bundle
    from gf2_account_import.panel_equipment import equipped_key_scenarios
    bundle = read_bundle(synthetic_bundle(tmp_path/'fixture', panel_ready=True))
    row = bundle.rows['common_keys.csv'][0]
    row['evolution_observation_status'] = status
    result = equipped_key_scenarios(bundle.rows)[1008]
    assert result['base_raw'] == {9:30, 29:30}
    if known:
        assert not result['blockers']
        assert result['overlay_raw_candidate'] == result['additive_raw_candidate'] == result['base_raw']
    else:
        assert result['blockers'] == ['key_enhancement_state_unavailable']
        assert result['overlay_raw_candidate'] is None and result['additive_raw_candidate'] is None
