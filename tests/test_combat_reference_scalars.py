"""Observed, generation-bound display reference rules, not a game formula claim."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.active_buffs import replay_team_buffs
from gfl2tool.services.doll_combat.buff_damage import compare_team_buff_damage, MODEL
from gfl2tool.services.doll_combat.buff_chains import chain_references
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.registry import BY_DOLL
from test_combat_buff_chains import seed, events
from test_combat_buff_chain_bridges import action, run
from test_team_survival import m, REV, hit


def path(did, rank, bid, recipient=2):
    refs = chain_references(BY_DOLL[did], rank, include_effects=True)
    for root in refs['roots']:
        for cmd in refs['commands'].get(root['buff_id'], ()):
            if cmd['opcode']==5 and cmd['buff_id']==bid:
                return [seed(root), action(root['buff_id'],cmd,recipient=recipient,stacks=1)]
    raise AssertionError('missing direct path')


def basis(bid, recipient=2, grant=3, value=1234):
    return dict(recipient_id=recipient,buff_id=bid,source_unit_id=1,grant_occurrence=grant,
                basis_unit_id=1 if bid==103907012 else recipient,
                basis_kind='base_defense' if bid==103907012 else 'initial_attack',value=value)


def direct(rows, hits, ms):
    return compare_team_buff_damage(revision=REV,members=ms,model=MODEL,events=events(*rows)[1:],hits=hits)


def oracle(a,d,mult,bonus):
    raw=Fraction(a)**2/(Fraction(a)+Fraction(d))*Fraction(mult)*(1+Fraction(bonus,100))
    return Fraction(4,5)*ceil(raw)+Fraction(1,5)*ceil(raw*Fraction(3,2))


@pytest.mark.parametrize('did,rank,bid',[(1039,r,103907012) for r in range(7)]+[(1083,r,1083080311) for r in (5,6)])
def test_rank_basis(did,rank,bid):
    # Direct comparison permits a synthetic buffed target; team sequences only permit external enemies.
    recipient=99 if did==1039 else 2
    ms=[m(1,did,rank),m(2,1022)]
    rows=path(did,rank,bid,recipient)
    h=hit(4)['hit']|dict(after_occurrence=3,target_base_defense=500,reference_bases=[basis(bid,recipient)])
    original=deepcopy((rows,h))
    result=direct(rows,[h],ms)['hits'][0]
    a=Decimal(1000) if did==1039 else Decimal('1037.02')
    d=Decimal('870.2') if did==1039 else Decimal(500)
    assert Fraction(result['after']['expected_damage'])==oracle(a,d,result['skill_multiplier'],0 if did==1039 else 30)
    assert result['reference_defense_flat']==d-500
    assert result['reference_attack_flat']==a-1000
    assert result['reference_model']=='assume_flat_after_percent_single_observed_stack'
    assert (rows,h)==original
    assert bid in {r['buff_id'] for r in doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_basis_references']}
    if did==1083:
        out=run(events(*rows,hit(4)|dict(hit={k:v for k,v in h.items() if k!='after_occurrence'})),ms)
        assert out['hits'][0]['after']==result['after']
        assert next(r for r in out['team_active_buffs'] if r['recipient_id']==2)['additive_scalar_subset'] is None


@pytest.mark.parametrize('patch',[dict(source_unit_id=2),dict(grant_occurrence=2),dict(basis_unit_id=1),dict(basis_kind='base_defense'),dict(value=-1),dict(value=True),dict(value='NaN'),dict(value=0),dict(recipient_id=99),dict(buff_id=103907012),dict(grant_occurrence=True)])
def test_bad_reference(patch):
    rows=path(1083,5,1083080311)
    h=hit(4)['hit']|dict(after_occurrence=3,reference_bases=[basis(1083080311)|patch])
    with pytest.raises(ValueError): direct(rows,[h],[m(1,1083,5),m(2,1022)])


def test_missing_duplicate_expired_and_multistack():
    bid=1083080311
    ms=[m(1,1083,5),m(2,1022)]
    rows=path(1083,5,bid)
    h=hit(4)['hit']|dict(after_occurrence=3)
    for payload in (None,[],[basis(bid)]*2):
        with pytest.raises(ValueError): direct(rows,[h if payload is None else h|dict(reference_bases=payload)],ms)
    with pytest.raises(ValueError,match='1스택'):
        direct([rows[0],rows[1]|dict(observed_stacks=2)],[h|dict(reference_bases=[basis(bid)])],ms)
    expired=rows+[dict(event='observe_remove',recipient_id=2,buff_id=bid)]
    with pytest.raises(ValueError,match='사용되지 않는'):
        direct(expired,[h|dict(after_occurrence=4,reference_bases=[basis(bid)])],ms)
    assert direct(expired,[h|dict(after_occurrence=4)],ms)['difference']==0


def test_frozen_basis_and_flat_after_percent():
    bid=1083080311
    rows=path(1083,5,bid)
    ms=[m(1,1083,5),m(2,1022)]
    h=hit(4)['hit']|dict(after_occurrence=3,target_base_defense=500,reference_bases=[basis(bid)])
    h['other_effects']['attack_buff_percent']=20
    out=direct(rows,[h,h],ms)
    a=Decimal('1237.02')
    assert Fraction(out['hits'][0]['after']['expected_damage'])==oracle(a,500,out['hits'][0]['skill_multiplier'],30)
    with pytest.raises(ValueError,match='능력치 입력 불일치'):
        direct(rows,[h,h|dict(reference_bases=[basis(bid,value=1500)])],ms)


def test_refresh_generation_and_unknown_buff_still_blocked():
    bid=1083080311
    ms=[m(1,1083,5),m(2,1022)]
    rows=path(1083,5,bid)
    # A second independently seeded recipient can refresh the first recipient.
    fresh=[rows[0]|dict(recipient_id=3),rows[1]|dict(source_recipient_id=3)]
    rows+=fresh
    h=hit(6)['hit']|dict(after_occurrence=5,reference_bases=[basis(bid)])
    with pytest.raises(ValueError,match='부여 시점'):
        direct(rows,[h],ms)
    assert direct(rows,[h|dict(reference_bases=[basis(bid,grant=5)])],ms)['difference']>0
    # The auxiliary root is not numerically understood, and remains unresolved.
    rows=path(1083,5,bid,recipient=1)
    h=hit(4)['hit']|dict(after_occurrence=3,target_id=1,reference_bases=[basis(bid,recipient=1)])
    with pytest.raises(ValueError,match='미해석'):
        direct(rows,[h],ms)


@pytest.mark.parametrize('multi',[False,True])
def test_search_with_fixed_grant(multi):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_batch_search import cast_action, round_plan
    from test_team_resources import init
    from test_team_survival import SEQUENCE_MODEL, start
    bid=1083080311
    sid=10220101
    rows=path(1083,5,bid)
    prefix=[init(1,2,[(sid,0)],points=4),start(2),dict(rows[0],occurrence=3),dict(rows[1],occurrence=4)]
    h=hit(5)['hit']|dict(reference_bases=[basis(bid,grant=4)])
    action=cast_action(sid,[dict(event='confirmed_hit',hit=h)],unit=2,cost=0,cooldown=0)
    args=dict(revision=REV,members=[m(1,1083,5),m(2,1022)],model=SEQUENCE_MODEL,tololo_initial=[],events=prefix)
    if multi:
        out=search_team_rounds(**args,rounds=[round_plan([action])])
    else:
        out=search_team_orders(**args,actions=[action],action_count=1)
    assert out['ranked_orders']==1
    h['reference_bases'][0]['grant_occurrence']=3
    if multi:
        stale=search_team_rounds(**args,rounds=[round_plan([action])])
    else:
        stale=search_team_orders(**args,actions=[action],action_count=1)
    assert stale['ranked_orders']==0


def test_loadout_rebinding_is_explicitly_blocked():
    from gfl2tool.services.doll_combat.team_loadout_compare import _hit_panels
    h=hit(4)|dict(hit=hit(4)['hit']|dict(reference_bases=[basis(1083080311)]))
    plan=dict(events=[h],rounds=[])
    before=deepcopy(plan)
    with pytest.raises(ValueError,match='자동 교체 미지원'):
        _hit_panels(plan,{2:dict(attack=1200,crit_rate=20,crit_damage=150)})
    assert plan==before


@pytest.mark.parametrize('did,rank,bid',[(1039,0,103907012),(1083,5,1083080311)])
@pytest.mark.parametrize('model',['separate','assume_additive'])
def test_nominal_projection_with_other_unresolved_active_buffs(did,rank,bid,model):
    # Both the source's auxiliary root and the real self-recipient remain active.
    es=events(*path(did,rank,bid,recipient=1))[1:]
    payload=[basis(bid,recipient=1)]
    original=deepcopy((es,payload))
    result=replay_team_buffs(revision=REV,members=[m(1,did,rank)],summation_model=model,
                             events=es,reference_bases=payload)
    row=result['reference_projection']['recipients'][0]
    item=next(b for b in row['active_buffs'] if b['buff_id']==bid)
    expected=Decimal('370.2') if did==1039 else Decimal('37.02')
    assert item['scalar_subset'][-1]['value']==expected
    assert row['unresolved_buffs'] and row['additive_scalar_subset'] is None
    assert result['recipients'][0]['additive_scalar_subset'] is None
    assert bid in result['recipients'][0]['unresolved_buffs']
    assert result['recipients']==result['history'][-1]['recipients']
    assert (es,payload)==original


def test_nominal_projection_separate_mode_and_unused_reference():
    es=events(*path(1039,0,103907012))[1:]
    args=dict(revision=REV,members=[m(1,1039)],events=es,reference_bases=[basis(103907012)])
    result=replay_team_buffs(**args,summation_model='separate')
    assert result['reference_projection']['recipients'][0]['additive_scalar_subset'] is None
    result=replay_team_buffs(**args,summation_model='assume_additive')
    assert result['reference_projection']['recipients'][0]['additive_scalar_subset']=={'defense_flat':Decimal('370.2')}
    with pytest.raises(ValueError,match='사용되지 않는'):
        replay_team_buffs(**(args|dict(reference_bases=[basis(103907012,recipient=9)])),summation_model='assume_additive')


def test_nominal_cli_example(capsys):
    import json
    from pathlib import Path
    from gfl2tool.cli import main
    sample=Path(__file__).resolve().parents[1]/'examples/reference_basis_SYNTHETIC.json'
    main(['combat-team-buffs',str(sample)])
    output=json.loads(capsys.readouterr().out)
    row=output['reference_projection']['recipients'][0]
    scalar=next(b for b in row['active_buffs'] if b['buff_id']==1083080311)['scalar_subset'][-1]
    assert Decimal(str(scalar['value']))==60
    assert row['additive_scalar_subset'] is None
