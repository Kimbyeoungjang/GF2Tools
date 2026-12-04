"""Rank-bound display-matched scalars and observed stack transitions."""
from decimal import Decimal
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.chain_scalar_data import CHAIN_SCALARS, PER_STACK_IDS
from gfl2tool.services.doll_combat.active_buffs import _snapshot
from gfl2tool.services.doll_combat.skill_buff_data import CONDITIONAL_SCALARS
from gfl2tool.services.doll_combat.buff_chains import chain_references
from gfl2tool.services.doll_combat.buff_damage import _project
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.registry import BY_DOLL
from test_combat_buff_chains import seed, events
from test_combat_buff_chain_bridges import action, run
from test_team_survival import m, REV, hit


def cases():
    for did,module in BY_DOLL.items():
        if not did:
            continue
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            queue=list(paths)
            while queue:
                source=queue.pop(0)
                for cmd in refs['commands'].get(source,()):
                    bid=cmd['buff_id']
                    if cmd['opcode']==5 and bid not in paths:
                        paths[bid]=paths[source]+[action(source,cmd)]
                        queue.append(bid)
            for bid in sorted(paths.keys() & CHAIN_SCALARS.keys()):
                yield pytest.param(did,rank,bid,paths[bid],id=f'{did}-{rank}-{bid}')


CASES=list(cases())


def expected(bid,stacks):
    return {ch:Decimal(raw)*(stacks if bid in PER_STACK_IDS else 1)/div for _,ch,raw,div in CHAIN_SCALARS[bid][-1]}


@pytest.mark.parametrize('did,rank,bid,path',CASES)
def test_rank_path(did,rank,bid,path):
    stacks=CHAIN_SCALARS[bid][1]
    rows=deepcopy(path)
    rows[-1].update(recipient_id=2,observed_stacks=stacks)
    es=events(*rows)
    original=deepcopy(es)
    ms=[m(1,did,rank),m(2,1022)]
    out=run(es,ms)
    target=next(r for r in out['team_active_buffs'] if r['recipient_id']==2)
    assert target['additive_scalar_subset']==expected(bid,stacks)
    assert es==original
    assert bid in {r['buff_id'] for r in doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_scalar_references']}
    assert out['expected_total']==dict(before=0,after=0)
    if stacks>1:
        delta=dict(event='observe_stack_delta',recipient_id=2,buff_id=bid,stacks_before=stacks,delta=-1)
        changed=run(events(*rows,delta),ms)
        assert next(r for r in changed['team_active_buffs'] if r['recipient_id']==2)['additive_scalar_subset']==expected(bid,stacks-1)
    rows[-1]['observed_stacks']=stacks+1
    overflow=run(events(*rows),ms)
    assert next(r for r in overflow['team_active_buffs'] if r['recipient_id']==2)['additive_scalar_subset'] is None


@pytest.mark.parametrize('bid',sorted(CHAIN_SCALARS))
def test_channel_projection(bid):
    cap=CHAIN_SCALARS[bid][1]
    row=_snapshot({(1,bid):dict(stacks=cap,source_unit_id=5)},'assume_additive')[0]
    for role in ('attacker','target'):
        for element in ('physical','fire','ice','acid','water','electric'):
            for attack in ('single','area'):
                _,applied,excluded=_project(row,role=role,element=element,attack_type=attack,skill_category=2)
                assert len(applied)+len(excluded)==len(expected(bid,cap))+int(bid in CONDITIONAL_SCALARS)
                for r in applied:
                    assert r['value']==expected(bid,cap)[r['channel']]
                if bid==214201:
                    assert len(applied)==int(role=='attacker' and element!='physical')
                if bid==10400803:
                    assert len(applied)==int(role=='attacker' and attack=='single')


def test_frost_drive_formula_and_damage():
    did,rank,bid,path=next(c.values for c in CASES if c.values[2]==1067070323)
    rows=deepcopy(path)
    rows[-1].update(recipient_id=2,observed_stacks=3)
    ms=[m(1,did,rank),m(2,1022)]
    for element,bonus in [('ice',60),('physical',0)]:
        attack=hit(len(rows)+2)
        attack['hit']['element']=element
        out=run(events(*rows,attack),ms)
        scalar=next(r for r in out['team_active_buffs'] if r['recipient_id']==2)['active_buffs'][0]['scalar_subset'][0]
        assert scalar['reference_value_evaluated'] is False and scalar['observed_stack_factor']==3
        result=out['hits'][0]
        assert (result['after']['expected_damage']>result['before']['expected_damage']) == bool(bonus)
        if bonus:
            assert any(r['value']==60 for r in result['applied_scalars'])


def test_scope_and_no_unconfirmed_mismatches():
    assert {c.values[2] for c in CASES}==CHAIN_SCALARS.keys()
    assert not {10080501,10080502,103907012,10530801,1083080311} & CHAIN_SCALARS.keys()
    assert len(PER_STACK_IDS)==5
    row=_snapshot({(1,205202):dict(stacks=1,source_unit_id=1),(1,205101):dict(stacks=1,source_unit_id=1)},'assume_additive')[0]
    assert row['possible_conflicts'] and row['additive_scalar_subset'] is None


@pytest.mark.parametrize('bid,stacks,channel,value',[
    (10400803, 3, 'outgoing_single_damage_percent', 30),
    (1067070323, 1, 'outgoing_ice_percent', 20),
    (1067070323, 2, 'outgoing_ice_percent', 40),
    (1067070323, 3, 'outgoing_ice_percent', 60),
    (1071070312, 4, 'attack_percent', 12),
    (1075080122, 6, 'critical_damage_pp', 30),
    (1083080151, 5, 'outgoing_damage_percent', 30),
    (262201, 1, 'incoming_stability_points', 2),
    (106507216, 1, 'incoming_ice_percent', 20),
])
def test_independent_display_arithmetic(bid,stacks,channel,value):
    row=_snapshot({(1,bid):dict(stacks=stacks,source_unit_id=1)},'assume_additive')[0]
    assert row['additive_scalar_subset']=={channel:Decimal(value)}
