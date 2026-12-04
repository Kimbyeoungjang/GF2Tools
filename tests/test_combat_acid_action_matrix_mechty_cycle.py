"""Scheduled utility entry, dream basic resource and movement research."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_area import setup
from test_combat_acid_action_matrix_mechty_dream import dream, basic, multi_turn
from test_combat_acid_action_matrix_skill_policy import rule, choice
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_area import dream_entry, dream_basic_gain


def cycle(p, remaining=0, cost=1, turn=2, casts=None):
    d=dream(p,remaining)
    rank=p['mechty_area']['rank']
    sid=10510401 if rank==0 else 10510402 if rank<5 else 10510403
    d['cycle']=dict(casts=[dict(turn=turn,skill_id=sid,point_cost=cost)] if casts is None else casts,
        assume_cast_before_other_actions=True,assume_no_movement_on_dream_cast=True,
        assume_basic_rule_excludes_dream_gain=True,assume_dream_movement_per_primary=True)
    return d['cycle']


def scenario(rank=5, remaining=0, cost=1, points=2):
    p,sid,ult,g=setup(rank); c=cycle(p,remaining,cost); p['units'][-1]['initial_points']=points
    basic(p,g,10510102); return p,sid,ult,g,c


@pytest.mark.parametrize('rank,gain,move',[(0,1,0),(1,1,0),(4,1,0),(5,2,2),(6,2,2)])
def test_entry_and_basic_gain(rank,gain,move):
    p,sid,ult,g,c=scenario(rank); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(1,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]; entry=path['actions'][1]['preceding_mechty_dream_cast']
    assert entry['points_after']==1 and entry['after']['remaining']==3
    assert entry['nominal_movement_bonus']==move
    assert path['actions'][2]['mechty_dream']['nominal_basic_point_gain']==gain
    assert path['actions'][2]['movement']['budget']==move
    assert path['projected_resources'][1051]['points']==1+gain


def test_expiry_allows_normal_variant_and_no_gain():
    p,sid,ult,g,c=scenario(); basic(p,g,10510101)
    m=multi_turn(p,sid,ult,[(1,sid,1),(2,ult,3),(5,10510101,3)])
    assert m['complete']; a=m['paths'][0]['actions'][-1]
    assert a['mechty_dream']['before']['remaining']==0
    assert a['mechty_dream']['nominal_basic_point_gain']==0 and a['movement']['budget']==0


def test_both_variants_as_choices():
    p,sid,ult,g,c=scenario(); basic(p,g,10510101)
    p['choices'].append(choice(3,4,10510101,3))
    m=go(p,[(1,sid,1),(2,ult,3),(5,10510102,3)],extra=(4,))
    assert m['complete'] and m['paths'][0]['actions'][-1]['skill_id']==10510101


def test_gain_cap():
    p,sid,ult,g,c=scenario(cost=0,points=6)
    m=multi_turn(p,sid,ult,[(1,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']; a=m['paths'][0]['actions'][-1]
    assert a['mechty_dream']['nominal_basic_point_gain']==2 and a['mechty_dream']['applied_basic_point_gain']==0
    assert m['paths'][0]['projected_resources'][1051]['points']==6


def test_insufficient_entry():
    p,sid,ult,g,c=scenario(points=0)
    m=multi_turn(p,sid,ult,[(1,sid,1),(2,ult,3),(3,10510102,3)])
    assert not m['complete']


@pytest.mark.parametrize('bad',['active','wrong_rank','same_turn','no_turn','checkpoint','double','gain','flag','cost'])
def test_reject_bad_entry(bad):
    p,sid,ult,g,c=scenario()
    if bad=='active': p['mechty_area']['dream_state']['initial_remaining']=3
    if bad=='wrong_rank': c['casts'][0]['skill_id']=10510401
    if bad=='same_turn': c['casts'][0]['turn']=3
    if bad=='no_turn': c['casts'][0]['turn']=4
    if bad=='checkpoint': c['casts'][0]['turn']=1
    if bad=='double': c['casts']*=2
    if bad=='gain': p['units'][-1]['skills'][-1]['gain']=1
    if bad=='flag': c['assume_cast_before_other_actions']=False
    if bad=='cost': c['casts'][0]['point_cost']=7
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(1,sid,1),(2,ult,3),(3,10510102,3)])


def test_pure_entry_preserves_pending_bonus():
    s=(0,1); r={1051:(4,((10510101,0),))}
    d,after,e=dream_entry(s,r,(10510403,3),5,5)
    assert d==(3,1) and after[1051][0]==1 and e['complete'] and r[1051][0]==4
    assert dream_basic_gain(d,10510102,5)==2
    assert dream_basic_gain(d,10510502,5)==0
    for state,cost in [((1,0),0),((0,0),5)]:
        d,after,e=dream_entry(state,r,(10510403,cost),5,5)
        assert d==state and after==r and not e['complete']


def go(p,slots,extra=()):
    ids=set(range(1,len(slots)+1))|{210,211,201,202,203}|set(extra)
    return model(run(p,{i:state(10000,30) for i in (1,2,3)},[condition(i,attack=100) for i in sorted(ids)],slots=slots,ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))


def test_repeated_entry_and_same_turn_not_double_charged():
    p,sid,ult,g,c=scenario(points=4)
    p['units'][0]['skills'].append(rule(10520101))
    # A second ally acts in the entry turn, so the boundary must not run twice.
    g["allies"]["units"][0]["budget"]=0
    from test_combat_acid_action_matrix_support import P
    c['casts'].append(dict(turn=5,skill_id=10510403,point_cost=2))
    slots=[(1,sid,1),(2,ult,3),(2,P,3),(3,10510102,3),(5,10520101,3),(6,10510102,3)]
    m=go(p,slots); assert m['complete']; a=m['paths'][0]['actions']
    assert [x['preceding_mechty_dream_cast']['turn'] for x in a if 'preceding_mechty_dream_cast' in x]==[2,5]
    assert m['paths'][0]['projected_resources'][1051]['points']==5


def test_rank_five_walk_can_reach_beyond_base_budget():
    for rank in (4,5):
        p,sid,ult,g,c=scenario(rank)
        g['allies']['units'][-1]['tile']=[11,3]
        # First cast is in range, later basic needs extra movement.
        for row,t in zip(g['target_tiles'],((4,3),(4,2),(3,5))): row['tile']=list(t)
        m=go(p,[(1,sid,1),(2,ult,3),(3,10510102,3)])
        assert m['complete']==(rank==5)
        if rank==5: assert m['paths'][0]['actions'][-1]['movement']['cost']==2


def test_active_checkpoint_without_entry():
    p,sid,ult,g=setup(5); cycle(p,remaining=3,casts=[]); basic(p,g,10510102)
    m=go(p,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete']; a=m['paths'][0]['actions'][-1]
    assert a['mechty_dream']['nominal_basic_point_gain']==2
    assert a['movement']['budget']==2


def test_turn_gain_can_fund_entry():
    p,sid,ult,g,c=scenario(points=0)
    p['units'][-1]['turn_gain']=1
    m=go(p,[(1,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']; e=m['paths'][0]['actions'][1]['preceding_mechty_dream_cast']
    assert e['points_before']==1 and e['points_after']==0
