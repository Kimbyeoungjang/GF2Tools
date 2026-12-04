"""Shared doll contract; expected rank/gauge data comes from pinned CSV, not registry rules."""
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from gf2_account_import.reference_data import load_index
from gfl2tool.services.doll_combat.profile import doll_combat_profile

REVISION = '1216453'
ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def reference():
    snapshot = load_index(ROOT / 'src/gfl2tool/reference_data/approved_reference/reference_data.json')
    def rows(name):
        return csv.DictReader(snapshot.data['static_tables/' + name + '.csv'].decode('utf-8-sig').splitlines())
    skills, keys = defaultdict(list), defaultdict(list)
    for r in rows('doll_grade_current_skill_reference'):
        skills[int(r['doll_id']), int(r['rank'])].append((int(r['position']), int(r['skill_id'])))
    for r in rows('doll_grade_key_skill_reference'):
        keys[int(r['doll_id']), int(r['rank'])].append({k: int(v) for k, v in r.items()})
    model = {int(r['doll_id']): int(r['base_property_id']) for r in rows('doll_stat_model_reference')}
    props = {(int(r['property_id']), int(r['field_code'])): int(r['value_units']) for r in rows('doll_stat_property_reference') if r['field_code'] in ('51','52','54') and r['value_units']}
    return skills, keys, model, props


def assert_rank_contract(doll_id, module_name, rank):
    skills, keys, model, props = reference()
    p = doll_combat_profile(revision=REVISION, doll_id=doll_id, rank=rank)
    assert (p['doll_id'], p['rank'], p['module']) == (doll_id, rank, module_name)
    assert sorted((r['position'], r['skill_id']) for r in p['skills']) == sorted(skills[doll_id, rank])
    assert len({r['position'] for r in p['skills']}) == len(p['skills'])
    assert p['rank_key_skill_references'] == keys[doll_id, rank]
    assert p['base_gauge']['property_id'] == model[doll_id]
    assert p['base_gauge']['base_max_potential'] == props[model[doll_id], 51]
    assert p['base_gauge']['base_start_potential'] == props[model[doll_id], 54]
    assert p['base_gauge']['round_potential_field'] == props.get((model[doll_id], 52))
    for s in p['skills']:
        assert s['source_fields']['cost_confirmed'] is False
        assert s['source_fields']['cooldown_confirmed'] is False
    for r in p['personal_keys']:
        assert r['source_doll_id'] == doll_id and not r['transferable']
    for r in p['originated_common_keys']:
        assert r['source_doll_id'] == doll_id and r['transferable']
    return p
