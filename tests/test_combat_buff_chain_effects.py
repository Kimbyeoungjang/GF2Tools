"""Every rank-bound gauge/dispatch path, with explicit observed transitions."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, EFFECT_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from test_combat_buff_chains import seed, events
from test_combat_buff_chain_bridges import action, run
from test_team_survival import m, REV
from test_team_resources import init, cast
from test_batch_search import single, round_plan


def cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_EFFECT_COMMANDS',{}):continue
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            queue=list(paths)
            while queue:
                bid=queue.pop(0)
                for cmd in refs['commands'].get(bid,()):
                    if cmd['opcode']==5 and cmd['buff_id'] not in paths:
                        paths[cmd['buff_id']]=paths[bid]+[action(bid,cmd)]
                        queue.append(cmd['buff_id'])
            for bid,cmds in refs['effects'].items():
                for cmd in cmds:
                    if cmd['opcode'] not in (7,24): continue
                    yield pytest.param(did,rank,bid,cmd,paths[bid],id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


CASES=list(cases())


def effect(bid,cmd,recipient=2,before=3,after=4):
    row=dict(event=EFFECT_EVENT,unit_id=1,source_recipient_id=1,source_buff_id=bid,
             command_index=cmd['command_index'],opcode=cmd['opcode'],activation_observed=True)
    return row | (dict(recipient_id=recipient,points_before=before,points_after=after) if cmd['opcode']==7 else dict(raw_actor_operand=cmd['raw_operands'][0]))


def numbered(*rows):
    return [dict(row,occurrence=i) for i,row in enumerate(rows,1)]


@pytest.mark.parametrize('did,rank,bid,cmd,path',CASES)
def test_every_effect_path(did,rank,bid,cmd,path):
    ms=[m(1,did,rank),m(2,1039)]
    base=numbered(init(1,2,points=3),*events(*path))
    row=effect(bid,cmd)
    if cmd['opcode']==7:
        for after in (0,3,6):
            es=numbered(*base,row|dict(points_after=after));original=deepcopy(es)
            out=run(es,ms)
            assert es==original
            change=out['team_observed_chain_gauge_changes'][0]
            assert change['observed_delta']==after-3
            assert out['team_resource_states'][2]['remaining_points']==after
            assert not out['team_resource_wasted_gain_complete'][2]
            assert not change['nominal_gain_confirmed'] and not change['wasted_gain_confirmed']
        for bad in (dict(points_before=2),dict(points_after=7),dict(points_after=True),dict(recipient_id=99)):
            with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
    else:
        out=run(numbered(*base,row),ms)
        assert out['team_resource_states'][2]['remaining_points']==3
        assert not out['trace'][-1]['damage_confirmed'] and not out['trace'][-1]['summon_creation_confirmed']
        with pytest.raises(ValueError):run(numbered(*base,row|dict(raw_actor_operand=row['raw_actor_operand']+1)),ms)
    ref=out['trace'][-1]['chain_effect_reference']
    assert ref['raw_operands']==cmd['raw_operands'] and ref['source_grant_occurrence']==len(base)
    assert not ref['operand_semantics_confirmed'] and not ref['automatic_activation_confirmed']
    assert out['trace'][-1]['buff_changes']==[] and out['expected_total']==dict(before=0,after=0)
    for bad in (dict(activation_observed=False),dict(source_grant_occurrence=1),dict(command_index=1024),dict(unit_id=2),dict(source_recipient_id=99)):
        with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
    with pytest.raises(ValueError,match='중복'):run(numbered(*base,row,row),ms)
    with pytest.raises(ValueError,match='활성 원인'):run(numbered(*base,dict(event='observe_remove',recipient_id=1,buff_id=bid),row),ms)
    assert not run(base,ms)['team_observed_chain_gauge_changes']


def test_scope():
    assert len(CASES)==484
    assert len({c.values[0] for c in CASES})==34
    assert sum(c.values[3]['opcode']==7 for c in CASES)==264


def example(op=7):
    for case in CASES:
        did,rank,bid,cmd,path=case.values
        if cmd['opcode']==op and did not in DEDICATED and len(path)==1:
            return did,rank,bid,cmd,path
    raise AssertionError('root missing')


@pytest.mark.parametrize('op',[7,24])
@pytest.mark.parametrize('multi',[False,True])
def test_search(op,multi):
    did,rank,bid,cmd,path=example(op)
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    rows=path+[effect(bid,cmd,recipient=1)]
    args=single(did,rank,sid,rows)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args); replay=out['best_replay_events']
    else:
        out=search_team_orders(**args);n=args['events'][-1]['occurrence']+1
        replay=args['events']+[cast(n,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    assert out['ranked_orders']==1
    state=run(replay,[m(1,did,rank)])
    assert state['trace'][-1]['chain_effect_reference']['opcode']==op
    assert state['team_resource_states'][1]['remaining_points']==(4 if op==7 else 3)
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_effect_references']==chain_references(BY_DOLL[did],rank,include_effects=True)


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('op',[7,24])
def test_dedicated_search(did,op):
    from test_combat_dedicated_followup_observations import scenario,replay
    refdid,rank,bid,cmd,path=example(op)
    args,entries=scenario(did,0);args['members'][1]=m(2,refdid,rank)
    args['events']=numbered(init(1,2,points=3),*args['events'])
    entries[0]['followups']=[dict(row,unit_id=2,**({'recipient_id':2} if 'recipient_id' in row else {}),**({'source_recipient_id':2} if 'source_recipient_id' in row else {})) for row in path+[effect(bid,cmd)]]
    out=search_team_rounds(**args);state=replay(args,out)
    assert any(r.get('chain_effect_reference',{}).get('opcode')==op for r in state['trace'])
    assert state['team_resource_states'][2]['remaining_points']==(4 if op==7 else 3)


def test_gauge_changes_branch_readiness_without_automatic_gain():
    from test_batch_search import cast_action
    from test_team_search import config
    did,rank,bid,cmd,path=example()
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    other=10210701
    a=cast_action(sid,path+[effect(bid,cmd,before=1,after=3)],name='gain')
    b=cast_action(other,[],unit=2,cost=3,name='spend')
    args=config([a,b]);args.update(members=[m(1,did,rank),m(2,1021)],
        events=numbered(init(1,1,[(sid,0)]),init(2,2,[(other,0)],points=1),events()[0]))
    out=search_team_orders(**args)
    assert out['declared_orders']==2 and out['ranked_orders']==1
    assert out['comparison_groups'][0]['best_orders']==[['gain','spend']]
    leaf=next(r for r in out['branches'] if r['leaf'] and r['status']=='replayed')
    assert leaf['snapshot']['resource_states'][2]['remaining_points']==0
    assert leaf['snapshot']['chain_gauge_changes'][0]['observed_delta']==2
    args['rounds']=[round_plan(args.pop('actions'),2)];args.pop('action_count')
    out=search_team_rounds(**args)
    assert out['ranked_orders']==1
    leaf=out['branches'][-1] if out['branches'][-1]['status']=='replayed' else next(r for r in out['branches'] if len(r['path'])==2 and r['status']=='replayed')
    assert leaf['snapshot']['resources'][2]['points']==0
    assert leaf['snapshot']['chain_gauge_changes'][0]['observed_delta']==2


def test_gauge_requires_enrolled_living_recipient():
    from test_team_survival import ally, damage
    did,rank,bid,cmd,path=example()
    row=effect(bid,cmd)
    ms=[m(1,did,rank),m(2,1039)]
    with pytest.raises(ValueError,match='원장 초기화'):
        run(events(*path,row),ms)
    es=numbered(init(1,2),*events(*path),ally(1,2,hp=100,shield=0),damage(1,hp_lost=100,shield_consumed=0),row)
    with pytest.raises(ValueError,match='생존'):
        run(es,ms)
