from copy import deepcopy
from fractions import Fraction
from types import SimpleNamespace
import pytest
from gf2_account_import import account_panel as ap
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.doll_growth_catalog import core_models
from gf2_account_import.panel_references import read_static_csv
from test_v35_synthetic_integration import synthetic_bundle


def terms(b, static=None, **opts):
    r=ap._panel_from_bundle(b,(None,{}),static or read_static_csv(),**opts)['private_results'][1008]['metrics']
    return [r[k]['base']['terms']['remolding'] for k in ('attack','defense','hp')]

@pytest.mark.parametrize('level,expected', [(10,True),(40,True),(54,True),(55,False),(60,False)])
def test_locked_core_gate(tmp_path,level,expected):
    b=read_bundle(synthetic_bundle(tmp_path/'fixture',level=level))
    before=deepcopy(b.rows)
    result=terms(b)
    assert all((t['value']=='0')==expected for t in result)
    if expected: assert all(t['basis']=='core_locked_below_level55_screen_candidate' for t in result)
    assert b.rows==before

@pytest.mark.parametrize('conflict',['future_reference','slot_rows','slot_flag','model_id','level','status','present'])
def test_no_zero_on_conflict(tmp_path,monkeypatch,conflict):
    b=read_bundle(synthetic_bundle(tmp_path/'fixture',level=40))
    p=b.rows['doll_progress.csv'][0]
    if conflict=='future_reference': monkeypatch.setattr(ap,'current',lambda:SimpleNamespace(sha256='f'*64))
    elif conflict=='slot_rows': b.rows['doll_core_slots.csv'].append({'doll_id':'1008','uid':'0','wire_position':'1'})
    elif conflict=='slot_flag': p['core_slots_present']='1'
    elif conflict=='model_id': p['core_model_id']=str(core_models()[1008])
    elif conflict=='level': p['core_level']='1'
    elif conflict=='status': p['core_model_reference_status']='model_absent'
    elif conflict=='present': p['core_present']='1'
    assert all(t['value'] is None for t in terms(b))


def test_growth_axis_order_and_model_owner(tmp_path,monkeypatch):
    b=read_bundle(synthetic_bundle(tmp_path/'fixture'))
    p=b.rows['doll_progress.csv'][0]; model=core_models()[1008]
    p.update(core_present='1',core_model_reference_status='catalog_consistent',core_level='45',core_model_id=str(model))
    static=read_static_csv(); values=static[-1][2][model]
    monkeypatch.setattr(ap.wp,'level_reference',lambda l:(1000,2000,3000))
    assert [Fraction(t['value']) for t in terms(b,static)]==[values[0],values[1]*3,values[2]*2]
    p['core_model_id']=str(next(m for m in static[-1][2] if m!=model))
    assert all(t['value'] is None for t in terms(b,static))
