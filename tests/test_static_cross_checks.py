"""Cross-table integrity, not confirmation of the game's combat formulas."""
import csv
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from gf2_account_import import account_semantics, common_key_enhancement_catalog as common
from gf2_account_import import panel_ledger, panel_references
from gf2_account_import.attachment_affixes import catalogs, upgrade_catalogs
from gf2_account_import.doll_growth_catalog import core_models
from gf2_account_import.doll_stat_catalog import catalog as doll_catalog
from gf2_account_import.reference_data import baseline, load_index, use_snapshot, _snapshot, _logical_name
from gf2_account_import.weapon_growth_catalog import limits
from gf2_account_import.weapon_property_catalog import level_catalog


def modified(name, change):
    data = dict(baseline().data)
    key = _logical_name('static_tables/' + name + '.csv')
    reader = csv.DictReader(io.StringIO(data[key].decode('utf-8-sig')))
    rows = list(reader)
    change(rows)
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    data[key] = out.getvalue().encode('utf-8')
    return _snapshot(data)


@pytest.mark.parametrize('approved', [False, True])
def test_baseline_and_approved_reference_cross_joins(approved):
    root = Path(__file__).resolve().parents[1]
    snapshot = load_index(root/'src/gfl2tool/reference_data/approved_reference/reference_data.json') if approved else baseline()
    with use_snapshot(snapshot):
        control, food, _, roles, links, (scales, love, cores, suppress, foods) = panel_references.read_static_csv()
        aff, bonds = panel_ledger.research_refs()
        sets, effects = account_semantics.set_catalog()
        assert len(doll_catalog().models) == len(roles) == 67
        assert len(limits()) == 194
        assert len(sets) == len(catalogs()[0]) == len(upgrade_catalogs()[0]) == 782
        assert len(effects) == 16 and {v[0] for v in effects.values()} == {3}
        assert len(control) == 36 and len(food) == 30 and len(links) == 2
        assert len(aff) == 272 and len(bonds) == 65 and len(common.base_catalog()) == 158
        assert {d for d,_,_ in aff} - set(core_models()) == {1085}
        assert set(cores) == set(core_models().values())
        assert love == {5:10,6:20,7:30,8:40,9:50}
        # Distinct source namespaces must never be merged as duplicate rows.
        assert sum(scales[l][1]!=v for l,v in level_catalog().items()) == 50
        assert scales[60][1] == (6950,)*3 and level_catalog()[60] == (7000,)*3
        assert all(suppress[l]==(pid, rs['Suppress']) for l,(pid,rs) in control.items())
        assert all(foods[rid]==(pid,tuple(props.get(c,0) for c in (2,5,3))) for rid,_,_,_,_,pid,props in food)


def test_duplicate_logical_affinity_stage_is_rejected():
    def change(rows):
        rows.append(dict(rows[0], property_id='999999999'))
    with use_snapshot(modified('AFFINITY_PROPERTY_REFERENCE_SAFE',change)):
        with pytest.raises(ValueError, match='affinity stage'):
            panel_ledger.research_refs()


def test_duplicate_logical_bond_key_is_rejected():
    def change(rows):
        rows.append(dict(rows[0], property_id='999999999'))
    with use_snapshot(modified('BOND_KEY_PROPERTY_REFERENCE_SAFE',change)):
        with pytest.raises(ValueError, match='bond key'):
            panel_ledger.research_refs()


@pytest.mark.parametrize('source,match', [('ControlRoomData_suppress','management reference disagreement'),('LobbyCookPropertyData','food reference disagreement')])
def test_duplicate_source_values_must_agree(source,match):
    def change(rows):
        row=next(r for r in rows if r['source']==source)
        row['attack_raw']=str(int(row['attack_raw'])+1)
    with use_snapshot(modified('STAT_BREAKDOWN_STATIC_SAFE',change)):
        with pytest.raises(ValueError,match=match):
            panel_references.read_static_csv()


@pytest.mark.parametrize('source', ['GunLevelExpData','CoreData','LoveTalentKeyData'])
def test_incomplete_growth_reference_is_rejected(source):
    def change(rows):
        rows.remove(next(r for r in rows if r['source']==source))
    with use_snapshot(modified('STAT_BREAKDOWN_STATIC_SAFE',change)):
        with pytest.raises(ValueError,match='incomplete growth'):
            panel_references.read_static_csv()


def test_common_key_model_property_mismatch():
    with use_snapshot(modified('common_key_model_reference',lambda rows: rows[0].update(property_id='999999999'))):
        assert not common.base_catalog()


def test_attachment_set_missing_model():
    with use_snapshot(modified('attachment_set_model_reference',lambda rows: rows.pop(0))):
        with pytest.raises(ValueError,match='model coverage'):
            account_semantics.set_catalog()


@pytest.mark.parametrize('xp,status,expected', [('13300','threshold_consistent',True),('0','threshold_mismatch',None),('0','threshold_consistent',None),('','xp_absent',None)])
def test_semantics_oath_requires_consistent_experience(xp,status,expected):
    bundle=SimpleNamespace(complete_capture=True, rows={'dolls.csv':[{'doll_id':'1008'}], 'doll_progress.csv':[{'doll_id':'1008','affinity_level':'6','affinity_cumulative_xp':xp,'affinity_reference_status':status}]})
    assert account_semantics.affinity_oath_lower_bound(bundle)['dolls'][0]['vowed'] is expected
