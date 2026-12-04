from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_team_survival import e, m, start, hit as base_hit


def run(es, ms=None):
    return replay_team_sequence(revision='1216453',members=ms or [m(1,1021)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)


def gauge(n=2,target=99,current=8):
    return e(n,'stability_start',target_id=target,maximum=10,current=current,broken=False)


def hit(n=3,target=99,sid=10210701,rank=0):
    h=base_hit(n,1)
    h['hit'].update(target_id=target,selection=dict(rank=rank,skill_id=sid),element='acid',attack_type='area')
    return h


def loss(n=4,**kw):
    return e(n,'stability_hit',trigger_hit=3,command_index=1,current_after=4,broken_after=False)|kw


def cooldown(n=7,**kw):
    return e(n,'peritya_cooldown_receipt',unit_id=1,skill_id=10210701,cast_hit_ids=[3,5,6],cooldown_before=5,cooldown_after=2)|kw


def cases():
    grades,_=_rank_catalog()
    for (d,r),rows in grades.items():
        for sid in {row['skill_id'] for row in rows}:
            for kind,_,value,j in getattr(BY_DOLL[d],'DIRECT_RECEIPTS',{}).get(sid,()):
                if kind=='stability_recovery': yield d,r,sid,j,value


@pytest.mark.parametrize('d,r,sid,j,value',list(cases()))
def test_recovery(d,r,sid,j,value):
    es=[start(),gauge(2,2,1),e(3,'stability_recovery',unit_id=1,skill_id=sid,command_index=j,recipients=[dict(target_id=2,current_after=4,broken_after=True)])]
    original=deepcopy(es)
    out=run(es,[m(1,d,r),m(2,1021)])
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==value
    assert out['stability_states'][2]==dict(maximum=10,current=4,broken=True)
    assert out['expected_total']==dict(before=0,after=0) and es==original


@pytest.mark.parametrize('rank',range(7))
def test_peritya(rank):
    grades,_=_rank_catalog()
    sid=next(row['skill_id'] for row in grades[1021,rank] if row['skill_id'] in (10210701,10210702))
    es=[start(),gauge(),hit(sid=sid,rank=rank),loss(),hit(5,98,sid,rank),hit(6,98,sid,rank),cooldown(skill_id=sid)]
    out=run(es,[m(1,1021,rank)])
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==3
    assert out['stability_receipts'][0]['observed_changes'][0]['observed_delta']==-4
    rec=out['peritya_cooldown_receipts'][0]
    assert rec['target_ids']==[98,99] and rec['nominal_reduction']==2 and rec['nominal_cooldown_after']==3 and rec['observed_reduction']==3
    assert out['expected_total']==run([x for x in es if x['event'] in ('confirmed_turn_start','confirmed_hit')],[m(1,1021,rank)])['expected_total']


@pytest.mark.parametrize('es',[[gauge(1)], [start(),gauge(current=11)], [start(),gauge(),gauge(3)], [start(),gauge(),loss(3,trigger_hit=2)], [start(),gauge(),hit(),loss(command_index=0)], [start(),gauge(),hit(),loss(current_after=9)], [start(),gauge(),hit(),loss(broken_after=1)], [start(),gauge(),hit(),loss(),loss(5)], [start(),gauge(),hit(),start(4,2),loss(5)]])
def test_bad_state(es):
    with pytest.raises(ValueError): run(es)


@pytest.mark.parametrize('kw',[dict(cast_hit_ids=[3,3]),dict(cast_hit_ids=[1]),dict(cast_hit_ids=[4]),dict(skill_id=10210702),dict(cooldown_after=6),dict(cast_hit_ids=[]),dict(unit_id=2)])
def test_bad_cooldown(kw):
    args=dict(cast_hit_ids=[3])|kw
    with pytest.raises(ValueError): run([start(),hit(),cooldown(5,**args)])


def test_independent_break_and_clamp():
    out=run([start(),gauge(current=1),hit(),loss(current_after=0),e(5,'stability_observed',target_id=99,current_after=0,broken_after=True),hit(6,98),cooldown(7,cast_hit_ids=[3,6],cooldown_before=1,cooldown_after=0)])
    assert out['trace'][3]['observed_changes'][0]['after']['broken'] is False
    assert out['stability_states'][99]['broken'] is True
    assert out['peritya_cooldown_receipts'][0]['nominal_cooldown_after']==0
    with pytest.raises(ValueError): run([start(),hit(),cooldown(4,cast_hit_ids=[3]),cooldown(5,cast_hit_ids=[3])])


@pytest.mark.parametrize('es',[
    [start(),hit(2),gauge(3),loss(trigger_hit=2)],
    [start(),gauge(),hit(),hit(4),loss(5)],
    [start(),gauge(),hit(),e(4,'stability_observed',target_id=99,current_after=7,broken_after=False),loss(5)],
])
def test_stale_hit_observation(es):
    with pytest.raises(ValueError): run(es)


def test_faye_laceration_with_stability():
    from test_buff_damage import event as buff
    es=[start(),gauge(),buff(3,2,10430501,0,10430501,99,observed_stacks=8),hit(4),loss(5,trigger_hit=4)]
    es[3]['hit']['element']='physical'
    out=run(es,[m(1,1021),m(2,1043)])
    assert out['expected_total']['after']>out['expected_total']['before']
    assert out['stability_states'][99]['current']==4
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==3
    assert out['hits'][0]['applied_scalars'][-1]['buff_id']==10430501


def test_all_compatible_direct_hit_references():
    from gfl2tool.services.doll_combat.damage import _selection
    grades,_=_rank_catalog()
    count=0
    dolls=set()
    for (d,r),rows in grades.items():
        if d==1025:  # Tololo uses dedicated sequence, not direct hit.
            continue
        for sid in {row['skill_id'] for row in rows}:
            commands=[(v,j) for k,_,v,j in getattr(BY_DOLL[d],'DIRECT_RECEIPTS',{}).get(sid,()) if k=='base_stability_argument']
            if not commands:
                continue
            try:
                _selection('1216453',d,dict(rank=r,skill_id=sid))
            except ValueError:
                continue
            for value,j in commands:
                out=run([start(),gauge(),hit(sid=sid,rank=r),loss(command_index=j)],[m(1,d,r)])
                assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==value
                assert out['stability_states'][99]['current']==4
                count+=1
                dolls.add(d)
    print(f'RC165 compatible stability hits: {count}, dolls: {len(dolls)}')
    assert count>=900 and len(dolls)>=60
