from fractions import Fraction as F
import pytest
from gf2_account_import.account_panel import term, primary_projection
from gfl2tool.services.panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from test_panel_calculation_v2 import fixture


def complete(*, base=200, rate='12.2', emblem=1, core=0):
    session=fixture()
    session['reference_data']['sha256']=VALIDATED_PANEL_REFERENCE
    session['sidecar_status']['equipment_state']='valid'
    session['panel']['options']['round_each_affix']=True
    session['panel']['private_results'][1]['metrics']['attack']=primary_projection(
        {'doll':term(F(base)-F(core),'growth'),'remolding':term(core,'growth')},
        {'doll':term(rate,'rate'),'remolding':term(0,'rate')},term(emblem,'emblem'))
    return session


def test_complete_detail_and_exact_are_distinct():
    p=AccountPanel(complete(base=203,rate='12.2',emblem=1))
    r=p.calculated_metric(1,'attack')
    assert r=={'value':F('228.77'),'exact':F('228.766'),'status':'calculated','confirmed':False}
    assert p.verified_metric(1,'attack')['value'] is None

@pytest.mark.parametrize('change,status',[
    ('reference','reference_or_state_unverified'),('equipment','reference_or_state_unverified'),
    ('panel','reference_or_state_unverified'),('round','reference_or_state_unverified'),
    ('rule','incomplete'),('unknown','incomplete'),('core','core_rounding_unverified'),
    ('tie','display_tie_unverified')])
def test_guards(change,status):
    s=complete(core=F(1,2)) if change=='core' else complete(base=1,rate='0.5') if change=='tie' else complete()
    m=s['panel']['private_results'][1]['metrics']['attack']
    if change=='reference':s['reference_data']['sha256']='x'
    if change=='equipment':s['sidecar_status']['equipment_state']='absent'
    if change=='panel':s['sidecar_status']['panel_state']='invalid'
    if change=='round':s['panel']['options']['round_each_affix']=False
    if change=='rule':m['unresolved_rules']=['unverified']
    if change=='unknown':m['base']['terms']['doll']=term(basis='missing')
    assert AccountPanel(s).calculated_metric(1,'attack')['status']==status
    assert AccountPanel(s).calculated_metric(1,'attack')['value'] is None


def test_percentage_is_not_rounded_as_flat():
    s=complete(); m=s['panel']['private_results'][1]['metrics']['crit_pp']
    m['terms']['keys']=term('4.5','known')
    assert AccountPanel(s).calculated_metric(1,'crit_pp')['value']==F('34.5')
