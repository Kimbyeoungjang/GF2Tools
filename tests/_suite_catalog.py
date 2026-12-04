"""Explicit file taxonomy and rank/owner-based test indexing."""
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def catalog():
    from gfl2tool.services.doll_combat.registry import BY_DOLL
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    from gfl2tool.services.combat_key_catalog import KEY_CATALOG
    groups = json.loads((ROOT / 'test_groups.json').read_text(encoding='utf-8'))
    files = {}
    for group, paths in groups.items():
        for path in paths:
            if path in files:
                raise ValueError(f'Duplicate test group: {path}')
            files[path] = group
    dolls = {did: m.__name__.rsplit('.', 1)[-1] for did, m in BY_DOLL.items() if did}
    manual = json.loads((ROOT / 'doll_legacy_cases.json').read_text(encoding='utf-8'))
    skill_owners = {}
    for (did, _), rows in _rank_catalog()[0].items():
        for row in rows:
            skill_owners.setdefault(row['skill_id'], set()).add(dolls[did])
    keys = {kid: dolls[row[3]] for kid, row in KEY_CATALOG.items() if row[3] in dolls and row[0] != 2}
    return groups, files, dolls, manual, skill_owners, keys


def classify(relative_path, function, params):
    _, files, dolls, manual, skill_owners, keys = catalog()
    group = files.get(relative_path)
    if group is None:
        raise ValueError(f'Unclassified test file: {relative_path}')
    owners = set(manual.get(relative_path + '::' + function, ()))
    if relative_path.startswith('dolls/'):
        name = Path(relative_path).stem.removeprefix('test_')
        if name not in dolls.values():
            raise ValueError(f'Unknown doll test file: {relative_path}')
        owners.add(name)
    # Never parse numeric substrings from pytest IDs or treat arbitrary integers
    # as doll IDs. Transferable keys are deliberately not owned by their origin.
    if group in ('combat_doll', 'combat_team', 'combat_formula'):
        for field in ('did', 'doll_id'):
            value = params.get(field)
            if type(value) is int and value in dolls:
                owners.add(dolls[value])
        for field in ('sid', 'skill_id'):
            value = params.get(field)
            if type(value) is int:
                owners.update(skill_owners.get(value, ()))
        for field in ('kid', 'key_id'):
            value = params.get(field)
            if type(value) is int and value in keys:
                owners.add(keys[value])
    return group, owners
