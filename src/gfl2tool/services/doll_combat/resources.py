"""Pinned base gauge properties, not resolved battle-state properties."""
import csv
from functools import lru_cache
from pathlib import Path

from gf2_account_import.reference_data import load_index
from ..panel_calculation import VALIDATED_PANEL_REFERENCE
from .registry import BY_DOLL


@lru_cache(maxsize=1)
def _base_gauge_catalog():
    snapshot = load_index(Path(__file__).resolve().parents[2] / 'reference_data' / 'approved_reference' / 'reference_data.json')
    if snapshot.sha256 != VALIDATED_PANEL_REFERENCE:
        raise ValueError('지수 기본 속성 참조 팩 불일치')
    props = {}
    for row in csv.DictReader(snapshot.data['static_tables/doll_stat_property_reference.csv'].decode('utf-8-sig').splitlines()):
        if row['field_code'] not in ('51', '52', '54') or not row['value_units']:
            continue
        key = (int(row['property_id']), int(row['field_code']))
        if key in props:
            raise ValueError('지수 기본 속성 중복')
        props[key] = int(row['value_units'])
    result = {}
    for row in csv.DictReader(snapshot.data['static_tables/doll_stat_model_reference.csv'].decode('utf-8-sig').splitlines()):
        did, pid = int(row['doll_id']), int(row['base_property_id'])
        if did in result or did not in BY_DOLL or not did:
            raise ValueError('지수 인형 참조 오류')
        cap, start, round_gain = (props.get((pid, f)) for f in (51, 54, 52))
        if cap is None or start is None or not 0 <= start <= cap or cap <= 0:
            raise ValueError('지수 기본 속성 누락 또는 범위 오류')
        result[did] = (pid, cap, start, round_gain)
    if set(result) != set(BY_DOLL) - {0}:
        raise ValueError('지수 기본 속성 인형 누락')
    return result


def base_gauge_reference(doll_id):
    pid, cap, start, round_gain = _base_gauge_catalog()[doll_id]
    return dict(property_id=pid, base_max_potential=cap, base_start_potential=start,
                round_potential_field=round_gain,
                scope='base PropertyData fields 51/54/52 only; not final gauge, opening event or automatic per-turn gain')
