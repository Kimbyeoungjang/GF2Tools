from fractions import Fraction
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.active_buffs import replay_team_buffs, SCALAR_RULES
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.buff_active_data import ACTIVE_SCALARS
from gfl2tool.services.doll_combat.buff_reference_data import BUFF_SCALARS
REV='1216453'
GRADES,_=_rank_catalog()
CASES=[]
for (d,r),rows in GRADES.items():
    m=BY_DOLL[d]
    for sid in sorted({v['skill_id'] for v in rows}):
        n=m.SKILL_REFERENCE_NODES[sid]
        for i in sorted({sid}|{x[2] for x in n[0]}|{x[1] for x in n[2] if x[2]}):
            for j,_,bid,*_ in m.SKILL_REFERENCE_NODES[i][1]:
                CASES.append((d,r,sid,i,j,bid))

def observe(sid,source,j,bid,*,n=1,recipient=7,stacks=1,ticks=2,kind='observe_active'):
    return dict(event=kind,occurrence=n,skill_id=sid,source_skill_id=source,command_index=j,buff_id=bid,recipient_id=recipient,observed_stacks=stacks,remaining_confirmed_ticks=ticks)

def run(d,r,events,model='assume_additive'):
    return resolve_doll_mechanics(revision=REV,doll_id=d,rank=r,mechanic='active_buff_replay',state=dict(summation_model=model,events=events))['result']

@pytest.mark.parametrize('d,r,sid,source,j,bid',CASES)
def test_each_rank_buff_reference(d,r,sid,source,j,bid):
    events=[observe(sid,source,j,bid),dict(event='confirmed_duration_tick',occurrence=2,recipient_id=7,buff_id=bid),dict(event='confirmed_duration_tick',occurrence=3,recipient_id=7,buff_id=bid)]
    original=deepcopy(events); result=run(d,r,events);assert original==events
    row=result['history'][0]['recipients'][0];active=row['active_buffs'][0]
    assert active['remaining_confirmed_ticks']==2 and active['source_skill_id']==source
    assert result['history'][1]['recipients'][0]['active_buffs'][0]['remaining_confirmed_ticks']==1
    assert result['recipients']==[]
    if bid in SCALAR_RULES:
        values={c:Fraction(v,div) for _,c,v,div in SCALAR_RULES[bid][-1]}
        assert {c:Fraction(v) for c,v in row['additive_scalar_subset'].items()}==values
    else:assert row['additive_scalar_subset'] is None and row['unresolved_buffs']==[bid]

def test_reference_subset_and_nonstacking():
    for bid,rule in ACTIVE_SCALARS.items():
        for j,_,v,_ in rule[-1]:assert any(i==j and raw==v for i,p,slot,raw in BUFF_SCALARS[bid])
    for stacks in (1,2,8):
        r=run(1043,0,[observe(10430501,10430501,0,10430501,stacks=stacks)])['recipients'][0]
        assert r['additive_scalar_subset']=={'incoming_physical_percent':30}
    r=run(1043,0,[observe(10430501,10430501,0,10430501,stacks=9)])['recipients'][0]
    assert r['additive_scalar_subset'] is None

def test_refresh_history_remove_and_unknown_duration():
    a=observe(10410701,10410701,1,201103,ticks=None)
    tick=dict(event='confirmed_duration_tick',occurrence=2,recipient_id=7,buff_id=201103)
    with pytest.raises(ValueError):run(1041,0,[a,tick])
    b=a|dict(event='observe_refresh',occurrence=2,remaining_confirmed_ticks=3)
    remove=tick|dict(event='observe_remove',occurrence=3)
    result=run(1041,0,[a,b,remove]);assert result['recipients']==[]
    assert result['history'][0]['recipients'][0]['active_buffs'][0]['remaining_confirmed_ticks'] is None
    assert result['history'][1]['recipients'][0]['active_buffs'][0]['remaining_confirmed_ticks']==3
    for ev in ([a,a|dict(occurrence=2)],[b],[a,a|dict(event='observe_refresh')],[a|dict(buff_id=201202)],[a|dict(skill_id=10430501)],[a|dict(observed_stacks=True)]):
        with pytest.raises(ValueError):run(1041,0,ev)

def test_team_conflict_and_recipient_isolation():
    members=[dict(unit_id=1,doll_id=1041,rank=0),dict(unit_id=2,doll_id=1054,rank=1),dict(unit_id=3,doll_id=1017,rank=0)]
    a=observe(10410701,10410701,1,201103)|dict(source_unit_id=1)
    b=observe(10540402,10540402,1,201202,n=2)|dict(source_unit_id=2)
    c=observe(10170701,10170701,1,202202,n=3,recipient=8)|dict(source_unit_id=3)
    result=replay_team_buffs(revision=REV,members=members,summation_model='assume_additive',events=[a,b,c])
    r,s=result['recipients'];assert r['possible_conflicts'] and r['additive_scalar_subset'] is None
    assert s['additive_scalar_subset']=={'defense_percent':30}
    assert s['active_buffs'][0]['source_unit_id']==3
    for e in (a|dict(source_unit_id=2),a|dict(source_unit_id=99)):
        with pytest.raises(ValueError):replay_team_buffs(revision=REV,members=members,summation_model='separate',events=[e])
    assert replay_team_buffs(revision=REV,members=members,summation_model='separate',events=[a])['recipients'][0]['additive_scalar_subset'] is None

def test_exclusive_stances_not_summed():
    a=observe(10540821,105408211,0,105408011)
    b=observe(10540831,105408311,0,105408012,n=2)
    r=run(1054,0,[a,b])['recipients'][0];assert r['possible_conflicts']==[105408012] and r['additive_scalar_subset'] is None
