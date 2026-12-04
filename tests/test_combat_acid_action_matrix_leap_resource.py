"""Explicit primary-only leap support and nominal Klukai counter in dynamic policy."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_acid_action_matrix_support import policy as old_policy, execute as old_execute, support_rule, SLOTS as OLD_SLOTS, P
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_order_policy import B, selected, effect
from test_combat_acid_action_matrix_skill_policy import ULT as OLD_ULT, PRECISION, rec
from test_combat_acid_vitals import state


ULT=10520401
SLOTS=tuple((t,ULT if sid==OLD_ULT else sid,tid) for t,sid,tid in OLD_SLOTS)

def policy(*args,**kwargs):
    p=old_policy(*args,**kwargs)
    p['units'][0]['skills'][0]['skill_id']=ULT
    return p

def execute(p,rows=None,states=None,slots=SLOTS,**kwargs):
    return old_execute(p,rows,states,slots=slots,**kwargs)

def leap_policy(used=2, rank=0, reorder=False, sources=(1,)):
    p = policy(rank=rank,used=used,reorder=reorder,rules=[support_rule(i,200+i) for i in sources])
    cfg = p['peritya_support']
    del cfg['assume_no_leap']
    cfg['assume_leap_primary_only'] = True
    for r in cfg['rules']:
        r['leap_case_id'] = r['case_id']+20
    return p


def klukai(p, rank=0, counter=0, key=False):
    p['klukai_resource'] = dict(rank=rank,initial_counter=counter,support_key=key,
        assume_no_single_enemy_turn_key=True,assume_no_extra_acid_damage=True)
    return p


def rows(*ids):
    return [condition(i,attack=100) for i in ids]


@pytest.mark.parametrize('used,rank,expected,sid,stability',[(0,0,201,102108011,1),(1,5,201,102108011,1),(2,0,221,102109081,2),(5,6,221,102109081,2),(6,6,201,102108031,1),(8,6,221,102109081,2)])
def test_leap_occurrence(used,rank,expected,sid,stability):
    p=leap_policy(used,rank)
    before=deepcopy(p)
    r=execute(p,rows(1,2,3,expected)); m=model(r)
    assert m['complete'] and p==before
    a=m['paths'][0]['actions'][0]
    assert a['peritya_support']['case_id']==expected
    assert a['hits'][1]['skill_id']==sid and a['hits'][1]['nominal_stability_argument']==stability
    assert a['peritya_support']['used_after']==used+1
    assert r['skill_policy']['peritya_support']['leap_primary_only_assumed']
    assert not r['skill_policy']['peritya_support']['no_leap_assumed']


def test_leap_missing_selected_operands_blocks_but_unused_normal_not_needed():
    p=leap_policy()
    assert not model(execute(p,rows(1,2,3,201)))['complete']
    assert model(execute(p,rows(1,2,3,221)))['complete']


def test_leap_cap_skips_both_operands():
    m=model(execute(leap_policy(used=6),rows(1,2,3)))
    assert m['complete'] and m['paths'][0]['actions'][0]['peritya_support']['reason']=='nominal_turn_cap'


def test_leap_resets_next_turn():
    p=leap_policy(sources=(1,4)); p['units'][0]['skills'][0]['cost']=0
    m=model(execute(p,rows(1,2,3,4,221,204),slots=(*SLOTS,(2,ULT,1))))
    assert m['complete']
    a=m['paths'][0]['actions']
    assert a[0]['hits'][1]['skill_id']==102109081 and a[-1]['hits'][1]['skill_id']==102108011
    assert a[-1]['peritya_support']['used_before']==0


def test_leap_branch_skips_direct_death_and_preserves_third_support():
    p=leap_policy(sources=(1,2))
    r=[condition(1,attack=100,critical=None,rate=25),*rows(2,3,221,222,202)]
    m=model(execute(p,r,{1:state(125,0),2:state(1000,0)},slots=((1,ULT,1),(1,B,2),(1,P,2))))
    assert m['complete']
    normal,crit=m['paths']
    assert [x['probability'] for x in (normal,crit)]==['3/4','1/4']
    assert normal['actions'][1]['hits'][1]['case_id']==202
    assert crit['actions'][1]['hits'][1]['case_id']==222


@pytest.mark.parametrize('rank,expected',[(0,1),(1,1),(2,2)])
def test_counter_threshold_reduces_ultimate_cooldown(rank,expected):
    p=klukai(policy(reorder=False),rank=rank,counter=2)
    p['units'][0]['skills'][0]['cooldown']=5
    m=model(execute(p))
    assert m['complete']
    first=m['paths'][0]['actions'][0]['klukai_resource']
    assert first['counter_after']==0
    assert first['events']==[dict(cause='own_active_damage',gain=1,counter_before=2,counter_after=0,
        cooldown_before=5,cooldown_after=5-expected,thresholds=1,extra_acid_grant_candidate=rank>=2)]
    assert m['paths'][0]['projected_klukai_counter']==2


@pytest.mark.parametrize('leap,key,causes',[(False,False,['own_active_damage']),(False,True,['own_active_damage','ally_support_key']),
    (True,False,['own_active_damage','ally_acid_support_damage']),(True,True,['own_active_damage','ally_acid_support_damage','ally_support_key'])])
def test_support_counter_source_separation(leap,key,causes):
    p=klukai(leap_policy() if leap else policy(reorder=False),counter=0,key=key)
    p['units'][0]['skills'][0]['cooldown']=5
    m=model(execute(p,rows(1,2,3,221 if leap else 201)))
    assert m['complete']
    first=m['paths'][0]['actions'][0]['klukai_resource']
    assert [e['cause'] for e in first['events']]==causes
    assert first['counter_after']==len(causes)%3
    assert first['events'][-1]['cooldown_after']==5-len(causes)//3


def test_counter_unlocks_ordered_ultimate():
    p=klukai(policy(reorder=True),rank=2,counter=2)
    p['units'][0]['skills'][0]['initial_cooldown']=2
    m=model(execute(p))
    assert m['complete'] and selected(m)[0]==2
    assert rec(m,1)['resources_before'][1052]['cooldowns'][ULT]==0


def test_counter_zero_damage_does_not_gain():
    p=klukai(policy(reorder=False),counter=2)
    m=model(execute(p,[condition(1,attack=1,defense=1000),*rows(2,3)]))
    assert m['complete']
    first=m['paths'][0]['actions'][0]['klukai_resource']
    assert first['events']==[] and first['counter_after']==2


def test_counter_persists_across_turns():
    p=klukai(policy(reorder=False),counter=1)
    p['units'][0]['skills'][0]['cost']=0
    m=model(execute(p,rows(1,2,3,4,201),slots=(*SLOTS,(2,ULT,1))))
    assert m['complete']
    assert m['paths'][0]['actions'][-1]['klukai_resource']['counter_before']==1
    assert m['paths'][0]['projected_klukai_counter']==2


@pytest.mark.parametrize('mutate',[
    lambda p:p['peritya_support'].update(assume_leap_primary_only=False),
    lambda p:p['peritya_support'].update(assume_no_leap=True),
    lambda p:p['peritya_support']['rules'][0].update(leap_case_id=201),
    lambda p:p['peritya_support']['rules'][0].update(leap_case_id=2),
    lambda p:p['klukai_resource'].update(initial_counter=3),
    lambda p:p['klukai_resource'].update(rank=3),
    lambda p:p['klukai_resource'].update(support_key=1),
    lambda p:p['klukai_resource'].update(assume_no_extra_acid_damage=False),
    lambda p:p['klukai_resource'].update(assume_no_single_enemy_turn_key=False),
    lambda p:p.update(resource_effects=[dict(effect(reduction=1),cooldown_skill_id=ULT)]),
])
def test_invalid_config(mutate):
    p=klukai(leap_policy()); mutate(p)
    with pytest.raises(ValueError): execute(p,rows(1,2,3,221))


def test_leap_and_counter_roster_validation():
    from gfl2tool.services.doll_combat.acid_matrix_skill_policy import configure_skill_policy
    from test_combat_acid_action_matrix_stability import _hit
    p=klukai(leap_policy(),key=True)
    refs={i:dict(_hit(sid,cid=i,action=i+1,tid=tid),turn=turn) for i,(turn,sid,tid) in enumerate(SLOTS,1)}
    paths={1:[(dict(turn=t,action_index=i+1,doll_id=sid//10000,skill_id=sid,kind='primary'),[refs[i]]) for i,(t,sid,_) in enumerate(SLOTS,1)]}
    roster={u['doll_id']:dict(rank=0,skills=u['skills'],loadout={'other_key_ids':[]}) for u in p['units']}
    roster[1021]['loadout']['other_key_ids']=[921021]
    roster[1052]['loadout']['other_key_ids']=[205204]
    cfg,_=configure_skill_policy(p,paths,refs,{1:state(1000,0)},(1,1),set(refs),roster)
    assert cfg['support']['leap'] and cfg['klukai']['support_key']
    for did,keys in [(1021,[]),(1052,[]),(1052,[205201,205204])]:
        invalid=deepcopy(roster); invalid[did]['loadout']['other_key_ids']=keys
        with pytest.raises(ValueError): configure_skill_policy(p,paths,refs,{1:state(1000,0)},(1,1),set(refs),invalid)


def test_counter_different_critical_paths_do_not_share_state():
    p=klukai(leap_policy(sources=(1,2)),counter=0,key=True)
    r=[condition(1,attack=100,critical=None,rate=25),*rows(2,3,221,222,202)]
    m=model(execute(p,r,{1:state(125,0),2:state(1000,0)},slots=((1,ULT,1),(1,B,2),(1,P,2))))
    assert m['complete']
    normal,crit=m['paths']
    # Normal: own + leap acid + support key; ally acid + ordinary support key; ally acid.
    # Critical: own; ally acid + leap acid + support key; ally acid.
    assert normal['projected_klukai_counter']==0
    assert crit['projected_klukai_counter']==2
    assert Fraction(normal['probability'])+Fraction(crit['probability'])==1


@pytest.mark.parametrize('rank,sid',[(3,10520402),(5,10520402),(6,10520403)])
def test_counter_high_rank_ultimate_catalog(rank,sid):
    p=klukai(policy(reorder=False),rank=rank,counter=2)
    p['units'][0]['skills'][0].update(skill_id=sid,cooldown=5)
    m=model(execute(p,slots=tuple((t,sid if s==ULT else s,tid) for t,s,tid in SLOTS)))
    assert m['complete']
    assert m['paths'][0]['actions'][0]['klukai_resource']['events'][0]['cooldown_after']==3


def test_random_counter_independent_threshold_oracle():
    from random import Random
    rng=Random(374)
    for _ in range(30):
        rank=rng.randrange(3); initial=rng.randrange(3); cd=rng.randrange(7)
        used=rng.randrange(6); key=bool(rng.randrange(2))
        p=klukai(leap_policy(used=used,sources=(1,2)),rank=rank,counter=initial,key=key)
        p['units'][0]['skills'][0]['cooldown']=cd
        m=model(execute(p,rows(1,2,3,201,202,221,222)))
        assert m['complete']
        counter=initial; cooldown=cd
        for a in m['paths'][0]['actions']:
            gains=1  # all three direct casts are positive acid damage
            if a['peritya_support']['fired']:
                used+=1
                gains+=int(used%3==0)+int(key)
            for _ in range(gains):
                counter+=1
                if counter==3:
                    counter=0; cooldown=max(0,cooldown-(2 if rank>=2 else 1))
            assert a['klukai_resource']['counter_after']==counter
        assert m['paths'][0]['projected_klukai_counter']==counter
        assert m['paths'][0]['projected_resources'][1052]['cooldowns'][ULT]==cooldown
