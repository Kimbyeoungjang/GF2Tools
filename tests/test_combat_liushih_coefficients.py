"""Independent arithmetic for the opt-in display model (not game evidence)."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.liushih_coefficients import select_liushih_basic, project_liushih_single
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from test_combat_reference_scalars import path, direct
from test_combat_buff_chain_bridges import run
from test_combat_buff_chains import events
from test_team_survival import m, REV, hit


def attack(rank, initial=600, occurrence=0):
    return hit(4)['hit'] | dict(attacker_id=1, after_occurrence=occurrence,
        selection=dict(rank=rank, skill_id=10720101, liushih_initial_attack=initial),
        element='water', attack_type='single', target_base_defense=500)


def damage(mult, crit):
    raw = Fraction(1000**2, 1500) * mult
    return (1-crit)*ceil(raw)+crit*ceil(raw*Fraction(3,2))


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('initial,passive', [(1,0),(59,0),(60,5),(119,5),(120,10),(599,45),(600,50),(601,50),(2500,50)])
def test_passive_breakpoints(rank, initial, passive):
    h = attack(rank, initial)
    out = direct([], [h], [m(1,1072,rank)])['hits'][0]
    proj = out['liushih_coefficient_projection']
    assert proj['base_coefficient_percent'] == 90 and proj['passive_coefficient_pp'] == passive
    assert not proj['runtime_formula_confirmed'] and not proj['raw_reference_evaluated']
    mult = Fraction(90+passive,100)
    assert Fraction(proj['after_multiplier']) == mult
    assert Fraction(out['after']['expected_damage']) == damage(mult,Fraction(1,5))
    assert out['before'] == out['after']
    assert doll_combat_profile(revision=REV,doll_id=1072,rank=rank)['skills'][0]['display_coefficient_candidate']['base_percent']==90


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('key_variant',[False,True])
@pytest.mark.parametrize('stacks',[1,3,12])
def test_rank_single_coefficient(rank,key_variant,stacks):
    bid = (10720501 if rank<3 else 10720502)+(10 if key_variant else 0)
    rows = path(1072,rank,bid,1)
    rows[-1]['observed_stacks']=stacks
    # Explicitly remove the unresolved trigger from the synthetic snapshot;
    # the real engine never infers that removal.
    rows.append(dict(event='observe_remove',recipient_id=1,buff_id=rows[1]['source_buff_id']))
    h=attack(rank,601,4)
    ms=[m(1,1072,rank)]
    original=deepcopy((rows,h))
    out=direct(rows,[h],ms)['hits'][0]
    pp=(10 if rank<3 else 20)*stacks
    crit=min(Fraction(1),Fraction(20+(5*stacks if key_variant else 0),100))
    proj=out['liushih_coefficient_projection']
    assert Fraction(proj['before_multiplier'])==Fraction(14,10)
    assert Fraction(proj['after_multiplier'])==Fraction(140+pp,100)
    assert Fraction(out['after']['expected_damage'])==damage(Fraction(140+pp,100),crit)
    assert Fraction(out['before']['expected_damage'])==damage(Fraction(14,10),Fraction(1,5))
    assert out['resolved_effects']['damage_bonus_percent']==0
    assert (rows,h)==original
    event=hit(5)|dict(hit={k:v for k,v in h.items() if k!='after_occurrence'})
    replay=run(events(*rows,event),ms)
    assert replay['hits'][0]['after']==out['after']
    assert replay['team_active_buffs'][0]['additive_scalar_subset'] is None
    removed=rows+[dict(event='observe_remove',recipient_id=1,buff_id=bid)]
    assert direct(removed,[h|dict(after_occurrence=5)],ms)['difference']==0


@pytest.mark.parametrize('bad',[0,-1,True,'NaN','Infinity',None])
def test_bad_initial(bad):
    with pytest.raises(ValueError): direct([], [attack(0,bad)], [m(1,1072)])


def test_guard_scope_and_unknowns():
    h=attack(0)
    for selection in [dict(rank=0,skill_id=10720101),h['selection']|dict(skill_id=10720501),h['selection']|dict(rank=1),h['selection']|dict(source_buff_counts=[])]:
        with pytest.raises(ValueError): direct([], [h|dict(selection=selection)], [m(1,1072)])
    for patch in [dict(element='fire'),dict(attack_type='area')]:
        with pytest.raises(ValueError): direct([], [h|patch], [m(1,1072)])
    with pytest.raises(ValueError): direct([], [h], [m(1,1022)])
    with pytest.raises(ValueError,match='능력치 입력 불일치'):
        direct([], [h,attack(0,601)], [m(1,1072)])
    rows=path(1072,0,10720501,1)
    with pytest.raises(ValueError,match='미해석'): direct(rows,[attack(0,600,3)],[m(1,1072)])


@pytest.mark.parametrize('bid,source,rank,stacks',[(10720501,2,0,1),(10720501,1,3,1),(10720501,1,0,1000)])
def test_projection_rejects_wrong_identity(bid,source,rank,stacks):
    row=dict(active_buffs=[dict(buff_id=bid,source_unit_id=source,stacks=stacks)],possible_conflicts=[],unresolved_buffs=[bid])
    with pytest.raises(ValueError): project_liushih_single(row,attacker=1,rank=rank,multiplier=Decimal('1.4'))


def test_mixed_variant_rejected():
    row=dict(active_buffs=[dict(buff_id=bid,source_unit_id=1,stacks=1) for bid in (10720501,10720511)],possible_conflicts=[],unresolved_buffs=[10720501,10720511])
    with pytest.raises(ValueError,match='혼합'): project_liushih_single(row,attacker=1,rank=0,multiplier=Decimal('1.4'))


@pytest.mark.parametrize('rank',[0,3,6])
def test_order_and_round_search(rank):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_team_search import action, config
    from test_team_resources import init
    from test_team_survival import start
    from test_batch_search import round_plan
    bid=10720501 if rank<3 else 10720502
    rows=path(1072,rank,bid,1)
    rows.append(dict(event='observe_remove',recipient_id=1,buff_id=rows[1]['source_buff_id']))
    h=attack(rank)
    h.pop('after_occurrence')
    a=action('basic',1,cost=0,cooldown=0,events=[dict(event='confirmed_hit',hit=h)])
    a['candidate']['skill_id']=10720101
    args=config([a],1,1)
    args.update(members=[m(1,1072,rank)],events=[init(1,1,[(10720101,0)]),start(2),*[dict(row,occurrence=i) for i,row in enumerate(rows,3)]])
    original=deepcopy(args)
    result=search_team_orders(**args)
    assert result['ranked_orders']==1 and args==original
    assert Fraction(result['branches'][-1]['modeled_delta']['after'])==damage(Fraction(150 if rank<3 else 160,100),Fraction(1,5))
    args.pop('actions');args.pop('action_count')
    rounds=search_team_rounds(**args,rounds=[round_plan([a],1)])
    assert rounds['ranked_orders']==1
