"""Generation-bound flat reference effects on observed callback components."""
from copy import deepcopy
from fractions import Fraction as F

import pytest

from gfl2tool.services.doll_combat.observed_attack_damage import project_callback_damage
from gfl2tool.services.doll_combat.team_loadout_compare import _hit_panels
from gfl2tool.services.doll_combat.callback_panels import replace_callback_panel
from test_combat_buff_chains import events
from test_combat_reference_scalars import path, basis
from test_combat_typed_callback_sequence import observed
from test_combat_callback_buff_projection import PROJECTION
from test_observed_damage_callbacks import CTX, independent
from test_team_survival import m, run, hit
from test_buff_damage import event as buff
from test_combat_observed_team import report, run as trial


def case(rank=5, value=1234, *, defense=False):
    did, bid, recipient = (1039, 103907012, 99) if defense else (1083, 1083080311, 2)
    es = events(*path(did, rank, bid, recipient))
    e = observed(4, unit_id=2, active_buff_context=PROJECTION, reference_bases=[basis(bid, recipient, value=value)])
    es.append(e)
    return es, [m(1,did,rank),m(2,1026,5)]


@pytest.mark.parametrize('rank',[5,6])
@pytest.mark.parametrize('value',[1,1234,'1234.5678',10000])
def test_attack_reference(rank,value):
    es,ms=case(rank,value); before=deepcopy(es)
    result=run(es,ms); r=result['observed_callback_attacks'][0]; p=r['buff_projection']
    attack=F('1000.125')+F(value)*F(3,100)
    assert F(p['effective_attack'])==attack
    assert F(p['reference_attack_flat'])==F(value)*F(3,100)
    assert F(r['modeled_damage']['expected_damage'])==independent(attack,800,CTX|dict(damage_bonus_percent=50))[2]
    assert es==before and not r['ranking_included']
    assert next(x for x in result['team_active_buffs'] if x['recipient_id']==2)['additive_scalar_subset'] is None


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('value',[0,1234,'1234.5678'])
def test_defense_reference(rank,value):
    es,ms=case(rank,value,defense=True)
    r=run(es,ms)['observed_callback_attacks'][0]; p=r['buff_projection']
    d=F(500)+F(value)*F(3,10)
    assert F(p['projected_context']['target_defense'])==d
    assert F(p['reference_defense_flat'])==d-500
    assert F(r['modeled_damage']['expected_damage'])==independent('1000.125',800,CTX|dict(target_defense=d))[2]


@pytest.mark.parametrize('patch',[dict(grant_occurrence=2),dict(basis_unit_id=1),dict(source_unit_id=2),dict(basis_kind='base_defense'),dict(value=0),dict(value=True),dict(recipient_id=9)])
def test_invalid_reference(patch):
    es,ms=case(); es[-1]['reference_bases'][0].update(patch)
    with pytest.raises(ValueError): run(es,ms)


@pytest.mark.parametrize('order',['direct_first','callback_first'])
@pytest.mark.parametrize('same',[True,False])
def test_shared_basis(order,same):
    es,ms=case(); e=es.pop(); h=hit(4)
    h['hit']['selection']=dict(rank=5,skill_id=10260101)
    h['hit']['reference_bases']=[basis(1083080311,value=1234 if same else 1500)]
    seq=[h,e] if order=='direct_first' else [e,h]
    es.extend(dict(x,occurrence=i) for i,x in enumerate(seq,4))
    if same:
        r=run(es,ms); assert r['hits'][0]['reference_attack_flat']==r['observed_callback_attacks'][0]['buff_projection']['reference_attack_flat']
    else:
        with pytest.raises(ValueError,match='능력치 입력 불일치'): run(es,ms)


def test_callbacks_share_basis_and_expiry():
    es,ms=case(); second=deepcopy(es[-1]); second['occurrence']=5
    assert len(run(es+[second],ms)['observed_callback_attacks'])==2
    second['reference_bases'][0]['value']=1500
    with pytest.raises(ValueError,match='능력치 입력 불일치'): run(es+[second],ms)
    second['occurrence']=6
    with pytest.raises(ValueError,match='사용되지 않는'): run(es+[dict(event='observe_remove',occurrence=5,recipient_id=2,buff_id=1083080311),second],ms)


def test_no_overlap_required_and_unused_rejected():
    es,ms=case(); row=es[-1]; saved=deepcopy(row)
    row.pop('active_buff_context')
    with pytest.raises(ValueError,match='버프 적용 전'): run(es,ms)
    row.update(saved); row.pop('reference_bases')
    with pytest.raises(ValueError,match='미해석'): run(es,ms)
    with pytest.raises(ValueError,match='사용되지 않는'): run([es[0],dict(saved,occurrence=2)],ms)
    row['reference_bases']=[basis(1083080311)]*2
    with pytest.raises(ValueError,match='중복'): run(es,ms)


def test_percent_then_flat():
    es,ms=case(); ms.append(m(3,1041)); e=es.pop(); es.append(buff(4,3,10410701,1,201103,2)); es.append(dict(e,occurrence=5))
    p=run(es,ms)['observed_callback_attacks'][0]['buff_projection']
    assert F(p['effective_attack'])==F('1000.125')*F(11,10)+F('37.02')


def test_auto_panel_rebinding_rejected():
    es,_=case(); e=es[-1]; saved=deepcopy(e)
    with pytest.raises(ValueError,match='자동 교체 미지원'): _hit_panels(dict(events=es,rounds=[]),{})
    with pytest.raises(ValueError,match='자동 교체 미지원'): replace_callback_panel(e,dict(attack=1234,crit_rate=25,crit_damage=160))
    assert e==saved


def test_support_provenance():
    es,ms=case(); result=report(trial(dict(members=ms,model='assume_additive_confirmed_sequence',tololo_initial=[],events=es)))['runs'][0]
    p=result['hits'][0]['scalar_projection']; x=next(x for x in p['scalars'] if x['channel']=='attack_flat')
    assert x['exact_value']=='1851/50' and x['exact_basis_value']=='1234' and x['basis_unit_id']==2
    assert result['support_projection_summary']['by_provider'][1]['included_hit_count']==1


def test_failed_projection_does_not_mutate_basis():
    # No supplied grant can be accepted against an empty snapshot.
    es,_=case(); seen={(2,'initial_attack'):F(1234)}; saved=dict(seen)
    with pytest.raises(ValueError): project_callback_damage(dict(raw_pow=800),es[-1],{},reference_seen=seen)
    assert seen==saved


@pytest.mark.parametrize('kind',['single','area'])
def test_cause_bound_callback_reference(kind):
    from test_team_sequence import regular
    from test_observed_summon_callbacks import callback
    from test_summon_callback_components import observed as single
    es,ms=case(); e=es.pop(); ms[1]=m(2,1008 if kind=='single' else 1021); ms.append(m(3,1041))
    es.append(regular(4,u=3,attack_type=kind))
    factory=single if kind=='single' else callback
    es.append(factory(5,unit_id=2,trigger_hit=4,damage_context=CTX,active_buff_context=PROJECTION,reference_bases=e['reference_bases']))
    r=run(es,ms)['observed_callback_attacks'][0]
    assert F(r['buff_projection']['effective_attack'])==F('1037.145') and r['trigger_hit']==4
    assert F(r['modeled_damage']['expected_damage'])==independent('1037.145',800 if kind=='single' else 500,CTX|dict(damage_bonus_percent=50))[2]
