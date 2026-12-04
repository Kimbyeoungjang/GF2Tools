"""Confirmed stack, duration, replacement and rank-bound removal regression tests."""
from collections import defaultdict
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.active_buffs import replay_team_buffs, removal_reference
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.buff_receipts import _root
from test_active_buffs import observe, run
from test_buff_damage import event, hit, run as damage_run, MEMBERS
from test_team_sequence import turn, regular, run as sequence_run
from test_combat_dummy_validation import fixture
from test_combat_dummy_state_validation import compare, obs
REV='1216453'
def batch(n, *rows):
    return dict(event='confirmed_duration_batch', occurrence=n, buffs=[dict(recipient_id=u,buff_id=b,remaining_before=p,elapsed=e) for u,b,p,e in rows])
def delta(n,recipient,bid,before,change):
    return dict(event='observe_stack_delta',occurrence=n,recipient_id=recipient,buff_id=bid,stacks_before=before,delta=change)
def team(events,members=MEMBERS):
    return replay_team_buffs(revision=REV,members=members,summation_model='assume_additive',events=events)

def test_batch_expiry_atomic_and_damage_timing():
    a=event(1,1,10410701,1,201103,1,remaining_confirmed_ticks=3)
    b=event(2,2,10170701,1,202202,9,remaining_confirmed_ticks=2)
    events=[a,b,batch(3,(1,201103,3,2),(9,202202,2,2)),batch(4,(1,201103,1,1))]
    old=deepcopy(events); out=team(events); assert events==old
    assert out['recipients']==[]
    assert [c['after'] is None for c in out['history'][2]['changes']]==[False,True]
    assert out['history'][0]['recipients'][0]['active_buffs'][0]['remaining_confirmed_ticks']==3
    rows=damage_run(events,[hit(2),hit(3),hit(4)])['hits']
    assert rows[1]['after']['expected_damage']>rows[0]['after']['expected_damage']
    assert rows[2]['before']==rows[2]['after']

@pytest.mark.parametrize('rows', [[],[(1,201103,2,1),(1,201103,2,1)],[(1,201103,3,1)],[(1,201103,2,3)],[(1,201103,2,0)],[(2,201103,2,1)],[(1,201103,True,1)]])
def test_batch_invalid(rows):
    with pytest.raises(ValueError):team([event(1,1,10410701,1,201103,1),batch(2,*rows)])

def test_unknown_duration_not_inferred():
    a=event(1,1,10410701,1,201103,1,remaining_confirmed_ticks=None)
    with pytest.raises(ValueError):team([a,batch(2,(1,201103,3,1))])

def test_replacement_uses_new_source_and_no_conflict():
    a=event(1,1,10410701,1,201103,1)
    b=event(2,4,10540402,1,201202,1,event='observe_replace',replaced_buff_id=201103)
    members=MEMBERS+[dict(unit_id=4,doll_id=1054,rank=1)]
    out=team([a,b],members)
    assert out['recipients'][0]['additive_scalar_subset']=={'attack_percent':15}
    assert out['recipients'][0]['active_buffs'][0]['source_unit_id']==4
    assert [r['buff_id'] for r in out['history'][1]['changes']]==[201103,201202]
    assert out['history'][0]['recipients'][0]['additive_scalar_subset']=={'attack_percent':10}
    rows=damage_run([a,b],[hit(1),hit(2)],members)['hits']
    assert rows[1]['after']['expected_damage']>rows[0]['after']['expected_damage']
    for bad in (b|dict(replaced_buff_id=201202),b|dict(recipient_id=2),b|dict(source_unit_id=1)):
        with pytest.raises(ValueError):team([a,bad],members)
    with pytest.raises(ValueError):team([a,event(2,2,10170701,1,202202,1,event='observe_replace',replaced_buff_id=201103)])

def test_stack_delta_and_scalar_support_boundary():
    a=observe(10430501,10430501,0,10430501,stacks=1)
    result=run(1043,0,[a,delta(2,7,10430501,1,7),delta(3,7,10430501,8,1),delta(4,7,10430501,9,-9)])
    assert result['history'][1]['recipients'][0]['additive_scalar_subset']=={'incoming_physical_percent':30}
    assert result['history'][2]['recipients'][0]['additive_scalar_subset'] is None
    assert result['recipients']==[]
    for before,change in [(2,1),(1,0),(1,-2),(True,1),(1,True)]:
        with pytest.raises(ValueError):run(1043,0,[a,delta(2,7,10430501,before,change)])

REFERENCES=[]; REPLAYS=[]
for (d,r), rows in _rank_catalog()[0].items():
    allowed={x['skill_id'] for x in rows}; module=BY_DOLL[d]; grants=defaultdict(list); removes=[]
    for sid in sorted(allowed):
        for source,node in _root(module,allowed,sid).items():
            for j,_,b,*_ in node[1]:grants[b].append((sid,source,j))
            for f,j,k,b,op in GRAPH_NODES.get(('skill',source),((),))[0]:
                if (f,k,op)==(17,'buff',6):removes.append((d,r,sid,source,j,b))
    REFERENCES.extend(removes)
    REPLAYS.extend((*x,*grants[x[-1]][0]) for x in removes if grants[x[-1]])

@pytest.mark.parametrize('did,r,sid,source,j,b',REFERENCES)
def test_rank_removal_reference(did,r,sid,source,j,b):
    allowed={x['skill_id'] for x in _rank_catalog()[0][did,r]}
    assert removal_reference(BY_DOLL[did],allowed,sid,source,j,b)['opcode']==6
    with pytest.raises(ValueError):removal_reference(BY_DOLL[did],allowed,sid,source,1024,b)

@pytest.mark.parametrize('did,r,sid,source,j,b,grant,grant_source,grant_j',REPLAYS)
def test_rank_grant_remove(did,r,sid,source,j,b,grant,grant_source,grant_j):
    a=observe(grant,grant_source,grant_j,b)
    remove=dict(event='observe_skill_remove',occurrence=2,recipient_id=7,buff_id=b,skill_id=sid,source_skill_id=source,command_index=j)
    out=run(did,r,[a,remove]); assert out['recipients']==[]
    assert out['history'][1]['changes'][0]['removal_reference']['opcode']==6
    with pytest.raises(ValueError):run(did,r,[a,remove,remove|dict(occurrence=3)])


def test_sequence_and_dummy_identity():
    a=event(2,1,10410701,1,201103,1)
    b=event(3,2,10170701,1,202202,1)
    events=[turn(),a,b,batch(4,(1,201103,2,2),(1,202202,2,1)),regular(5)]
    members=MEMBERS[:2]
    state=sequence_run(events,members,[])
    assert state['team_active_buffs'][0]['active_buffs'][0]['buff_id']==202202
    assert len(state['trace'][3]['buff_changes'])==2
    args=fixture(events,members)
    readings=[obs(4,'buff_present',False)|dict(target_id=1,buff_id=201103),obs(4,'buff_remaining_ticks',1)|dict(target_id=1,buff_id=202202),obs(4,'buff_stacks',1)|dict(target_id=1,buff_id=202202)]
    out=compare(args,readings); assert out['matched_count']==3 and out['reviewed_transition_match_count']==0
    with pytest.raises(ValueError):compare(args,[obs(4,'buff_present',False)])
    assert compare(args,[readings[0]|dict(buff_id=202202)])['mismatch_count']==1
    with pytest.raises(ValueError):compare(args,[readings[0]|dict(buff_id=999)])
    with pytest.raises(ValueError):compare(args,[readings[0],readings[0]])


def test_buff_only_sequence_and_no_implicit_turn_tick():
    a=event(2,1,10410701,1,201103,1)
    state=sequence_run([turn(),a,turn(3,2)],MEMBERS[:1],[])
    assert state['team_active_buffs'][0]['active_buffs'][0]['remaining_confirmed_ticks']==2
    assert state['hits']==[]
