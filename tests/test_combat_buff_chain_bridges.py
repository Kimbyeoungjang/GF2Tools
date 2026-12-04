"""Observed bridge grants preserve opaque operands and never infer activation."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.buff_chains import chain_references, CHAIN_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from test_combat_buff_chains import seed, chain, events
from test_team_survival import m, REV, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_team_resources import cast
from test_batch_search import single, round_plan


def run(es, ms):
    initial = [dict(unit_id=row["unit_id"], initial_points=0, initial_stacks=0)
               for row in ms if row["doll_id"]==1025]
    return replay_team_sequence(revision=REV, members=ms, model=SEQUENCE_MODEL, tololo_initial=initial, events=es)


def action(bid, cmd, recipient=1, stacks=3):
    row = chain(bid, cmd['command_index'], cmd['opcode'], recipient=recipient, stacks=stacks)
    if 'raw_bridge_tail' in cmd:
        row['bridge_grant_observed'] = True
    return row


def cases(*, reference=False):
    for did, module in BY_DOLL.items():
        if not did or (not reference and not getattr(module, 'BUFF_CHAIN_BRIDGE_COMMANDS', {})):
            continue
        for rank in range(7):
            refs = chain_references(module, rank, include_reference_bridges=reference, include_observed_removals=False)
            strict = chain_references(module, rank, include_observed_bridges=reference, include_reference_bridges=False)
            paths = {r['buff_id']: [seed(r)] for r in refs['roots']}
            queue = list(paths)
            while queue:
                bid = queue.pop(0)
                for cmd in refs['commands'].get(bid, ()):
                    target = cmd['buff_id']
                    if cmd['opcode'] == 5 and target not in paths:
                        paths[target] = paths[bid] + [action(bid,cmd)]
                        queue.append(target)
            assert set(refs['commands']) <= set(paths)
            for bid, cmds in refs['commands'].items():
                for cmd in cmds:
                    if cmd not in strict['commands'].get(bid, ()):
                        yield pytest.param(did, rank, bid, cmd, paths[bid], paths.get(cmd['buff_id']),
                                           id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


@pytest.mark.parametrize('did,rank,bid,cmd,path,target_path', list(cases()))
def test_every_new_observed_bridge_path(did, rank, bid, cmd, path, target_path):
    ms = [m(1,did,rank), m(2,1039)]
    rows = path + [action(bid,cmd,recipient=2,stacks=4)]
    if cmd['opcode'] == 6:
        if target_path is None:
            with pytest.raises(ValueError, match='연쇄 제거 대상 활성 버프 없음'):
                run(events(*rows), ms)
            return
        other = [dict(row,recipient_id=2,**({'source_recipient_id':2} if row['event']==CHAIN_EVENT else {})) for row in target_path]
        rows = path + other + rows[-1:]
    es = events(*rows)
    original = deepcopy(es)
    result = run(es,ms)
    assert original == es
    change = result['trace'][-1]['buff_changes'][0]
    assert change['buff_id'] == cmd['buff_id'] and change['recipient_id'] == 2
    evidence = change['chain_reference']
    assert evidence['automatic_activation_confirmed'] is False
    assert evidence['source_grant_occurrence'] == len(path)+1
    if 'raw_bridge_tail' in cmd:
        assert evidence['raw_bridge_tail'] == cmd['raw_bridge_tail']
        assert evidence['literal_quantity'] is None
        assert evidence['quantity_semantics_confirmed'] is False
    if cmd['opcode'] == 5:
        assert change['after']['stacks'] == 4
    else:
        assert change['after'] is None
    assert result['expected_total'] == dict(before=0,after=0)


def krolik_bridge():
    refs = chain_references(BY_DOLL[1001],6)
    root = next(r for r in refs['roots'] if r['buff_id']==100105011)
    cmd = next(c for c in refs['commands'][root['buff_id']] if c['buff_id']==501005)
    return seed(root), action(root['buff_id'],cmd), chain(501005,1)


@pytest.mark.parametrize('did',[1001,1013,1028,1034,1068,1081])
@pytest.mark.parametrize('rank',range(7))
def test_bridge_profile(did,rank):
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_references'] == chain_references(BY_DOLL[did],rank)


def test_bridge_requires_explicit_observation_and_no_automatic_grant():
    initial,bridge,followup = krolik_bridge()
    result=run(events(initial),[m(1,1001,6)])
    assert [b['buff_id'] for b in result['team_active_buffs'][0]['active_buffs']]==[100105011]
    missing=dict(bridge)
    missing.pop('bridge_grant_observed')
    for bad in (missing,dict(bridge,bridge_grant_observed=False),dict(bridge,bridge_grant_observed=1),dict(bridge,activation_observed=False)):
        with pytest.raises(ValueError):
            run(events(initial,bad),[m(1,1001,6)])
    with pytest.raises(ValueError,match='활성 원인'):
        run(events(initial,followup),[m(1,1001,6)])
    with pytest.raises(ValueError,match='명시 관측'):
        run(events(initial,bridge,dict(followup,bridge_grant_observed=True)),[m(1,1001,6)])
    out=run(events(initial,bridge,followup),[m(1,1001,6)])
    assert out['trace'][-1]['buff_changes'][0]['chain_reference']['source_grant_occurrence']==3


@pytest.mark.parametrize('multi',[False,True])
def test_bridge_search(multi):
    rows=list(krolik_bridge())
    args=single(1001,6,10010101,rows)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))]
        args.pop('action_count')
        out=search_team_rounds(**args)
        replay=out['best_replay_events']
    else:
        out=search_team_orders(**args)
        n=args['events'][-1]['occurrence']+1
        replay=args['events']+[cast(n,1,10010101,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    assert out['ranked_orders']==1
    assert run(replay,[m(1,1001,6)])['trace'][-1]['buff_changes'][0]['buff_id']==501100


@pytest.mark.parametrize('did',[1025,1027])
def test_bridge_dedicated_search(did):
    from test_combat_dedicated_followup_observations import scenario,replay
    args,entries=scenario(did,0)
    args['members'][1]=m(2,1001,6)
    entries[0]['followups']=[dict(row,unit_id=2,recipient_id=2,**({'source_recipient_id':2} if row['event']==CHAIN_EVENT else {})) for row in krolik_bridge()]
    out=search_team_rounds(**args)
    state=replay(args,out)
    assert any(b['buff_id']==501100 for row in state['team_active_buffs'] for b in row['active_buffs'])
