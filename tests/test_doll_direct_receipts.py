from fractions import Fraction
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile, doll_combat_catalog
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics

REV='1216453'
def run(did, rank, mechanic, state):
    return resolve_doll_mechanics(revision=REV,doll_id=did,rank=rank,mechanic=mechanic,state=state)['result']
GRADES,_=_rank_catalog()
CASES=[(did,rank,sid) for (did,rank),rows in sorted(GRADES.items()) for sid in sorted({r['skill_id'] for r in rows}) if sid in getattr(BY_DOLL[did],'DIRECT_RECEIPTS',{})]
@pytest.mark.parametrize('did,rank,sid',CASES)
def test_direct_all_rank_rules(did,rank,sid):
    rules=BY_DOLL[did].DIRECT_RECEIPTS[sid]
    state=dict(skill_id=sid,receipts=[dict(command_index=j,target_ids=[1,2],basis_value=None if basis=='none' else '2345.67') for kind,basis,n,j in rules])
    before=deepcopy(state);r=run(did,rank,'direct_receipts',state)
    assert state==before and not r['omitted_command_indices']
    assert len(r['components'])==len(rules)
    for result,(kind,basis,n,j) in zip(r['components'],rules,strict=True):
        assert (result['kind'],result['basis'],result['raw_value'],result['command_index'])==(kind,basis,n,j)
        expected=Fraction(n) if basis=='none' else Fraction('2345.67')*n/1000
        assert [x['target_id'] for x in result['targets']]==[1,2]
        assert all(Fraction(x['nominal_value'])==expected for x in result['targets'])

AFFINE=[(did,rank,sid) for (did,rank),rows in sorted(GRADES.items()) for sid in sorted({r['skill_id'] for r in rows}) if sid in getattr(BY_DOLL[did],'AFFINE_RECEIPTS',{})]
@pytest.mark.parametrize('did,rank,sid',AFFINE)
def test_affine_all_rank_rules(did,rank,sid):
    rules=BY_DOLL[did].AFFINE_RECEIPTS[sid]
    for n in (0,1,5,64):
        r=run(did,rank,'affine_receipts',dict(skill_id=sid,source_buff_counts={str(row[2]):n for row in rules}))
        assert [x['raw_value'] for x in r['components']]==[base+step*n for _,_,_,base,step in rules]

def colphne(**updates):
    return dict(skill_id=10090401,receipts=[dict(command_index=1,target_ids=[1],basis_value=3000)])|updates
@pytest.mark.parametrize('receipts', [[],[dict(command_index=1,target_ids=[1,1],basis_value=3000)],[dict(command_index=1,target_ids=[True],basis_value=3000)],[dict(command_index=1,target_ids=[1],basis_value=-1)],[dict(command_index=1,target_ids=[1],basis_value='NaN')],[dict(command_index=1,target_ids=[1],basis_value=True)],[dict(command_index=0,target_ids=[1],basis_value=1)],[dict(command_index=999,target_ids=[1],basis_value=None)],[dict(command_index=1,target_ids=[1],basis_value=1)]*2])
def test_direct_invalid(receipts):
    with pytest.raises(ValueError):run(1009,0,'direct_receipts',colphne(receipts=receipts))

def test_colphne_heal_recovery_cleanse():
    r=run(1009,0,'direct_receipts',dict(skill_id=10090401,receipts=[dict(command_index=1,target_ids=[7],basis_value=3000),dict(command_index=0,target_ids=[7],basis_value=None),dict(command_index=2,target_ids=[7],basis_value=None)]))
    assert [x['targets'][0]['nominal_value'] for x in r['components']]==[4200,4,2]
    r=run(1009,0,'direct_receipts',colphne());assert r['omitted_command_indices']==[0,2]

def test_wrong_owner_and_rank():
    with pytest.raises(ValueError):run(1039,0,'direct_receipts',colphne())
    with pytest.raises(ValueError):run(1009,0,'direct_receipts',colphne(skill_id=10090403))

@pytest.mark.parametrize('counts',[{}, {'103209094':True},{'103209094':-1},{'103209094':65},{'103209094':0,'other':1}])
def test_affine_invalid(counts):
    with pytest.raises(ValueError):run(1032,0,'affine_receipts',dict(skill_id=10320401,source_buff_counts=counts))

def summon(rank, events, start=3, present=False):
    return run(1058,rank,'summon_replay',dict(initial_points=start,point_cap=6,initial_summon_present=present,events=events))
def cast(sid,occ=1):return dict(event='confirmed_summon',occurrence=occ,skill_id=sid)
def end(occ,round,remaining=None):return dict(event='confirmed_round_end',occurrence=occ,round=round,observed_remaining_if_shortfall=remaining)
@pytest.mark.parametrize('rank',range(7))
def test_summon_all_ranks(rank):
    sid=next(iter(set(BY_DOLL[1058].SUMMON_REPLAY)&{r['skill_id'] for r in GRADES[1058,rank]}));gain,upkeep=BY_DOLL[1058].SUMMON_REPLAY[sid]
    r=summon(rank,[cast(sid),end(2,1)],start=3)
    assert r['points']==min(6,3+gain)-upkeep and r['summon_present']
def test_summon_shortfall_observed():
    r=summon(0,[cast(10580401),end(2,1,1)],start=2)
    assert not r['summon_present'] and r['points']==1 and r['events'][-1]['spent']==1
@pytest.mark.parametrize('events',[[cast(10580401),cast(10580401,2)],[cast(10580401),end(2,1)],[cast(10580402)],[end(1,1),end(2,1)],[dict(event='confirmed_summon_removed',occurrence=1)]])
def test_invalid_summon(events):
    with pytest.raises(ValueError):summon(0,events,start=2)
def test_catalog_coverage():
    dolls=doll_combat_catalog(revision=REV)['dolls'];assert len(dolls)==67
    assert all(x['direct_receipt_skills'] or x['affine_receipt_skills'] for x in dolls)
    assert sum(x['direct_receipt_skills'] for x in dolls)==411 and sum(x['affine_receipt_skills'] for x in dolls)==11
    for did in (1009,1032,1058,1082):
        r=doll_combat_profile(revision=REV,doll_id=did,rank=0)
        assert any(x['direct_receipts'] or x['affine_receipts'] or x['summon_replay_rule'] for x in r['skills'])
