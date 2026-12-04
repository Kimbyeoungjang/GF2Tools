"""Projection provenance is not provider damage attribution."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_observed_team import report, run, pair
from test_team_sequence import SEQUENCE_MODEL, turn, regular
from test_buff_damage import event as buff
from test_combat_callback_buff_projection import PROJECTION, typed, NAGANT, LOTTA
from test_combat_alva_ally_ice import case
from test_combat_reference_scalars import path, basis
from test_combat_buff_chains import events
from test_team_survival import m, hit


def scenario(es, members):
    return dict(members=members, model=SEQUENCE_MODEL, tololo_initial=[], events=es)


@pytest.mark.parametrize('element',['physical','fire','ice','acid','water','electric'])
@pytest.mark.parametrize('attack_type',['single','area'])
def test_element_role_and_provider(element, attack_type):
    ms=[m(1,1041),m(2,1043),m(3,1017)]
    es=[turn(),buff(2,1,10410701,1,201103,1),buff(3,2,10430501,0,10430501,9,observed_stacks=8),
        buff(4,3,10170701,1,202202,9),regular(5,element=element,attack_type=attack_type,target_base_defense=500)]
    s=scenario(es,ms); saved=deepcopy(s); r=report(run(s))['runs'][0]
    p=r['hits'][0]['scalar_projection']; rows={x['buff_id']:x for x in p['scalars']}
    assert p['element']==element and p['attack_type']==attack_type
    assert rows[201103]['relationship']=='self' and rows[201103]['recipient_id']==1
    assert rows[10430501]['recipient_id']==9 and rows[10430501]['status']==('included' if element=='physical' else 'excluded')
    assert rows[202202]['exact_value']=='30' and rows[202202]['role']=='target'
    q=r['support_projection_summary']; assert q['by_provider'][2]['included_hit_count']==int(element=='physical')
    assert q['by_provider'][2]['excluded_hit_count']==int(element!='physical')
    assert q['by_provider'][3]['other_provider_included_hit_count']==1 and not q['damage_credit_assigned']
    assert Fraction(p['exact_combined_model_difference'])==Fraction(p['exact_projected_expected'])-Fraction(p['exact_baseline_expected'])
    assert s==saved


def test_equal_damage_different_elements_and_types():
    ms=[m(1,1041)]
    a=scenario([turn(),regular(2,element='fire')],ms)
    b=scenario([turn(),regular(2,element='ice')],ms)
    c=scenario([turn(),regular(2,element='fire',attack_type='area')],ms)
    out=report(run(a),run(b,2),run(c,3),run(a,4))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,4],[2],[3]]
    assert len({r['hits'][0]['exact_expected_damage'] for r in out['runs']})==1


@pytest.mark.parametrize('active',[False,True])
def test_callback_projection_vs_final_input(active):
    s=scenario([turn(),buff(2,2,10410701,1,201103,1),typed(3,**({'active_buff_context':PROJECTION} if active else {}))],[NAGANT,LOTTA])
    r=report(run(s))['runs'][0]; p=r['hits'][0]['scalar_projection']; q=r['support_projection_summary']
    assert q['scalar_projected_hit_count']==int(active)
    assert q['scalar_projection_unavailable_hit_count']==int(not active)
    if active:
        assert p['scope']=='callback_combined_context' and p['scalars'][0]['source_unit_id']==2
        assert q['by_provider'][2]['other_provider_included_hit_count']==1
    else:
        assert p is None and q['by_provider']=={}


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('vulnerability',[None,106507212,106507232])
def test_alva_candidate_separate(rank,vulnerability):
    s=case(rank,vulnerability=vulnerability); s.pop('revision')
    r=report(run(s))['runs'][0]; h=r['hits'][0]; p=h['alva_support_candidate']
    assert p['provider_id']==1 and p['recipient_id']==2 and not p['included_in_primary_expected_damage']
    assert p['vulnerability_command_buff_id']==vulnerability
    q=r['support_projection_summary']['by_provider'][1]
    assert q['candidate_hit_count']==1 and q['included_hit_count']==0


def test_pair_candidate_and_quarantine():
    r=report(run(pair('observed_pair_ledger'),mode='pair'))['runs'][0]
    assert r['support_projection_summary']['scalar_projection_unavailable_hit_count']==len(r['hits'])
    assert all(h['scalar_projection'] is None for h in r['hits'])
    assert r['support_projection_summary']['by_provider'][1]['candidate_hit_count']==1
    p=next(h['alva_support_candidate'] for h in r['hits'] if h['alva_support_candidate'] is not None)
    assert p['recipient_id']==2 and not p['included_in_primary_expected_damage']
    q=report(run(pair('alva_multi'),mode='pair'))['runs'][0]
    assert q['support_projection_summary']['recorded_hit_count']==0


def test_reference_basis_projection():
    bid=1083080311; rows=path(1083,5,bid)
    h=hit(4); h['hit']['reference_bases']=[basis(bid)]
    r=report(run(scenario(events(*rows,h),[m(1,1083,5),m(2,1022)])))['runs'][0]
    p=r['hits'][0]['scalar_projection']; x=next(x for x in p['scalars'] if x['channel']=='attack_flat')
    assert x['exact_value']=='1851/50' and x['exact_basis_value']=='1234' and x['basis_unit_id']==2
    assert r['support_projection_summary']['by_provider'][1]['included_hit_count']==1
    assert r['support_projection_summary']['by_provider'][1]['included_scalar_count']==2


def test_callback_rejects_flat_reference_projection():
    from gfl2tool.services.doll_combat.observed_attack_damage import project_callback_damage
    from test_observed_damage_callbacks import CTX
    from decimal import Decimal
    b=dict(buff_id=1083080311,source_unit_id=2,scalar_subset=[dict(channel='attack_flat',value=Decimal(20))])
    snap={1:dict(recipient_id=1,additive_scalar_subset={'attack_flat':Decimal(20)},active_buffs=[b])}
    e=dict(unit_id=1,target_id=99,effective_attack=1000,damage_context=CTX,active_buff_context=PROJECTION)
    with pytest.raises(ValueError,match='정액 참조'):
        project_callback_damage(dict(raw_pow=800),e,snap)
