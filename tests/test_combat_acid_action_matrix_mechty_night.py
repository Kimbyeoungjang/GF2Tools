"""Scheduled recovery, same-turn followup, and key 205104 terrain."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_area import setup
from test_combat_acid_action_matrix_mechty_dream import dream, basic, multi_turn
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_mechty_keys import keys
from gfl2tool.services.doll_combat.mechty_night import night_tick


def prepare(rank=3,remaining=3,key=False,cost=1):
    p,sid,ult,g=setup(rank)
    d=dream(p,remaining)
    basic(p,g,10510102)
    if key:
        keys(p,[205104]); enable_tiles(d)
    p['units'][-1]['initial_points']=3
    n=d['night']=dict(casts=[dict(turn=2,skill_id=(10510702 if rank>=3 else 10510701)+10*int(key),point_cost=cost)],
        initial_vitals=[dict(doll_id=i,max_hp=1001 if i==1051 else 1000,hp=500 if i==1051 else 100 if i==1021 else 300,stability_cap=10,stability=2) for i in (1051,1052,1021)],
        initial_self_debuff_ids=[1,2],cooldown=3,initial_cooldown=0,assume_floor_healing=True,
        assume_lowest_absolute_hp_other_ally=True,assume_no_incoming_damage=True,assume_cast_before_turn_actions_no_movement=True,
        assume_round_tick=True,assume_all_self_debuffs_removable=True)
    return p,sid,ult,g,n


@pytest.mark.parametrize('rank',[0,2,3,4,6])
def test_recovery_followup(rank):
    p,sid,ult,g,n=prepare(rank); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]; a=path['actions'][-1]; e=a['preceding_mechty_night_cast']
    assert e['extra_action_granted'] and e['reserved_followup'] and e['points_after']==2
    assert e['removed_self_debuff_ids']==[1,2]
    v=path['projected_mechty_night']
    assert v['vitals'][1051]['hp']==(800 if rank>=3 else 500)
    assert v['vitals'][1051]['stability']==8
    assert v['vitals'][1021]['hp']==(250 if rank>=3 else 100)
    assert v['vitals'][1021]['stability']==(5 if rank>=3 else 2)
    assert v['sweet_sleep_stacks']==(2 if rank>=3 else 1)
    assert not v['self_debuff_ids'] and v['cooldown']==3
    assert path['projected_resources'][1051]['points']==2


def test_tiles_nearest_and_expiry():
    p,sid,ult,g,n=prepare(key=True)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete']; path=m['paths'][0]; e=path['actions'][-1]['preceding_mechty_night_cast']
    assert e['nearest_target_id']==1
    assert len(e['acid_tiles']['created_or_refreshed'])==13
    assert path['projected_mechty_acid_tiles']==e['acid_tiles']['after']


def test_capped_heals():
    p,sid,ult,g,n=prepare()
    for row in n['initial_vitals']:
        row['hp']=row['max_hp']-1; row['stability']=9
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete']; e=m['paths'][0]['actions'][-1]['preceding_mechty_night_cast']
    assert [h['applied_hp'] for h in e['heals']]==[1,1]
    assert [h['applied_stability'] for h in e['heals']]==[1,1]
    assert e['ally_heal_target']==1021


def test_no_dream_blocks_followup():
    p,sid,ult,g,n=prepare(remaining=1)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert not m['complete']


def test_insufficient_points():
    p,sid,ult,g,n=prepare(cost=4)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert not m['complete']


@pytest.mark.parametrize('bad',['key','skill','duplicate','vitals','dead','flag','turn','debuff','cooldown'])
def test_invalid_config(bad):
    p,sid,ult,g,n=prepare()
    if bad=='key': keys(p,[205104]); n['casts'][0]['skill_id']+=10
    if bad=='skill': n['casts'][0]['skill_id']=10510701
    if bad=='duplicate': n['casts']*=2
    if bad=='vitals': n['initial_vitals'].pop()
    if bad=='dead': n['initial_vitals'][0]['hp']=0
    if bad=='flag': n['assume_no_incoming_damage']=False
    if bad=='turn': n['casts'][0]['turn']=3
    if bad=='debuff': n['initial_self_debuff_ids']=[1,1]
    if bad=='cooldown': n['initial_cooldown']=4
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])


def test_tick_cooldown_and_stacks():
    v=((1051,(100,50,10,2)),); s=(v,(1,),3,2,2)
    assert night_tick(s,1,1)==(v,(1,),2,2,1)
    assert night_tick(s,3,1)==(v,(1,),0,0,0)


def add_klukai_basic(p):
    from test_combat_acid_action_matrix_skill_policy import rule
    p['units'][0]['skills'].append(rule(10520101))


def test_outside_dream_recovery_without_attack():
    p,sid,ult,g,n=prepare(remaining=1,key=True); add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10520101,3)])
    assert m['complete']; path=m['paths'][0]; e=path['actions'][-1]['preceding_mechty_night_cast']
    assert not e['extra_action_granted'] and not e['reserved_followup']
    assert e['after']['sweet_sleep_stacks']==0 and len(e['acid_tiles']['created_or_refreshed'])==13


def test_repeated_night_cooldown_and_tile_lifecycle():
    p,sid,ult,g,n=prepare(key=True); add_klukai_basic(p)
    n['casts'].append(dict(turn=5,skill_id=10510712,point_cost=1))
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3),(5,10520101,3)])
    assert m['complete']; path=m['paths'][0]; e=path['actions'][-1]['preceding_mechty_night_cast']
    assert e['before']['cooldown']==0 and e['before']['sweet_sleep_stacks']==0
    assert e['acid_tiles']['before']==[] and e['removed_self_debuff_ids']==[]
    assert path['projected_resources'][1051]['points']==1
    assert path['projected_mechty_night']['vitals'][1051]['hp']==1001


def test_active_cooldown_rejects_cast():
    p,sid,ult,g,n=prepare(); n['initial_cooldown']=3
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert not m['complete']


def test_repeated_night_before_cooldown():
    p,sid,ult,g,n=prepare(); add_klukai_basic(p)
    n['casts'].append(dict(turn=3,skill_id=10510702,point_cost=0))
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3),(3,10520101,3)])
    assert not m['complete']


def test_no_double_charge_in_same_turn():
    p,sid,ult,g,n=prepare(); add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3),(2,10520101,3)])
    assert m['complete']; path=m['paths'][0]
    assert sum('preceding_mechty_night_cast' in a for a in path['actions'])==1
    assert path['projected_resources'][1051]['points']==2


def test_night_and_dream_reservations_cannot_overlap():
    p,sid,ult,g,n=prepare(remaining=0); add_klukai_basic(p)
    p['mechty_area']['dream_state']['cycle']=dict(casts=[dict(turn=2,skill_id=10510402,point_cost=0)],
        assume_cast_before_other_actions=True,assume_no_movement_on_dream_cast=True,assume_basic_rule_excludes_dream_gain=True,assume_dream_movement_per_primary=True)
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10520101,3)])
