"""No test file can silently escape the taxonomy or acquire an unknown doll."""
import ast
from pathlib import Path

from _suite_catalog import ROOT, catalog, classify


def test_catalog_is_complete_and_unique():
    groups, files, dolls, manual, _, _ = catalog()
    paths = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob('test_*.py')}
    paths.update(p.relative_to(ROOT).as_posix() for p in ROOT.rglob('*_test.py'))
    assert set(files) == paths
    assert len(dolls) == len(set(dolls.values())) == 67
    assert {p for p in files if p.startswith('dolls/')} == {f'dolls/test_{m}.py' for m in dolls.values()}
    for entry, names in manual.items():
        file, func = entry.split('::')
        assert file in files and set(names) <= set(dolls.values())
        tree = ast.parse((ROOT / file).read_text(encoding='utf-8-sig'))
        assert func in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}


def test_classification_does_not_guess_from_arbitrary_values():
    name = 'test_summon_callback_components.py'
    assert classify(name, 'test_callback_rank_component', {'did': 1008, 'rank': 6}) == ('combat_doll', {'sentinel_nemesis'})
    assert classify(name, 'test_callback_rank_component', {'rank': 1008, 'raw': 1034}) == ('combat_doll', set())
    assert classify(name, 'test_callback_rank_component', {'did': True}) == ('combat_doll', set())
    assert classify('test_team_followup_integration.py', 'test_maki_and_qiongjiu_all_ranks', {})[1] == {'sentinel_makiatto', 'sentinel_qiongjiu'}
    assert classify('dolls/test_sentinel_makiatto.py', 'test_rank_reference', {'rank': 3}) == ('combat_doll', {'sentinel_makiatto'})


def test_release_batches_cover_taxonomy_and_reject_missing(tmp_path, monkeypatch):
    import importlib.util
    import json
    import pytest
    spec = importlib.util.spec_from_file_location('packager_rc185', ROOT.parent / 'tools/package_release.py')
    packager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packager)
    expected = catalog()[1]
    batches = packager.classified_test_batches(11)
    assert all(0 < len(paths) <= 11 for _, paths in batches)
    assert {p.relative_to(ROOT).as_posix(): group for group, paths in batches for p in paths} == expected
    assert sum(len(paths) for _, paths in batches) == len(expected)
    root = tmp_path / 'tests'
    root.mkdir()
    (root / 'test_a.py').touch()
    (root / 'test_b.py').touch()
    monkeypatch.setattr(packager, 'ROOT', tmp_path)
    for groups in ({'x':['test_a.py']}, {'x':['test_a.py','test_a.py','test_b.py']}, {'x':['test_a.py','test_b.py','test_c.py']}):
        (root / 'test_groups.json').write_text(json.dumps(groups))
        with pytest.raises(RuntimeError):
            packager.classified_test_batches(2)
