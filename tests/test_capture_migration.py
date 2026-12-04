"""RC20: read-only account extension, legacy CSV and v2->v3 migration."""
from __future__ import annotations

from contextlib import closing
import csv
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from gfl2tool.account_extension import ExtensionCollector, NAME, validate_document
from gfl2tool.models import Doll
from gfl2tool.repository import Repository, V2_SCHEMA_DDL, SchemaMismatchError
from gfl2tool.services.account_captures import (
    current_capture, format_capture_summary,
)
from gfl2tool.services.data_exchange import (
    export_user_csv_bundle, import_user_csv_bundle,
)
from gfl2tool.snapshot import export_snapshot, import_snapshot


def _legacy_bundle(path: Path, *, with_extension: bool = False,
                   corrupted: bool = False, partial: bool = False) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    tables = {
        "dolls.csv": (["doll_id", "level", "rank"], [[1008, 60, 6]]),
        "remoldings.csv": (["uid", "stat1", "stat2", "stat3"], []),
        "formations.csv": (["formation_name", "position", "doll_id", "doll_name"], []),
        "items.csv": (["item_id", "quantity"], [[300003, 12]]),
    }
    for filename, (headers, rows) in tables.items():
        with (path / filename).open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(headers)
            writer.writerows(rows)
    manifest = {"schema_id": "gfl2-user-csv-backup", "schema_version": 1,
                "export_reason": "login_sync_incomplete" if partial else "login_sync"}
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if with_extension:
        extension = ExtensionCollector().document()
        extension["status"]["support_unit_ids"] = "observed"
        extension["sections"]["support_unit_ids"] = [1001, 1003]
        validate_document(extension)
        (path / NAME).write_text(
            '{broken-json' if corrupted else json.dumps(extension), encoding="utf-8"
        )
    archive = path.with_suffix(".zip")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(path.iterdir()):
            z.write(p, p.name)
    return archive


def _v2(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(V2_SCHEMA_DDL)
        conn.execute("INSERT INTO meta VALUES('schema_id','gfl2-tools')")
        conn.execute("INSERT INTO meta VALUES('schema_version','2')")
        conn.execute("INSERT INTO dolls VALUES(1008,'수동 이름',40,2,'portrait.png',1,'time')")
        conn.commit()
    finally:
        conn.close()


def test_v2_upgrade_saves_original_sqlite_and_preserves_user_settings(tmp_path):
    path = tmp_path / "data" / "gfl2.db"
    path.parent.mkdir()
    _v2(path)
    with Repository(path) as repo:
        assert repo.get_meta("schema_version") == "3"
        assert repo.rows("dolls")[0]["favorite"] == 1
        assert repo.rows("dolls")[0]["illustration_path"] == "portrait.png"
        assert repo.rows("account_captures") == []
    backup = path.with_name("gfl2.db.pre-v3.sqlite")
    assert backup.is_file()
    with closing(sqlite3.connect(backup)) as conn, conn:
        assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == '2'
        assert conn.execute("SELECT favorite FROM dolls WHERE doll_id=1008").fetchone()[0] == 1
        assert 'account_captures' not in {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    with Repository(path) as repo:
        assert repo.get_meta("schema_version") == "3"


def test_altered_v2_schema_is_rejected_without_modification_or_backup(tmp_path):
    path = tmp_path / "bad.db"
    _v2(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE untrusted_extra(x TEXT)")
    with pytest.raises(SchemaMismatchError, match="v2"):
        Repository(path)
    assert not path.with_name(path.name + ".pre-v3.sqlite").exists()
    with closing(sqlite3.connect(path)) as conn, conn:
        assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == '2'


def test_legacy_zip_is_accepted_with_explicit_missing_status_and_roundtrips(tmp_path):
    archive = _legacy_bundle(tmp_path / 'legacy')
    with Repository(tmp_path / 'data' / 'gfl2.db') as repo:
        repo.replace_dolls([Doll(1008, '네메시스', 50, 3)])
        repo.set_doll_favorite(1008, True)
        counts = import_user_csv_bundle(repo, archive)
        assert counts['dolls'] == 1 and counts['items_by_id'] == 1
        info = current_capture(repo)
        assert info is not None and not info['stale']
        assert not info['document']['sections']
        assert all(value == 'missing' for value in info['document']['status'].values())
        assert '미수집' in format_capture_summary(repo)
        assert repo.rows('dolls')[0]['favorite'] == 1
        exported = export_user_csv_bundle(repo, tmp_path / 'roundtrip.zip')
        with zipfile.ZipFile(exported) as z:
            assert NAME not in z.namelist()
            assert z.read('dolls.csv').startswith(b'\xef\xbb\xbf')
            assert len(list(csv.DictReader(z.read('items.csv').decode('utf-8-sig').splitlines()))) == 1
        with Repository(tmp_path / 'fresh' / 'gfl2.db') as target:
            import_user_csv_bundle(target, exported)
            assert len(target.rows('dolls')) == 1
            assert target.rows('account_captures')


def test_extension_import_roundtrip_backup_and_old_legacy_still_accepted(tmp_path):
    ext_zip = _legacy_bundle(tmp_path / 'new', with_extension=True)
    old_zip = _legacy_bundle(tmp_path / 'old')
    db = tmp_path / 'data' / 'gfl2.db'
    with Repository(db) as repo:
        import_user_csv_bundle(repo, ext_zip)
        info = current_capture(repo)
        assert info['document']['sections']['support_unit_ids'] == [1001, 1003]
        exported = export_user_csv_bundle(repo, tmp_path / 'exported.zip')
        with zipfile.ZipFile(exported) as z:
            assert 'account_status.csv' in z.namelist() and NAME not in z.namelist()
            assert len(list(csv.DictReader(z.read('dolls.csv').decode('utf-8-sig').splitlines()))) == 1
        snapshot = export_snapshot(repo, tmp_path / 'snapshot.json')
        assert json.loads(snapshot.read_text())['snapshot_version'] == 3
        import_user_csv_bundle(repo, old_zip)
        assert len(repo.rows('account_captures')) == 2
        assert not current_capture(repo)['document']['sections']
    with Repository(tmp_path / 'other' / 'gfl2.db') as dst:
        import_snapshot(dst, snapshot)
        assert current_capture(dst)['document']['sections']['support_unit_ids'] == [1001, 1003]
        with Repository(tmp_path / 'again' / 'gfl2.db') as target:
            import_user_csv_bundle(target, exported)
            assert current_capture(target)['document']['sections']['support_unit_ids'] == [1001, 1003]


def test_corrupt_extension_does_not_damage_previous_state(tmp_path):
    valid = _legacy_bundle(tmp_path / 'valid', with_extension=True)
    broken = _legacy_bundle(tmp_path / 'corrupt', with_extension=True, corrupted=True)
    with Repository(tmp_path / 'data' / 'gfl2.db') as repo:
        import_user_csv_bundle(repo, valid)
        rows_before = len(repo.rows('account_captures'))
        with pytest.raises(ValueError):
            import_user_csv_bundle(repo, broken)
        assert len(repo.rows('account_captures')) == rows_before
        assert current_capture(repo)['document']['sections']['support_unit_ids'] == [1001, 1003]


def test_partial_export_does_not_replace_account_history(tmp_path):
    valid = _legacy_bundle(tmp_path / 'valid', with_extension=True)
    partial = _legacy_bundle(tmp_path / 'partial', partial=True)
    with Repository(tmp_path / 'data' / 'gfl2.db') as repo:
        import_user_csv_bundle(repo, valid)
        with pytest.raises(ValueError, match='미완료'):
            import_user_csv_bundle(repo, partial)
        assert len(repo.rows('account_captures')) == 1


def test_legacy_v2_snapshot_without_new_table_imports_into_v3(tmp_path):
    with Repository(tmp_path / 'source.db') as src:
        src.replace_dolls([Doll(1008, '네메시스', 60, 6)])
        snap = export_snapshot(src, tmp_path / 'v3.json')
    payload = json.loads(snap.read_text(encoding='utf-8'))
    payload['snapshot_version'] = 2
    payload['data'].pop('account_captures')
    snap.write_text(json.dumps(payload), encoding='utf-8')
    with Repository(tmp_path / 'other.db') as target:
        import_snapshot(target, snap)
        assert len(target.rows('dolls')) == 1
        assert target.rows('account_captures') == []


def test_legacy_user_data_bundle_missing_capture_dataset_is_supported(tmp_path):
    from gfl2tool.services.data_exchange import export_all_user_data, import_all_user_data
    path = tmp_path / 'new_user.zip'
    with Repository(tmp_path / 'source' / 'gfl2.db') as source:
        source.replace_dolls([Doll(1008, '네메시스', 60, 6)])
        export_all_user_data(source, path)
    old = tmp_path / 'legacy_user.zip'
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(old, 'w', compression=zipfile.ZIP_DEFLATED) as dest:
        manifest = json.loads(src.read('manifest.json'))
        manifest['datasets'] = [e for e in manifest['datasets'] if e['key'] != 'account_captures']
        for member in src.infolist():
            if member.filename == 'datasets/account_captures.json':
                continue
            if member.filename == 'manifest.json':
                dest.writestr(member, json.dumps(manifest).encode())
            else:
                dest.writestr(member, src.read(member))
    with Repository(tmp_path / 'destination' / 'gfl2.db') as target:
        restored = import_all_user_data(target, old)
        assert 'account_captures' in restored
        assert target.rows('account_captures') == []
        assert len(target.rows('dolls')) == 1


def test_old_full_backup_stages_and_upgrades_v2_database(tmp_path):
    from gfl2tool.services.data_backup import prepare_data_restore, PENDING_RESTORE_NAME
    old_db = tmp_path / 'old.db'
    _v2(old_db)
    full_backup = tmp_path / 'full-v2.zip'
    with zipfile.ZipFile(full_backup, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('backup_manifest.json', json.dumps({'schema': 1, 'application': 'GFL2 Tools'}))
        z.write(old_db, 'data/gfl2.db')
    target = tmp_path / 'installation' / 'data' / 'gfl2.db'
    result = prepare_data_restore(target, full_backup)
    pending = json.loads((target.parent.parent / PENDING_RESTORE_NAME).read_text())
    staged_db = Path(pending['staging_root']) / 'data' / 'gfl2.db'
    with closing(sqlite3.connect(staged_db)) as conn, conn:
        assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == '3'
        assert conn.execute('SELECT favorite FROM dolls WHERE doll_id=1008').fetchone()[0] == 1
    assert result['source'] == str(full_backup)


def test_new_account_state_becomes_stale_after_manual_roster_change(tmp_path):
    archive = _legacy_bundle(tmp_path / 'with_extension', with_extension=True)
    with Repository(tmp_path / 'account.db') as repo:
        import_user_csv_bundle(repo, archive)
        assert not current_capture(repo)['stale']
        repo.con.execute('UPDATE dolls SET level=59 WHERE doll_id=1008')
        repo.con.commit()
        assert current_capture(repo)['stale']
        assert '만료' in format_capture_summary(repo)
        # Invalidated data must not be exported as though it were the live account.
        out = export_user_csv_bundle(repo, tmp_path / 'stale.zip')
        with zipfile.ZipFile(out) as z:
            assert NAME not in z.namelist()
