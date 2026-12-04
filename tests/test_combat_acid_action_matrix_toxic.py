"""Opt-in toxic durations, ordered action-end grant and nominal area tick ledger."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from gfl2tool.services.doll_combat.acid_matrix_lifecycle import advance_combined_lifecycle
from test_combat_acid_action_matrix_lifecycle import lifecycle, event
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_action_matrix_leap_resource import policy, ULT, B, rows
from test_combat_acid_action_matrix_branch import chain
from test_combat_acid_action_matrix_dynamic import config, condition, model
from test_combat_acid_action_matrix_stability import _hit
from test_combat_acid_action_matrix_retarget import share
from test_combat_acid_vitals import state


def tick(turn,tid,bid,order='grant_first',targets=None):
    e=dict(event(turn,tid,bid,1000),tick_order=order)
    if targets is not None:
        e['tick_target_ids']=list(targets)
    return e


def combined(initial=((1,1),),acid=(),boundaries=(),rank=2,reorder=False):
    p=lifecycle(policy(reorder=reorder),initial=acid,boundaries=boundaries)
    del p['peritya_support']
    p['units'] = [u for u in p['units'] if u['doll_id']!=1021]
    p['klukai_resource']['rank']=rank
    p['units'][0]['skills'][0]['skill_id']=ULT if rank<3 else 10520402 if rank<6 else 10520403
    p['klukai_resource']['strong_acid']['toxic_lifecycle']=dict(initial_durations=[dict(target_id=i,duration=d) for i,d in initial],
        assume_static_distances=True,assume_death_spread_refresh=True,assume_no_other_toxic_changes=True)
    return p


def run(p,st=None,rr=None,slots=None,ch=None,rank=None):
    rank=p['klukai_resource']['rank'] if rank is None else rank
    sid=p['units'][0]['skills'][0]['skill_id']
    slots=slots if slots is not None else ((1,B,3),(2,sid,3))
    actions,refs=[],[]
    indices={1:1}
    for cid,(turn,skill,tid) in enumerate(slots,1):
        idx=indices.get(turn,0)+1; indices[turn]=idx
        actions.append(dict(turn=turn,action_index=idx,doll_id=skill//10000,skill_id=skill,kind='primary'))
        refs.append(dict(_hit(skill,cid=cid,action=idx,tid=tid),turn=turn))
    if ch is None:
        ch=chain(active=tuple(r['target_id'] for r in p['klukai_resource']['strong_acid']['toxic_lifecycle']['initial_durations']),damages=())
    cfg=config(rr if rr is not None else rows(*range(1,len(slots)+1)),critical_branching=share(),skill_policy=p,
        assume_no_death_effects=False,death_chain=ch)
    return compile_dynamic_preview(cfg,st if st is not None else states(),[dict(pair_id=1)],{1:refs},checkpoint=(1,1),
        future_actions={1:actions},compare_intermediate=False,chain_rank=rank)


@pytest.mark.parametrize('order,basis,stacks',[('grant_first','480',4),('tick_first','360',3)])
def test_tick_order_spread_and_nominal_area(order,basis,stacks):
    p=combined(acid=((1,3,1),),boundaries=[tick(2,1,1,order,targets=(1,2)),tick(2,2,1,targets=(2,3))])
    before=deepcopy(p)
    r=run(p); m=model(r); path=m['paths'][0]; es=path['actions'][-1]['strong_acid']['preceding_boundaries']
    assert m['complete'] and p==before and not r['damage_scoring']
    assert es[0]['tick_stacks']==stacks and es[0]['nominal_tick_basis']==basis
    assert es[0]['stacks_after']==4 and es[0]['duration_after']==2
    assert es[0]['toxic_spread_target_ids']==[2] and es[1]['toxic_spread_target_ids']==[3]
    assert path['projected_toxic_durations']=={1:1,2:2,3:2}
    assert m['strong_acid_area_basis_expectation_by_target']=={1:basis,2:str(Fraction(basis)+120),3:'120'}
    assert m['strong_acid_nominal_tick_basis_expectation']==str(Fraction(basis)+120)
    assert path['effective_hp_loss']==230


@pytest.mark.parametrize('rank,spreads',[(2,[]),(4,[]),(5,[2]),(6,[2])])
def test_rank_radius_and_active_not_refreshed(rank,spreads):
    p=combined(initial=((1,1),(3,1)),boundaries=[tick(2,1,1)],rank=rank)
    m=model(run(p,ch=chain(active=(1,3),distance=4,damages=())))
    path=m['paths'][0]; e=path['actions'][-1]['strong_acid']['preceding_boundaries'][0]
    assert e['toxic_spread_target_ids']==spreads and path['projected_toxic_durations'][3]==1
    assert m['strong_acid_area_basis_expectation_by_target'] is None


def test_expiration_prevents_spread_and_tick_first_new_grant():
    p=combined(initial=((1,1),(2,2)),boundaries=[event(2,1,1),tick(2,1,1),tick(2,2,1,'tick_first',targets=(2,)),event(2,2,1)])
    m=model(run(p)); es=m['paths'][0]['actions'][-1]['strong_acid']['preceding_boundaries']
    assert not es[1]['toxic_action_grant'] and es[1]['nominal_tick_basis'] is None
    assert es[2]['toxic_action_grant'] and es[2]['nominal_tick_basis'] is None
    assert es[2]['toxic_spread_target_ids']==[1,3]
    assert m['paths'][0]['projected_toxic_durations']=={1:2,2:1,3:2}
    assert m['strong_acid_area_basis_expectation_by_target']=={}


def test_spread_feeds_later_death_chain_and_refreshes_existing_toxic():
    p=combined(initial=((1,1),(3,1)),boundaries=[tick(2,1,1,targets=(1,2))])
    st=states(); st[2]=state(100,0)
    r=run(p,st,slots=((1,B,3),(2,ULT,2)),ch=chain(active=(1,3),damages=((2,1,20),(2,3,30))))
    m=model(r); path=m['paths'][0]
    assert m['complete'] and path['death_chains'][0]['bursts'][0]['origin']==2
    assert path['projected_toxic_durations']=={1:2,3:2}
    assert path['effective_hp_loss']==280
    assert 2 not in path['projected_strong_acid_stacks']


def test_critical_death_branch_and_area_expectation():
    p=combined(initial=((1,1),),boundaries=[tick(2,1,1,targets=(1,2))])
    st=states(); st[1]=state(150,0)
    rr=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=100)]
    # B deals 130 normally, 195 critically; crit death spreads before the boundary.
    m=model(run(p,st,rr,slots=((1,B,1),(2,ULT,3)),ch=chain(active=(1,),damages=((1,2,0),))))
    assert m['complete'] and len(m['paths'])==2
    normal,crit=m['paths']
    assert normal['projected_toxic_durations']=={1:1,2:2} and crit['projected_toxic_durations']=={2:2}
    assert m['strong_acid_area_basis_expectation_by_target']=={1:'90',2:'90'}
    assert m['strong_acid_nominal_tick_basis_expectation']=='90'


@pytest.mark.parametrize('mutate',[lambda c:c['toxic_lifecycle'].update(assume_static_distances=False),
    lambda c:c['toxic_lifecycle']['initial_durations'][0].update(duration=True),
    lambda c:c['toxic_lifecycle']['initial_durations'].append(dict(target_id=1,duration=2)),
    lambda c:c['boundaries'][0].update(tick_order='auto'),
    lambda c:c['boundaries'][0].update(tick_target_ids=[1,1]),
    lambda c:c['boundaries'][0].update(tick_target_ids=[999]),
    lambda c:c['boundaries'][0].update(tick_target_ids=[True])])
def test_reject_invalid(mutate):
    p=combined(boundaries=[tick(2,1,1)]); mutate(p['klukai_resource']['strong_acid'])
    with pytest.raises(ValueError): run(p)


def test_chain_rank_and_roster_must_agree():
    p=combined(boundaries=[tick(2,1,1)])
    with pytest.raises(ValueError): run(p,rank=3)
    with pytest.raises(ValueError): run(p,ch=chain(active=(2,),damages=()))


def test_random_boundary_state_oracle():
    rng=Random(377); st=states(); ch=chain(damages=()); geo={(1,2):3,(1,3):6,(2,3):3}
    for _ in range(100):
        acid={i:(rng.randint(1,15),rng.randint(1,2)) for i in st if rng.randrange(2)}
        toxic={i:rng.randint(1,2) for i in st if rng.randrange(2)}
        expected,active=deepcopy((acid,toxic)); es=[]; total=Fraction(0)
        for bid in range(1,21):
            i=rng.randint(1,3); order=rng.choice(['tick_first','grant_first',None])
            es.append(event(2,i,bid) if order is None else tick(2,i,bid,order))
            if order is None:
                if i in expected:
                    n,d=expected.pop(i)
                    if d>1: expected[i]=(n,d-1)
                if i in active:
                    d=active.pop(i)
                    if d>1: active[i]=d-1
                continue
            n=expected.get(i,(0,0))[0]
            total+=120*(min(15,n+1) if i in active and order=='grant_first' else n)
            if i in active:
                expected[i]=(min(15,n+1),2)
                for j in st:
                    if j!=i and geo[tuple(sorted((i,j)))]<=3 and j not in active: active[j]=2
        a,t,receipts=advance_combined_lifecycle(dict(boundaries=es,cap=15,nominal_duration=2),acid,tuple(toxic.items()),st,1,2,ch,2)
        assert a==expected and dict(t)==active
        assert sum((Fraction(e['nominal_tick_basis']) for e in receipts if e['nominal_tick_basis'] is not None),Fraction(0))==total


def test_reordered_boundary_once_and_input_independence():
    p=combined(boundaries=[tick(2,1,1,targets=(1,2))],reorder=True)
    rr=rows(1,2,3); st=states(); before=deepcopy((p,rr,st))
    m=model(run(p,st,rr,slots=((1,B,3),(2,ULT,3),(2,B,3))))
    assert m['complete'] and (p,rr,st)==before
    assert sum(len(a['strong_acid']['preceding_boundaries']) for a in m['paths'][0]['actions'])==1
    assert m['strong_acid_area_basis_expectation_by_target']=={1:'120',2:'120'}


def test_dead_area_target_excluded_even_if_declared():
    p=combined(boundaries=[tick(2,1,1,targets=(1,2,3))])
    st=states(); st[2]=state(100,0)
    m=model(run(p,st,slots=((1,B,2),(2,ULT,3))))
    assert m['complete'] and m['strong_acid_area_basis_expectation_by_target']=={1:'120',3:'120'}
    assert m['paths'][0]['projected_toxic_durations']=={1:1}


def test_incomplete_future_blocks_area_expectation():
    p=combined(boundaries=[tick(2,1,1,targets=(1,2))])
    m=model(run(p,rr=rows(1)))
    assert not m['complete'] and m['strong_acid_area_basis_expectation_by_target'] is None
    assert m['strong_acid_nominal_tick_basis_expectation'] is None


def test_expired_toxic_cannot_trigger_death_burst():
    p=combined(boundaries=[event(2,1,1)])
    st=states(); st[1]=state(100,0)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,1))))
    assert m['complete'] and m['paths'][0]['death_chains'][0]['bursts']==[]
    assert m['paths'][0]['projected_toxic_durations']=={}
