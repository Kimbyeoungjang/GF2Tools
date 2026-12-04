from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, SEED_EVENT, CHAIN_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from test_team_survival import m, start, run, e, REV
from test_team_resources import cast
from test_batch_search import single, round_plan
from test_combat_extra_slot_effects import effect

DOLLS = [1032,1042,1059,1060,1063,1079]
CASES = [(did,rank,root,cmd) for did in DOLLS for rank in range(7)
         for root in chain_references(BY_DOLL[did],rank,include_observed_bridges=False)['roots']
         for cmd in chain_references(BY_DOLL[did],rank,include_observed_bridges=False)['commands'][root['buff_id']]]


def seed(root, unit=1, recipient=1):
    return dict(event=SEED_EVENT,unit_id=unit,recipient_id=recipient,auxiliary_skill_id=root['auxiliary_skill_id'],
                reference_index=root['reference_index'],observed_stacks=1,remaining_confirmed_ticks=2,activation_observed=True)


def chain(bid, j=0, op=5, unit=1, source=1, recipient=1, stacks=1):
    row=dict(event=CHAIN_EVENT,unit_id=unit,source_recipient_id=source,source_buff_id=bid,
             command_index=j,opcode=op,recipient_id=recipient,activation_observed=True)
    if op==5:
        row.update(observed_stacks=stacks,remaining_confirmed_ticks=2)
    return row


def events(*rows):
    return [start(),*[dict(row,occurrence=i) for i,row in enumerate(rows,2)]]


def phaetusa_seed(rank):
    sid=106008011 if rank<3 else 106008021 if rank<5 else 106008031
    return seed(dict(auxiliary_skill_id=sid,reference_index=2))


@pytest.mark.parametrize('did,rank,root,cmd', CASES)
def test_rank_root_commands(did,rank,root,cmd):
    refs=chain_references(BY_DOLL[did],rank)
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_references']==refs
    initial=seed(root)
    event=chain(root['buff_id'],cmd['command_index'],cmd['opcode'],recipient=2)
    ms=[m(1,did,rank),m(2,1039)]
    es=events(initial,event)
    if cmd['opcode']==6:
        with pytest.raises(ValueError,match='연쇄 제거 대상 활성 버프 없음'): run(es,ms)
    else:
        out=run(es,ms)
        change=out['trace'][-1]['buff_changes'][0]
        assert change['buff_id']==cmd['buff_id']
        assert change['chain_reference']['literal_quantity']==cmd['literal_quantity']
        assert change['chain_reference']['source_grant_occurrence']==2
        assert not change['chain_reference']['automatic_activation_confirmed']
        assert out['expected_total']==dict(before=0,after=0)


@pytest.mark.parametrize('rank',range(7))
def test_phaetusa_chain_and_extra_slot_removal(rank):
    sid=10600801 if rank<3 else 10600802 if rank<5 else 10600803
    rows=[phaetusa_seed(rank)]
    if rank>=3:
        rows.append(chain(1060080111,stacks=2))
    rows.append(chain(10600801))
    rows.append(effect(5,sid,3,6,106008014)|dict(recipient_id=1))
    if rank<3:
        rows.append(effect(5,sid,2,6,10600801)|dict(recipient_id=1))
    es=events(*rows)
    original=deepcopy(es)
    out=run(es,[m(1,1060,rank)])
    assert es==original
    assert out['trace'][-1]['buff_changes'][0]['after'] is None
    active={b['buff_id'] for row in out['team_active_buffs'] for b in row['active_buffs']}
    assert 106008014 not in active
    assert (10600801 in active)==(rank>=3)
    assert not out['hits']


def test_no_inferred_chain():
    out=run(events(phaetusa_seed(0)),[m(1,1060)])
    assert [b['buff_id'] for b in out['team_active_buffs'][0]['active_buffs']]==[10600801]


@pytest.mark.parametrize('patch',[dict(activation_observed=False),dict(reference_index=1),dict(auxiliary_skill_id=106008021),dict(observed_stacks=0),dict(remaining_confirmed_ticks=0),dict(unit_id=3)])
def test_invalid_seed(patch):
    with pytest.raises(ValueError): run(events(phaetusa_seed(0)|patch),[m(1,1060)])


@pytest.mark.parametrize('patch',[dict(source_buff_id=1060080111),dict(source_recipient_id=2),dict(unit_id=2),dict(command_index=1),dict(activation_observed=False),dict(opcode=6),dict(observed_stacks=True)])
def test_invalid_chain(patch):
    with pytest.raises(ValueError):run(events(phaetusa_seed(0),chain(10600801)|patch),[m(1,1060),m(2,1060)])


@pytest.mark.parametrize('intervening',[None,dict(event='observe_remove',recipient_id=1,buff_id=106008014),dict(event='confirmed_duration_tick',recipient_id=1,buff_id=10600801)])
def test_duplicate_per_source_generation(intervening):
    rows=[phaetusa_seed(0),chain(10600801)]
    if intervening:
        rows.append(intervening)
    rows.append(chain(10600801))
    with pytest.raises(ValueError,match='중복'):run(events(*rows),[m(1,1060)])


def test_expired_source_and_duplicate_seed():
    with pytest.raises(ValueError,match='활성 원인'):
        run(events(phaetusa_seed(0)|dict(remaining_confirmed_ticks=1),dict(event='confirmed_duration_tick',recipient_id=1,buff_id=10600801),chain(10600801)),[m(1,1060)])
    with pytest.raises(ValueError,match='중복'):run(events(phaetusa_seed(0),phaetusa_seed(0)),[m(1,1060)])


@pytest.mark.parametrize('multi',[False,True])
def test_general_search(multi):
    rows=[phaetusa_seed(0),chain(10600801),effect(5,10600801,3,6,106008014)|dict(recipient_id=1)]
    args=single(1060,0,10600101,rows)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))]
        args.pop('action_count')
        out=search_team_rounds(**args)
        replay=out['best_replay_events']
    else:
        out=search_team_orders(**args)
        n=args['events'][-1]['occurrence']+1
        replay=args['events']+[cast(n,1,10600101,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    assert out['ranked_orders']==1
    assert run(replay,[m(1,1060)])['trace'][-1]['buff_changes'][0]['after'] is None


@pytest.mark.parametrize('did',[1025,1027])
def test_dedicated_search(did):
    from test_combat_dedicated_followup_observations import scenario,replay
    args,entries=scenario(did,0)
    args['members'][1]=m(2,1060)
    entries[0]['followups']=[phaetusa_seed(0)|dict(unit_id=2,recipient_id=2),chain(10600801,unit=2,source=2,recipient=2)]
    out=search_team_rounds(**args)
    state=replay(args,out)
    assert any(b['buff_id']==106008014 for row in state['team_active_buffs'] for b in row['active_buffs'])


@pytest.mark.parametrize('rank',range(7))
def test_koleda_chain_self_removal(rank):
    root=107904011 if rank<5 else 107904021
    initial=seed(dict(auxiliary_skill_id=root,reference_index=0))
    out=run(events(initial,chain(root),chain(502000,1),chain(502000,2,6)),[m(1,1079,rank)])
    ids={b['buff_id'] for row in out['team_active_buffs'] for b in row['active_buffs']}
    assert ids=={root,509997}
    assert out['trace'][-1]['buff_changes'][0]['chain_reference']['source_grant_occurrence']==3


@pytest.mark.parametrize('rank',range(4))
def test_andoris_grant_then_remove(rank):
    initial=seed(dict(auxiliary_skill_id=104208041,reference_index=0))
    out=run(events(initial,chain(104208041),chain(104208041,1),chain(104208043,2,6),chain(104208043,3,6)),[m(1,1042,rank)])
    ids={b['buff_id'] for row in out['team_active_buffs'] for b in row['active_buffs']}
    assert ids=={104208041}


def test_andoris_current_rank_guard():
    with pytest.raises(ValueError,match='보조 버프 참조'):
        run(events(seed(dict(auxiliary_skill_id=104208041,reference_index=0))),[m(1,1042,6)])


@pytest.mark.parametrize('rank',range(7))
def test_welrod_literal_quantity_not_final_stack(rank):
    initial=seed(dict(auxiliary_skill_id=10630711,reference_index=3))
    out=run(events(initial,chain(10630714,stacks=5)),[m(1,1063,rank)])
    change=out['trace'][-1]['buff_changes'][0]
    assert change['chain_reference']['literal_quantity']==3
    assert change['after']['stacks']==5


def test_phaetusa_chain_uses_intermediate_generation():
    # The intermediate is itself a new observed generation; its command cannot repeat.
    rows=[phaetusa_seed(3),chain(1060080111,stacks=2),chain(10600801)]
    out=run(events(*rows),[m(1,1060,3)])
    assert out['trace'][-1]['buff_changes'][0]['chain_reference']['source_grant_occurrence']==3
    with pytest.raises(ValueError,match='중복'):
        run(events(*rows,chain(10600801)),[m(1,1060,3)])


# Each reachable command, including descendants rather than only direct roots.
# Paths use a single recipient to exercise actual generation/ancestry checks.
def reachable_cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_COMMANDS',{}):
            continue
        for rank in range(7):
            refs=chain_references(module,rank,include_observed_bridges=False)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            queue=list(paths)
            while queue:
                bid=queue.pop(0)
                for cmd in refs['commands'].get(bid,()):
                    target=cmd['buff_id']
                    if cmd['opcode']==5 and target not in paths:
                        paths[target]=paths[bid]+[chain(bid,cmd['command_index'])]
                        queue.append(target)
            assert set(refs['commands'])<=set(paths)
            for bid,cmds in refs['commands'].items():
                for cmd in cmds:
                    yield pytest.param(did,rank,bid,cmd,paths[bid],paths.get(cmd['buff_id']),id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


@pytest.mark.parametrize('did,rank,bid,cmd,path,target_path',list(reachable_cases()))
def test_every_reachable_chain_command(did,rank,bid,cmd,path,target_path):
    from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
    ms=[m(1,did,rank),m(2,1039)]
    # Different recipient: avoids treating an intentional repeated ID as a self-cycle.
    action=chain(bid,cmd['command_index'],cmd['opcode'],recipient=2,stacks=3)
    if cmd['opcode']==6:
        if target_path is None:
            with pytest.raises(ValueError,match='연쇄 제거 대상 활성 버프 없음'):
                run(events(*path,action),ms)
            return
        other=[dict(row,recipient_id=2,**({'source_recipient_id':2} if row['event']==CHAIN_EVENT else {})) for row in target_path]
        rows=path+other+[action]
    else:
        rows=path+[action]
    out=run(events(*rows),ms)
    change=out['trace'][-1]['buff_changes'][0]
    assert change['buff_id']==cmd['buff_id']
    assert change['recipient_id']==2
    evidence=change['chain_reference']
    assert evidence['raw_condition_opcodes']==GRAPH_NODES['buff',bid][5]
    assert evidence['source_grant_occurrence']==len(path)+1
    assert evidence['automatic_activation_confirmed'] is False
    if cmd['opcode']==5:
        assert change['after']['stacks']==3
    else:
        assert change['before'] is not None and change['after'] is None
    assert out['expected_total']==dict(before=0,after=0)


@pytest.mark.parametrize('did,rank',[(did,rank) for did,module in BY_DOLL.items() if getattr(module,'BUFF_CHAIN_COMMANDS',{}) for rank in range(7)])
def test_expanded_chain_profile_rank_scope(did,rank):
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_references']==chain_references(BY_DOLL[did],rank)


@pytest.mark.parametrize('did,rank',[(1060,0),(1060,3),(1079,6)])
@pytest.mark.parametrize('offset',[0,1,-1,True])
def test_explicit_source_generation(did,rank,offset):
    refs=chain_references(BY_DOLL[did],rank,include_observed_bridges=False)
    root=next(r for r in refs['roots'] if any(c['opcode']==5 and c['buff_id']!=r['buff_id'] for c in refs['commands'][r['buff_id']]))
    cmd=next(c for c in refs['commands'][root['buff_id']] if c['opcode']==5 and c['buff_id']!=root['buff_id'])
    expected=2+offset if type(offset) is int else offset
    event=chain(root['buff_id'],cmd['command_index'],recipient=2)|dict(source_grant_occurrence=expected)
    if offset==0:
        out=run(events(seed(root),event),[m(1,did,rank),m(2,1039)])
        assert out['trace'][-1]['buff_changes'][0]['chain_reference']['source_grant_occurrence']==2
    else:
        with pytest.raises(ValueError,match='원인 버프 부여 발생 번호'):
            run(events(seed(root),event),[m(1,did,rank),m(2,1039)])


@pytest.mark.parametrize('did',[1060])
def test_generation_not_allowed_in_relative_template(did):
    from gfl2tool.services.doll_combat.buff_chains import validate_chain_event
    with pytest.raises(ValueError,match='입력 항목'):
        validate_chain_event(chain(10600801)|dict(source_grant_occurrence=2))
