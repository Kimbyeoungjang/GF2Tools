"""Dream critical probability and separate terrain lifecycle (not terrain damage)."""
from copy import deepcopy
from fractions import Fraction
from random import Random
import pytest
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import dream, basic, multi_turn
from test_combat_acid_action_matrix_mechty_cycle import cycle
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_area import acid_tile_cast, acid_tile_tick


def enable_crit(d):
    d['critical_bonus']=dict(assume_operands_exclude_dream_crit=True,assume_additive_cap_100=True)


def enable_tiles(d,initial=()):
    d['acid_tiles']=dict(initial=[dict(tile=list(t),remaining=n) for t,n in initial],
        assume_manhattan_radius=True,assume_round_tick=True,assume_refresh=True,assume_exclude_blocked_tiles=True)
    return d['acid_tiles']


def fight(p,slots,rate=0,critical=None):
    ids=set(range(1,len(slots)+1))|{210,211,201,202,203}
    rows=[condition(i,attack=100,rate=rate if i==len(slots) else 0,critical=critical if i==len(slots) else False) for i in sorted(ids)]
    return model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=slots,
        ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))


@pytest.mark.parametrize('rank,rate,expected',[(0,0,0),(1,0,30),(3,25,55),(4,70,100),(6,95,100)])
def test_critical_branch_probability(rank,rate,expected):
    p,sid,ult,g=setup(rank); d=dream(p); enable_crit(d); basic(p,g,10510102); saved=deepcopy(p)
    m=fight(p,[(1,sid,1),(1,ult,3),(2,10510102,3)],rate)
    assert m['complete'] and p==saved
    weights=sum(Fraction(x['probability']) for x in m['paths'] if x['actions'][-1]['hits'][0]['assumed_critical'])
    assert weights==Fraction(expected,100)
    for path in m['paths']:
        hit=path['actions'][-1]['hits'][0]
        assert hit['predicted_damage']==(160 if rank>=4 else 80)*(Fraction(3,2) if hit['assumed_critical'] else 1)
        if rank:
            assert hit['target_modifier_hypothesis']['effective_crit_rate_percent']==str(expected)


def test_normal_basic_no_bonus_after_expiry():
    p,sid,ult,g=setup(6); d=dream(p,remaining=1); enable_crit(d); basic(p,g,10510101)
    m=fight(p,[(1,sid,1),(1,ult,3),(2,10510101,3)],rate=20)
    assert m['complete']
    assert sum(Fraction(x['probability']) for x in m['paths'] if x['actions'][-1]['hits'][0]['assumed_critical'])==Fraction(1,5)


def test_reject_fixed_outcome_with_automatic_bonus():
    p,sid,ult,g=setup(1); enable_crit(dream(p)); basic(p,g,10510102)
    with pytest.raises(ValueError,match='critical=null'):
        fight(p,[(1,sid,1),(1,ult,3),(2,10510102,3)],critical=False)


@pytest.mark.parametrize('rank,remaining',[(0,3),(4,3),(6,0)])
def test_tiles_only_during_dream(rank,remaining):
    p,sid,ult,g=setup(rank); enable_tiles(dream(p,remaining)); saved=deepcopy(p)
    m=execute(p,sid,ult); assert m['complete'] and p==saved
    path=m['paths'][0]; a=path['actions'][0]
    if remaining:
        tiles=a['mechty_acid_tiles']; assert tiles['created_or_refreshed']==[[2,4],[3,3],[3,4],[3,5],[4,4]]
        assert tiles['damage_mode']=='not_modeled'
        assert path['projected_mechty_acid_tiles']==tiles['after']
        assert all(t['remaining']==2 for t in tiles['after'])
    else:
        assert 'mechty_acid_tiles' not in a and path['projected_mechty_acid_tiles']==[]


@pytest.mark.parametrize('turn,remaining',[(2,1),(3,0),(5,0)])
def test_tile_expiry_across_turns(turn,remaining):
    p,sid,ult,g=setup(4); enable_tiles(dream(p)); b=10510102 if turn<4 else 10510101; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(turn,b,3)])
    assert m['complete']; tiles=m['paths'][0]['projected_mechty_acid_tiles']
    assert len(tiles)==(5 if remaining else 0) and all(t['remaining']==remaining for t in tiles)


def test_refresh_initial_and_keep_unrelated_tile():
    p,sid,ult,g=setup(); enable_tiles(dream(p),[((3,4),1),((0,0),1)])
    m=execute(p,sid,ult); assert m['complete']
    tiles={tuple(t['tile']):t['remaining'] for t in m['paths'][0]['projected_mechty_acid_tiles']}
    assert tiles[(3,4)]==2 and tiles[(0,0)]==1 and len(tiles)==6


def test_edge_blocked_and_random_reference():
    rng=Random(409)
    for _ in range(200):
        w,h=rng.randint(1,10),rng.randint(1,10)
        center=(rng.randrange(w),rng.randrange(h))
        blocked={(x,y) for x in range(w) for y in range(h) if (x,y)!=center and rng.random()<.25}
        initial=tuple(sorted(((x,y),1) for x in range(w) for y in range(h) if (x,y) not in blocked and rng.random()<.25))
        result,receipt=acid_tile_cast(initial,center,dict(board_size=(w,h),blocked_tiles=blocked))
        expected=dict(initial)
        expected.update({(x,y):2 for x in range(w) for y in range(h) if abs(x-center[0])+abs(y-center[1])<=1 and (x,y) not in blocked})
        assert dict(result)==expected
        assert dict(acid_tile_tick(result,1))=={t:n-1 for t,n in expected.items() if n>1}
        assert acid_tile_tick(result,2)==()


@pytest.mark.parametrize('bad',['duplicate','bounds','duration','bool','blocked','flag','crit_flag'])
def test_invalid_input(bad):
    p,sid,ult,g=setup(); d=dream(p); t=enable_tiles(d,[((0,0),1)]); enable_crit(d)
    if bad=='duplicate': t['initial']*=2
    elif bad=='bounds': t['initial'][0]['tile']=[-1,0]
    elif bad=='duration': t['initial'][0]['remaining']=3
    elif bad=='bool': t['initial'][0]['remaining']=True
    elif bad=='blocked': g['blocked_tiles'].append([0,0])
    elif bad=='flag': t['assume_refresh']=False
    else: d['critical_bonus']['assume_additive_cap_100']=False
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_scheduled_entry_preserves_tile_ledger():
    p,sid,ult,g=setup(5); cycle(p,remaining=0,cost=0); d=p['mechty_area']['dream_state']; enable_tiles(d,[((0,0),2)]); enable_crit(d); basic(p,g,10510102)
    m=fight(p,[(1,sid,1),(2,ult,3),(3,10510102,3)],rate=0)
    assert m['complete']
    assert all(x['projected_mechty_acid_tiles']==[] for x in m['paths'])
    assert sum(Fraction(x['probability']) for x in m['paths'] if x['actions'][-1]['hits'][0]['assumed_critical'])==Fraction(3,10)
