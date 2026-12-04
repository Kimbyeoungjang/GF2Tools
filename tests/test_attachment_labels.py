import json
import csv
import io
from pathlib import Path
from zipfile import ZipFile

from gfl2tool.services.attachment_labels import AttachmentLabelIndex
from gfl2tool import reference


def test_catalog_maps_type_and_effect_through_power_map():
    index = AttachmentLabelIndex(reference.program_remolding_catalog())
    first_type = next(k for k in index.types if k >= 1000)
    label = index.resolve(first_type * 10000 + 1234, 20)
    assert label.part_type_id == first_type
    assert label.part_type == index.types[first_type]
    assert label.effect_known
    assert label.effect == index.effects[index.power_map[20][0]]
    unknown = index.resolve(first_type * 10000 + 1, 41)
    assert not unknown.effect_known
    assert '41' in unknown.effect
    assert index.resolve(111111111, 0).part_type_id is None


def test_bad_raw_values_are_safe():
    index = AttachmentLabelIndex({})
    assert not index.resolve('bad', 'bad').effect_known
    assert index.resolve(1, 41).effect == '효과 ID 41 (미확인)'


def test_part_type_and_set_effect_resolve_independently():
    index = AttachmentLabelIndex({"mod_types": [{"id": 5, "name_ko": "조준경"}],
                                  "power_effects": [{"id": 7, "name_ko": "위상 타격"}],
                                  "power_map": [{"id": 99, "effect_id": 7}]})
    for missing in (None, "", "unknown"):
        row = index.resolve(50001, missing)
        assert row.part_type == "조준경" and row.part_type_id == 5
        assert not row.effect_known
    row = index.resolve(None, 99)
    assert row.part_type_id is None and row.effect_known and row.effect == "위상 타격"
