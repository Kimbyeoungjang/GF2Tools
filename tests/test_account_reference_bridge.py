import io
import json
import os
import zipfile
import tempfile
import unittest
from pathlib import Path
from gfl2tool.services.account_reference_bridge import (
    backup_reference, resolve_reference, import_account, saved_formations,
    support_formations, install_from_offline_package, ReferenceUnavailable, account_preview,
)
from gf2_account_import.reference_data import BASELINE_SHA256


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
    def tearDown(self):
        self.tmp.cleanup()
    def hint(self, manifest):
        p = self.root / 'backup.zip'
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('manifest.json', json.dumps(manifest))
        return p
    def test_legacy_baseline(self):
        identity, digest = backup_reference(self.hint({}))
        self.assertEqual(identity, BASELINE_SHA256)
        self.assertEqual(len(digest), 64)
        self.assertIsNone(resolve_reference(identity, self.root))
    def test_invalid_reference_hint(self):
        for ref in [None, {'schema':'gf2-reference-csv-1','sha256':'../private'}, {'schema':'other','sha256':'a'*64}]:
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                backup_reference(self.hint({'reference_data': ref}))
    def test_missing_exact_reference_does_not_fallback(self):
        with self.assertRaises(ReferenceUnavailable):
            resolve_reference('a'*64, self.root)
    def test_invalid_backup_not_accepted_after_hint(self):
        with self.assertRaises(ValueError):
            import_account(self.hint({}), self.root)
    def test_saved_positions_preserved(self):
        s = {'rows': {'formation_saved_groups.csv':[{'formation_position':'1','slot_count':'3'}],
             'formation_slots.csv':[{'formation_position':'1','slot_position':'3','doll_id':'101'}, {'formation_position':'1','slot_position':'1','doll_id':''}],
             'formation_slot_equipment_refs.csv':[{'formation_position':'1','slot_position':'3','uid':'42'}]}}
        slots = saved_formations(s)[0]['slots']
        self.assertEqual([r['slot_position'] for r in slots], ['1','3'])
        self.assertEqual(slots[0]['doll_id'],'')
        self.assertEqual(slots[1]['details']['formation_slot_equipment_refs.csv'][0]['uid'],'42')
        self.assertNotIn('details',s['rows']['formation_slots.csv'][0])
    def test_preview_absent_is_not_zero(self):
        s={'rows':{'dolls.csv':[]},'reference_data':{},'sidecar_status':{}}
        p=account_preview(s)
        self.assertEqual(p['counts']['dolls'],0)
        self.assertIsNone(p['counts']['weapons'])
    def test_support_candidates_not_promoted(self):
        s = {'rows':{'support_formations.csv':[{'position':'1','used_capacity':'','level_capacity_candidate':'180'}],
             'support_frame_slots.csv':[{'formation_position':'1','frame_id':'2','slot_position':'3','uid':''}]}}
        f = support_formations(s)[0]
        self.assertEqual(f['formation']['used_capacity'],'')
        self.assertEqual(f['formation']['level_capacity_candidate'],'180')
        self.assertEqual(f['frame_slots'][0]['uid'],'')
    @unittest.skipUnless(os.environ.get('GF2_TEST_BACKUP') and os.environ.get('GF2_TEST_API'), 'external private fixture not configured')
    def test_real_backup(self):
        p = Path(os.environ['GF2_TEST_BACKUP'])
        api = Path(os.environ['GF2_TEST_API'])
        identity, _ = backup_reference(p)
        index = install_from_offline_package(api, self.root, identity)
        self.assertEqual(resolve_reference(identity, self.root), index)
        result = import_account(p,self.root,require_sidecars=True)
        self.assertEqual(result['reference_data']['sha256'],identity)
        self.assertEqual(result['sidecar_status'],{'panel_state':'valid','equipment_state':'valid'})
        groups = saved_formations(result)
        self.assertEqual(sum(len(g['slots']) for g in groups),len(result['rows']['formation_slots.csv']))
        self.assertEqual(len(support_formations(result)),len(result['rows']['support_formations.csv']))
        # No silent fallback to the baseline or to a different snapshot.
        (index.parent / json.loads(index.read_text())['file']).write_bytes(b'corrupt')
        with self.assertRaises(ReferenceUnavailable):
            resolve_reference(identity,self.root)
    @unittest.skipUnless(os.environ.get('GF2_TEST_API'), 'external API fixture not configured')
    def test_approval_mismatch_even_with_updated_checksum(self):
        import hashlib
        original = Path(os.environ['GF2_TEST_API'])
        target = self.root / 'modified.zip'
        with zipfile.ZipFile(original) as src, zipfile.ZipFile(target, 'w') as dst:
            pm = json.loads(src.read('gfl2tools-package.json'))
            manifest = json.loads(src.read('api/v1/manifest.json'))
            identity = manifest['exporter_reference']['reference_sha256']
            approval_path = 'api/v1/exporter-reference/approval.json'
            approval = json.loads(src.read(approval_path))
            approval['status'] = 'review-only'
            modified = json.dumps(approval).encode()
            # Only required public members; adjust the package checksum so the
            # semantic approval check, not merely a digest check, is exercised.
            rows = [r for r in pm['files'] if r['path'] == 'api/v1/manifest.json' or r['path'].startswith('api/v1/exporter-reference/')]
            for row in rows:
                name = row['path']
                data = modified if name == approval_path else src.read(name)
                row.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
                dst.writestr(name,data)
            pm['files'] = rows
            dst.writestr('gfl2tools-package.json',json.dumps(pm))
        with self.assertRaisesRegex(ValueError,'approval mismatch'):
            install_from_offline_package(target,self.root / 'cache',identity)
        self.assertFalse((self.root / 'cache').exists())

    @unittest.skipUnless(os.environ.get('GF2_TEST_API'), 'external API fixture not configured')
    def test_unknown_identity_not_available(self):
        with self.assertRaises((ValueError, KeyError)):
            install_from_offline_package(os.environ['GF2_TEST_API'], self.root,'a'*64)

if __name__ == '__main__':
    unittest.main()


def test_compact_cache_and_legacy_migration(tmp_path):
    from gfl2tool.services.account_reference_bridge import _store
    from gf2_account_import.reference_data import load_index, parse_index
    source = Path(__file__).parents[1] / 'src/gfl2tool/reference_data/approved_reference/reference_data.json'
    raw = source.read_bytes()
    entry = parse_index(raw)
    pack = (source.parent / entry['file']).read_bytes()
    root = tmp_path / 'account_packs'
    old = root / entry['reference_sha256'] / entry['sha256']
    old.mkdir(parents=True)
    (old / source.name).write_bytes(raw)
    (old / entry['file']).write_bytes(pack)
    index = resolve_reference(entry['reference_sha256'], root)
    assert index == root / 'v3' / entry['sha256'] / source.name
    assert parse_index(index.read_bytes()) == {**entry, 'file': 'pack.zip'} and old.is_dir()
    assert load_index(index).sha256 == entry['reference_sha256']
    assert _store(root, raw, pack) == index
    assert len(str(index.parent / 'pack.zip')) < len(str(old / entry['file'])) - 130
    from pathlib import PureWindowsPath
    windows_root = PureWindowsPath(r'D:\gfl\GF2Tools-v2.0.0-win64\data\reference_data\account_packs')
    assert len(str(windows_root / 'v2' / entry['sha256'] / entry['file'])) < 259


def test_compact_cache_rejects_tampering(tmp_path):
    import pytest
    from gfl2tool.services.account_reference_bridge import _store
    from gf2_account_import.reference_data import parse_index
    source = Path(__file__).parents[1] / 'src/gfl2tool/reference_data/approved_reference/reference_data.json'
    raw = source.read_bytes(); entry = parse_index(raw)
    pack = (source.parent / entry['file']).read_bytes()
    index = _store(tmp_path, raw, pack)
    (index.parent / 'pack.zip').write_bytes(b'corrupt')
    with pytest.raises(ValueError):
        _store(tmp_path, raw, pack)
    with pytest.raises(ReferenceUnavailable):
        resolve_reference(entry['reference_sha256'], tmp_path)


def test_compact_api_path_is_bound_to_table_and_zip_digest():
    import pytest
    from gfl2tool.services.remote_catalog import _compact_reference_path
    entry = {'sha256': 'a' * 64}
    manifest = {'source_table_version': '1216453', 'exporter_reference': {}}
    assert _compact_reference_path(manifest, entry) is None
    path = 'exporter-reference/table/1216453/' + 'a' * 16 + '/'
    manifest['exporter_reference']['compact_path'] = path
    assert _compact_reference_path(manifest, entry) == path
    for invalid in ('../pack.zip', path.replace('1216453', '123'), path.replace('a'*16, 'b'*16)):
        manifest['exporter_reference']['compact_path'] = invalid
        with pytest.raises(ValueError):
            _compact_reference_path(manifest, entry)
