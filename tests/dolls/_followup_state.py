"""Shared manually aligned callback state fixtures for doll tests."""
from test_observed_summon_callbacks import LOTTA, turn, callback, area
from test_team_sequence import event
from test_team_resources import init

def gauge(n, target=9, current=2):
    return event(n, 'stability_start', target_id=target, maximum=10, current=current, broken=False)


def stability(index=3, before=2, after=0, broken=True):
    return dict(command_index=index, current_before=before, broken_before=False, current_after=after, broken_after=broken)


def potential(index=1, before=2, after=3):
    return dict(command_index=index, points_before=before, points_after=after)


def peritya(rank=0, after=3, **changes):
    ms=[dict(unit_id=1,doll_id=1021,rank=rank),LOTTA]
    ref=dict(buff_id=102108036,skill_id=102108031) if rank==6 else {}
    cb=callback(5,trigger_hit=4,**ref,observed_state_after=dict(stability=stability(),potential=potential(after=after)))
    cb.update(changes)
    es=[init(1,1,[(10210101,0)],points=2),turn(2),gauge(3),area(4),cb]
    return ms,es



from test_observed_summon_callbacks import REV, replay
from test_status_callbacks import row as status
from test_team_sequence import regular
from gfl2tool.services.doll_combat.status_callbacks import status_callback_reference

def assert_status_state_observation(did,rank):
    keys=[202202] if did==1022 else []
    es=[init(1,1,points=2,keys=keys),event(2,'team_key_loadout',unit_id=1,key_ids=keys),turn(3),gauge(4),regular(5,u=2)]
    state=dict(stability=stability(index=1))
    if did==1056:
        state['potential']=potential(index=2)
    es.append(status(did,rank,6,5,observed_state_after=state))
    ms=[dict(unit_id=1,doll_id=did,rank=rank),LOTTA]
    out=replay(es,ms)
    ref=status_callback_reference(revision=REV,doll_id=did,rank=rank)
    assert ref['stability_arguments']==[dict(command_index=1,raw_value=2 if did==1022 else 1)]
    assert out['stability_states'][9]['current']==0
    assert out['team_resource_states'][1]['remaining_points']==(2 if did==1022 else 3)


