from fractions import Fraction as F
from math import ceil
from types import SimpleNamespace

import pytest

from gf2_account_import import account_panel as ap
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.doll_growth_catalog import core_models
from gf2_account_import.panel_references import read_static_csv
from gfl2tool.services.panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from test_core_gate import terms
from test_calculated_panel import complete
from test_v35_synthetic_integration import synthetic_bundle


@pytest.mark.parametrize('raw', [F(0), F(1,4), F(1,2), F(3,4), F(321,4), F(99)])
def test_reference_scoped_core_growth(raw):
    term = ap.core_growth_term(raw, VALIDATED_PANEL_REFERENCE)
    assert F(term['value']) == ceil(raw)
    assert F(term['raw_growth']) == raw
    assert term['basis'] == 'core_growth_ceiling_screen_corroborated'
    old = ap.core_growth_term(raw, 'f'*64)
    assert F(old['value']) == raw
    assert 'raw_growth' not in old


@pytest.mark.parametrize('reviewed', [False, True])
def test_importer_rounds_each_axis(tmp_path, monkeypatch, reviewed):
    b = read_bundle(synthetic_bundle(tmp_path/'fixture'))
    model = core_models()[1008]
    b.rows['doll_progress.csv'][0].update(core_present='1', core_model_reference_status='catalog_consistent',
                                          core_level='45', core_model_id=str(model))
    static = read_static_csv()
    values = static[-1][2][model]
    rates = (1003, 1007, 1009)
    monkeypatch.setattr(ap.wp, 'level_reference', lambda level: rates)
    identity = VALIDATED_PANEL_REFERENCE if reviewed else 'f'*64
    monkeypatch.setattr(ap, 'current', lambda: SimpleNamespace(sha256=identity))
    expected = [F(v*r,1000) for v,r in zip(values,(rates[0],rates[2],rates[1]),strict=True)]
    result = terms(b,static)
    assert [F(t['value']) for t in result] == [ceil(v) if reviewed else v for v in expected]
    assert [t.get('raw_growth') for t in result] == [str(v) if reviewed else None for v in expected]


@pytest.mark.parametrize('raw', [F(1,4),F(1,2),F(3,4),F(100)])
@pytest.mark.parametrize('rate', ['0','17.2','56.9'])
def test_calculated_and_sensitivity_share_applied_baseline(raw,rate):
    s = complete(base=500+ceil(raw),core=ceil(raw),rate=rate,emblem=1)
    m = s['panel']['private_results'][1]['metrics']['attack']
    m['base']['terms']['remolding'] = ap.core_growth_term(raw, VALIDATED_PANEL_REFERENCE)
    p = AccountPanel(s)
    total = (500+ceil(raw))*(1+F(rate)/100)+1
    assert p.calculated_combat_metric(1,'attack')['exact'] == total
    r = p.core_rounding_sensitivity(1,'attack')
    assert r['raw_core'] == raw
    assert [c['exact'] for c in r['candidates']] == [(500+v)*(1+F(rate)/100)+1 for v in (raw//1,raw,ceil(raw))]
    assert r['candidates'][-1]['exact'] == total
    assert p.verified_metric(1,'attack')['value'] is None
