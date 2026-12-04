from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile, reviewed_cast_skills
from gfl2tool.services.doll_combat.extra_slot_effects import EXTRA_EFFECT_EVENT, extra_effect_reference
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import m, e, start, run, ally, REV
from test_team_resources import cast
from test_batch_search import single, round_plan

CASES=[(did,rank,x['position'],x['skill_id'],j,op,v) for (did,rank),rows in _rank_catalog()[0].items()
       for x in rows if x['position']>4 for j,op,v in getattr(BY_DOLL[did],'EXTRA_SLOT_EFFECTS',{}).get(x['skill_id'],())]


def effect(position,sid,j,op,v,unit=1):
    fields={5:dict(recipient_id=2,observed_stacks=1,remaining_confirmed_ticks=2),6:dict(recipient_id=2),3:dict(recipient_id=2,basis_value='3000.25',hp_recovered=777),13:dict(raw_operand=v),24:dict(raw_operand=v)}
    return dict(event=EXTRA_EFFECT_EVENT,unit_id=unit,position=position,skill_id=sid,command_index=j,opcode=op,activation_observed=True,**fields[op])


@pytest.mark.parametrize('did,rank,position,sid,j,op,v',CASES)
def test_all_reviewed_extra_effects(did,rank,position,sid,j,op,v):
    event=effect(position,sid,j,op,v)
    es=[start(),ally(2,2),dict(event,occurrence=3)]
    ms=[m(1,did,rank),m(2,1039)]
    if op==6:
        # Source grant is not verified for these IDs: absent active state must fail closed.
        with pytest.raises(ValueError,match='활성 버프 없음'): run(es,ms)
    else:
        orig=deepcopy(es);out=run(es,ms)
        r=out['extra_slot_effect_receipts'][0]
        assert r['raw_operand']==v and not r['ranking_included'] and not r['automatic_activation_confirmed']
        assert not out['hits'] and out['expected_total']==dict(before=0,after=0)
        if op==5:
            assert out['team_active_buffs'][0]['active_buffs'][0]['buff_id']==v
        elif op==3:
            assert Fraction(r['nominal_heal'])==Fraction('3000.25')*v/1000
            assert out['ally_survival_states'][2]['hp']==2577
        else:
            assert not r['summon_creation_confirmed'] and not r['damage_confirmed']
        assert es==orig
    ref=extra_effect_reference(did,rank,position,sid)
    assert dict(command_index=j,opcode=op,raw_operand=v) in ref['commands']
    assert next(x for x in doll_combat_profile(revision=REV,doll_id=did,rank=rank)['skills'] if x['position']==position)['extra_slot_effect_reference']==ref
    assert sid not in reviewed_cast_skills(BY_DOLL[did])


@pytest.mark.parametrize('change',[{'unit_id':3},{'position':4},{'position':6},{'skill_id':10540822},{'command_index':2},{'activation_observed':False},{'opcode':True},{'observed_stacks':0},{'remaining_confirmed_ticks':0},{'recipient_id':True}])
def test_invalid_grants(change):
    with pytest.raises(ValueError):run([start(),dict(effect(5,10540821,0,5,105408011)|change,occurrence=2)],[m(1,1054)])


@pytest.mark.parametrize('reverse',[True,False])
def test_manual_and_extra_duplicates(reverse):
    event=effect(5,10800811,0,5,10800811)
    legacy=dict(event='observe_apply',source_unit_id=1,skill_id=10800811,source_skill_id=10800811,command_index=0,buff_id=10800811,recipient_id=2,observed_stacks=1,remaining_confirmed_ticks=2)
    events=[event,legacy] if reverse else [legacy,event]
    with pytest.raises(ValueError,match='중복'):run([start(),*[dict(x,occurrence=i) for i,x in enumerate(events,2)]],[m(1,1080)])


def test_duplicate_and_turn_reset():
    event=effect(5,104505012,0,13,3)
    with pytest.raises(ValueError,match='중복'):run([start(),dict(event,occurrence=2),dict(event,occurrence=3)],[m(1,1045)])
    out=run([start(),dict(event,occurrence=2),start(3,2),dict(event,occurrence=4)],[m(1,1045)])
    assert [r['turn'] for r in out['extra_slot_effect_receipts']]==[1,2]


@pytest.mark.parametrize('change',[{'hp_recovered':1201},{'recipient_id':3},{'basis_value':-1},{'hp_recovered':-1}])
def test_heal_guard(change):
    with pytest.raises(ValueError):run([start(),ally(2,2),dict(effect(5,10790411,0,3,500)|change,occurrence=3)],[m(1,1079),m(2,1039)])


def test_partial_removal_blocked():
    event=effect(5,10600802,2,6,10600801)
    with pytest.raises(ValueError,match='검토된 추가 슬롯 명령'):run([start(),dict(event,occurrence=2)],[m(1,1060,3)])


@pytest.mark.parametrize('multi',[False,True])
def test_general_search(multi):
    row=effect(5,10800811,0,5,10800811)|dict(recipient_id=1)
    args=single(1080,0,10800101,[row]);orig=deepcopy(args)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args);events=out['best_replay_events']
    else:
        out=search_team_orders(**args);n=args['events'][-1]['occurrence']+1
        events=args['events']+[cast(n,1,10800101,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
        assert args==orig
    assert out['ranked_orders']==1
    assert run(events,[m(1,1080)])['extra_slot_effect_receipts'][0]['buff_id']==10800811


@pytest.mark.parametrize('did',[1025,1027])
def test_dedicated_extra_effect(did):
    from test_combat_dedicated_followup_observations import scenario,replay
    args,entries=scenario(did,0)
    args['members'][1]=m(2,1045)
    entries[0]['followups']=[effect(5,104505012,0,13,3,unit=2)]
    out=search_team_rounds(**args)
    state=replay(args,out)
    assert state['extra_slot_effect_receipts'][0]['raw_operand']==3
    assert 'trigger_hit' not in next(r for r in out['best_replay_events'] if r['event']==EXTRA_EFFECT_EVENT)


def test_no_turn_and_dead_provider():
    row=effect(5,104505012,0,13,3)
    for es in ([dict(row,occurrence=1)],[start(),ally(2,1,hp=0),dict(row,occurrence=3)]):
        with pytest.raises(ValueError):run(es,[m(1,1045)])
